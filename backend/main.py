import os
import shutil
import uuid
import asyncio
from typing import List, Dict
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# 引入我们刚才写的 LangGraph 大脑
from app.services.bom_engine.workflow import bom_app 

app = FastAPI(title="Smart Quote AI - LangChain Agent 网关")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "upload"
os.makedirs(UPLOAD_DIR, exist_ok=True)

class ExtractionMockRequest(BaseModel):
    cabinet_id: str
    features: Dict

# 1. 原有的上传接口 (保持不变)
@app.post("/api/v1/upload")
async def upload_files(files: List[UploadFile] = File(...)):
    saved_files = []
    for file in files:
        safe_filename = f"{uuid.uuid4().hex[:8]}_{file.filename}"
        file_path = os.path.join(UPLOAD_DIR, safe_filename)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        saved_files.append({"original_name": file.filename})
        
    return {"status": "success", "data": saved_files}

# 2. 【新增】LangGraph 智能推演工作流接口
@app.post("/api/v1/generate_bom")
async def run_bom_agent(request: ExtractionMockRequest):
    """
    接收前端传来的特征数据，启动 LangGraph 进行多模态知识推理
    """
    # 初始化工作流状态
    initial_state = {
        "cabinet_id": request.cabinet_id,
        "extracted_features": request.features,
        "current_bom": [],
        "retrieved_context": [],
        "validation_errors": [],
        "requires_human": False
    }
    
    # 模拟耗时操作，假装机器在深度思考
    await asyncio.sleep(1.5)
    
    # 触发 LangGraph Agent 执行
    final_state = bom_app.invoke(initial_state)
    
    return {
        "status": "success",
        "agent_state": final_state
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)