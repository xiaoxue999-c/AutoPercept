"""
联网搜索节点。

职责：
调用 Tavily Search API 执行网页搜索，
将结果格式化为结构化数据写入 search_results。

设计决策：
使用 Tavily 而非直接爬取 Google/Bing，因为 Tavily 专为 Agent 场景优化，
返回的是经过摘要的、LLM 友好的内容，而非原始 HTML 噪声。
"""

import json
from core.state import AgentState
from core.config import settings
from core.tools.search_tool import tavily_search
from utils.logger import get_logger

logger = get_logger(__name__)

import asyncio

async def search_node(state: AgentState) -> dict:
    """搜索节点（异步版）。"""
    plan = state.get("plan", [])
    query = state.get("current_question", "")

    if plan:
        try:
            params = json.loads(plan[0])
            query = params.get("query", query)
        except (json.JSONDecodeError, IndexError):
            pass

    # Tavily 客户端是同步的，用 to_thread 包装
    try:
        results = await asyncio.to_thread(
            tavily_search, query, settings.max_search_results
        )
    except Exception as e:
        logger.error(f"搜索失败: {e}", exc_info=True)
        results = []

    existing = state.get("search_results", []).copy()
    existing.extend(results)

    sources = state.get("sources", []).copy()
    for r in results:
        url = r.get("url", "")
        if url and url not in sources:
            sources.append(url)

    return {
        "search_results": existing,
        "sources": sources,
        "completed_steps": state.get("completed_steps", []) + [
            f"联网搜索: '{query}' → {len(results)} 条"
        ],
    }