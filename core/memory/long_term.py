"""
长期记忆管理：从对话中提取记忆、为新会话召回相关记忆。

两个核心函数：
- extract_memories_from_session: 会话结束时调用，提取关键信息
- build_memory_context: 新会话开始时调用，构造记忆上下文

设计决策：
- 提取提示词从 prompts/memory_extraction.md 加载，便于迭代
- JSON 解析做多层容错：空响应、code fence、前后杂文、截断
- 解析失败只记日志，不抛异常，避免影响主流程
"""

import json
import re
from storage.memory_store import (
    add_memory, get_memories, memory_exists, mark_memories_used,
)
from storage.memory_quality import add_memory_with_quality
from models.deepseek_client import deepseek_synthesize
from prompts import load_prompt
from utils.logger import get_logger

logger = get_logger(__name__)


def _parse_memories_response(response: str) -> list[dict]:
    """
    从 DeepSeek 的响应中稳健解析出记忆列表。

    容错顺序：
    1. 空响应 → 返回 []
    2. 剥离 Markdown 代码块
    3. 尝试直接 json.loads
    4. 用正则提取第一个 [...] 片段再解析
    5. 全部失败 → 返回 []

    Args:
        response: DeepSeek 返回的原始文本

    Returns:
        list[dict]: 记忆列表，解析失败时返回空列表
    """
    if not response or not response.strip():
        logger.warning("记忆提取返回空响应")
        return []

    text = response.strip()

    # --- 1. 剥离 Markdown 代码块 ---
    # 匹配 ```json ... ``` 或 ``` ... ```
    fence_match = re.search(r"```(?:json)?\s*(.+?)\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    # --- 2. 直接解析 ---
    try:
        data = json.loads(text)
        return _normalize_memories(data)
    except json.JSONDecodeError:
        pass

    # --- 3. 用正则提取第一个 JSON 数组 ---
    # 匹配 [...] 结构，允许内部有嵌套的中括号
    array_match = re.search(r"\[[\s\S]*\]", text)
    if array_match:
        try:
            data = json.loads(array_match.group(0))
            return _normalize_memories(data)
        except json.JSONDecodeError as e:
            logger.warning(f"数组片段解析失败: {e}")

    # --- 4. 全部失败，记录原始响应便于排查 ---
    logger.warning(
        f"记忆提取响应无法解析为 JSON，原文前 300 字: {response[:300]}"
    )
    return []


def _normalize_memories(data) -> list[dict]:
    """
    规范化解析结果。

    支持以下格式：
    - 数组: [{"category": ..., "content": ...}, ...]
    - 对象包裹: {"memories": [...]} / {"data": [...]} / {"items": [...]}

    过滤掉缺字段、content 为空、category 不合法的条目。
    """
    # 如果返回的是对象，尝试常见的包裹字段
    if isinstance(data, dict):
        for key in ("memories", "data", "items", "results"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
        else:
            logger.warning(f"记忆响应是对象但没有已知包裹字段: {list(data.keys())}")
            return []

    if not isinstance(data, list):
        logger.warning(f"记忆响应不是数组: {type(data).__name__}")
        return []

    valid_categories = {"identity", "preference", "fact", "task"}
    normalized = []

    for item in data:
        if not isinstance(item, dict):
            continue

        content = (item.get("content") or "").strip()
        if not content:
            continue

        category = item.get("category", "fact")
        if category not in valid_categories:
            category = "fact"  # 未知分类兜底为 fact

        normalized.append({
            "category": category,
            "content": content,
        })

    return normalized


async def extract_memories_from_session(
    messages: list[dict],
    session_id: str,
    user_id: str = "default",
) -> int:
    """
    从会话消息中提取长期记忆并写入数据库。

    Args:
        messages: [{"role": "user", "content": "..."}, ...]
        session_id: 来源会话 ID
        user_id: 用户标识

    Returns:
        int: 新增记忆条数
    """
    if not messages:
        return 0

    # 只保留用户消息，减少 token 消耗
    user_messages = [
        f"[{m['role']}] {m['content']}"
        for m in messages
        if m.get("content")
    ]
    if not user_messages:
        return 0

    conversation_text = "\n".join(user_messages)[:6000]

    system_prompt = load_prompt("memory_extraction")

    # --- 调用 DeepSeek 提取 ---
    try:
        response = await deepseek_synthesize(
            system_prompt=system_prompt,
            context=f"## 对话记录\n{conversation_text}",
            temperature=0.1,
            max_tokens=1024,
        )
    except Exception as e:
        logger.error(f"记忆提取调用失败: {e}", exc_info=True)
        return 0

    logger.info(f"记忆提取原始响应: {response[:500] if response else '(空)'}")

    # --- 解析响应 ---
    memories = _parse_memories_response(response)

    if not memories:
        logger.info("会话无可提取的记忆")
        return 0

    # --- 写入数据库（带质量控制去重）---
    added = 0
    for m in memories:
        category = m["category"]
        content = m["content"]
        try:
            ok, op = await add_memory_with_quality(
                user_id=user_id,
                category=category,
                content=content,
                source_session=session_id,
            )
            if ok:
                added += 1
                logger.info(f"记忆 {op}: [{category}] {content[:60]}")
        except Exception as e:
            logger.warning(f"写入记忆失败: {e}")

    logger.info(f"会话记忆提取完成 | 新增={added} | 会话={session_id}")
    return added


async def build_memory_context(user_id: str = "default", limit: int = 10) -> str:
    """
    构造记忆上下文，供 planner 和 synthesizer 注入（异步版）。
    """
    memories = await get_memories(user_id=user_id, limit=limit)
    if not memories:
        return ""

    lines = []
    category_names = {
        "identity": "身份",
        "preference": "偏好",
        "fact": "事实",
        "task": "任务",
    }
    for m in memories:
        cat = category_names.get(m["category"], m["category"])
        lines.append(f"- [{cat}] {m['content']}")

    # 标记这些记忆被使用过
    try:
        await mark_memories_used([m["id"] for m in memories])
    except Exception:
        pass

    return "## 关于用户的已知信息（长期记忆）\n" + "\n".join(lines)