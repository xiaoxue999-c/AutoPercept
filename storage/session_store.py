"""
会话和消息的 CRUD 操作（PostgreSQL asyncpg 异步版）。

所有函数都是 async，调用方需要 await。
所有写操作强制关联 user_id（int），读操作按 user_id 隔离。
"""

import json
import uuid
from storage.db import db_session
from utils.logger import get_logger

logger = get_logger(__name__)


async def create_session(user_id: int, title: str = "新对话") -> str:
    """创建一个新会话，返回 session_id。"""
    session_id = uuid.uuid4().hex[:12]
    async with db_session() as conn:
        await conn.execute(
            "INSERT INTO sessions (id, user_id, title) VALUES ($1, $2, $3)",
            session_id, user_id, title,
        )
    logger.info(f"创建会话 | id={session_id} | user={user_id} | title={title}")
    return session_id


async def list_sessions(user_id: int, limit: int = 50) -> list[dict]:
    """列出指定用户的所有会话，按更新时间倒序。"""
    async with db_session() as conn:
        rows = await conn.fetch(
            """SELECT id, title, created_at, updated_at, message_count
               FROM sessions
               WHERE user_id = $1
               ORDER BY updated_at DESC
               LIMIT $2""",
            user_id, limit,
        )
    return [dict(r) for r in rows]


async def get_session(session_id: str) -> dict | None:
    """获取单个会话的元数据（不检查 user_id，内部调用方谨慎使用）。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM sessions WHERE id = $1", session_id
        )
    return dict(row) if row else None


async def get_user_session(session_id: str, user_id: int) -> dict | None:
    """获取指定用户的会话（带 user_id 校验，防止越权）。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM sessions WHERE id = $1 AND user_id = $2",
            session_id, user_id,
        )
    return dict(row) if row else None


async def update_session_title(session_id: str, title: str):
    """更新会话标题。"""
    async with db_session() as conn:
        await conn.execute(
            "UPDATE sessions SET title = $1, updated_at = CURRENT_TIMESTAMP WHERE id = $2",
            title, session_id,
        )


async def touch_session(session_id: str):
    """更新会话的 updated_at 时间戳。"""
    async with db_session() as conn:
        await conn.execute(
            "UPDATE sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = $1",
            session_id,
        )


async def delete_session(session_id: str, user_id: int = None):
    """
    删除会话及其所有消息（外键级联）。
    如果传了 user_id，会做安全校验（只删属于该用户的会话）。
    """
    async with db_session() as conn:
        if user_id is not None:
            await conn.execute(
                "DELETE FROM sessions WHERE id = $1 AND user_id = $2",
                session_id, user_id,
            )
        else:
            await conn.execute("DELETE FROM sessions WHERE id = $1", session_id)
    logger.info(f"删除会话 | id={session_id}")


async def add_message(
    session_id: str,
    role: str,
    content: str,
    files: list[str] = None,
):
    """向会话追加一条消息，并更新会话的 updated_at 和消息计数。"""
    files_json = json.dumps(files or [], ensure_ascii=False)
    async with db_session() as conn:
        await conn.execute(
            """INSERT INTO messages (session_id, role, content, files)
               VALUES ($1, $2, $3, $4)""",
            session_id, role, content, files_json,
        )
        await conn.execute(
            """UPDATE sessions
               SET updated_at = CURRENT_TIMESTAMP,
                   message_count = message_count + 1
               WHERE id = $1""",
            session_id,
        )


async def get_messages(session_id: str, limit: int = 100) -> list[dict]:
    """获取指定会话的所有消息，按时间正序。"""
    async with db_session() as conn:
        rows = await conn.fetch(
            """SELECT role, content, files, created_at
               FROM messages
               WHERE session_id = $1
               ORDER BY id ASC
               LIMIT $2""",
            session_id, limit,
        )

    result = []
    for row in rows:
        d = dict(row)
        try:
            d["files"] = json.loads(d.get("files") or "[]")
        except json.JSONDecodeError:
            d["files"] = []
        result.append(d)
    return result


async def get_session_messages_for_memory(session_id: str) -> list[dict]:
    """获取会话消息用于长期记忆提取。"""
    async with db_session() as conn:
        rows = await conn.fetch(
            "SELECT role, content FROM messages WHERE session_id = $1 ORDER BY id ASC",
            session_id,
        )
    return [{"role": r["role"], "content": r["content"]} for r in rows]
