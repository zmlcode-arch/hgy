from typing import TypedDict, List, Dict, Any
from langgraph.graph import StateGraph, END

# 1. 定义工作流状态 (State)
class BOMState(TypedDict):
    cabinet_id: str               # 柜号
    extracted_features: Dict      # OCR提取的特征
    current_bom: List[Dict]       # 当前生成的 BOM 清单
    retrieved_context: List[str]  # RAG 检索到的知识
    validation_errors: List[str]  # 规则校验风险
    requires_human: bool          # 是否需要人工介入

# 2. 定义节点：硬性规则匹配
def hard_rule_node(state: BOMState) -> Dict:
    features = state.get("extracted_features", {})
    bom = state.get("current_bom", [])
    
    # 模拟规则引擎拦截：根据额定电流推导主元件
    if features.get("额定电流") == "250A":
        bom.append({
            "物料名称": "塑壳断路器 (250A适配)",
            "来源": "[规则推演]",
            "数量": 1,
            "高危标签": False
        })
    return {"current_bom": bom}

# 3. 定义节点：RAG 检索与大模型推演
def rag_reasoning_node(state: BOMState) -> Dict:
    bom = state.get("current_bom", [])
    features = state.get("extracted_features", {})
    
    # 这里未来替换为真实的 FAISS 检索和 ChatOpenAI 调用
    # prompt = ChatPromptTemplate.from_messages(...)
    # chain = prompt | llm
    
    # 模拟大模型基于进出线方式推演辅材
    if features.get("进出线方式") == "电缆下进线":
        bom.append({
            "物料名称": "电缆夹具与绝缘支撑件",
            "来源": "[知识库 RAG 推演]",
            "数量": 2,
            "高危标签": False
        })
        
    return {"current_bom": bom, "retrieved_context": ["历史相似项目001：电缆下进线必须配置绝缘支撑件"]}

# 4. 定义节点：质量校验拦截器
def quality_validator_node(state: BOMState) -> Dict:
    bom = state.get("current_bom", [])
    errors = state.get("validation_errors", [])
    requires_human = False
    
    # 模拟识别到高危品牌冲突或主元件缺失
    # 为了演示人机协同，我们强制抛出一个高危警告
    if len(bom) > 0:
        errors.append("检测到潜在的长交期物料，请人工强制复核")
        requires_human = True
        # 给清单打上红灯标签
        bom.append({
            "物料名称": "施耐德特种接触器",
            "来源": "[原始清单抽取]",
            "数量": 1,
            "高危标签": True 
        })
        
    return {"validation_errors": errors, "requires_human": requires_human, "current_bom": bom}

# 5. 定义条件路由：决定是否进入人工交互
def routing_logic(state: BOMState) -> str:
    if state["requires_human"]:
        return "human_review" # 挂起，返回给前端展示高危信息
    return "export"

# 6. 编译 LangGraph 图
def build_bom_graph():
    workflow = StateGraph(BOMState)
    
    # 添加节点
    workflow.add_node("rule_engine", hard_rule_node)
    workflow.add_node("rag_reasoning", rag_reasoning_node)
    workflow.add_node("quality_validator", quality_validator_node)
    
    # 设置边 (流转顺序)
    workflow.set_entry_point("rule_engine")
    workflow.add_edge("rule_engine", "rag_reasoning")
    workflow.add_edge("rag_reasoning", "quality_validator")
    
    # 条件分支
    workflow.add_conditional_edges(
        "quality_validator",
        routing_logic,
        {
            "human_review": END,
            "export": END
        }
    )
    return workflow.compile()

# 实例化可调用的应用
bom_app = build_bom_graph()