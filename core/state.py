"""
Agent 状态定义。

AgentState 是 LangGraph 图的核心数据结构，
所有节点读取和写入这个状态，图框架负责在节点间传递和合并。

设计决策：
使用 TypedDict 而非 Pydantic BaseModel，因为 LangGraph 原生支持
TypedDict 的 Annotated 字段作为状态通道，能自动处理消息列表的追加逻辑。
"""

from typing import TypedDict, Annotated, Literal, Optional
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """
    Agent 全局状态。

    每个字段代表一类信息，节点按需读写。
    Annotated[list, add_messages] 表示该字段使用"追加"合并策略，
    而非默认的"覆盖"策略。
    """

    # --- 对话历史 ---
    # add_messages reducer 确保新消息追加到列表末尾，而非覆盖
    messages: Annotated[list, add_messages]

    # --- 用户输入 ---
    # 输入类型：text（纯文本）/ audio（语音）/ image（图片）/ document（文档）/ mixed（混合）
    user_input_type: Literal["text", "audio", "image", "document", "mixed"]

    # 用户原始问题文本
    current_question: str

    # 用户上传的文件本地路径列表
    raw_files: list[str]

    # --- 多模态解析结果 ---
    # 结构：{"text_summary": str, "entities": list, "audio_transcript": str, ...}
    parsed_content: dict

    # --- 规划与执行 ---
    # 当前计划：待执行步骤列表
    plan: list[str]

    # 已完成步骤列表
    completed_steps: list[str]

    # --- 工具执行结果 ---
    # 搜索结果：[{"title": str, "url": str, "content": str}, ...]
    search_results: list[dict]

    # 浏览器操作记录：[{"action": str, "url": str, "result": str}, ...]
    browser_actions: list[dict]

    # 文档 RAG 检索结果：[{"chunk": str, "source": str, "score": float}, ...]
    rag_results: list[dict]

    # --- 最终输出 ---
    final_answer: Optional[str]

    # 引用来源 URL 列表
    sources: list[str]

    # 下一步路由指令（由 planner 节点写入，条件边读取）
    # 可选值："multimodal_parser" / "search" / "browser" / "document" / "synthesize" / "end"
    next_action: str

    # 会话 ID，用于浏览器上下文隔离
    session_id: str

    # 浏览器是否处于持久模式（窗口保持打开）
    browser_persistent: bool

    # 浏览器最后停留的页面 URL
    browser_page_url: str