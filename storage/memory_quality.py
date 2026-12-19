"""
长期记忆质量控制（PostgreSQL asyncpg 异步版）。

三个核心机制：
1. 相似度去重：新记忆与已有记忆的 embedding 余弦相似度 > 0.88 时，跳过
2. 冲突检测：同类记忆相似度在 0.75~0.88 之间时，用 LLM 判断是否冲突
3. 时效性：task 类记忆默认 30 天过期，fact 类半年过期

成本控制：
- 相似度用本地 embedding 计算，不消耗 LLM 调用
- 只在"可能冲突"的窄区间（0.75~0.88）才调用 LLM
- 冲突检测一次最多检查 3 条候选，且 max_tokens=16

全链路 async：所有 memory_store 函数已改为 async，这里相应地全部 await。
"""

import math
from datetime import datetime, timedelta
from storage.memory_store import (
    get_memories, add_memory, delete_memory, memory_exists,
)
from models.embedding_client import get_embeddings
from prompts import load_prompt
from utils.logger import get_logger

logger = get_logger(__name__)

# 相似度阈值
MERGE_THRESHOLD = 0.88       # 高于此值视为重复，跳过写入
CONFLICT_LOW = 0.75          # 低于此值视为不同记忆
CONFLICT_HIGH = 0.88         # 高于此值已在上面合并

# 时效性配置（天）
DEFAULT_TTL = {
    "identity": None,       # 不过期
    "preference": None,     # 不过期
    "fact": 180,            # 半年
    "task": 30,             # 一个月
}


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """计算两个向量的余弦相似度。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _find_similar_memories(
    new_content: str,
    existing_memories: list[dict],
    top_k: int = 3,
) -> list[tuple[dict, float]] | None:
    """
    找出与 new_content 最相似的已有记忆（同步，只调本地 embedding）。

    Returns:
        list[(memory, similarity)]: 成功时返回排序结果
        None: embedding 调用失败，无法计算相似度
    """
    if not existing_memories:
        return []

    try:
        texts = [new_content] + [m["content"] for m in existing_memories]
        embeddings = get_embeddings(texts)

        if not embeddings or all(v == 0.0 for v in embeddings[0][:10]):
            logger.warning("Embedding 返回零向量，跳过相似度检测")
            return None

        new_emb = embeddings[0]
        old_embs = embeddings[1:]

        scored = []
        for mem, emb in zip(existing_memories, old_embs):
            sim = _cosine_similarity(new_emb, emb)
            scored.append((mem, sim))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    except Exception as e:
        logger.warning(f"相似度计算失败，跳过向量去重: {e}")
        return None


async def _llm_check_conflict(new_content: str, old_content: str) -> str:
    """用 LLM 判断两条记忆是否冲突。"""
    from models.deepseek_client import deepseek_synthesize

    prompt = load_prompt("conflict_check")
    context = f"旧记忆：{old_content}\n新记忆：{new_content}"

    try:
        result = await deepseek_synthesize(
            system_prompt=prompt,
            context=context,
            temperature=0.0,
            max_tokens=16,
        )
        result = (result or "").strip().lower()
        if result in ("merge", "update", "keep_both"):
            return result
    except Exception as e:
        logger.warning(f"冲突判断失败: {e}")

    return "keep_both"


async def add_memory_with_quality(
    user_id: str,
    category: str,
    content: str,
    source_session: str = None,
) -> tuple[bool, str]:
    content = (content or "").strip()
    if not content:
        return False, "skipped"

    # --- 1. 精确去重 ---
    if await memory_exists(user_id, content):
        return False, "skipped"

    # --- 2. 向量相似度检测 ---
    existing = await get_memories(user_id=user_id, category=category, limit=50)
    if not existing:
        await add_memory(user_id, category, content, source_session)
        return True, "added"

    similar = _find_similar_memories(content, existing, top_k=3)

    if similar is None:
        logger.warning(
            f"Embedding 不可用，跳过向量去重，直接写入记忆: {content[:50]}"
        )
        await add_memory(user_id, category, content, source_session)
        return True, "added_fallback"

    # --- 3. 高相似度：跳过 ---
    if similar and similar[0][1] >= MERGE_THRESHOLD:
        old_mem, sim = similar[0]
        logger.info(f"记忆高度相似({sim:.3f})，跳过 | 已有: {old_mem['content'][:50]}")
        return False, "skipped"

    # --- 4. 中相似度：LLM 判断 ---
    if similar and CONFLICT_LOW <= similar[0][1] < CONFLICT_HIGH:
        old_mem, sim = similar[0]
        decision = await _llm_check_conflict(content, old_mem["content"])

        if decision == "merge":
            await delete_memory(old_mem["id"])
            await add_memory(user_id, category, content, source_session)
            return True, "merged"
        if decision == "update":
            await delete_memory(old_mem["id"])
            await add_memory(user_id, category, content, source_session)
            return True, "updated"

    # --- 5. 低相似度：新增 ---
    await add_memory(user_id, category, content, source_session)
    return True, "added"


async def cleanup_expired_memories(user_id: str = "default") -> int:
    """清理过期记忆（异步版）。"""
    memories = await get_memories(user_id=user_id, limit=1000)
    now = datetime.now()
    deleted = 0

    for m in memories:
        ttl_days = DEFAULT_TTL.get(m["category"])
        if ttl_days is None:
            continue

        try:
            created = datetime.fromisoformat(m["created_at"])
        except (ValueError, TypeError):
            continue

        if now - created > timedelta(days=ttl_days):
            await delete_memory(m["id"])
            deleted += 1
            logger.info(f"删除过期记忆 | id={m['id']} | 分类={m['category']}")

    return deleted
