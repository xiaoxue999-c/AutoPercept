"""
文档 RAG 检索节点。

职责：
1. 将用户上传的文档分块并存入 ChromaDB（首次访问时）
2. 根据用户问题检索相关文档片段
3. 将检索结果写入 rag_results

设计决策：
文档解析在 multimodal_parser 中完成（提取文本），
本节点专注于向量化和检索，职责分离更清晰。
"""

from core.state import AgentState
from core.config import settings
from core.tools.rag_tool import retrieve_from_vector_store, index_documents
from utils.logger import get_logger
from core.tools.rag_enhanced import hybrid_retrieve

logger = get_logger(__name__)


async def document_node(state: AgentState) -> dict:
    """文档检索节点（异步版）。"""
    from core.tools.rag_enhanced import hybrid_retrieve

    parsed = state.get("parsed_content", {})
    question = state.get("current_question", "")
    raw_files = state.get("raw_files", [])
    session_id = state.get("session_id", "default")  # 会话隔离用

    doc_files = [
        f for f in raw_files
        if f.lower().endswith((".pdf", ".docx", ".doc", ".txt", ".md"))
    ]

    # 索引（异步，带 thread_id 隔离）
    if doc_files:
        try:
            await index_documents(doc_files, thread_id=session_id)
        except Exception as e:
            logger.warning(f"文档索引失败: {e}")

    # 检索（异步，只搜本会话的 chunk）
    try:
        results = await hybrid_retrieve(
            query=question, top_k=5, candidate_k=20, thread_id=session_id
        )
    except Exception as e:
        logger.error(f"文档检索失败: {e}")
        results = []

    return {
        "rag_results": results,
        "completed_steps": state.get("completed_steps", []) + [
            f"文档检索: '{question}' → {len(results)} 条"
        ],
    }