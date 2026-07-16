##  项目文件结构

```text
smart-quotation-system/
├── frontend/                  # 前端：人机协同与结果展示端 (Vue3/React + TS)
│   ├── public/
│   ├── src/
│   │   ├── api/               # 后端接口请求封装 (axios)
│   │   ├── assets/            # 静态资源
│   │   ├── components/        # 通用组件 (如：上传组件、状态高亮标签)
│   │   ├── views/             # 页面视图
│   │   │   ├── Dashboard/     # 风险预警看板与项目概览
│   │   │   ├── Workspace/     # 人工确认与修正协同UI (图纸高亮比对)
│   │   │   └── Report/        # BOM清单导出与分析报告
│   │   ├── store/             # 状态管理 (如：图纸解析进度、BOM暂存数据)
│   │   ├── types/             # TypeScript 类型定义
│   │   └── utils/             # 前端工具类
│   ├── package.json
│   └── vite.config.ts
│
├── backend/                   # 后端：网关与核心调度层 (FastAPI + Python)
│   ├── app/
│   │   ├── api/               # 路由层 (Endpoints)
│   │   │   ├── v1/
│   │   │   │   ├── upload.py  # 处理多模态文件上传
│   │   │   │   ├── bom.py     # BOM生成与推演接口
│   │   │   │   └── sync.py    # 人工修正结果的同步与学习接口
│   │   ├── core/              # 核心配置 (Config, 安全校验, 日志)
│   │   ├── db/                # 数据库连接 (PostgreSQL, FAISS)
│   │   ├── models/            # 关系型数据库 ORM 模型 (SQLAlchemy)
│   │   ├── schemas/           # 数据校验与序列化 (Pydantic Models)
│   │   └── services/          # 核心业务逻辑层 (对应六大核心模块)
│   │       ├── parser/        # 1. 资料解析 (LayoutLMv3, PaddleOCR, OpenCV预处理)
│   │       ├── extractor/     # 2. 柜体识别与信息抽取 (实体提取)
│   │       ├── bom_engine/    # 3. BOM推演引擎 (规则匹配 + 大模型Agent调用)
│   │       ├── validator/     # 4. 质量校验与物料归一 (BERT匹配, 异常检测, Diff对比)
│   │       └── rag/           # RAG检索增强专属模块 (FAISS向量化检索历史相似柜型)
│   ├── tests/                 # 单元测试与集成测试
│   ├── main.py                # FastAPI 启动入口
│   └── requirements.txt       # Python 依赖清单
│
├── data_pipeline/             # 离线数据与知识库处理脚本
│   ├── raw_data/              # 原始历史报价单、价格库、规则库 (Excel/CSV)
│   ├── scripts/               # 离线处理脚本 (如：清洗历史数据并建立 FAISS 索引)
│   └── vector_store/          # 编译好的本地向量数据库文件 (FAISS Index)
│
├── .gitignore
├── docker-compose.yml         # 容器化编排 (一键拉起 Postgres, Redis, 后端服务)
└── README.md                  # 项目说明与启动文档