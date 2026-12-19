"""
ChromaDB 向量存储初始化与管理。

设计决策：
使用 PersistentClient 而非内存模式，
确保服务重启后向量数据不丢失。
"""

import os
import chromadb
from chromadb.config import Settings as ChromaSettings
from core.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# 全局客户端和集合（单例）
_client = None
_collection = None

# 集合名称
COLLECTION_NAME = "autopercept_documents"


def _get_client():
    """获取或初始化 ChromaDB 持久化客户端。"""
    global _client
    if _client is None:
        persist_dir = settings.chroma_persist_dir
        os.makedirs(persist_dir, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=persist_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        logger.info(f"ChromaDB 客户端初始化 | 路径={persist_dir}")
    return _client


def get_or_create_collection():
    """
    获取或创建文档集合。

    使用余弦相似度作为距离度量。

    Returns:
        chromadb.Collection: 文档集合实例
    """
    global _collection
    if _collection is None:
        client = _get_client()
        _collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},  # 余弦相似度
        )
        logger.info(f"ChromaDB 集合就绪: {COLLECTION_NAME}")
    return _collection


def reset_collection():
    """清空并重建集合（用于测试或重新索引）。"""
    global _collection
    client = _get_client()
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    _collection = None
    return get_or_create_collection()


def delete_by_thread_id(thread_id: str) -> int:
    """
    删除指定 thread_id 下的所有 chunk（级联清理会话文档）。

    Args:
        thread_id: 会话 ID

    Returns:
        int: 实际删除的 chunk 数量
    """
    collection = get_or_create_collection()

    # 先 count 一下将要删除的量
    try:
        matching = collection.get(where={"thread_id": thread_id})
        count = len(matching.get("ids", []))
    except Exception:
        count = 0

    if count == 0:
        logger.info(f"ChromaDB 清理: thread_id={thread_id} 无 chunk 需要删除")
        return 0

    collection.delete(where={"thread_id": thread_id})
    logger.info(f"ChromaDB 清理完成: thread_id={thread_id} | 删除 {count} 个 chunk")
    return count