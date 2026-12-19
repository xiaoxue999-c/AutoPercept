"""
PostgreSQL 异步数据库连接池与 schema 初始化（asyncpg）。

设计决策：
- 用 asyncpg 异步连接池，与 FastAPI + LangGraph async 架构天然契合
- 连接池在 FastAPI lifespan 里创建和关闭（server.py 里 app.state.db_pool）
- SQL 占位符从 SQLite 的 ? 改成 PostgreSQL 的 $1, $2, ...
- 表结构兼容原有三张表：sessions / messages / memories
- 字段类型适配：TEXT / SERIAL / TIMESTAMP / INTEGER
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Any
import asyncpg
from core.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


# 全局连接池（由 server.py 的 lifespan 初始化）
_pool: asyncpg.Pool | None = None


async def create_pool() -> asyncpg.Pool:
    """
    创建 PostgreSQL 连接池。

    在 FastAPI lifespan 启动时调用一次，
    整个应用生命周期内复用这一个连接池。
    """
    global _pool
    if _pool is not None:
        return _pool

    logger.info(f"正在连接 PostgreSQL | dsn={settings.postgres_dsn}")
    _pool = await asyncpg.create_pool(
        settings.postgres_dsn,
        min_size=2,
        max_size=20,
    )
    logger.info("PostgreSQL 连接池已创建")
    return _pool


async def close_pool():
    """关闭连接池（FastAPI lifespan 关闭时调用）。"""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        logger.info("PostgreSQL 连接池已关闭")


def get_pool() -> asyncpg.Pool:
    """获取连接池（供需要直接操作 pool 的地方使用）。"""
    if _pool is None:
        raise RuntimeError(
            "PostgreSQL 连接池未初始化。请在 FastAPI lifespan 里调用 create_pool()"
        )
    return _pool


@asynccontextmanager
async def db_session():
    """
    异步数据库会话上下文管理器（替代旧的同步 db_session）。

    自动开启事务，退出时提交；异常时回滚。

    用法：
        async with db_session() as conn:
            await conn.execute("SELECT ...")
            row = await conn.fetchrow("SELECT ...")

    返回的 conn 是 asyncpg 连接对象，方法都是 await 的。
    """
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            yield conn


# ============================================================
# 查询结果辅助：把 asyncpg Record 转成 dict
# ============================================================

def _record_to_dict(record: asyncpg.Record) -> dict[str, Any]:
    """asyncpg.Record → dict（sqlite3.Row 直接 dict(row) 就行，asyncpg 不行）。"""
    return dict(record)


async def _fetch_all(conn: asyncpg.Connection, sql: str, *args) -> list[dict]:
    """执行 SELECT 并返回 dict 列表。"""
    rows = await conn.fetch(sql, *args)
    return [_record_to_dict(r) for r in rows]


async def _fetch_one(conn: asyncpg.Connection, sql: str, *args) -> dict | None:
    """执行 SELECT 并返回单条 dict（无结果返回 None）。"""
    row = await conn.fetchrow(sql, *args)
    return _record_to_dict(row) if row else None


# ============================================================
# Schema 初始化
# ============================================================

async def init_schema():
    """
    初始化 PostgreSQL schema（幂等，可重复调用）。

    四张表：users / sessions / messages / memories

    迁移历史：
    - 2026-12-19: 新增 users 表，sessions 表加 user_id 列
      旧 sessions 用 user_id='default' 回填
    """
    async with db_session() as conn:
        # --- 兼容性清理：旧表结构不兼容的直接 DROP 重建 ---
        # messages 表结构没变（session_id TEXT FK），无需重建
        # sessions 需要新增 user_id，memories 的 user_id 从 TEXT→INTEGER
        try:
            # 如果 memories.user_id 是 TEXT 类型（旧版），重建
            col_type = await conn.fetchval(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name='memories' AND column_name='user_id'"
            )
            if col_type and col_type.lower() in ("text", "character varying"):
                await conn.execute("DROP TABLE IF EXISTS memories CASCADE")
                logger.info("旧 memories 表（TEXT user_id）已删除，将重建")
        except Exception:
            pass

        # --- users ---
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # --- sessions ---
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL DEFAULT '新对话',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                message_count INTEGER DEFAULT 0
            )
        """)

        # 兼容旧表：如果 sessions 已经存在但缺 user_id 列，加上
        # 注意：每个可能失败的操作放在独立的 try/except 里，
        # 失败时必须 ROLLBACK，否则整个事务会被 abort
        try:
            await conn.execute(
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS user_id INTEGER"
            )
        except Exception as e:
            try: await conn.execute("ROLLBACK")
            except Exception: pass
            logger.debug(f"sessions.user_id 列添加跳过: {e}")

        try:
            await conn.execute("""
                ALTER TABLE sessions
                ADD CONSTRAINT fk_sessions_user
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            """)
        except Exception as e:
            try: await conn.execute("ROLLBACK")
            except Exception: pass
            logger.debug(f"sessions 外键约束跳过（可能已存在）: {e}")

        # --- messages ---
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id SERIAL PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT,
                files TEXT,           -- JSON 字符串
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id, created_at)
        """)

        # --- memories ---
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                source_session TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_used_at TIMESTAMP,
                use_count INTEGER DEFAULT 0
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_memories_user
                ON memories(user_id, category)
        """)

    logger.info("PostgreSQL schema 初始化完成")
