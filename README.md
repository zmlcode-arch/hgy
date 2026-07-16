# 🏭 Smart Quote AI — 低压电气智能报价系统

基于多模态知识推理的低压电气成套设备智能报价系统。上传 PDF 图纸、DWG 源文件、Excel 清单或 Word 技术说明，系统自动进行多模态解析、规则推演与 RAG 检索增强，生成逐柜 BOM 清单，并智能评估合规风险与交期风险。

---

## ✨ 核心特性

| 模块 | 说明 |
|------|------|
| 📄 **多模态资料解析** | 支持 PDF / DWG / Excel / Word 格式，基于 LayoutLMv3 + PaddleOCR + OpenCV 进行图纸预处理与文字识别 |
| 🧠 **BOM 智能推演引擎** | LangGraph 驱动的多节点工作流：规则引擎 → RAG 知识检索 → 大模型推理 → 质量校验 |
| 🔍 **RAG 检索增强** | 基于 FAISS 向量数据库检索历史相似柜型项目，辅助辅材推荐与配置校验 |
| ⚠️ **质量校验与风险拦截** | 自动检测主元件缺失、品牌冲突、长交期物料，触发人工复核（Human-in-the-loop） |
| 🤝 **人机协同** | 图纸高亮比对、BOM 逐项确认/修正、修正结果反馈学习 |
| 📊 **一键导出** | BOM 清单导出为 Excel 报价单，支持分析报告生成 |

---

## 🏗️ 系统架构

```text
┌─────────────────────────────────────────────────────────────┐
│                     Frontend (Vue3/React + TS)                │
│  上传界面  →  解析进度  →  BOM预览  →  人工复核  →  导出Excel  │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP/REST
┌──────────────────────────▼──────────────────────────────────┐
│                  Backend Gateway (FastAPI)                    │
│   /api/v1/upload   │   /api/v1/generate_bom                  │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              LangGraph BOM Agent Workflow                     │
│                                                              │
│  ┌──────────┐    ┌──────────────┐    ┌──────────────────┐   │
│  │ 规则引擎  │───▶│ RAG知识检索   │───▶│  质量校验拦截器   │   │
│  │ 硬性匹配  │    │ FAISS + LLM  │    │  品牌/交期/缺失   │   │
│  └──────────┘    └──────────────┘    └────────┬─────────┘   │
│                                        ┌──────┴──────┐      │
│                                        ▼              ▼      │
│                                   Human Review    Export     │
└──────────────────────────────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              Data Pipeline (离线数据处理)                      │
│  历史报价单 → 清洗 → 分块 → Embedding → FAISS Index           │
└──────────────────────────────────────────────────────────────┘
```

---

## 🛠️ 技术栈

### 前端
- **框架**: Vue3 / React 18 + TypeScript（脚手架就绪）
- **构建工具**: Vite
- **UI**: Tailwind CSS + Lucide Icons
- **状态管理**: 预留 Store 层
- **HTTP 客户端**: Axios

### 后端
- **框架**: FastAPI (Python 3.11+)
- **工作流引擎**: LangGraph（StateGraph 多节点编排）
- **OCR/文档解析**: LayoutLMv3, PaddleOCR, OpenCV
- **向量检索**: FAISS
- **大模型**: OpenAI API（ChatOpenAI），支持 Prompt Caching
- **数据校验**: Pydantic v2

### 基础设施
- **容器化**: Docker Compose（PostgreSQL + Redis + 后端服务）
- **数据库**: PostgreSQL（关系型持久化）、FAISS（向量存储）
- **离线管道**: 数据清洗 → 分块 → 向量化 → 入库

---

## 🚀 快速开始

### 环境要求

- Python 3.11+
- Node.js 18+
- Docker & Docker Compose（可选）

### 1. 克隆项目

```bash
git clone <repo-url>
cd smart-quotation-system
```

### 2. 初始化项目结构

```bash
python init_project.py
```

### 3. 启动后端

```bash
cd backend
pip install -r requirements.txt
python main.py
```

后端服务默认运行在 `http://127.0.0.1:8000`

### 4. 启动前端

```bash
cd frontend
npm install
npm run dev
```

前端开发服务器默认运行在 `http://localhost:5173`

### 5. Docker 一键启动（可选）

```bash
docker-compose up -d
```

---

## 📡 API 接口

### `POST /api/v1/upload`

上传多模态图纸资料文件。

**请求**: `multipart/form-data`
| 参数 | 类型 | 说明 |
|------|------|------|
| `files` | File[] | PDF / DWG / Excel / Word 文件列表 |

**响应**:
```json
{
  "status": "success",
  "data": [{ "original_name": "图纸1.pdf" }]
}
```

### `POST /api/v1/generate_bom`

触发 LangGraph Agent 执行 BOM 智能推演。

**请求**: `application/json`
```json
{
  "cabinet_id": "MCC-01",
  "features": {
    "柜型": "交流列头柜",
    "额定电流": "250A",
    "进出线方式": "电缆下进线"
  }
}
```

**响应**:
```json
{
  "status": "success",
  "agent_state": {
    "cabinet_id": "MCC-01",
    "extracted_features": { ... },
    "current_bom": [
      {
        "物料名称": "塑壳断路器 (250A适配)",
        "来源": "[规则推演]",
        "数量": 1,
        "高危标签": false
      }
    ],
    "retrieved_context": ["历史相似项目001：..."],
    "validation_errors": ["检测到潜在的长交期物料，请人工强制复核"],
    "requires_human": true
  }
}
```

---

## 🧩 LangGraph 工作流详解

系统核心推演流程由 `backend/app/services/bom_engine/workflow.py` 中的 LangGraph StateGraph 驱动：

```text
  entry_point
      │
      ▼
┌─────────────┐
│  rule_engine │  ← 硬性规则匹配（额定电流 → 主元件推导）
└──────┬──────┘
       │
       ▼
┌─────────────────┐
│  rag_reasoning   │  ← FAISS 检索 + LLM 推演（辅材/配件推荐）
└──────┬──────────┘
       │
       ▼
┌────────────────────┐
│ quality_validator   │  ← 品牌冲突、交期风险、主元件缺失检测
└──────┬─────────────┘
       │
       ▼ (条件路由)
  ┌────────┴────────┐
  ▼                  ▼
human_review       export
(人工复核)       (导出BOM)
```

| 节点 | 功能 | 技术实现 |
|------|------|----------|
| `rule_engine` | 基于电气规则的硬性匹配 | 规则字典匹配 |
| `rag_reasoning` | 历史项目检索 + 大模型推理 | FAISS + ChatOpenAI |
| `quality_validator` | 多维度质量校验与风险标记 | BERT匹配 + 异常检测 |

---

## 📂 项目文件结构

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

---

## 🔧 开发路线图

- [ ] Parser 模块：接入 LayoutLMv3 / PaddleOCR 真实解析管线
- [ ] RAG 模块：实现 FAISS 索引构建与增量更新
- [ ] BOM Engine：接入 ChatOpenAI 替换模拟推理节点
- [ ] Validator：实现 BERT 物料匹配与 Diff 对比算法
- [ ] 前端 Dashboard：风险预警看板可视化
- [ ] 前端 Workspace：图纸高亮比对人机协同 UI
- [ ] 数据库：PostgreSQL Schema 设计与 ORM 模型实现
- [ ] 用户系统：登录认证与多租户权限
- [ ] Sync 接口：人工修正结果的反馈学习闭环

---

## 📄 许可

© 2026 基于多模态知识推理的低压电气智能报价系统
