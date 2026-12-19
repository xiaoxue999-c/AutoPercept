"""
统一日志配置。

设计决策：
使用标准 logging 模块而非第三方库，
但统一格式，便于在 Langfuse 等可观测性平台中关联。
"""

import logging
import sys
from core.config import settings


def get_logger(name: str) -> logging.Logger:
    """
    获取配置好的 logger 实例。

    Args:
        name: 模块名称，通常传入 __name__

    Returns:
        logging.Logger: 配置好的 logger
    """
    logger = logging.getLogger(name)

    # 避免重复添加 handler
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # 控制台输出格式：时间 | 级别 | 模块 | 消息
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)

    logger.addHandler(console_handler)

    return logger