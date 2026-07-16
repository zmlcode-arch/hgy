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
├── frontend/                    # 前端：人机协同与结果展示端 (Vue3/React + TS)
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
│   │       ├── bom_engine/      # 3. BOM推演引擎 (LangGraph + LLM Agent)
│   │           └──tools/         （存放Agent工具，一个工具一个文件，给出对外的接口）
│   │       ├── validator/       # 4. 质量校验与物料归一 (BERT, Diff对比)
│   │       └── rag/             # 5. RAG检索增强 (FAISS向量化检索)
│   ├── tests/                   # 单元测试与集成测试
│   ├── upload/                  # 上传文件存储目录
│   ├── main.py                  # FastAPI 启动入口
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
├── .gitignore
├── docker-compose.yml           # 容器化编排 (Postgres, Redis, 后端服务)
├── init_project.py              # 项目结构初始化脚本
└── README.md
```

