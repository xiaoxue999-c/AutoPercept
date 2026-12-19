"""
用户认证模块：密码哈希 + JWT 签发验证 + FastAPI dependency。

认证流程：
1. 注册：username + password → bcrypt 哈希后存入 users 表
2. 登录：username + password → 验证密码 → 签发 JWT（payload 含 user_id + username）
3. 请求：前端带 Authorization: Bearer <token> → FastAPI dependency 解析 JWT → 拿到当前用户

设计决策：
- 用 passlib[bcrypt] 做密码哈希（行业标准）
- 用 python-jose 做 JWT（HS256 签名，默认 7 天过期）
- dependency 注入 current_user: User（FastAPI 的 Depends 机制）
- 没配密码的默认用户自动创建（dev 模式开箱即用）
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import jwt, JWTError
from passlib.context import CryptContext

from core.config import settings
from storage.db import db_session

# ============================================================
# 密码哈希
# ============================================================
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """明文密码 → bcrypt 哈希。"""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """明文密码 vs 哈希值。"""
    return pwd_context.verify(plain, hashed)


# ============================================================
# JWT
# ============================================================
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def create_access_token(data: dict, expires_hours: int = None) -> str:
    """签发 JWT。payload 会被加上 exp（过期时间）。

    jose 库要求 sub 字段必须是 string，所以自动把 sub 转成 str。
    """
    to_encode = data.copy()
    # jose 要求 sub 必须是 string
    if "sub" in to_encode and not isinstance(to_encode["sub"], str):
        to_encode["sub"] = str(to_encode["sub"])
    expire = datetime.now(timezone.utc) + timedelta(
        hours=expires_hours or settings.jwt_expire_hours
    )
    to_encode["exp"] = expire
    return jwt.encode(
        to_encode,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> Optional[dict]:
    """解析 JWT，返回 payload；无效返回 None。"""
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError:
        return None


# ============================================================
# 用户表 CRUD
# ============================================================
async def get_user_by_username(username: str) -> Optional[dict]:
    """按用户名查用户。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT id, username, password_hash, is_admin, created_at FROM users WHERE username = $1",
            username,
        )
    return dict(row) if row else None


async def get_user_by_id(user_id: int) -> Optional[dict]:
    """按 ID 查用户。"""
    async with db_session() as conn:
        row = await conn.fetchrow(
            "SELECT id, username, password_hash, is_admin, created_at FROM users WHERE id = $1",
            user_id,
        )
    return dict(row) if row else None


async def create_user(username: str, password: str, is_admin: bool = False) -> dict:
    """注册新用户。"""
    hash_ = hash_password(password)
    async with db_session() as conn:
        row = await conn.fetchrow(
            """INSERT INTO users (username, password_hash, is_admin)
               VALUES ($1, $2, $3)
               RETURNING id, username, is_admin, created_at""",
            username, hash_, is_admin,
        )
    return dict(row)


async def authenticate_user(username: str, password: str) -> Optional[dict]:
    """验证用户名密码，返回用户或 None。"""
    user = await get_user_by_username(username)
    if not user:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return user


# ============================================================
# FastAPI dependency：当前用户
# ============================================================
async def get_current_user(
    token: str = Depends(oauth2_scheme),
) -> dict:
    """
    从 Authorization: Bearer <token> 解析出当前用户。

    如果没登录或 token 无效，返回 HTTP 401。
    调用方在 endpoint 参数里写 current_user: dict = Depends(get_current_user) 就行。
    """
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token 无效或已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = int(payload.get("sub"))  # jose 要求 sub 是 string，这里转回 int
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token payload 缺少或 sub 格式错误",
        )
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token payload 缺少 sub",
        )

    user = await get_user_by_id(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )

    return user


async def get_current_user_optional(
    token: Optional[str] = Depends(oauth2_scheme),
) -> Optional[dict]:
    """可选认证：有 token 就解析，没有就返回 None（用于前端入口等不需要登录的接口）。"""
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        if not payload:
            return None
        user_id = payload.get("sub")
        if user_id is None:
            return None
        return await get_user_by_id(user_id)
    except Exception:
        return None


# ============================================================
# 启动时自动创建默认用户（dev 模式）
# ============================================================
async def ensure_default_user():
    """
    如果 users 表为空，自动创建一个默认用户。
    用户名/密码在 .env 里配：DEFAULT_USER / DEFAULT_PASSWORD
    默认值：admin / admin123
    """
    import os
    default_user = os.getenv("DEFAULT_USER", "admin")
    default_password = os.getenv("DEFAULT_PASSWORD", "admin123")

    existing = await get_user_by_username(default_user)
    if existing:
        return existing

    user = await create_user(default_user, default_password, is_admin=True)
    from utils.logger import get_logger
    logger = get_logger(__name__)
    logger.info(f"首次启动，自动创建默认用户 | username={default_user} | id={user['id']}")
    return user
