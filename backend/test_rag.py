import os
import sys

# 解决可能会出现的控制台输出编码问题
os.environ["PYTHONIOENCODING"] = "utf-8"

# 导入 LangChain 相关组件 (与你的 agent_2.py 保持一致)
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings

def run_rag_test():
    print("="*50)
    print("🛠️  RAG 向量知识库独立测试工具")
    print("="*50)

    # 1. 初始化相同的 Embedding 模型
    model_name = "moka-ai/m3e-base"
    print(f"\n[1/3] 正在加载 Embedding 模型 ({model_name})...")
    try:
        embeddings = HuggingFaceEmbeddings(model_name=model_name)
    except Exception as e:
        print(f"❌ 无法加载 Embedding 模型: {e}")
        sys.exit(1)

    # 2. 确认向量数据库路径
    # 注意：此处需与 agent_2.py 中定义的 self.vector_store_path 一致
    vector_store_path = "rag_faiss_index" 
    
    print(f"[2/3] 正在检查本地 FAISS 索引 ({vector_store_path})...")
    if not os.path.exists(vector_store_path):
        print(f"❌ 错误: 未找到目录 '{vector_store_path}'。")
        print("💡 请确认你是否已经成功运行过 update_knowledge 任务，或者路径名称是否正确。")
        sys.exit(1)

    # 3. 加载本地索引
    print(f"[3/3] 正在将 FAISS 索引加载到内存...")
    try:
        vector_store = FAISS.load_local(
            vector_store_path, 
            embeddings, 
            allow_dangerous_deserialization=True
        )
        print("✅ 知识库加载成功！")
    except Exception as e:
        print(f"❌ 加载 FAISS 索引失败: {e}")
        sys.exit(1)

    # 4. 开启交互式循环测试
    print("\n" + "="*50)
    print("🔍 检索测试已启动 (输入 'exit', 'q' 或 'quit' 退出)")
    print("="*50)
    
    while True:
        try:
            query = input("\n👉 请输入要查询的元器件名称/型号 (例如: '塑壳断路器 160A'): ").strip()
        except KeyboardInterrupt:
            print("\n退出测试。")
            break
            
        if query.lower() in ['exit', 'q', 'quit']:
            print("退出测试。")
            break
            
        if not query:
            continue
            
        print(f"\n正在检索与「{query}」最相似的记录...")
        
        # 使用 similarity_search_with_score 可以返回匹配得分
        # 默认 k=5，即返回最相似的前 5 条
        results = vector_store.similarity_search_with_score(query, k=5)
        
        if not results:
            print("⚠️ 知识库中未找到任何结果 (这通常不应该发生，除非库是空的)。")
        else:
            print(f"🎯 成功召回 {len(results)} 条相关知识：")
            for idx, (doc, score) in enumerate(results):
                # 注意：FAISS 默认使用 L2 距离(欧氏距离)，分数【越小】代表【越相似】
                print("-" * 40)
                print(f"Top {idx + 1} | 相似度距离: {score:.4f} (越接近0越匹配)")
                print(f"📝 内容: {doc.page_content}")
                print(f"📁 来源: {doc.metadata.get('source', '未知')}")
                
    print("\n👋 测试结束。")

if __name__ == "__main__":
    run_rag_test()