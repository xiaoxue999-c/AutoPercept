"""
会话管理的 UI 辅助函数。

将存储层的数据结构转换为 Gradio 组件需要的格式。
"""


def format_session_list(sessions: list[dict]) -> list[tuple[str, str]]:
    """
    将会话列表格式化为 Gradio Radio 需要的 (label, value) 元组。

    Label 格式：标题 · 消息数 · 更新时间
    """
    choices = []
    for s in sessions:
        title = s.get("title") or "无标题"
        if len(title) > 20:
            title = title[:20] + "..."
        count = s.get("message_count", 0)
        updated = (s.get("updated_at") or "")[:16]  # 只显示到分钟
        label = f"{title}  ({count}条 · {updated})"
        choices.append((label, s["id"]))
    return choices


def format_history_for_chatbot(messages: list[dict]) -> list[dict]:
    """
    将数据库消息格式化为 Gradio Chatbot 需要的历史格式。

    每条消息的 files 字段会被渲染为附件列表。
    """
    history = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content") or ""

        # 用户消息若带附件，附加文件名显示
        files = m.get("files") or []
        if role == "user" and files:
            file_names = ", ".join(
                f.split("/")[-1].split("\\")[-1] for f in files
            )
            content = f"{content}\n\n📎 {file_names}"

        history.append({"role": role, "content": content})

    return history