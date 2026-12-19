"""
向量存储检索工具。

封装 ChromaDB 的文档索引和检索功能，
供 document_node 调用。
"""

import os
import hashlib
from core.config import settings
from multimodal.vector_store import get_or_create_collection
from multimodal.document_handler import extract_pdf_text, extract_docx_text
from models.embedding_client import get_embeddings
from utils.logger import get_logger

logger = get_logger(__name__)


def _chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """
    将长文本分割为重叠的块。

    Args:
        text: 原始文本
        chunk_size: 每块的最大字符数
        overlap: 相邻块之间的重叠字符数

    Returns:
        list[str]: 文本块列表
    """
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk.strip())
        start = end - overlap  # 重叠部分
    return chunks


async def index_documents(file_paths: list[str], thread_id: str = "default") -> int:
    """
    将文档索引到向量库。

    对每个文件：
    1. 提取文本内容
    2. 分块
    3. 生成 Embedding
    4. 存入 ChromaDB（metadata 携带 thread_id，用于会话隔离和级联删除）

    Args:
        file_paths: 文档文件路径列表
        thread_id: 所属会话 ID，chunk 将按此隔离

    Returns:
        int: 索引的文本块总数
    """
    collection = get_or_create_collection()
    total_chunks = 0

    for file_path in file_paths:
        ext = os.path.splitext(file_path)[1].lower()

        # --- 提取文本 ---
        if ext == ".pdf":
            text = extract_pdf_text(file_path)
        elif ext in (".docx", ".doc"):
            text = extract_docx_text(file_path)
        elif ext in (".txt", ".md"):
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        else:
            logger.warning(f"不支持的文件类型: {ext}")
            continue

        if not text.strip():
            continue

        # --- 分块 ---
        chunks = _chunk_text(text, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            continue

        # --- 生成 Embedding ---
        embeddings = await get_embeddings(chunks)

        # --- 生成唯一 ID（基于 thread_id + 路径 + 序号 + 内容哈希，避免跨会话重复） ---
        ids = [
            hashlib.md5(
                f"{thread_id}_{file_path}_{i}_{chunk[:50]}".encode()
            ).hexdigest()
            for i, chunk in enumerate(chunks)
        ]

        # --- 存入 ChromaDB（metadata 携带 thread_id 做会话隔离） ---
        collection.add(
            ids=ids,
            documents=chunks,
            embeddings=embeddings,
            metadatas=[
                {
                    "thread_id": thread_id,
                    "source": os.path.basename(file_path),
                    "chunk_index": i,
                }
                for i in range(len(chunks))
            ],
        )

        total_chunks += len(chunks)
        logger.info(
            f"文档索引完成: {os.path.basename(file_path)} → {len(chunks)} 块 | thread_id={thread_id}"
        )

    return total_chunks


async def retrieve_from_vector_store(
    query: str, top_k: int = 5, thread_id: str = None
) -> list[dict]:
    """
    从向量库检索与查询最相关的文本块。

    仅检索指定 thread_id 下的 chunk，确保会话隔离。

    Args:
        query: 查询文本
        top_k: 返回的最大结果数
        thread_id: 只检索该会话的 chunk；为 None 时查全部（兼容旧数据）

    Returns:
        list[dict]: 检索结果，每条包含 chunk, source, score
    """
    collection = get_or_create_collection()

    # 检查集合是否为空
    if collection.count() == 0:
        logger.debug("向量库为空，跳过检索")
        return []

    # --- 生成查询 Embedding ---
    query_embedding = get_embeddings([query])[0]

    # --- 按 thread_id 过滤 ---
    where_filter = {"thread_id": thread_id} if thread_id else None

    # --- 检索 ---
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count()),
        include=["documents", "metadatas", "distances"],
        where=where_filter,  # ChromaDB 的 metadata 过滤
    )

    # --- 格式化结果 ---
    formatted = []
    if results and results.get("documents"):
        for i, doc in enumerate(results["documents"][0]):
            metadata = results["metadatas"][0][i] if results.get("metadatas") else {}
            distance = results["distances"][0][i] if results.get("distances") else 1.0

            formatted.append({
                "chunk": doc,
                "source": metadata.get("source", "未知"),
                "score": 1.0 - distance,  # 距离转相似度
            })

    return formatted