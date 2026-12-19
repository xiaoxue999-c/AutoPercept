"""
提示词模板管理。

将提示词集中存储在 Markdown 文件中，
便于版本控制和迭代，也便于在面试中展示 prompt 设计思路。
"""

import os

# 提示词目录
_PROMPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 缓存已加载的提示词
_cache = {}


def load_prompt(name: str) -> str:
    """
    加载指定名称的提示词模板。

    Args:
        name: 提示词名称（不含 .md 扩展名）

    Returns:
        str: 提示词内容
    """
    if name in _cache:
        return _cache[name]

    file_path = os.path.join(_PROMPT_DIR, f"{name}.md")

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        _cache[name] = content
        return content
    except FileNotFoundError:
        # 返回默认提示词
        default = f"你是一个智能助手。当前任务：{name}"
        _cache[name] = default
        return default