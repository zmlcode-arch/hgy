# 开发目标（请勿将以下文字丢给ai一键生成）
## 1、在backend/app/services/bom_engine目录下开发一个Agent，此Agent用于做决策的大脑
## 2、目前前端主页面可上传文件至backend/upload/目录，在主页面右上角有"知识配置"这一选项，目标在点击该选项后跳转另一页面用于上传CAD元器件图，上传至   backend/upload/目录（该目录用于充当缓冲池），在Agent一次工作结束后删除缓冲池内文件。
## 3、Agent工作分为两部分
  ### （1）从backend/upload/目录接收主页面上传的文件，判断是pdf，word，excel，dwg中的哪个，并启动对应的解析方法，并从data_pipeline目录下（即RAG方法）检索对应的器件，生成BOM并支持导出
  ### （2）从backend/upload/目录接收"知识配置"上传的文件（仅dwg）将其解析，并存入RAG知识库供检索。
  ### 区别方式：可在提交文件时发送不同的信息给Agent以便做出合理的决策。
## 4、供Agent使用的工具的开发，如：解析不同文件的方法（写在backend/app/services/bom_engine/tools目录下）
## 目前重点：如何解析pdf，dwg文件并将其存入RAG知识库。

# 开发要求（先完成基础功能，再扩展）
## 1、提交现有文件更改时，写清楚更改的功能
## 2、创建新的文件或目录时，在下面文件结构中写明文件提供的功能
## 3、若创建新目录，目录下尚未有文件时，添加.gitkeep文件以防git忽略空目录
## 4、若有更好的方法，在开发目标处修改
## 5、不要当甩手掌柜全丢给ai！！！
## 6、不要当甩手掌柜全丢给ai！！！
## 7、不要当甩手掌柜全丢给ai！！！

##  项目文件结构

```text
smart-quotation-system/
├── frontend/                    # 前端：人机协同与结果展示端 (纯HTML + CDN)
│   ├── public/                  # 静态资源
│   ├── src/
│   │   ├── api/                 # 后端接口请求封装 (axios)
│   │   ├── assets/              # 静态资源
│   │   ├── components/          # 通用组件（上传、状态标签等）
│   │   ├── views/               # 页面视图
│   │   │   ├── Dashboard/       # 风险预警看板与项目概览
│   │   │   ├── Workspace/       # 人工确认与修正协同UI（图纸高亮比对）
│   │   │   └── Report/          # BOM清单导出与分析报告
│   │   ├── store/               # 状态管理（解析进度、BOM暂存数据）
│   │   ├── types/               # TypeScript 类型定义
│   │   └── utils/               # 前端工具类
│   ├── index.html               # 入口 HTML（Tailwind + Lucide CDN）
│   ├── app.js                   # 前端主逻辑（文件上传、页面交互）
│   ├── styles.css               # 全局样式
│   ├── package.json
│   └── vite.config.ts
│
├── backend/                     # 后端：网关与核心调度层 (FastAPI + Python)
│   ├── app/
│   │   ├── api/v1/              # 路由层 (upload, bom, sync)
│   │   ├── core/                # 核心配置 (Config, 安全校验, 日志)
│   │   ├── db/                  # 数据库连接 (PostgreSQL, FAISS)
│   │   ├── models/              # ORM 模型 (SQLAlchemy)
│   │   ├── schemas/             # 数据校验与序列化 (Pydantic)
│   │   └── services/            # 核心业务逻辑层
│   │       ├── parser/          # 1. 资料解析 (LayoutLMv3, PaddleOCR, OpenCV)
│   │       ├── extractor/       # 2. 柜体识别与信息抽取
│   │       │   └── dwg_converter.py  # DWG → DXF 格式转换 (ODA File Converter)
│   │       ├── bom_engine/      # 3. BOM推演引擎 (LangGraph + LLM Agent)
│   │       │   ├── agent.py     # Agent 决策主逻辑（路由解析/知识库写入）
│   │       │   └── tools/       # Agent 工具目录（一个工具一个文件，对外接口统一）
│   │       ├── validator/       # 4. 质量校验与物料归一 (BERT, Diff对比)
│   │       └── rag/             # 5. RAG检索增强 (FAISS向量化检索)
│   ├── rag_faiss_index/         # FAISS 向量索引持久化目录
│   │   ├── index.faiss          # 向量索引文件
│   │   └── index.pkl            # 文档元数据映射
│   ├── tests/                   # 单元测试与集成测试
│   ├── upload/                  # 上传文件缓冲池（Agent工作结束后清理）
│   ├── main.py                  # FastAPI 启动入口
│   ├── test_rag.py              # RAG 检索功能测试脚本
│   └── requirements.txt
│
├── data_pipeline/               # 离线数据与知识库处理
│   ├── raw_data/                # 原始历史报价单、价格库、规则库 (Excel/CSV)
│   ├── scripts/                 # 离线处理脚本（清洗历史数据、建立FAISS索引）
│   ├── chunks/                  # 文档分块中间产物
│   ├── embeddings/              # 向量嵌入中间产物
│   ├── parsed/                  # 解析结果中间产物
│   └── vector_store/            # 编译好的本地向量数据库 (FAISS Index)
│
├── poppler/                     # Poppler PDF 处理工具（Windows 移植版）
├── .gitignore
├── docker-compose.yml           # 容器化编排 (Postgres, Redis, 后端服务)
├── init_project.py              # 项目结构初始化脚本
└── README.md
```

---

# 📦 环境依赖与安装清单

## 一、Python 后端依赖 (requirements.txt)

### Web 框架与服务

| 包名 | 版本 | 用途 |
|------|------|------|
| `fastapi` | latest | 异步 Web 框架 |
| `uvicorn` | latest | ASGI 服务器 |
| `python-multipart` | latest | 文件上传解析 |

### AI 核心与 RAG 检索

| 包名 | 版本 | 用途 |
|------|------|------|
| `langchain` | latest | LLM 编排框架 |
| `langchain-openai` | latest | DeepSeek API 适配（兼容 OpenAI SDK） |
| `langchain-community` | latest | FAISS 向量库集成 |
| `langchain-huggingface` | latest | HuggingFace Embedding 模型加载 |
| `faiss-cpu` | latest | 本地向量检索数据库 |
| `sentence-transformers` | latest | 句子嵌入（m3e-base 依赖） |

### 文档与图纸解析

| 包名 | 版本 | 用途 |
|------|------|------|
| `ezdxf` | latest | DXF 图纸结构化解析 |
| `openpyxl` | latest | Excel 表格读写 |
| `PyMuPDF` | latest | PDF 文本层提取 |
| `python-docx` | latest | Word 文档解析 |
| `pdf2image` | latest | PDF → 图片转换（OCR 前置） |

### OCR 引擎（版本已锁定）

| 包名 | 版本 | 用途 |
|------|------|------|
| `paddlepaddle` | **2.6.2** | 百度飞桨深度学习框架 |
| `paddleocr` | **2.8.1** | OCR 文字检测与识别 |

### ⚠️ 代码中引用但 requirements.txt 未声明的包（需补充）

| 包名 | 导入方式 | 用途 |
|------|----------|------|
| `opencv-python` | `import cv2` | 图纸柜体边框检测与物理切割 |
| `numpy` | `import numpy` | 数值计算（paddle/cv2 隐式依赖） |
| `torch` | `import torch` | PyTorch（sentence-transformers 隐式依赖） |

> 安装命令：
> ```bash
> pip install -r requirements.txt
> pip install opencv-python numpy torch
> ```

---

## 二、🤖 AI 模型（首次运行自动下载）

以下模型在代码首次运行时自动从网络下载，**无需手动操作**。首次启动需保持网络通畅，预计下载总量约 **700MB ~ 1GB**。

| 模型 | 来源 | 大小估算 | 下载时机 | 用途 |
|------|------|----------|----------|------|
| `moka-ai/m3e-base` | HuggingFace | ~400MB | `QuoteAgent.__init__()` | 中文文本向量化（Embedding） |
| PaddleOCR 检测模型 | PaddleOCR 自动拉取 | ~100MB | `PaddleOCR()` 初始化 | 文字区域检测 |
| PaddleOCR 识别模型 | PaddleOCR 自动拉取 | ~100MB | `PaddleOCR()` 初始化 | 中文文字识别 |
| PaddleOCR 方向分类模型 | PaddleOCR 自动拉取 | ~10MB | `PaddleOCR()` 初始化 | 文字方向判断 |

### 云端模型（API 调用，无需本地下载）

| 模型 | 提供商 | 调用方式 | 用途 |
|------|--------|----------|------|
| `deepseek-v4-flash` | DeepSeek API | `langchain-openai` (OpenAI 兼容协议) | BOM 推演、一致性检验、变更分析 |

> **必需环境变量**：
> ```
> DEEPSEEK_API_KEY=<你的 DeepSeek API Key>
> DEEPSEEK_BASE_URL=https://api.deepseek.com    # 可选，默认值
> DEEPSEEK_MODEL=deepseek-v4-flash              # 可选，默认值
> ```

---

## 三、🌐 前端 CDN 资源 (index.html)

前端采用纯 HTML + CDN 架构，**无需 npm install**，资源由浏览器运行时加载。

| 资源 | 版本 | URL | 用途 |
|------|------|-----|------|
| Tailwind CSS | latest (CDN) | `cdn.tailwindcss.com` | 原子化 CSS 框架 |
| Lucide Icons | latest (CDN) | `unpkg.com/lucide@latest` | 轻量图标库 |
| Cropper.js | 1.5.12 | `cdnjs.cloudflare.com/ajax/libs/cropperjs/1.5.12/` | PDF 截取区域框选 |

---

## 四、🖥️ 外部系统工具（需手动安装）

这些工具是本地可执行文件，**不在 Python 包管理范围内**，必须单独下载安装。

| 工具 | 代码中硬编码路径 | 下载地址 | 用途 |
|------|-------------------|----------|------|
| **ODA File Converter** | `D:\ODA\ODAFileConverter.exe` | [Open Design Alliance](https://www.opendesign.com/guestfiles/oda_file_converter) | DWG → DXF 格式转换 |

> **安装步骤**：
> 1. 下载 ODA File Converter，安装到 `D:\ODA\`，确保 `ODAFileConverter.exe` 可执行
> 2. 若安装路径不同，需修改代码中对应路径常量

---

## 五、🗄️ 基础设施（规划中）

| 服务 | 当前状态 | 用途 |
|------|----------|------|
| PostgreSQL | 未配置（docker-compose.yml 预留） | 关系型数据库 |
| Redis | 未配置（docker-compose.yml 预留） | 缓存服务 |

---

## 六、🚀 快速启动检查清单

- [ ] Python 3.10+ 已安装
- [ ] `pip install -r requirements.txt` 执行成功
- [ ] `pip install opencv-python numpy torch` 补充缺失依赖
- [ ] ODA File Converter 已安装至 `D:\ODA\`
- [ ] 系统环境变量 `DEEPSEEK_API_KEY` 已配置
- [ ] 后端启动：`cd backend && python main.py`
- [ ] 首次运行等待模型自动下载完成（约 5~15 分钟，视网络速度）
- [ ] 前端启动：在前端代码所在目录下运行python -m http.server 5500，然后浏览器打开http://127.0.0.1:5500
