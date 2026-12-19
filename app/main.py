"""
Gradio Web 界面入口。

职责：
1. 构建多模态对话界面（文本 + 语音 + 图片 + 文档上传）
2. 将用户输入转换为 AgentState 并调用 Agent 图
3. 将 Agent 的流式输出渲染到聊天界面

设计决策：
使用 Gradio 而非自定义前端，因为 Gradio 的 MultimodalTextbox 组件
原生支持文本、图片、音频、文件混合上传，开发效率最高，
适合作品集快速演示。
"""
"""
Gradio 界面（多会话版）。

布局：
┌────────────┬──────────────────────────┐
│ 会话列表    │  对话区                  │
│ [新建会话]  │                          │
│ · 会话1     │  [聊天记录显示]           │
│ · 会话2     │                          │
│ · 会话3     │  [多模态输入框]           │
│            │                          │
│ [记忆管理]  │                          │
└────────────┴──────────────────────────┘
"""

import os
import gradio as gr
from core.graph import build_graph
from core.state import AgentState
from core.memory.long_term import extract_memories_from_session
from storage.session_store import (
    create_session, list_sessions, get_messages, add_message,
    delete_session, update_session_title, get_session_messages_for_memory,
)
from storage.memory_store import get_memories, clear_memories, delete_memory
from app.session_ui import format_session_list, format_history_for_chatbot
from utils.logger import get_logger
from langchain_core.messages import HumanMessage

logger = get_logger(__name__)

agent_graph = build_graph()


# ============================================================
# 文件处理工具
# ============================================================
def _save_uploaded_files(files) -> list[str]:
    """将 Gradio 上传的文件保存到 upload_dir，返回稳定路径列表。"""
    import shutil, uuid
    from core.config import settings

    if not files:
        return []
    os.makedirs(settings.upload_dir, exist_ok=True)
    saved = []
    for f in files:
        if isinstance(f, str):
            src = f
        elif isinstance(f, dict):
            src = f.get("path") or f.get("name") or ""
        elif hasattr(f, "path"):
            src = f.path
        else:
            continue
        if not src or not os.path.exists(src):
            continue
        ext = os.path.splitext(src)[1]
        dest = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}{ext}")
        shutil.copy2(src, dest)
        saved.append(dest)
    return saved


# ============================================================
# 会话管理事件
# ============================================================
def on_new_session(current_session_id: str):
    """
    新建会话前，先把当前会话的记忆提取出来。
    """
    if current_session_id:
        _maybe_extract_memory(current_session_id)

    new_id = create_session("新对话")
    sessions = list_sessions()
    return (
        new_id,                                 # 当前 session_id
        gr.update(choices=format_session_list(sessions), value=new_id),
        [],                                     # 清空聊天记录
    )


def on_switch_session(selected_id: str, current_session_id: str):
    """
    切换会话前，先提取当前会话的记忆。
    """
    if current_session_id and current_session_id != selected_id:
        _maybe_extract_memory(current_session_id)

    if not selected_id:
        return current_session_id, []

    messages = get_messages(selected_id)
    history = format_history_for_chatbot(messages)
    return selected_id, history


def on_delete_session(session_id: str, current_session_id: str):
    """
    删除会话。如果删除的是当前会话，自动新建一个。
    """
    if session_id:
        delete_session(session_id)

    sessions = list_sessions()
    if session_id == current_session_id:
        # 当前会话被删除，切换到第一个或新建
        if sessions:
            new_id = sessions[0]["id"]
            messages = get_messages(new_id)
            history = format_history_for_chatbot(messages)
        else:
            new_id = create_session("新对话")
            sessions = list_sessions()
            history = []
    else:
        new_id = current_session_id
        history = []  # 保持当前会话界面不变（由前端刷新）

    return (
        new_id,
        gr.update(choices=format_session_list(sessions), value=new_id),
        history,
    )


def _maybe_extract_memory(session_id: str):
    """
    尝试从会话中提取长期记忆。

    设计决策：
    切换会话时才提取，避免每轮都调用 LLM 增加成本。
    只提取消息数 >= 4 的会话，太短的会话没有价值。
    """
    try:
        messages = get_session_messages_for_memory(session_id)
        if len(messages) < 4:
            return
        extract_memories_from_session(messages, session_id=session_id)
    except Exception as e:
        logger.error(f"会话记忆提取失败: {e}", exc_info=True)


# ============================================================
# 对话主流程
# ============================================================
def handle_user_input(
    history: list,
    message: dict,
    session_id: str,
) -> tuple:
    """
    处理用户输入。写入数据库、调用 Agent、更新界面。
    """
    # --- 提取输入 ---
    if isinstance(message, dict):
        question = (message.get("text") or "").strip()
        raw_files = message.get("files") or []
    else:
        question = str(message).strip()
        raw_files = []

    if not question and not raw_files:
        return history, gr.MultimodalTextbox(value=None), session_id

    # --- 保存文件 ---
    saved_files = _save_uploaded_files(raw_files)

    # --- 写入用户消息 ---
    add_message(session_id, "user", question, files=saved_files)

    # --- 更新历史显示 ---
    user_display = question or "（上传了文件）"
    if saved_files:
        file_names = ", ".join(os.path.basename(f) for f in saved_files)
        user_display = f"{user_display}\n\n📎 {file_names}"
    history.append({"role": "user", "content": user_display})

    # --- 判断输入类型 ---
    input_type = "mixed" if saved_files else "text"

    # --- 构建 Agent 状态 ---
    initial_state: AgentState = {
        "messages": [],
        "user_input_type": input_type,
        "raw_files": saved_files,
        "parsed_content": {},
        "plan": [],
        "completed_steps": [],
        "search_results": [],
        "browser_actions": [],
        "rag_results": [],
        "final_answer": None,
        "sources": [],
        "current_question": question,
    }

    # --- 调用 Agent（带 session 作为 thread_id）---
    config = {"configurable": {"thread_id": session_id}}
    try:
        final_state = agent_graph.invoke(initial_state, config=config)
        answer = final_state.get("final_answer", "Agent 未能生成回答。")
        sources = final_state.get("sources", [])
    except Exception as e:
        logger.error(f"Agent 执行失败: {e}", exc_info=True)
        answer = f"处理过程中出现错误：{str(e)}"
        sources = []

    if sources:
        answer += "\n\n**参考来源：**\n" + "\n".join(
            f"- [{s}]({s})" for s in sources[:5]
        )

    # --- 写入助手消息 ---
    add_message(session_id, "assistant", answer)
    history.append({"role": "assistant", "content": answer})

    # --- 首轮对话后自动设置会话标题 ---
    _maybe_set_session_title(session_id, question)

    return history, gr.MultimodalTextbox(value=None), session_id


def _maybe_set_session_title(session_id: str, first_question: str):
    """如果会话还是"新对话"，用第一个问题自动命名。"""
    from storage.session_store import get_session
    if not first_question:
        return
    session = get_session(session_id)
    if session and session.get("title") == "新对话":
        title = first_question[:30] + ("..." if len(first_question) > 30 else "")
        update_session_title(session_id, title)


# ============================================================
# 记忆管理面板
# ============================================================
def load_memory_list():
    """加载长期记忆列表，格式化为 Markdown 表格。"""
    memories = get_memories(user_id="default", limit=50)
    if not memories:
        return "## 🧠 长期记忆\n\n*暂无记忆。与 Agent 交流后会自动提取。*"

    lines = ["## 🧠 长期记忆\n"]
    category_names = {
        "identity": "身份", "preference": "偏好",
        "fact": "事实", "task": "任务",
    }
    for m in memories:
        cat = category_names.get(m["category"], m["category"])
        lines.append(f"- **[{cat}]** {m['content']}  \n  <sub>ID: {m['id']} | 使用 {m['use_count']} 次</sub>")
    return "\n".join(lines)


def on_clear_memories():
    """清空所有长期记忆。"""
    clear_memories()
    return load_memory_list()


# ============================================================
# 界面构建
# ============================================================
def create_demo() -> gr.Blocks:
    """构建多会话 Gradio 界面。"""

    # 初始化：如果没有任何会话，创建一个
    existing = list_sessions()
    if not existing:
        initial_session_id = create_session("新对话")
        existing = list_sessions()
    else:
        initial_session_id = existing[0]["id"]

    initial_choices = format_session_list(existing)
    initial_history = format_history_for_chatbot(
        get_messages(initial_session_id)
    )

    with gr.Blocks(title="AutoPercept - 多模态智能分析助手") as demo:
        # --- 全局状态 ---
        current_session_id = gr.State(value=initial_session_id)

        gr.Markdown("# 🔍 AutoPercept\n上传**语音 / 图片 / 文档**，Agent 会规划任务、联网检索并生成回答。")

        with gr.Row():
            # ============================================================
            # 左侧栏：会话列表 + 记忆管理
            # ============================================================
            with gr.Column(scale=1, min_width=240):
                new_session_btn = gr.Button("➕ 新建会话", variant="primary")

                session_list = gr.Radio(
                    choices=initial_choices,
                    value=initial_session_id,
                    label="会话列表",
                    interactive=True,
                )

                delete_session_btn = gr.Button("🗑️ 删除当前会话", variant="stop", size="sm")

                gr.Markdown("---")

                memory_display = gr.Markdown(value=load_memory_list())
                refresh_memory_btn = gr.Button("🔄 刷新记忆", size="sm")
                clear_memory_btn = gr.Button("⚠️ 清空所有记忆", variant="stop", size="sm")

            # ============================================================
            # 右侧：对话区
            # ============================================================
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(
                    value=initial_history,
                    elem_id="chatbot",
                    height=520,
                )

                chat_input = gr.MultimodalTextbox(
                    interactive=True,
                    file_count="multiple",
                    placeholder="输入问题，或上传语音/图片/PDF...",
                    show_label=False,
                    sources=["microphone", "upload"],
                    file_types=["audio", "image", ".pdf", ".docx", ".txt"],
                )

        # ============================================================
        # 事件绑定
        # ============================================================

        # 提交消息
        chat_input.submit(
            handle_user_input,
            inputs=[chatbot, chat_input, current_session_id],
            outputs=[chatbot, chat_input, current_session_id],
        ).then(
            # 提交完成后自动刷新会话列表（更新时间和消息数）
            lambda: gr.update(choices=format_session_list(list_sessions())),
            outputs=[session_list],
        )

        # 新建会话
        new_session_btn.click(
            on_new_session,
            inputs=[current_session_id],
            outputs=[current_session_id, session_list, chatbot],
        )

        # 切换会话
        session_list.change(
            on_switch_session,
            inputs=[session_list, current_session_id],
            outputs=[current_session_id, chatbot],
        )

        # 删除会话
        delete_session_btn.click(
            on_delete_session,
            inputs=[session_list, current_session_id],
            outputs=[current_session_id, session_list, chatbot],
        )

        # 记忆管理
        refresh_memory_btn.click(load_memory_list, outputs=[memory_display])
        clear_memory_btn.click(on_clear_memories, outputs=[memory_display])

    return demo


if __name__ == "__main__":
    from storage.db import init_schema
    init_schema()                        # 初始化数据库

    demo = create_demo()
    # share=False 仅本地访问；面试演示时可设为 True 生成临时公网链接
    demo.launch(server_name="127.0.0.1", server_port=7860, share=False)