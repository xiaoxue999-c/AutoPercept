"""
长期记忆的 CRUD 操作（PostgreSQL asyncpg 异步版）。

记忆分类：
- identity: 用户身份信息（"我是一名后端工程师"）
- preference: 用户偏好（"喜欢简洁的回答"）
- fact: 用户提到的事实（"我在字节跳动工作"）
- task: 用户正在进行的工作（"正在准备 AI Agent 面试"）

所有 DB 操作函数都是 async；文件导出/导入保持同步（低频操作，不涉及 IO 密集）。
"""
import json
import os
from datetime import datetime
from storage.db import db_session
from utils.logger import get_logger

logger = get_logger(__name__)


async def add_memory(
    user_id: str,
    category: str,
    content: str,
    source_session: str = None,
) -> int:
    """写入一条长期记忆，返回新记忆的 ID。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            """INSERT INTO memories (user_id, category, content, source_session)
               VALUES ($1, $2, $3, $4)
               RETURNING id""",
            user_id, category, content, source_session,
        )
        memory_id = row["id"]

    logger.info(f"写入长期记忆 | id={memory_id} | 分类={category} | 内容={content[:50]}")
    # 导出到 JSON 文档
    try:
        await async_export_to_document(user_id)
    except Exception as e:
        logger.warning(f"记忆文档同步失败: {e}")
    return memory_id


async def get_memories(
    user_id: str = "default",
    category: str = None,
    limit: int = 20,
) -> list[dict]:
    """获取用户的长期记忆，按最近使用时间排序。"""
    async with db_session() as conn:
        if category:
            rows = await conn.fetch(
                """SELECT id, category, content, created_at, use_count
                   FROM memories
                   WHERE user_id = $1 AND category = $2
                   ORDER BY COALESCE(last_used_at, created_at) DESC
                   LIMIT $3""",
                user_id, category, limit,
            )
        else:
            rows = await conn.fetch(
                """SELECT id, category, content, created_at, use_count
                   FROM memories
                   WHERE user_id = $1
                   ORDER BY COALESCE(last_used_at, created_at) DESC
                   LIMIT $2""",
                user_id, limit,
            )
    return [dict(r) for r in rows]


async def mark_memories_used(memory_ids: list[int]):
    """标记一组记忆被使用过。"""
    if not memory_ids:
        return
    async with db_session() as conn:
        placeholders = ",".join(f"${i + 1}" for i in range(len(memory_ids)))
        await conn.execute(
            f"""UPDATE memories
                SET last_used_at = CURRENT_TIMESTAMP,
                    use_count = use_count + 1
                WHERE id IN ({placeholders})""",
            *memory_ids,
        )


async def delete_memory(memory_id: int):
    """删除一条记忆。"""
    async with db_session() as conn:
        await conn.execute("DELETE FROM memories WHERE id = $1", memory_id)
    try:
        await async_export_to_document()
    except Exception as e:
        logger.warning(f"记忆文档同步失败: {e}")


async def clear_memories(user_id: str = "default"):
    """清空用户所有记忆。"""
    async with db_session() as conn:
        await conn.execute("DELETE FROM memories WHERE user_id = $1", user_id)
    try:
        await async_export_to_document(user_id)
    except Exception as e:
        logger.warning(f"记忆文档同步失败: {e}")
    logger.info(f"清空用户记忆 | user_id={user_id}")


async def memory_exists(user_id: str, content: str) -> bool:
    """检查记忆是否已存在（精确匹配）。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT 1 FROM memories WHERE user_id = $1 AND content = $2 LIMIT 1",
            user_id, content,
        )
    return row is not None


# ============================================================
# 文档同步
# ============================================================
MEMORY_DOC_PATH = os.getenv("MEMORY_DOC_PATH", "./data/memories.json")


async def async_export_to_document(user_id: str = "default") -> str:
    """异步版：将所有长期记忆导出到 JSON 文档。"""
    memories = await get_memories(user_id=user_id, limit=1000)

    os.makedirs(os.path.dirname(os.path.abspath(MEMORY_DOC_PATH)), exist_ok=True)

    doc = {
        "user_id": user_id,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "count": len(memories),
        "memories": memories,
    }

    with open(MEMORY_DOC_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)

    logger.info(f"长期记忆已导出到文档 | 路径={MEMORY_DOC_PATH} | 条数={len(memories)}")
    return MEMORY_DOC_PATH


async def import_from_document(user_id: str = "default") -> int:
    """从 JSON 文档导入长期记忆（异步版）。"""
    if not os.path.exists(MEMORY_DOC_PATH):
        return 0

    try:
        with open(MEMORY_DOC_PATH, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        logger.warning(f"读取记忆文档失败: {e}")
        return 0

    memories = doc.get("memories", [])
    if not memories:
        return 0

    imported = 0
    for m in memories:
        content = (m.get("content") or "").strip()
        category = m.get("category", "fact")
        if not content:
            continue
        if await memory_exists(user_id, content):
            continue
        try:
            await add_memory(user_id, category, content,
                            source_session=m.get("source_session"))
            imported += 1
        except Exception as e:
            logger.warning(f"导入记忆失败: {e}")

    if imported > 0:
        logger.info(f"从文档恢复长期记忆 | 新增={imported} | 路径={MEMORY_DOC_PATH}")
    return imported


async def get_memories_as_text(user_id: str = "default", limit: int = 20) -> str:
    """将长期记忆格式化为纯文本。"""
    memories = await get_memories(user_id=user_id, limit=limit)
    if not memories:
        return "（无长期记忆）"

    category_names = {
        "identity": "身份", "preference": "偏好",
        "fact": "事实", "task": "任务",
    }
    lines = []
    for m in memories:
        cat = category_names.get(m["category"], m["category"])
        lines.append(f"[{cat}] {m['content']}")
    return "\n".join(lines)


# 保留旧的同步函数签名（给 server.py 启动时用）
# 用 asyncio.run 桥接，方便在 FastAPI lifespan 外的同步代码里用
def import_from_document_sync(user_id: str = "default") -> int:
    """同步版导入（供 FastAPI lifespan 启动前的同步初始化使用）。"""
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            return asyncio.run_coroutine_threadsafe(
                import_from_document(user_id), loop
            ).result(timeout=30)
    except RuntimeError:
        pass
    return asyncio.run(import_from_document(user_id))
