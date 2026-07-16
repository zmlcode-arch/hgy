import os

# 定义需要创建的目录路径
directories = [
    "frontend/public",
    "frontend/src/api",
    "frontend/src/assets",
    "frontend/src/components",
    "frontend/src/views/Dashboard",
    "frontend/src/views/Workspace",
    "frontend/src/views/Report",
    "frontend/src/store",
    "frontend/src/types",
    "frontend/src/utils",
    "backend/app/api/v1",
    "backend/app/core",
    "backend/app/db",
    "backend/app/models",
    "backend/app/schemas",
    "backend/app/services/parser",
    "backend/app/services/extractor",
    "backend/app/services/bom_engine",
    "backend/app/services/validator",
    "backend/app/services/rag",
    "backend/tests",
    "backend/upload",  # 你刚才要求的上传目录
    "data_pipeline/raw_data",
    "data_pipeline/scripts",
    "data_pipeline/vector_store",
    "data_pipeline/chunks",
    "data_pipeline/embeddings",
    "data_pipeline/parsed",
]

# 定义需要创建的空文件
files = [
    "frontend/package.json",
    "frontend/vite.config.ts",
    "backend/requirements.txt",
    "docker-compose.yml",
    ".gitignore"
]

print("正在创建项目目录结构...")

# 批量创建目录
for d in directories:
    os.makedirs(d, exist_ok=True)
    # 在空目录下创建一个 .gitkeep 文件，防止 Git 忽略空目录
    with open(os.path.join(d, ".gitkeep"), "w") as f:
        pass

# 批量创建初始空文件
for f in files:
    if not os.path.exists(f):
        with open(f, "w", encoding="utf-8") as file:
            pass
