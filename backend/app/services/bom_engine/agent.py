import tempfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

from app.services.extractor.dwg_converter import convert_dwg_to_dxf
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from ezdxf.lldxf.const import DXFStructureError
from paddleocr import PaddleOCR
from pdf2image import convert_from_path
import numpy as np
import cv2
import uuid
import openpyxl
import docx  # python-docx 库
import fitz  # PyMuPDF 库
import ezdxf
import shutil
from typing import Dict, Any, List
import logging
import json
import uvicorn
import torch
import os
import re
# 强制禁用 OneDNN/MKLDNN
os.environ["FLAGS_use_mkldnn"] = "0"
# 防止多线程冲突
os.environ["OMP_NUM_THREADS"] = "1"
# 【新增这一行】：允许重复加载 OpenMP 运行库，解决 Paddle 和 Torch 的冲突
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)
POPPLER_BIN = os.path.join(
    PROJECT_ROOT, "poppler", "poppler-26.02.0", "Library", "bin"
)


class QuoteAgent:
    """
    智能报价系统决策大脑：负责任务路由、调用解析器与 RAG 引擎，并管理生命周期。
    集成 DeepSeek 进行 BOM 推演与物料识别。
    """

    def __init__(self):
        self.temp_dir = "upload"

        # ---- 强制只读取 DeepSeek 相关的环境变量 ----
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError("未检测到 DEEPSEEK_API_KEY 环境变量，请在系统变量中配置。")

        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")

        self.llm = ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=base_url,
            temperature=0.3,
            max_tokens=4096,
            timeout=60.0
        )

        # 使用轻量级中文开源模型 m3e-base 进行文本向量化 (首次运行会自动下载)
        self.embeddings = HuggingFaceEmbeddings(model_name="moka-ai/m3e-base")
        self.vector_store_path = "rag_faiss_index"

        # 如果本地已有知识库，则加载；否则设为 None 等待首次创建
        if os.path.exists(self.vector_store_path):
            self.vector_store = FAISS.load_local(
                self.vector_store_path,
                self.embeddings,
                allow_dangerous_deserialization=True  # 允许加载本地 FAISS 文件
            )
            logger.info("已成功加载本地 RAG 知识库。")
        else:
            self.vector_store = None
            logger.info("未检测到本地知识库，等待初始化配置。")

        # 初始化 OCR 引擎 (首次运行会自动下载模型，耗时较长，请保持网络通畅)
        logger.info("正在加载 PaddleOCR 模型...")
        self.ocr = PaddleOCR(use_angle_cls=True, lang="ch")

        logger.info(
            f"QuoteAgent 初始化完成 | DeepSeek 网关: {base_url} | 模型: {model_name}"
        )

        #  初始化标准名词典
        self.standard_material_dict = {
            "微型断路器": ["微断", "MCB", "小型断路器", "C65", "C45"],
            "塑壳断路器": ["塑壳", "MCCB", "塑壳开关"],
            "双电源转换开关": ["双电源", "ATS", "ATSE"],
            "浪涌保护器": ["防雷器", "SPD", "浪涌"]
        }

        # 将其反转为 {别名: 标准名} 的扁平字典，实现 O(1) 极速查找
        self.alias_to_std = {}
        for std_name, aliases in self.standard_material_dict.items():
            for alias in aliases:
                self.alias_to_std[alias.upper()] = std_name

    # ==========================================
    # 公共入口
    # ==========================================
    def run_task(self, file_path: str, task_type: str, knowledge_type: str = "price_dict") -> Dict[str, Any]:
        logger.info(
            f"Agent 接收新任务 | 类型: {task_type} | 知识类型: {knowledge_type} | 文件: {file_path}")

        try:
            if task_type == "generate_bom":
                result = self._handle_generate_bom(file_path)
            elif task_type == "update_knowledge":
                result = self._handle_update_knowledge(
                    file_path, knowledge_type)
            else:
                raise ValueError(f"未知的任务类型: {task_type}")

            return {"status": "success", "data": result}

        except Exception as e:
            logger.error(f"Agent 任务执行失败: {str(e)}")
            return {"status": "error", "message": str(e)}

    def run_task_multi(self, file_paths: List[str], task_type: str) -> Dict[str, Any]:
        """多文件联合任务处理总线"""
        logger.info(
            f"Agent 接收多源联合任务 | 类型: {task_type} | 文件数: {len(file_paths)}")
        try:
            if task_type == "consistency_check":
                result = self._handle_consistency_check(file_paths)
            elif task_type == "change_impact":  # 【新增分支】
                result = self._handle_change_impact(file_paths)
            else:
                raise ValueError(f"未知的多文件任务类型: {task_type}")
            return {"status": "success", "data": result}
        except Exception as e:
            logger.error(f"Agent 多文件联合任务执行失败: {str(e)}")
            return {"status": "error", "message": str(e)}

    # ==========================================
    # 核心工作流 1：生成 BOM
    # ==========================================

    def _handle_generate_bom(self, file_path: str) -> Dict:
        ext = os.path.splitext(file_path)[1].lower()
        image_url = None
        # 1. 根据后缀路由到不同的解析引擎
        if ext == ".dwg":
            extracted_features = self._parse_dwg_for_bom(file_path)
        elif ext == ".pdf":
            # 将 PDF 独立出来，交由图纸 OCR 引擎处理以保留空间坐标
            extracted_features = self._parse_image_pdf_for_bom(file_path)
            image_url = extracted_features.get("image_url")
        elif ext in [".doc", ".docx", ".txt"]:
            # Word 文档继续走纯文本提取
            extracted_features = self._parse_document(file_path)
        elif ext in [".xls", ".xlsx"]:
            extracted_features = self._parse_excel(file_path)
        else:
            raise ValueError(f"不支持的图纸/清单格式: {ext}")

        # 2. 调用 LLM 进行检索与推演
        bom_result = self._retrieve_and_reason_bom(extracted_features)

        response_data = {
            "file_type": ext,
            "generated_bom": bom_result,
            "message": "BOM 生成完毕",
        }
        if image_url:
            response_data["image_url"] = image_url
        return response_data

    # ==========================================
    # 核心工作流 2：更新知识库
    # ==========================================
    def _handle_update_knowledge(self, file_path: str, knowledge_type: str) -> Dict:
        ext = os.path.splitext(file_path)[1].lower()

        # 1. 根据文件类型提取知识
        if ext == ".dwg":
            components_data = self._extract_knowledge_from_dwg(file_path)
        elif ext in [".xls", ".xlsx"]:
            if knowledge_type == "price_dict":
                components_data = self._extract_knowledge_from_excel_knowledge(
                    file_path)
            elif knowledge_type == "history_bom":
                # 调用你根据我们上一轮讨论所编写的“历史经验入库”函数
                components_data = self._extract_knowledge_from_historical_bom(
                    file_path)
            else:
                raise ValueError(f"未知的 Excel 知识类型: {knowledge_type}")
        else:
            raise ValueError(f"知识配置目前仅支持 DWG 图纸或 Excel 价格字典，当前格式: {ext}")

        # 2. 转化为向量文档
        docs = []
        for comp in components_data:
            # 【新增】如果存在类型信息，则将其置于最前，增强分类的语义权重
            type_info = f"泛化类型: {comp.get('type')}, " if comp.get(
                'type') else ""

            name_info = f"标准名词: {comp.get('name', '未知')}"

            # 如果有型号才拼接型号（适用于 DWG 提取过来的数据）
            specs_info = f", 规格型号: {comp.get('specs')}" if comp.get(
                'specs') else ""

            # 如果有价格才拼接价格（适用于 Excel 提取过来的数据）
            price_info = f", 单价参考: {comp.get('price')}元" if comp.get(
                'price') else ""

            # 【修改】拼接出包含类型的完整句子
            content = f"{type_info}{name_info}{specs_info}{price_info}"
            docs.append(Document(page_content=content,
                        metadata={"source": file_path}))

        # 3. 存入本地 FAISS 向量库
        if self.vector_store is None:
            self.vector_store = FAISS.from_documents(docs, self.embeddings)
        else:
            self.vector_store.add_documents(docs)

        self.vector_store.save_local(self.vector_store_path)
        inserted_count = len(docs)

        return {
            "inserted_items": inserted_count,
            "message": f"成功解析文件，已将 {inserted_count} 条规则存入 RAG 知识库",
        }

    # ==========================================
    # 核心工作流 3：多源一致性检验
    # ==========================================
    def _handle_consistency_check(self, file_paths: List[str]) -> Dict:
        combined_features = {
            "图纸提取特征": [],
            "主元器件清单特征": [],
            "文档约束特征": []
        }

        # 1. 严格分离：先解析提取新上传的工程图纸和各类组件，合并为统一上下文环境
        for file_path in file_paths:
            ext = os.path.splitext(file_path)[1].lower()
            logger.info(f"正在进行一致性前置解析，处理文件: {file_path}")
            if ext == ".dwg":
                combined_features["图纸提取特征"].append(
                    self._parse_dwg_for_bom(file_path))
            elif ext == ".pdf":
                # 对于一致性检验场景，假定PDF为图纸
                combined_features["图纸提取特征"].append(
                    self._parse_image_pdf_for_bom(file_path))
            elif ext in [".xls", ".xlsx"]:
                combined_features["主元器件清单特征"].append(
                    self._parse_excel(file_path))
            elif ext in [".doc", ".docx", ".txt"]:
                combined_features["文档约束特征"].append(
                    self._parse_document(file_path))

        # 2. 执行自动化比对：将聚合的组件清单与文档特征交由决策端推演
        report_data = self._reason_consistency(combined_features)

        return {
            "task": "consistency_check",
            "report": report_data,
            "message": "多源文件一致性检验完毕"
        }

    def _reason_consistency(self, combined_features: Dict) -> dict:
        """核心检验算法引擎"""
        logger.info("启动大模型深度一致性推演管线...")
        features_json_str = json.dumps(combined_features, ensure_ascii=False)

        # 溢出保护
        if len(features_json_str) > 80000:
            logger.warning("多源特征集过大，将进行截断...")
            features_json_str = features_json_str[:80000] + "...[内容已截断]"

        prompt_template = ChatPromptTemplate.from_messages([
            ("system", (
                "你是一名顶尖的低压电气总工，正在执行工程项目的多源数据一致性审核任务。\n"
                "用户已经预先提取了图纸特征、Excel物料清单以及Word配置约束文本，请比对它们的内容。\n\n"
                "【严格比对规则】：\n"
                "1. 数值校验：交叉核对图纸解析的柜内元器件数量与Excel清单中的物料数量是否存在偏差。\n"
                "2. 约束穿透：提取Word文本中的全局要求（如：强制某品牌、必须满足IP等级），核查图纸和清单中是否出现违规物料。\n"
                "3. 拓扑冲突：识别出仅在图纸中出现但清单遗漏（漏报），或清单存在但图纸未画出（多报）的情况。\n\n"
                "【强制输出规范】：\n"
                "只返回一个合法的 JSON 对象，不加任何 markdown 包装格式。格式要求：\n"
                "{{\n"
                "  \"summary\": \"高度一致/存在轻微偏差/存在重大缺陷等总结，50字内\",\n"
                "  \"discrepancies\": [\n"
                "    {{\"type\": \"品牌违规/数量缺失/型号不符...\", \"description\": \"具体发生在哪里的详细情况描述\", \"suggestion\": \"专业修复建议\"}}\n"
                "  ],\n"
                "  \"conclusion\": \"审核结果最终结论与放行/阻断判定\"\n"
                "}}"
            )),
            ("user", (
                "【已完成解析的多源数据集】：\n"
                "{features_json}\n\n"
                "请严格按照输出规范生成校验 JSON。"
            ))
        ])

        chain = prompt_template | self.llm

        try:
            response = chain.invoke({"features_json": features_json_str})
            raw = response.content.strip()
            parsed_json = self._safe_parse_json(raw)
            if isinstance(parsed_json, dict):
                logger.info("一致性差异报告推演成功")
                return parsed_json
            return {"summary": "分析失败", "discrepancies": [], "conclusion": "JSON反序列化异常"}
        except Exception as e:
            logger.error(f"一致性检验过程发生异常: {e}")
            return {
                "summary": "分析中断",
                "discrepancies": [{"type": "系统错误", "description": str(e), "suggestion": "检查 API 连接或文件是否过大"}],
                "conclusion": "暂无有效结论"
            }

    # ==========================================
    # 核心工作流 4：多版本变更影响分析
    # ==========================================
    def _handle_change_impact(self, file_paths: List[str]) -> Dict:
        combined_features = {
            "版本数据": []
        }

        # 将不同版本的文件分别解析，并带上文件名标识，方便大模型区分新旧
        for file_path in file_paths:
            ext = os.path.splitext(file_path)[1].lower()
            logger.info(f"正在解析变更对比文件: {file_path}")

            file_data = {"filename": os.path.basename(
                file_path), "content": {}}
            if ext == ".dwg":
                file_data["content"] = self._parse_dwg_for_bom(file_path)
            elif ext == ".pdf":
                file_data["content"] = self._parse_image_pdf_for_bom(file_path)
            elif ext in [".xls", ".xlsx"]:
                file_data["content"] = self._parse_excel(file_path)
            elif ext in [".doc", ".docx", ".txt"]:
                file_data["content"] = self._parse_document(file_path)

            combined_features["版本数据"].append(file_data)

        # 触发变更推演
        report_data = self._reason_change_impact(combined_features)

        return {
            "task": "change_impact",
            "report": report_data,
            "message": "变更影响分析完毕"
        }

    def _reason_change_impact(self, combined_features: Dict) -> dict:
        """核心变更影响推演算法"""
        logger.info("启动大模型变更影响深度推演管线...")
        features_json_str = json.dumps(combined_features, ensure_ascii=False)

        # 溢出保护
        if len(features_json_str) > 80000:
            logger.warning("多版本特征集过大，将进行截断...")
            features_json_str = features_json_str[:80000] + "...[内容已截断]"

        prompt_template = ChatPromptTemplate.from_messages([
            ("system", (
                "你是一名顶尖的低压电气总工，正在执行工程项目的【版本变更影响分析】任务。\n"
                "用户上传了不同版本的图纸、清单或技术规范文档的解析结果，请比对它们的内容（通过文件名判断新旧版本或不同对照组）。\n\n"
                "【严格比对规则】：\n"
                "1. 识别新增、删除、修改的元器件或技术约束（如数量增减、参数变更、品牌替换）。\n"
                "2. 评估变更对整体报价和工程量的影响（例如断路器极数从3P变4P会导致成本上升）。\n\n"
                "【强制输出规范】：\n"
                "只返回一个合法的 JSON 对象，不加任何 markdown 包装格式。格式要求：\n"
                "{{\n"
                "  \"summary\": \"变更总体概况，50字内\",\n"
                "  \"changes\": [\n"
                "    {{\"type\": \"新增/删除/修改\", \"item\": \"具体物料或条款名称\", \"description\": \"变更前后的具体细节对比\", \"impact\": \"对成本或工程量的具体影响评估\"}}\n"
                "  ],\n"
                "  \"conclusion\": \"变更最终影响结论与评审建议\"\n"
                "}}"
            )),
            ("user", (
                "【已完成解析的多版本数据集】：\n"
                "{features_json}\n\n"
                "请严格按照输出规范生成变更影响分析 JSON。"
            ))
        ])

        chain = prompt_template | self.llm

        try:
            response = chain.invoke({"features_json": features_json_str})
            raw = response.content.strip()
            parsed_json = self._safe_parse_json(raw)
            if isinstance(parsed_json, dict):
                logger.info("变更影响报告推演成功")
                return parsed_json
            return {"summary": "分析失败", "changes": [], "conclusion": "JSON反序列化异常"}
        except Exception as e:
            logger.error(f"变更影响过程发生异常: {e}")
            return {
                "summary": "分析中断",
                "changes": [{"type": "系统错误", "item": "N/A", "description": str(e), "impact": "N/A"}],
                "conclusion": "暂无有效结论"
            }

    # ==========================================
    # 交互式截取专用工作流
    # ==========================================
    def convert_pdf_for_preview(self, file_path: str) -> list:
        """将 PDF 转换为图片，供前端展示和截取"""
        logger.info(f"正在将 PDF 转换为预览图: {file_path}")
        try:
            # 使用现有配置将 PDF 转为高清晰度图片[cite: 18]
            images = convert_from_path(
                file_path, dpi=300, poppler_path=POPPLER_BIN
            )
            image_urls = []
            for i, image in enumerate(images):
                img_name = f"preview_{uuid.uuid4().hex[:8]}_page_{i}.png"
                img_path = os.path.join(self.temp_dir, img_name)
                image.save(img_path, 'PNG')
                # 假设通过静态路由访问 /static/...
                image_urls.append(f"/static/{img_name}") 
            return image_urls
        except Exception as e:
            logger.error(f"PDF 转换预览图失败: {e}")
            raise e

    def convert_drawing_for_preview(self, file_path: str) -> list:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            return self.convert_pdf_for_preview(file_path)
        if ext == ".dwg":
            return self.convert_dwg_for_preview(file_path)
        raise ValueError(f"交互式预览仅支持 PDF/DWG，当前格式: {ext}")

    def convert_dwg_for_preview(self, file_path: str) -> list:
        work_dir = tempfile.mkdtemp(prefix="dwg_preview_", dir=self.temp_dir)
        input_dir = os.path.join(work_dir, "oda_input")
        output_dir = os.path.join(work_dir, "oda_output")

        try:
            os.makedirs(input_dir, exist_ok=True)
            os.makedirs(output_dir, exist_ok=True)

            file_name = os.path.basename(file_path)
            shutil.copy2(file_path, os.path.join(input_dir, file_name))

            success = convert_dwg_to_dxf(input_dir, output_dir)
            if not success:
                raise RuntimeError("ODA 转换 DWG 到临时 DXF 失败")

            dxf_path = os.path.join(output_dir, os.path.splitext(file_name)[0] + ".dxf")
            if not os.path.exists(dxf_path):
                raise FileNotFoundError("ODA 转换成功但未找到临时 DXF 文件")

            doc = ezdxf.readfile(dxf_path)
            msp = doc.modelspace()

            plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS"]
            plt.rcParams["axes.unicode_minus"] = False

            fig = plt.figure(figsize=(16, 12), dpi=200)
            fig.patch.set_facecolor("white")
            ax = fig.add_axes([0, 0, 1, 1])
            ax.set_facecolor("white")
            ax.set_axis_off()

            Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(msp, finalize=True)

            img_name = f"preview_{uuid.uuid4().hex[:8]}_dwg.png"
            img_path = os.path.join(self.temp_dir, img_name)
            fig.savefig(img_path, dpi=200, bbox_inches="tight", pad_inches=0.05, facecolor="white")
            plt.close(fig)

            return [f"/static/{img_name}"]
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)



    

    def _handle_cropped_image_bom(self, file_path: str) -> Dict:
        """处理前端传来的局部截取图片，进行 OCR 和 BOM 推演"""
        logger.info(f"接收到局部截取图片，开始处理: {file_path}")
        
        extracted_features = {
            "解析状态": "成功",
            "分区提取内容": []
        }
        
        try:
            # 1. 直接对截取图片进行 PaddleOCR 识别[cite: 18]
            result = self.ocr.ocr(file_path)
            raw_elements = []
            
            if result and result[0]:
                for line in result[0]:
                    box = line[0]
                    text = line[1][0]
                    if text and len(text.strip()) > 1:
                        raw_elements.append({
                            "content": text.strip(),
                            "x": box[0][0],
                            "y": box[0][1]
                        })

            # 按 Y 坐标优先排序，再按 X 排序[cite: 18]
            raw_elements.sort(key=lambda e: (e['y'], e['x']))
            sorted_contents = [e['content'] for e in raw_elements]

            # 相邻去重[cite: 18]
            compressed_contents = []
            for item in sorted_contents:
                if not compressed_contents or item != compressed_contents[-1]:
                    compressed_contents.append(item)

            if compressed_contents:
                extracted_features["分区提取内容"].append({
                    "区域编号": "用户手动截取区域",
                    "文本序列": compressed_contents
                })
                
            # 2. 调用 LLM 进行检索与推演 (复用原有 RAG 链路)[cite: 18]
            bom_result = self._retrieve_and_reason_bom(extracted_features)
            
            return {
                "file_type": "image",
                "generated_bom": bom_result,
                "message": "局部截取 BOM 推演完毕",
            }
            
        except Exception as e:
            logger.error(f"截图解析失败: {str(e)}")
            raise e
        
    # ==========================================
    # 解析模块（从文件中提取结构化特征）
    # ==========================================
    def _normalize_component(self, raw_str: str) -> dict:
        """
        核心归一化方法：将原始字符串拆分为 标准名称 + 核心规格参数
        """
        raw_str = raw_str.upper().strip()
        standard_name = raw_str
        extracted_specs = []

        # 1. 提取极性/极数 (例如: 1P, 3P, 4P, 1P+N)
        pole_match = re.search(r'([1-4]P(?:\+N)?)', raw_str)
        if pole_match:
            extracted_specs.append(pole_match.group(1))
            raw_str = raw_str.replace(pole_match.group(1), "")  # 剥离已提取特征

        # 2. 提取电流安培数 (例如: 63A, 250A, 1000A)
        amp_match = re.search(r'(\d{1,4}A)', raw_str)
        if amp_match:
            extracted_specs.append(amp_match.group(1))
            raw_str = raw_str.replace(amp_match.group(1), "")

        # 3. 提取分断能力或其他特征 (例如: 6kA, 30mA)
        ka_match = re.search(r'(\d+K?A|\d+mA)', raw_str)
        if ka_match and ka_match.group(1) not in extracted_specs:
            extracted_specs.append(ka_match.group(1))
            raw_str = raw_str.replace(ka_match.group(1), "")

        # 4. 字典映射别名到标准名称
        # 提取剩下的纯文本部分作为基准名
        clean_name = re.sub(r'[^A-Z\u4e00-\u9fa5]', '', raw_str)

        # 遍历扁平字典进行子串匹配
        for alias, std_name in self.alias_to_std.items():
            if alias in clean_name:
                standard_name = std_name
                break
        else:
            # 如果没匹配到，保留原样但去除多余空白
            standard_name = clean_name if clean_name else raw_str.strip()

        # 组合最终的标准规格字符串
        final_spec = " ".join(extracted_specs)
        return {
            "standard_name": standard_name,
            "specs": final_spec,
            "combined": f"{standard_name} {final_spec}".strip()
        }

    def _parse_dwg_for_bom(self, file_path: str) -> Dict:
        logger.info(f"启动 DWG 拓扑解析引擎，准备处理文件: {file_path}")

        # 1. 准备 ODA 转换所需的临时输入/输出目录
        base_dir = os.path.dirname(file_path)
        input_dir = os.path.join(base_dir, "oda_input")
        output_dir = os.path.join(base_dir, "oda_output")

        os.makedirs(input_dir, exist_ok=True)
        os.makedirs(output_dir, exist_ok=True)

        # 2. 将待处理的单个 dwg 文件复制到 input_dir 中
        file_name = os.path.basename(file_path)
        temp_input_path = os.path.join(input_dir, file_name)
        shutil.copy2(file_path, temp_input_path)

        # 3. 调用你的 ODA 转换脚本
        success = convert_dwg_to_dxf(input_dir, output_dir)

        if not success:
            raise RuntimeError("ODA 转换 DWG 到 DXF 失败")

        # 4. 获取转换后的 DXF 文件路径
        dxf_file_name = os.path.splitext(file_name)[0] + ".dxf"
        dxf_file_path = os.path.join(output_dir, dxf_file_name)

        if not os.path.exists(dxf_file_path):
            raise FileNotFoundError("转换成功但未找到生成的 DXF 文件")

        # 5. 使用 ezdxf 读取并提取特征
        logger.info(f"DXF 文件已生成: {dxf_file_path}，准备提取特征...")
        extracted_features = {
            "解析状态": "成功",
            "提取文本": [],
            "图块引用": []
        }

        try:
            # 读取 DXF 文档
            doc = ezdxf.readfile(dxf_file_path)
            msp = doc.modelspace()

            raw_elements = []  # 用来存放带坐标的原始元素

            # A. 提取文本，并记录 X, Y 坐标
            for text_entity in msp.query('TEXT MTEXT'):
                # 获取插入点坐标
                insert = text_entity.dxf.insert

                if text_entity.dxftype() == 'TEXT':
                    text_content = text_entity.dxf.text.strip()
                else:  # MTEXT
                    text_content = text_entity.text.strip()

                if text_content and len(text_content) > 1:
                    raw_elements.append({
                        "type": "text",
                        "content": text_content,
                        "x": insert.x,
                        "y": insert.y
                    })

            # B. 提取图块，并记录坐标
            for insert_entity in msp.query('INSERT'):
                block_name = insert_entity.dxf.name
                if block_name and not block_name.startswith("*"):
                    insert = insert_entity.dxf.insert
                    raw_elements.append({
                        "type": "block",
                        "content": block_name,
                        "x": insert.x,
                        "y": insert.y
                    })

            # C. 核心逻辑：按 X 坐标(从左到右)升序排序，如果 X 相同则按 Y 坐标(从上到下)降序排序
            raw_elements.sort(key=lambda e: (e['x'], -e['y']))

            # 提取排序后的纯文本内容 (去掉坐标，节省发给大模型的 Token)
            sorted_contents = [e['content'] for e in raw_elements]

            # 由于不能全局去重（会破坏分柜），我们可以做一个“相邻去重”（合并挨在一起的重复文字）
            # 这既能保留不同柜子的相同元件，又能压缩冗余
            compressed_contents = []
            for item in sorted_contents:
                if not compressed_contents or item != compressed_contents[-1]:
                    compressed_contents.append(item)

            extracted_features["有序提取内容"] = compressed_contents

            logger.info(f"特征提取完毕: 按空间顺序排列的 {len(compressed_contents)} 个有效实体")

        except IOError:
            logger.error(f"读取 DXF 文件失败: {dxf_file_path}")
            extracted_features["解析状态"] = "读取失败"
        except DXFStructureError as e:
            logger.error(f"DXF 结构错误: {str(e)}")
            extracted_features["解析状态"] = "文件损坏或结构异常"
        except Exception as e:
            logger.error(f"解析 DXF 时发生未知错误: {str(e)}")
            extracted_features["解析状态"] = f"未知异常: {str(e)}"

        # 6. 清理临时转换目录
        shutil.rmtree(input_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)

        # 返回真实提取的特征数据给 LLM
        return extracted_features

    def _parse_image_pdf_for_bom(self, file_path: str) -> Dict:
        logger.info(f"启动基于 OpenCV 物理隔离的 PDF OCR 拓扑解析引擎: {file_path}")

        # 生成带 UUID 的唯一图片名，防止并发覆盖
        unique_img_name = f"pdf_page_{uuid.uuid4().hex[:8]}.png"

        extracted_features = {
            "解析状态": "成功",
            "分区提取内容": [],  # 数据结构升级为按物理区域分组
            # 【新增】返回图片地址供前端使用
        }

        try:
            # 1. 将 PDF 转为高清晰度图片
            images = convert_from_path(
                file_path, dpi=300, poppler_path=POPPLER_BIN)
            img_path = os.path.join(self.temp_dir, unique_img_name)
            images[0].save(img_path, 'PNG')

            # 2. 调用 OpenCV 进行机柜边界切割
            logger.info("开始执行 OpenCV 物理边框隔离...")
            cabinet_images = self._segment_image_by_cabinets(img_path)

            # 3. 对切割出的每个柜体图片独立执行 OCR
            for idx, region_img in enumerate(cabinet_images):
                region_name = f"物理切割区域_{idx + 1}"
                temp_region_path = os.path.join(
                    self.temp_dir, f'temp_region_{idx}.jpg')

                # 暂时保存切割后的局部图供 PaddleOCR 读取
                cv2.imwrite(temp_region_path, region_img)

                logger.info(f"正在对 {region_name} 执行 OCR...")
                result = self.ocr.ocr(temp_region_path)

                raw_elements = []
                if result and result[0]:
                    for line in result[0]:
                        box = line[0]
                        text = line[1][0]
                        if text and len(text.strip()) > 1:
                            # 局部图坐标系，取左上角
                            raw_elements.append({
                                "content": text.strip(),
                                "x": box[0][0],
                                "y": box[0][1]
                            })

                # 柜内元件通常从上到下排布，所以优先按 Y 坐标(从上到下)排序，再按 X 排序
                raw_elements.sort(key=lambda e: (e['y'], e['x']))
                sorted_contents = [e['content'] for e in raw_elements]

                # 相邻去重
                compressed_contents = []
                for item in sorted_contents:
                    if not compressed_contents or item != compressed_contents[-1]:
                        compressed_contents.append(item)

                if compressed_contents:
                    extracted_features["分区提取内容"].append({
                        "区域编号": region_name,
                        "文本序列": compressed_contents
                    })

                # 清理局部图
                os.remove(temp_region_path)

            # 清理全图
            if os.path.exists(img_path):
                os.remove(img_path)

            logger.info(f"OCR 提取完毕，共划分 {len(cabinet_images)} 个独立物理区域。")

        except Exception as e:
            logger.error(f"解析 PDF 图片失败: {str(e)}")
            extracted_features["解析状态"] = f"OCR 解析异常: {str(e)}"

        return extracted_features

    def _parse_document(self, file_path: str) -> Dict:
        logger.info(f"启动 PDF/Word NLP 解析引擎，准备处理文件: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        extracted_text = ""

        try:
            # 1. 根据文件扩展名选择不同的解析方案
            if ext == ".pdf":
                # 解析 PDF
                doc = fitz.open(file_path)
                for page in doc:
                    extracted_text += page.get_text() + "\n"
                doc.close()

            elif ext in [".docx", ".doc"]:
                # 解析 Word (注意: python-docx 仅原生支持 .docx)
                if ext == ".doc":
                    logger.warning(".doc 格式可能兼容性不佳，强烈建议转换为 .docx")
                doc = docx.Document(file_path)
                extracted_text = "\n".join(
                    [paragraph.text for paragraph in doc.paragraphs])

            elif ext == ".txt":
                # 解析纯文本
                with open(file_path, "r", encoding="utf-8") as f:
                    extracted_text = f.read()

            else:
                raise ValueError(f"不支持的文档格式: {ext}")

            # 2. 数据清洗
            cleaned_text = extracted_text.strip()
            if not cleaned_text:
                logger.warning(f"文档 {file_path} 解析完毕，但未发现有效文本内容。")
                return {"解析状态": "空文档", "提取文本": ""}

            # 3. 长度限制保护 (防止超长文档导致 LLM Token 上限溢出)
            max_chars = 15000  # 根据你的 LLM 上下文窗口调整
            if len(cleaned_text) > max_chars:
                logger.warning(
                    f"文档内容过长 ({len(cleaned_text)} 字符)，已截断至 {max_chars}。")
                cleaned_text = cleaned_text[:max_chars] + "\n...[后续内容已截断]..."

            logger.info(
                f"文档解析成功，共提取 {len(cleaned_text)} 个字符，准备提交给 Agent 推演...")

            # 4. 返回提取的文本，后续通过 LangChain 传递给 LLM
            return {
                "解析状态": "成功",
                "文档类型": ext,
                "提取文本": cleaned_text
                # 注意：最终的 {"技术要求": "必须使用施耐德"} 是由大模型根据这里的"提取文本"生成的，
                # 所以我们只需要负责把原生文本抓取出来交给 Agent 即可。
            }

        except Exception as e:
            logger.error(f"解析文档失败: {str(e)}")
            return {
                "解析状态": "失败",
                "错误信息": str(e)
            }

    def _parse_excel(self, file_path: str) -> Dict:
        logger.info(f"启动 Excel 清单结构化引擎，准备处理文件: {file_path}")

        extracted_data = []
        total_rows = 0

        try:
            # 1. 加载 Excel 工作簿 (data_only=True 确保读取的是公式计算后的最终值，而不是公式本身)
            wb = openpyxl.load_workbook(file_path, data_only=True)

            # 2. 遍历所有工作表 (Sheet)
            for sheet_name in wb.sheetnames:
                sheet = wb[sheet_name]
                sheet_data = []

                # 3. 提取每一行的数据
                for row in sheet.iter_rows(values_only=True):
                    # 过滤掉完全为空的行 (全都是 None 或者空字符串)
                    if any(cell is not None and str(cell).strip() != "" for cell in row):
                        # 将 None 替换为空字符串，并统一转为字符串格式
                        cleaned_row = [
                            str(cell).strip() if cell is not None else "" for cell in row]
                        sheet_data.append(cleaned_row)

                if sheet_data:
                    row_count = len(sheet_data)
                    total_rows += row_count

                    # 4. 长度限制保护：为防止超大 Excel 撑爆 LLM 的 Token 上限，这里限制每个 Sheet 最多提取前 200 行
                    # (表头通常在第一行，200行能覆盖绝大多数低压电气柜的单表清单量)
                    max_rows = 1000
                    if row_count > max_rows:
                        logger.warning(
                            f"Sheet '{sheet_name}' 数据量过大 ({row_count} 行)，已截断至前 {max_rows} 行。")
                        sheet_data = sheet_data[:max_rows]

                    extracted_data.append({
                        "Sheet名称": sheet_name,
                        "数据行数": row_count,
                        "表格内容": sheet_data
                    })

            # 5. 释放内存
            wb.close()

            if not extracted_data:
                logger.warning(f"Excel {file_path} 解析完毕，但未发现有效数据。")
                return {"解析状态": "空表格", "清单总数": 0, "提取数据": []}

            logger.info(f"Excel 解析成功，共提取 {total_rows} 行有效数据，准备提交给 Agent 推演...")

            # 6. 返回结构化数据
            return {
                "解析状态": "成功",
                "清单总数": total_rows,
                "提取数据": extracted_data
                # 提取出的数据是一个二维列表（列表嵌套列表），LangChain / LLM 处理这种格式来提取 BOM 会非常轻松。
            }

        except Exception as e:
            logger.error(f"解析 Excel 失败: {str(e)}")
            return {
                "解析状态": "失败",
                "清单总数": 0,
                "错误信息": str(e)
            }

    def insert_bom_to_rag(self, bom_payload: dict) -> int:
        """将修改后的 BOM 转换为知识库特征并入库"""
        logger.info("准备将前端 BOM 数据推入 RAG...")
        docs = []

        bom_data = bom_payload.get("bom_data", {})
        if isinstance(bom_data, dict):
            for cabinet_name, items in bom_data.items():
                if isinstance(items, list):
                    for item in items:
                        name = item.get("名称", "")
                        specs = item.get("型号", "")
                        price = item.get("单价", "")
                        brand = item.get("品牌", "")
                        content = f"标准名词: {name}, 规格型号: {specs}, 品牌: {brand}, 单价参考: {price}元"
                        docs.append(Document(page_content=content, metadata={
                                    "source": "user_modified_bom", "cabinet": cabinet_name}))

        if docs:
            if self.vector_store is None:
                self.vector_store = FAISS.from_documents(docs, self.embeddings)
            else:
                self.vector_store.add_documents(docs)
            self.vector_store.save_local(self.vector_store_path)

        return len(docs)
    # ==========================================
    # 阶段 1：特征提纯 (Query Transformation) - 提取全局元器件列表
    # ==========================================

    def _extract_unique_components(self, features_json_str: str) -> list:
        logger.info("启动阶段 1：LLM 特征提纯与物料规范化...")

        # 准备标准词典文本注入给 LLM
        dict_context = "\n".join(
            [f"- 标准名: {k}, 常见别名: {', '.join(v)}" for k, v in self.standard_material_dict.items()])

        prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "你是一个资深的低压电气数据清洗专家。你的任务是从杂乱的图纸特征中，"
                "提取出所有需要查询价格的【独立元器件】和【柜体名称】，并进行去重和规范化。\n\n"
                "【强制规范化规则】：\n"
                "你必须将提取到的元器件名称映射为以下行业标准名。如果遇到别名，请自动转换：\n"
                f"{dict_context}\n"
                "若未在上表中找到对应的别名，请保留其原有的专业名称。\n\n"
                "【规格提取规则】：\n"
                "请将规格（如极数 3P、电流 63A、容量 40kvar）与规范化后的标准名合并，如：'微型断路器 63A 3P'。\n"
                "忽略坐标、边框、冗余的汉字描述。"
            )),
            ("user", (
                "请提取并规范化以下特征，输出一个纯净的 JSON 字符串数组（列表）。\n\n"
                "【图纸特征】：\n"
                "{features}\n\n"
                "【输出示例】：\n"
                "[\"进线柜\", \"微型断路器 63A 3P\", \"塑壳断路器 250A\", \"浪涌保护器 40kA\"]\n\n"
                "注意：强制只输出合法的 JSON 数组，不要带 markdown 代码块标记，不要输出解释文字。"
            ))
        ])

        chain = prompt | self.llm
        try:
            response = chain.invoke({"features": features_json_str})
            clean_output = response.content.strip()

            # 清理 Markdown 代码块包裹
            if clean_output.startswith("```"):
                clean_output = "\n".join(clean_output.split("\n")[1:-1])

            # 将字符串解析为 Python 列表
            components_list = json.loads(clean_output)

            if not isinstance(components_list, list):
                logger.warning("LLM 未严格返回列表结构，尝试强制包装...")
                components_list = [str(components_list)]

            logger.info(
                f"提纯后的全局元器件列表 (共 {len(components_list)} 种):\n{components_list}")
            return components_list

        except Exception as e:
            logger.error(f"特征提纯失败，无法解析元器件列表: {e}")
            return []

    # ==========================================
    # 阶段 1.5：技术规范与约束条件抽取
    # ==========================================
    def _extract_technical_constraints(self, raw_text: str) -> Dict[str, Any]:
        """
        利用大模型从技术规范/配置说明文档或图纸附注中提取品牌、防护等级、接地系统等全局约束。
        """
        logger.info("启动技术规范/配置约束抽取引擎...")

        if not raw_text or len(raw_text.strip()) == 0:
            return {}

        prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "你是一名低压电气工程技术专家。请从给定的技术规范书、招标要求或图纸附注文本中，"
                "精准提取出工程全局的技术约束条件。"
            )),
            ("user", (
                "请从以下技术文本中抽取工程约束，并返回一个合法的 JSON 对象。\n\n"
                "【需提取的核心字段】：\n"
                "- `brand_requirements`: 品牌要求（指定或推荐的品牌列表，如 [\"施耐德\", \"ABB\"]）\n"
                "- `ip_rating`: 防护等级（如 IP30, IP40, IP54, IP65）\n"
                "- `grounding_system`: 接地方式/系统（如 TN-S, TN-C-S, TT, IT）\n"
                "- `rated_voltage`: 额定电压/频率（如 AC 380V/220V 50Hz）\n"
                "- `busbar_material`: 母线/排材质与要求（如 T2 紫铜排、含银铜排）\n"
                "- `inlet_outlet_type`: 进出线方式（如 上进下出、下进下出）\n"
                "- `other_constraints`: 其他核心技术/特殊防雷/二次回路要求（字符串数组）\n\n"
                "【技术文本内容】：\n"
                "{text}\n\n"
                "【强制输出格式】：只输出标准的 JSON 对象，不要使用 ```json 或 markdown 标记，找不到的字段填 null 或 []。"
            ))
        ])

        chain = prompt | self.llm
        try:
            # 限制发送字符数防止文本过长
            input_text = raw_text[:8000] if len(raw_text) > 8000 else raw_text
            response = chain.invoke({"text": input_text})
            clean_output = response.content.strip()

            parsed_constraints = self._safe_parse_json(clean_output)
            if isinstance(parsed_constraints, dict):
                logger.info(f"成功提取技术约束条件: {parsed_constraints}")
                return parsed_constraints
            return {}

        except Exception as e:
            logger.error(f"提取技术约束条件失败: {e}")
            return {}
    # ==========================================
    # 阶段 2 & 3：逐一精准检索与最终 BOM 推演
    # ==========================================

    def _retrieve_and_reason_bom(self, features: Dict) -> dict:
        features_json_str = json.dumps(features, ensure_ascii=False, indent=2)

        # 1. 阶段一：提取纯净元器件列表
        components_list = self._extract_unique_components(features_json_str)

        # 2. 阶段 1.5：提取技术规范/配置约束 (新增)
        # 将原始特征中的所有文本拼接，作为技术规范提取源
        raw_text_for_constraints = ""
        if "提取文本" in features:
            raw_text_for_constraints += "\n".join(features.get("提取文本", []))
        if "分区提取内容" in features:
            for region in features.get("分区提取内容", []):
                raw_text_for_constraints += "\n" + \
                    "\n".join(region.get("文本序列", []))

        technical_constraints = self._extract_technical_constraints(
            raw_text_for_constraints)
        constraints_json_str = json.dumps(
            technical_constraints, ensure_ascii=False, indent=2)

        # 3. 阶段二：RAG 检索阶段 - 逐个元器件查库并汇总
        retrieved_contexts = []
        if self.vector_store is not None and components_list:
            logger.info("启动阶段 2：逐个元器件在向量库中匹配价格...")
            for comp in components_list:
                try:
                    docs = self.vector_store.similarity_search(comp, k=2)
                    if docs:
                        retrieved_contexts.append(f"【{comp} 价格参考】:")
                        retrieved_contexts.extend(
                            [f"- {d.page_content}" for d in docs])
                except Exception as e:
                    logger.error(f"检索元器件 '{comp}' 失败: {e}")

        if retrieved_contexts:
            retrieved_context = "\n".join(retrieved_contexts)
            logger.info(f"RAG 汇总后的价格字典:\n{retrieved_context}")
        else:
            retrieved_context = "暂无匹配的历史价格储备。"

        # 4. 阶段三：增强生成阶段 (Generation)
        logger.info("启动阶段 3：结合 RAG 字典与技术规范约束生成最终 BOM 报价单...")
        prompt_template = ChatPromptTemplate.from_messages([
            ("system", (
                "你是一名资深低压电气报价工程师，精通配电柜系统图解析与元器件选型。\n"
                "用户提供的数据是按图纸物理坐标排序提取的文本集合。\n\n"
                "【核心解析规则】：\n"
                "1. 划定边界：利用大字标题（如“交流列头柜”）作为柜体分割线。\n"
                "2. 精准统计：统计同一柜体内相同型号的出现频次作为数量。\n"
                "3. 逻辑推演：区分进线主干与出线支路，识别特殊元件。\n\n"
                "【⚠️ 约束与价格获取铁律 ⚠️】\n"
                "4. 必须严格校验元器件品牌、防护等级和接地方式是否符合【技术规范/配置约束】。如技术规范明确指定了品牌，优先使用该品牌的对应规格。\n"
                "5. 你的核心任务是将解析出的元器件与【知识库匹配参考】进行比对。只要参考中存在相关设备单价，必须无条件使用该单价计算总价。\n"
                "6. 严禁凭空捏造价格！如果参考中未提供该元器件的价格，单价必须填 0，并在备注说明“知识库缺价”。\n"
                "7. 总价 = 数量 * 单价。\n\n"
                "【数据质量校验任务】\n"
                "在解析低压电气 BOM 数据时，你必须同时进行基础质量校验。请检查是否存在以下情况：\n"
                "1. 柜号缺失：组件未归属于任何明确的电气柜号。\n"
                "2. 数量为空：组件缺少采购或装配数量。\n"
                "3. 重复物料：同一柜号内出现型号和规格完全相同的重复物料。\n"
                "4. 品牌违规/缺失：关键元器件品牌不符合技术规范要求或未指定品牌。\n"
            )),
            ("user", (
                "请严格结合【技术规范/配置约束】与【知识库匹配参考】中的价格字典，解析【原始特征数据】，生成逐柜 BOM。\n\n"
                "【技术规范/配置约束】：\n"
                "{constraints}\n\n"
                "【知识库匹配参考】：\n"
                "{context}\n\n"
                "【原始特征数据】：\n"
                "{features_json}\n\n"
                "【输出格式要求】：\n"
                "请强制只返回一个标准的 JSON 对象，不要使用 markdown 标记。包含四个键：\n"
                "1. `\"technical_constraints\"`: 直接透传或复述本次识别到的技术约束JSON对象（品牌、防护等级、接地方式等）。\n"
                "2. `\"quality_report\"`: 根据质量校验结果与技术规范符合度，生成一段不超过 150 字的简明质量报告。\n"
                "3. `\"_reasoning\"`: 简述价格匹配与约束符合度推演过程。\n"
                "4. `\"bom_data\"`: 键为柜名，值为该柜物料数组 (需包含: 名称, 型号, 品牌, 数量, 单价, 总价, 备注)。\n"
                "5. `\"risk_assessment\"`: 风险评估分级对象，必须包含三个核心维度：`\"long_lead\"` (长交期物料判定，如进口件/大电流框架断路器等)，`\"brand_conflict\"` (品牌约束冲突判定)，`\"qty_anomaly\"` (数量异常判定)。每个维度对应一个对象 `{{\"level\": \"high\"|\"medium\"|\"low\", \"desc\": \"具体原因描述\"}}`。"
            ))
        ])

        chain = prompt_template | self.llm

        try:
            response = chain.invoke({
                "features_json": features_json_str,
                "context": retrieved_context,
                "constraints": constraints_json_str
            })

            raw = response.content.strip()
            logger.info(f"LLM 阶段三原始返回: {raw[:300]}...")

            parsed_json = self._safe_parse_json(raw)

            if isinstance(parsed_json, dict):
                # 兜底补充，防止 LLM 未返回完整的 technical_constraints
                if "technical_constraints" not in parsed_json or not parsed_json["technical_constraints"]:
                    parsed_json["technical_constraints"] = technical_constraints
                return parsed_json

            return parsed_json

        except Exception as e:
            logger.error(f"LLM 最终推演失败: {e}")
            return {
                "technical_constraints": technical_constraints,
                "quality_report": f"推演过程发生异常: {str(e)}",
                "bom_data": {"异常柜": [{"名称": "异常", "型号": "N/A", "数量": 0, "备注": str(e)}]}
            }

    # ==========================================
    # 知识提取模块
    # ==========================================

    def _extract_knowledge_from_dwg(self, file_path: str) -> list:
        logger.info(f"正在从标准图纸 {file_path} 提取元器件知识...")

        # 复用之前的 DWG 转 DXF 和 特征提取方法
        extracted_features = self._parse_dwg_for_bom(file_path)

        if extracted_features.get("解析状态") != "成功":
            logger.error("知识库图纸解析失败")
            return []

        knowledge_items = []

        # 将图块和文本组合成知识条目
        # 在实际业务中，你可以写更复杂的正则匹配来将图块(图形)和旁边的文本(参数)绑定
        # 这里演示基础实现：将提取到的每一个有效文本和图块当作一条基础知识

        for text in extracted_features.get("提取文本", []):
            knowledge_items.append({"name": "参数文本", "specs": text})

        for block in extracted_features.get("图块引用", []):
            knowledge_items.append({"name": "CAD图块", "specs": block})

        return knowledge_items

    def _extract_knowledge_from_excel_knowledge(self, file_path: str) -> list:
        logger.info(f"正在从标准 Excel {file_path} 提取价格与名词词典...")
        knowledge_items = []

        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            sheet = wb.active  # 读取第一个工作表

            # 假设表头第一行为：名称, 价格, 类型。我们从第二行开始读取真实数据
            for row in sheet.iter_rows(min_row=2, values_only=True):
                # 防空行检测：只要“名称”列不为空，就认为是一条有效数据
                if row[0] is not None and str(row[0]).strip() != "":
                    raw_name = str(row[0]).strip()

                    # --- 核心新增：入库前对 Excel 字典名称进行规范化 ---
                    norm_result = self._normalize_component(raw_name)

                    knowledge_items.append({
                        "name": norm_result["standard_name"],  # 存入规范化后的标准名
                        "specs": norm_result["specs"],         # 存入分离出的核心规格参数
                        "price": str(row[1]).strip() if len(row) > 1 and row[1] is not None else "",
                        "type": str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""
                    })
            wb.close()
            logger.info(
                f"成功提取 {len(knowledge_items)} 条 Excel 知识记录，已完成底层数据规范化映射。")

        except Exception as e:
            logger.error(f"提取 Excel 知识失败: {e}")

        return knowledge_items

    def _extract_knowledge_from_historical_bom(self, file_path: str) -> list:
        """
        解析历史 BOM 报价表格，提取柜型经验并存入 CBR 案例库。
        将每个柜子视为一个独立案例，提取其核心配置和价格组成。
        """
        logger.info(f"正在从历史 BOM 报价表 {file_path} 提取经验并存入 CBR 案例库...")
        knowledge_items = []

        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)

            for sheet_name in wb.sheetnames:
                sheet = wb[sheet_name]
                headers = []
                sheet_data = []

                # 1. 提取所有有效行并识别表头
                for row in sheet.iter_rows(values_only=True):
                    # 过滤全空行
                    if not any(cell is not None and str(cell).strip() != "" for cell in row):
                        continue

                    # 清洗单元格数据：去空格、转字符串、处理 None
                    cleaned_row = [
                        str(cell).strip() if cell is not None else "" for cell in row]

                    if not headers:
                        # 假设遇到的第一行非空行是表头
                        headers = cleaned_row
                        continue

                    # 组装成字典记录
                    row_dict = dict(zip(headers, cleaned_row))
                    sheet_data.append(row_dict)

                if not sheet_data:
                    continue

                # 2. 按柜号分组 (CBR 以“柜”为基本推理单元)
                # 动态寻找可能的柜号列名 (适配不同格式的历史表)
                cabinet_col = next(
                    (col for col in headers if "柜" in col or "设备号" in col or "箱号" in col), None)

                grouped_data = {}
                if cabinet_col:
                    for item in sheet_data:
                        c_name = item.get(cabinet_col, "")
                        if not c_name:
                            c_name = "未命名柜"
                        grouped_data.setdefault(c_name, []).append(item)
                else:
                    # 如果没有明确的柜号列，则默认当前整个 Sheet 是一个案例
                    grouped_data[sheet_name] = sheet_data

                # 3. 构建 RAG 知识条目
                for cabinet_name, components in grouped_data.items():
                    core_components = []
                    total_price = 0.0

                    # 遍历该柜内的所有元器件
                    for comp in components:
                        # 动态寻找名称、型号、价格列
                        comp_name = next(
                            (v for k, v in comp.items() if "名" in str(k) or "物料" in str(k)), "")
                        comp_spec = next((v for k, v in comp.items() if "型" in str(
                            k) or "规格" in str(k) or "参数" in str(k)), "")
                        price_str = next((v for k, v in comp.items() if "价" in str(
                            k) or "金额" in str(k) or "小计" in str(k)), "0")

                        if comp_name or comp_spec:
                            core_components.append(
                                f"{comp_name} {comp_spec}".strip())

                        try:
                            # 尝试累加这个柜子的总价
                            total_price += float(price_str)
                        except ValueError:
                            pass

                    # 将复杂 BOM 压缩为 JSON 字符串，供大模型精准提取
                    # 适当截断以防超过 Token 限制
                    bom_json_str = json.dumps(components, ensure_ascii=False)
                    if len(bom_json_str) > 2500:
                        bom_json_str = bom_json_str[:2500] + "...[明细过长已截断]"

                    # 拼接前几个核心元器件作为概览特征，这是为了让 FAISS 向量检索更容易匹配到相似的图纸
                    feature_summary = " ".join(core_components[:8])
                    if len(core_components) > 8:
                        feature_summary += " 等"

                    # 组装返回格式，兼容 _handle_update_knowledge 中的解包逻辑
                    knowledge_items.append({
                        "type": "历史BOM柜型案例",
                        "name": f"{cabinet_name} (来源表:{sheet_name})",
                        "specs": f"柜体特征: {feature_summary}。详细物料JSON: {bom_json_str}",
                        "price": str(total_price) if total_price > 0 else "详见JSON"
                    })

            wb.close()
            logger.info(f"成功提取并构建 {len(knowledge_items)} 个历史柜型 CBR 案例。")

        except Exception as e:
            logger.error(f"提取历史 BOM 知识失败: {e}")

        return knowledge_items
    # ==========================================
    # 工具方法
    # ==========================================

    def _segment_image_by_cabinets(self, img_path: str) -> list:
        """
        利用 OpenCV 识别图纸中的大矩形框（机柜边界）。
        如果未检测到封闭大框，则启动兜底策略：寻找贯穿画布的竖向长直线进行物理切割。
        """
        img = cv2.imread(img_path)
        if img is None:
            raise ValueError(f"OpenCV 无法读取图片: {img_path}")

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # 二值化处理 (黑白反转：转为黑底白线便于寻找轮廓)
        _, binary = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)

        img_h, img_w = img.shape[:2]

        # =========================================================
        # 策略 A：寻找闭合的大矩形外框 (常规策略)
        # =========================================================
        contours, _ = cv2.findContours(
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        min_area = img_w * img_h * 0.03
        max_area = img_w * img_h * 0.95

        boxes = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if min_area < area < max_area:
                x, y, w, h = cv2.boundingRect(cnt)
                aspect_ratio = w / float(h)
                # 过滤掉极端狭长的错误边框
                if 0.1 < aspect_ratio < 10.0:
                    boxes.append((x, y, w, h))

        # =========================================================
        # 策略 B：兜底策略 - 竖向长直线切割算法
        # 触发条件：找不到独立大框，或只找到 1 个占满全图的最外层大边框
        # =========================================================
        if len(boxes) <= 1:
            logger.info("未发现明显的多个独立矩形外框，启动竖向长直线兜底切割策略...")

            # 1. 定义一个高度很长的结构元素，专门用来提取长竖线
            # 假设柜体的分割线高度至少占图纸高度的 40%
            kernel_h = int(img_h * 0.4)
            vertical_kernel = cv2.getStructuringElement(
                cv2.MORPH_RECT, (1, kernel_h))

            # 2. 形态学开运算：保留长竖线，抹去所有文字、元器件符号和水平线
            detected_lines = cv2.morphologyEx(
                binary, cv2.MORPH_OPEN, vertical_kernel, iterations=1)

            # 3. 寻找这些幸存下来的竖线的轮廓
            line_contours, _ = cv2.findContours(
                detected_lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            # 4. 提取竖线的中心 X 坐标
            x_coords = []
            for cnt in line_contours:
                x, y, w, h = cv2.boundingRect(cnt)
                # 再次确认线足够长
                if h > img_h * 0.3:
                    x_coords.append(x + w // 2)

            # 5. X 坐标排序与聚类（防止图纸上一根粗线被识别成多根细线）
            x_coords.sort()
            merged_x = []
            merge_threshold = 50  # 像素容差，X坐标相差不到 50 像素的竖线视为同一条分割线

            for x_pos in x_coords:
                if not merged_x:
                    merged_x.append(x_pos)
                else:
                    if x_pos - merged_x[-1] > merge_threshold:
                        merged_x.append(x_pos)

            # 6. 根据合并后的竖线 X 坐标，把图纸像切蛋糕一样纵向切开
            # 加上 0 和 img_w 作为左右两端的边界
            split_points = [0] + merged_x + [img_w]
            boxes = []

            for i in range(len(split_points) - 1):
                x_start = split_points[i]
                x_end = split_points[i+1]
                w = x_end - x_start
                h = img_h
                y = 0

                # 过滤掉太窄的无用切片（比如图纸最边缘的留白边距）
                if w > img_w * 0.05:
                    boxes.append((x_start, y, w, h))

            if not boxes:
                logger.warning("兜底策略也未找到有效分割线，将退回全图 OCR 模式。")
                return [img]

        # =========================================================
        # 统一输出切割区域
        # =========================================================
        # 按照 X 坐标从左到右排序
        boxes.sort(key=lambda b: b[0])

        regions = []
        for i, (x, y, w, h) in enumerate(boxes):
            # 适当向外膨胀一点边距，防止压线的文字被切成两半
            pad = 15
            x1 = max(0, x - pad)
            y1 = max(0, y - pad)
            x2 = min(img_w, x + w + pad)
            y2 = min(img_h, y + h + pad)

            cabinet_img = img[y1:y2, x1:x2]
            regions.append(cabinet_img)

            logger.info(
                f"OpenCV 切割成功: 发现区域 {i+1}, 坐标(X:{x1}, Y:{y1}, W:{w}, H:{h})")

        return regions

    def _safe_parse_json(self, raw: str) -> Any:
        # 去除 markdown 标记
        if raw.startswith("```"):
            lines = raw.split("\n")
            if lines[-1].strip() == "```":
                lines = lines[:-1]
            if lines[0].startswith("```json") or lines[0].startswith("```"):
                lines = lines[1:]
            raw = "\n".join(lines).strip()

        # 尝试直接解析
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        # 尝试从文本中截取 JSON 对象 (字典)
        try:
            start_dict = raw.find("{")
            end_dict = raw.rfind("}") + 1
            if start_dict != -1 and end_dict != 0:
                return json.loads(raw[start_dict:end_dict])
        except (ValueError, json.JSONDecodeError):
            pass

        # 尝试从文本中截取 JSON 数组 (向下兼容旧版)
        try:
            start_list = raw.find("[")
            end_list = raw.rfind("]") + 1
            if start_list != -1 and end_list != 0:
                return json.loads(raw[start_list:end_list])
        except (ValueError, json.JSONDecodeError) as e:
            logger.warning(f"JSON 解析失败，返回原始文本。错误: {e}")
            return {"解析异常": [{"原始返回": raw, "错误原因": str(e)}]}

        return {"解析失败": [{"原始内容": raw}]}

    def _cleanup_buffer(self, file_path: str):
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
                logger.info(f"成功清理缓冲池文件: {file_path}")
            except Exception as e:
                logger.error(f"清理缓冲池文件失败: {file_path}, 报错: {e}")
