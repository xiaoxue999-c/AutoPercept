"""
综合输出节点（非流式版）。

设计决策：
放弃 LangGraph 的 StreamWriter 机制，改为普通 async 节点返回完整回答。
流式效果由 api_chat_stream 层「切片后逐个推送」模拟，
不依赖 LangGraph 的 custom stream，兼容所有版本、所有调用方式。
"""

import json
from core.state import AgentState
from models.deepseek_client import deepseek_synthesize
from prompts import load_prompt
from utils.logger import get_logger

logger = get_logger(__name__)


async def _build_synthesis_context(state: AgentState) -> str:
    """构建综合输出上下文，包含长期记忆、历史对话、所有工具结果（异步版）。"""
    from core.memory.long_term import build_memory_context

    parts = []

    # --- 注入长期记忆 ---
    try:
        memory_context = await build_memory_context(user_id="default", limit=10)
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
                history_lines.append(f"{role_name}: {content[:300]}")

        if history_lines:
            parts.append("## 对话历史\n" + "\n".join(history_lines))

    # --- 用户当前问题 ---
    parts.append(f"## 用户问题\n{state.get('current_question', '')}")

    # --- 多模态解析结果 ---
    if state.get("parsed_content"):
        parts.append(
            f"## 多模态解析结果\n"
            f"{json.dumps(state['parsed_content'], ensure_ascii=False, indent=2)[:2000]}"
        )

    # --- 联网搜索结果 ---
    if state.get("search_results"):
        search_text = "\n\n".join(
            f"### {r.get('title', '无标题')}\n"
            f"URL: {r.get('url', '')}\n"
            f"内容: {r.get('content', '')[:800]}"
            for r in state["search_results"][:5]
        )
        parts.append(f"## 联网搜索结果\n{search_text}")

    # --- 浏览器操作记录 ---
    if state.get("browser_actions"):
        browser_text = "\n".join(
            f"- {a.get('action', '')} {a.get('url', '')}: {a.get('result', '')[:200]}"
            for a in state["browser_actions"]
        )
        parts.append(f"## 浏览器操作记录\n{browser_text}")

    # --- 文档检索结果 ---
    if state.get("rag_results"):
        rag_text = "\n".join(
            f"- {r.get('chunk', '')[:400]}... (来源: {r.get('source', '未知')})"
            for r in state["rag_results"]
        )
        parts.append(f"## 文档检索结果\n{rag_text}")

    return "\n\n".join(parts)


async def synthesizer_node(state: AgentState) -> dict:
    """
    综合输出节点（非流式）。

    生成完整回答后写入 state，流式效果由上层 api_chat_stream 模拟。
    """
    context = await _build_synthesis_context(state)
    sources = state.get("sources", [])

    system_prompt = load_prompt("synthesizer")

    if sources:
        source_hint = (
            f"\n\n请在回答中自然地引用以下来源（标注 [1][2] 等）：\n"
            + "\n".join(f"[{i+1}] {url}" for i, url in enumerate(sources[:8]))
        )
        context += source_hint

    logger.info(f"synthesizer 上下文前 500 字: {context[:500]}")

    try:
        answer = await deepseek_synthesize(
            system_prompt=system_prompt,
            context=context,
            temperature=0.3,
            max_tokens=2048,
        )
    except Exception as e:
        logger.error(f"DeepSeek 综合输出失败: {e}", exc_info=True)
        answer = f"生成回答时出现错误：{str(e)}"

    logger.info(f"DeepSeek 综合输出完成 | 回答长度={len(answer)} 字符")

    return {
        "final_answer": answer,
        "messages": [{"role": "assistant", "content": answer}],
    }