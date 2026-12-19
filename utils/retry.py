"""
通用重试装饰器。

设计决策：
- 指数退避 + 抖动，避免雪崩
- 只重试可恢复的错误（网络超时、限流），不重试参数错误
- 可配置最大重试次数和基础延迟
"""

import asyncio
import random
import functools
from utils.logger import get_logger

logger = get_logger(__name__)


# 可重试的错误类型关键字
RETRYABLE_KEYWORDS = [
    "timeout", "rate limit", "429", "503", "502",
    "connection", "network", "temporarily unavailable",
]


def _is_retryable(exception: Exception) -> bool:
    """判断异常是否可重试。"""
    msg = str(exception).lower()
    return any(kw in msg for kw in RETRYABLE_KEYWORDS)


def async_retry(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 8.0,
    backoff: float = 2.0,
):
    """
    异步重试装饰器。

    Args:
        max_attempts: 最大尝试次数（含首次）
        base_delay: 首次重试延迟（秒）
        max_delay: 最大延迟
        backoff: 退避倍数
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    if not _is_retryable(e):
                        # 不可重试的错误直接抛出
                        raise
                    if attempt == max_attempts - 1:
                        logger.error(f"{func.__name__} 重试 {max_attempts} 次后失败: {e}")
                        raise

                    delay = min(base_delay * (backoff ** attempt), max_delay)
                    # 加抖动，避免多个请求同时重试
                    delay += random.uniform(0, 0.5)
                    logger.warning(
                        f"{func.__name__} 第 {attempt + 1} 次失败: {e}，"
                        f"{delay:.1f}s 后重试"
                    )
                    await asyncio.sleep(delay)
            raise last_error
        return wrapper
    return decorator


def sync_retry(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 8.0,
    backoff: float = 2.0,
):
    """同步版本的重试装饰器。"""
    import time

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    if not _is_retryable(e):
                        raise
                    if attempt == max_attempts - 1:
                        raise
                    delay = min(base_delay * (backoff ** attempt), max_delay)
                    delay += random.uniform(0, 0.5)
                    logger.warning(f"{func.__name__} 第 {attempt + 1} 次失败，{delay:.1f}s 后重试")
                    time.sleep(delay)
            raise last_error
        return wrapper
    return decorator