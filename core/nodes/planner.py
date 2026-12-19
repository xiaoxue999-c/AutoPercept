"""
规划节点：Agent 的"大脑"。

职责：
1. 接收当前 AgentState，分析已完成步骤和已有信息
2. 判断信息是否足以回答用户问题
3. 如不足，输出下一步应调用的工具名称和参数

设计决策：
使用 LLM 做规划而非硬编码规则，因为用户输入的多模态组合
千变万化（一段语音 + 一张截图 + 一个 PDF + 一个复杂问题），
规则难以穷举。LLM 能根据当前上下文灵活决定下一步。

规划节点：Agent 的“大脑”（DeepSeek 异步驱动）。

关键变更：
- planner_node 改为 async def
- deepseek_plan 调用加 await
"""

import json
from core.state import AgentState
from core.config import settings
from models.deepseek_client import deepseek_plan
from prompts import load_prompt
from utils.logger import get_logger

logger = get_logger(__name__)


# ============================================================
# 工具定义（OpenAI Function Calling 格式）
# ============================================================
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": "联网搜索。适用于需要最新信息、事实性数据、外部知识的场景。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索关键词，应简洁准确",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser",
            "description": (
                "浏览器操作。当用户说'打开某个网站'、'给我看看某个页面'时使用，"
                "此时 persistent=true 保持窗口打开。仅需抓取内容用于分析时 persistent=false。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "description": "按顺序执行的操作步骤",
                        "items": {
                            "type": "object",
                            "properties": {
                                "action": {
                                    "type": "string",
                                    "enum": ["navigate", "fill", "click",
                                             "press", "wait", "extract_text", "screenshot"],
                                },
                                "url": {"type": "string"},
                                "selector": {"type": "string"},
                                "value": {"type": "string"},
                                "key": {"type": "string"},
                                "ms": {"type": "integer"},
                            },
                            "required": ["action"],
                        },
                    },
                    "persistent": {
                        "type": "boolean",
                        "description": "是否保持浏览器窗口打开",
                    },
                },
                "required": ["steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "document",
            "description": "从用户上传的文档中检索信息。适用于需要从PDF/Word文档中查找具体内容的场景。",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "synthesize",
            "description": "综合输出。当已有足够信息回答用户问题时调用。",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
]


async def _build_planning_context(state: AgentState) -> str:
    """构建规划上下文，包含长期记忆、历史对话、已有信息（异步版）。"""
    from core.memory.long_term import build_memory_context

    parts = []

    # --- 注入长期记忆 ---
    try:
        memory_context = await build_memory_context(user_id="default")
        if memory_context:
            parts.append(memory_context)
    except Exception as e:
        logger.warning(f"长期记忆注入失败: {e}")

    # --- 注入短期记忆（历史对话）---
    history = state.get("messages", [])
    if history:
        recent = history[-10:]
        history_lines = []
        for msg in recent:
            if isinstance(msg, dict):
                msg_type = msg.get("role", "")
                content = msg.get("content", "")
                role = "user" if msg_type in ("user", "human") else "assistant"
            else:
                msg_type = getattr(msg, "type", "")
                content = getattr(msg, "content", "")
                role = "user" if msg_type == "human" else "assistant"

            if isinstance(content, list):
                text_parts = [
                    c.get("text", "") for c in content
                    if isinstance(c, dict) and c.get("type") == "text"
                ]
                content = " ".join(text_parts)

            if content:
                role_name = "用户" if role == "user" else "助手"
                history_lines.append(f"{role_name}: {content[:200]}")

        if history_lines:
            parts.append("## 对话历史\n" + "\n".join(history_lines))

    parts.append(f"## 用户问题\n{state.get('current_question', '')}")

    if state.get("parsed_content"):
        parts.append(
            f"## 多模态解析结果\n"
            f"{json.dumps(state['parsed_content'], ensure_ascii=False, indent=2)[:2000]}"
        )

    completed = state.get("completed_steps", [])
    if completed:
        parts.append(f"## 已完成步骤\n" + "\n".join(f"- {s}" for s in completed))

    if state.get("search_results"):
        search_summary = "\n".join(
            f"- [{r.get('title', '无标题')}]({r.get('url', '')})"
            for r in state["search_results"][:5]
        )
        parts.append(f"## 已有搜索结果\n{search_summary}")

    if state.get("browser_actions"):
        browser_summary = "\n".join(
            f"- {a.get('action', '')}: {a.get('url', '')}"
            for a in state["browser_actions"]
        )
        parts.append(f"## 浏览器操作记录\n{browser_summary}")

    if state.get("rag_results"):
        rag_summary = "\n".join(
            f"- {r.get('chunk', '')[:200]}... (来源: {r.get('source', '未知')})"
            for r in state["rag_results"][:3]
        )
        parts.append(f"## 文档检索结果\n{rag_summary}")

    return "\n\n".join(parts)


async def planner_node(state: AgentState) -> dict:
    """
    规划节点主逻辑（DeepSeek Function Calling 异步驱动）。
    """
    # ============================================================
    # 前置检查：未解析文件强制走多模态解析
    # ============================================================
    raw_files = state.get("raw_files", [])
    parsed_content = state.get("parsed_content", {})

    if raw_files and not parsed_content:
        logger.info(f"检测到 {len(raw_files)} 个未解析文件，强制执行多模态解析")
        return {
            "next_action": "multimodal_parser",
            "plan": [],
            "completed_steps": state.get("completed_steps", []) + [
                f"检测到 {len(raw_files)} 个待解析文件"
            ],
        }

    # --- 安全检查：防止无限循环 ---
    max_steps = settings.max_planning_steps
    if len(state.get("completed_steps", [])) >= max_steps:
        logger.warning(f"已达到最大规划步数 {max_steps}，强制综合输出")
        return {
            "next_action": "synthesize",
            "completed_steps": state.get("completed_steps", []) + ["达到最大步数限制"],
        }

    # --- 构建规划上下文 ---
    context = await _build_planning_context(state)
    system_prompt = load_prompt("planner")

    # --- 调用 DeepSeek 进行规划（异步，最多重试 3 次）---
    decision = None
    for attempt in range(3):
        try:
            decision = await deepseek_plan(
                system_prompt=system_prompt,
                context=context,
                tools=TOOLS,
                temperature=0.1 + attempt * 0.1,  # 每次提高温度，增加多样性
            )
            break
        except Exception as e:
            if attempt == 2:
                logger.error(f"规划 3 次失败，降级输出: {e}")
                return {
                    "next_action": "synthesize",
                    "completed_steps": state.get("completed_steps", []) + ["规划失败"],
                }
            logger.warning(f"规划第 {attempt + 1} 次失败，重试中")

    # --- 解析决策结果 ---
    action = decision.get("action", "synthesize")
    params = decision.get("params", {})
    reason = decision.get("reason", "")

    logger.info(f"DeepSeek 规划决策 | action={action} | reason={reason}")

    route_map = {
        "search": "search",
        "browser": "browser",
        "document": "document",
        "synthesize": "synthesize",
    }
    next_action = route_map.get(action, "synthesize")

    completed = state.get("completed_steps", []).copy()
    if next_action == "synthesize":
        completed.append(f"决定综合输出: {reason}")

    return {
        "next_action": next_action,
        "plan": [json.dumps(params, ensure_ascii=False)],
        "completed_steps": completed,
    }