import os
import shutil
import uuid
from typing import List
from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import uuid
from fastapi import APIRouter
# 引入我们写好的轻量化决策大脑
from app.services.bom_engine.agent import QuoteAgent
from fastapi.staticfiles import StaticFiles

# 1. 初始化 FastAPI 应用
app = FastAPI(
    title="Smart Quote AI",
    description="工业级低压电气报价系统后端网关",
    version="1.0.0"
)

# 2. 配置跨域 (CORS) - 允许前端随时调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 3. 初始化全局资源
UPLOAD_DIR = "upload"  # 定义缓冲池目录
os.makedirs(UPLOAD_DIR, exist_ok=True)  # 确保缓冲池目录存在
app.mount("/static", StaticFiles(directory=UPLOAD_DIR), name="static")

# 实例化 Agent 大脑（全局单例，避免每次请求重复初始化资源）
agent = QuoteAgent()

# ==========================================
# 核心 API 路由定义
# ==========================================

@app.post("/api/v1/agent_task", summary="Agent 核心任务分发接口")
async def handle_agent_task(
    files: List[UploadFile] = File(...,
                                   description="上传的文件列表 (支持 dwg, pdf, word, excel)"),
    task_type: str = Form(
        ..., description="任务类型：'generate_bom', 'update_knowledge' , 'consistency_check'或'change_impact'"),
    knowledge_type: str = Form(
        "price_dict", description="知识库类型：'price_dict'或'history_bom'")
):
    if task_type not in ["generate_bom", "update_knowledge", "consistency_check", "change_impact"]:
        raise HTTPException(status_code=400, detail=f"非法的任务类型: {task_type}")

    # 1. 集中暂存所有文件至缓冲池
    saved_file_paths = []
    for file in files:
        safe_filename = f"{uuid.uuid4().hex[:8]}_{file.filename}"
        file_path = os.path.join(UPLOAD_DIR, safe_filename)
        try:
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            saved_file_paths.append(file_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"文件暂存失败: {str(e)}")

    results = []

    # 2. 根据任务类型选择执行流
    if task_type in ["consistency_check", "change_impact"]:
        # 多源联合并行推演
        agent_result = agent.run_task_multi(
            file_paths=saved_file_paths, task_type=task_type)
        results.append({
            "original_filename": "多源文件联合装载",
            "agent_response": agent_result
        })
    else:
        # 原有逻辑：逐个文件独立流转
        for file_path, file in zip(saved_file_paths, files):
            agent_result = agent.run_task(
                file_path=file_path, task_type=task_type, knowledge_type=knowledge_type)
            results.append({
                "original_filename": file.filename,
                "agent_response": agent_result
            })

    return {
        "status": "success",
        "task_type_executed": task_type,
        "knowledge_type_executed": knowledge_type,
        "data": results
    }


@app.post("/api/v1/push_to_rag", summary="将修改后的 BOM 存入 RAG 知识库")
async def push_bom_to_rag(payload: dict):
    try:
        # 调用 agent 的新方法处理数据入库
        result = agent.insert_bom_to_rag(payload)
        return {"status": "success", "message": "成功存入 RAG 知识库", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"入库失败: {str(e)}")
# 可选：保留一个健康检查接口，方便在浏览器或者终端直接测试服务是否连通[cite: 12]
@app.get("/health", summary="服务健康检查")
async def health_check():
    return {"status": "ok", "message": "Smart Quote AI 后端运行正常"}


@app.post("/api/v1/clear_cache")
async def clear_cache():
    temp_dir = "upload"  # 你的缓存目录[cite: 12]
    if os.path.exists(temp_dir):
        try:
            shutil.rmtree(temp_dir)
            os.makedirs(temp_dir)  # 删完重建一个空目录备用[cite: 12]
            return {"status": "success", "message": "缓存已清理"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    return {"status": "success", "message": "无需清理"}

@app.post("/api/v1/prepare_pdf_preview", summary="PDF转图片供前端截取")
async def prepare_pdf_preview(file: UploadFile = File(...)):
    safe_filename = f"{uuid.uuid4().hex[:8]}_{file.filename}"
    file_path = os.path.join(UPLOAD_DIR, safe_filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        # 调用 agent 转换为图片
        image_urls = agent.convert_drawing_for_preview(file_path)
        return {"status": "success", "image_urls": image_urls}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"图纸 转换失败: {str(e)}")

@app.post("/api/v1/agent_task_crop", summary="处理局部截图 BOM 推演")
async def handle_agent_task_crop(
    file: UploadFile = File(..., description="前端截取上传的图片流")
):
    safe_filename = f"crop_{uuid.uuid4().hex[:8]}.png"
    file_path = os.path.join(UPLOAD_DIR, safe_filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        agent_result = agent._handle_cropped_image_bom(file_path)
        return {
            "status": "success",
            "data": [{
                "original_filename": "手动截图推演",
                "agent_response": {"data": agent_result}
            }]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
# ==========================================
# 启动配置
# ==========================================
if __name__ == "__main__":
    # 在终端直接运行 `python main.py` 时会触发此配置[cite: 12]
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
