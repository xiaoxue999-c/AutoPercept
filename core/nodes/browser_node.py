"""
浏览器自动化节点（持久会话版）。

关键变更：
- 从 params 读取 persistent 字段，决定是否保持浏览器打开
- 从 state 读取 session_id，用于浏览器上下文隔离
- 把 page_url 和持久状态写入 state，供 synthesizer 使用
"""
import asyncio
import json
from core.state import AgentState
from core.tools.browser_tool import execute_browser_steps
from utils.logger import get_logger

logger = get_logger(__name__)


def _normalize_to_steps(params: dict) -> list[dict]:
    """将参数统一转换为 steps 数组。"""
    if "steps" in params and isinstance(params["steps"], list):
        return params["steps"]

    operation = params.get("operation", "navigate")

    if operation == "navigate":
        return [
            {"action": "navigate", "url": params.get("url", "")},
            {"action": "wait", "ms": 1500},
            {"action": "extract_text"},
        ]

    if operation == "search_on_site":
        return [
            {"action": "navigate", "url": params.get("site_url", "")},
            {"action": "fill",
             "selector": "input[type='search'], input[name='q'], input[type='text']",
             "value": params.get("keyword", "")},
            {"action": "press", "key": "Enter"},
            {"action": "wait", "ms": 3000},
            {"action": "extract_text"},
        ]

    logger.warning(f"未知的浏览器操作: {operation}")
    return []


async def browser_node(state: AgentState) -> dict:
    """
    浏览器自动化节点。

    从 state 中获取 session_id 和 params，执行操作。
    支持持久模式（persistent=True）保持浏览器窗口打开。
    """
    plan = state.get("plan", [])
    params = {}
    if plan:
        try:
            params = json.loads(plan[0])
        except (json.JSONDecodeError, IndexError):
            logger.warning("无法解析浏览器操作参数")

    # --- 决定持久模式 ---
    # 优先级：params 显式指定 > 用户问题关键词启发式判断
    question = state.get("current_question", "")
    persistent = params.get("persistent")

    if persistent is None:
        # 启发式判断：包含"打开""展示""让我看看""显示"等词时，用持久模式
        keywords = ["打开", "展示", "让我看看", "显示", "给我看", "演示"]
        persistent = any(kw in question for kw in keywords)

    logger.info(f"浏览器模式 | persistent={persistent} | question='{question[:50]}'")

    steps = _normalize_to_steps(params)
    if not steps:
        return {
            "browser_actions": state.get("browser_actions", []) + [{
                "action": "skip", "result": "无有效操作",
            }],
            "completed_steps": state.get("completed_steps", []) + ["浏览器操作跳过"],
        }

    # --- 获取会话 ID ---
    # state 里没有的话用默认值（兼容旧调用）
    session_id = state.get("session_id", "default")

    # --- 执行 ---
    result = await asyncio.to_thread(
        execute_browser_steps,
        steps,
        session_id=session_id,
        persistent=persistent,
    )

    # --- 整理操作记录 ---
    actions = state.get("browser_actions", []).copy()
    for step_result in result.get("steps_executed", []):
        actions.append({
            "action": step_result.get("action", ""),
            "url": step_result.get("url", params.get("url", "")),
            "result": step_result.get("result", ""),
        })

    search_results = state.get("search_results", []).copy()
    sources = state.get("sources", []).copy()
    if result.get("final_text"):
        target_url = result.get("page_url") or params.get("url") or ""
        search_results.append({
            "title": f"浏览器抓取: {target_url}",
            "url": target_url,
            "content": result["final_text"][:3000],
        })
        if target_url and target_url not in sources:
            sources.append(target_url)

    # --- 完成步骤描述 ---
    step_summary = f"浏览器操作: {len(steps)} 步"
    if persistent:
        step_summary += "（窗口保持打开）"
    if result.get("error"):
        step_summary += f" (失败: {result['error']})"

    return {
        "browser_actions": actions,
        "search_results": search_results,
        "sources": sources,
        "browser_persistent": persistent,       # 新增：标记是否持久
        "browser_page_url": result.get("page_url", ""),  # 新增：最终页面 URL
        "completed_steps": state.get("completed_steps", []) + [step_summary],
    }