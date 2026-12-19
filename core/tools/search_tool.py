"""
Tavily 搜索工具封装。

设计决策：
Tavily 专为 AI Agent 设计，返回结果已做摘要和格式化，
比直接调用搜索引擎 API 或爬取 HTML 更适合 LLM 消费。
"""

import os
from tavily import TavilyClient
from core.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# 全局 Tavily 客户端（延迟初始化）
_tavily_client = None


def _get_client() -> TavilyClient:
    """获取或初始化 Tavily 客户端。

    支持两种模式：
    1. 有 API Key：正常模式，无速率限制（付费额度内）
    2. 无 API Key：Keyless 模式，SDK 自动加上 X-Tavily-Access-Mode: keyless header，
       返回数据结构完全一致，只是有速率限制，适合本地开发和验证
    """
    global _tavily_client
    if _tavily_client is None:
        api_key = settings.tavily_api_key or os.getenv("TAVILY_API_KEY", "")
        if api_key:
            logger.info("Tavily 客户端使用 API Key 模式")
            _tavily_client = TavilyClient(api_key=api_key)
        else:
            logger.warning(
                "TAVILY_API_KEY 未设置，自动切换为 Tavily Keyless 模式（有速率限制，适合本地验证）。"
                "如需更高配额，请注册并设置 TAVILY_API_KEY。"
            )
            # api_key=None + session=None → SDK 自动加 X-Tavily-Access-Mode: keyless
            _tavily_client = TavilyClient(api_key=None)
    return _tavily_client


def tavily_search(query: str, max_results: int = 5) -> list[dict]:
    """
    执行网页搜索。

    Args:
        query: 搜索关键词
        max_results: 最大返回结果数

    Returns:
        list[dict]: 搜索结果列表，每条包含 title, url, content
    """
    client = _get_client()

    # search_depth="advanced" 会进行更深入的检索和摘要
    # 对于 Agent 场景，质量比速度更重要
    response = client.search(
        query=query,
        search_depth="advanced",
        max_results=max_results,
    )

    # 标准化返回格式
    results = []
    for item in response.get("results", []):
        results.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", ""),
        })

    logger.debug(f"Tavily 搜索 '{query}' 返回 {len(results)} 条结果")
    return results