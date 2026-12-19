"""
增强型 RAG 检索。

核心改进：
1. 混合检索：BM25（关键词）+ 向量（语义），用 RRF 融合排序
2. 重排序：LLM rerank 只对融合后的 top 20 做，兼顾质量和成本

成本控制：
- BM25 是本地计算，零 API 成本
- 向量检索一次性批量查询
- Rerank 只对候选集（top 20）调用 LLM，一次调用处理全部候选
"""

import re
import math
from collections import Counter
from core.tools.rag_tool import retrieve_from_vector_store
from models.embedding_client import get_embeddings
from utils.logger import get_logger

logger = get_logger(__name__)


def _tokenize(text: str) -> list[str]:
    """简单中英文分词：中文按字符，英文按单词。"""
    text = text.lower()
    # 提取中文字符和英文单词
    tokens = re.findall(r'[\u4e00-\u9fff]|[a-z0-9]+', text)
    return tokens


def _bm25_score(
    query_tokens: list[str],
    doc_tokens: list[str],
    doc_freqs: dict[str, int],
    doc_count: int,
    avg_doc_len: float,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    """计算单条文档的 BM25 分数。"""
    score = 0.0
    doc_len = len(doc_tokens)
    doc_counter = Counter(doc_tokens)

    for token in query_tokens:
        if token not in doc_counter:
            continue
        tf = doc_counter[token]
        df = doc_freqs.get(token, 0)
        if df == 0:
            continue
        idf = math.log((doc_count - df + 0.5) / (df + 0.5) + 1.0)
        numerator = tf * (k1 + 1)
        denominator = tf + k1 * (1 - b + b * doc_len / avg_doc_len)
        score += idf * numerator / denominator

    return score


def _rrf_fusion(
    bm25_ranking: list[str],
    vector_ranking: list[str],
    k: int = 60,
) -> list[tuple[str, float]]:
    """
    倒数排名融合（Reciprocal Rank Fusion）。

    对两个排名列表中的每个文档，计算 RRF 分数。
    """
    scores = {}
    for rank, doc_id in enumerate(bm25_ranking):
        scores[doc_id] = scores.get(doc_id, 0) + 1 / (k + rank + 1)
    for rank, doc_id in enumerate(vector_ranking):
        scores[doc_id] = scores.get(doc_id, 0) + 1 / (k + rank + 1)

    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


async def hybrid_retrieve(
    query: str, top_k: int = 5, candidate_k: int = 20, thread_id: str = None
) -> list[dict]:
    """
    混合检索 + Rerank（全异步版）。

    之前的 bug：sync 函数内部调 async 的 retrieve_from_vector_store，
    协程没被 await 就被吞了，导致 RAG 检索静默返回空。

    链路：
    retrieve_from_vector_store (async) → 手写 BM25 (sync) → RRF (sync) → LLM Rerank (async)
    """
    # --- 1. 向量检索（异步，按 thread_id 隔离）---
    vector_results = await retrieve_from_vector_store(
        query, top_k=candidate_k, thread_id=thread_id
    )
    if not vector_results:
        return []

    # --- 2. BM25 检索（纯本地计算，同步）---
    docs = [r["chunk"] for r in vector_results]
    doc_ids = [str(i) for i in range(len(docs))]

    # 建立文档词频统计
    query_tokens = _tokenize(query)
    doc_tokens_list = [_tokenize(d) for d in docs]
    avg_doc_len = sum(len(d) for d in doc_tokens_list) / max(len(docs), 1)

    doc_freqs: dict[str, int] = {}
    for tokens in doc_tokens_list:
        for token in set(tokens):
            doc_freqs[token] = doc_freqs.get(token, 0) + 1

    bm25_scores = [
        (_bm25_score(query_tokens, dt, doc_freqs, len(docs), avg_doc_len), doc_ids[i])
        for i, dt in enumerate(doc_tokens_list)
    ]
    bm25_scores.sort(reverse=True)
    bm25_ranking = [doc_id for _, doc_id in bm25_scores]

    # --- 3. 向量排名（原始顺序）---
    vector_ranking = doc_ids

    # --- 4. RRF 融合（纯同步，只看排名）---
    fused = _rrf_fusion(bm25_ranking, vector_ranking)
    top_candidates = [docs[int(doc_id)] for doc_id, _ in fused[:candidate_k]]

    # --- 5. LLM Rerank（异步，只对候选集做）---
    if len(top_candidates) > top_k:
        top_candidates = await _llm_rerank(query, top_candidates, top_k)

    # --- 6. 组装结果 ---
    results = []
    for chunk in top_candidates[:top_k]:
        for r in vector_results:
            if r["chunk"] == chunk:
                results.append(r)
                break

    return results


async def _llm_rerank(query: str, candidates: list[str], top_k: int) -> list[str]:
    """LLM 重排序（异步版，调用 deepseek_synthesize）。"""
    from models.deepseek_client import deepseek_synthesize

    numbered = "\n\n".join(
        f"[{i+1}] {c[:300]}" for i, c in enumerate(candidates)
    )

    prompt = """你是文档相关性排序专家。根据用户查询，从候选文档中选出最相关的若干条。

只输出被选中文档的编号，用逗号分隔，按相关性从高到低排列。
例如：3,1,7,5,2
不要输出任何其他文字。"""

    context = f"用户查询：{query}\n\n候选文档：\n{numbered}\n\n请选出最相关的 {top_k} 条："

    try:
        result = await deepseek_synthesize(
            system_prompt=prompt,
            context=context,
            temperature=0.0,
            max_tokens=100,
        )
        indices = [int(x.strip()) - 1 for x in result.split(",") if x.strip().isdigit()]
        indices = [i for i in indices if 0 <= i < len(candidates)]
        if indices:
            return [candidates[i] for i in indices[:top_k]]
    except Exception as e:
        logger.warning(f"Rerank 失败，回退到原顺序: {e}")

    return candidates[:top_k]