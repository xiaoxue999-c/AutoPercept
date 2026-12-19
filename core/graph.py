"""
LangGraph Agent 图定义。

图的拓扑结构（supervisor 模式）：

    START
      │
      ▼
   planner ◄─────────────────────────────┐
      │                                   │
      ├── 需要多模态解析 → multimodal_parser ┘
      ├── 需要联网搜索   → search_node ──────┘
      ├── 需要操作网站   → browser_node ─────┘
      ├── 需要文档检索   → document_node ────┘
      └── 信息足够       → synthesizer → END

规划节点作为"主管"，每次决定下一步调用哪个 worker，
worker 执行完回到 planner 判断是否完成。

checkpointer 说明：
- 由 app/server.py 的 lifespan 传入 AsyncSqliteSaver 实例
- 支持 ainvoke/astream 异步调用与状态持久化
- 传 None 时编译无持久化版本（用于测试）
"""

from langgraph.graph import StateGraph, START, END
from core.state import AgentState
from core.nodes.planner import planner_node
from core.nodes.multimodal_parser import multimodal_parser_node
from core.nodes.search_node import search_node
from core.nodes.browser_node import browser_node
from core.nodes.document_node import document_node
from core.nodes.synthesizer import synthesizer_node
from utils.logger import get_logger

logger = get_logger(__name__)


def route_from_planner(state: AgentState) -> str:
    """
    条件边函数：根据 planner 写入的 next_action 决定路由目标。

    Args:
        state: 当前 AgentState

    Returns:
        str: 下一个节点的名称
    """
    next_action = state.get("next_action", "synthesize")

    # 安全检查：防止无效路由导致图执行失败
    valid_routes = {
        "multimodal_parser", "search", "browser",
        "document", "synthesize", "end",
    }
    if next_action not in valid_routes:
        logger.warning(f"无效的路由指令: {next_action}，回退到 synthesize")
        return "synthesize"

    return next_action


def build_graph(checkpointer=None):
    """
    构建并编译 Agent 状态图。

    Args:
        checkpointer: LangGraph checkpointer 实例。
            - AsyncSqliteSaver：支持 ainvoke/astream（生产用）
            - None：无持久化（测试用）

    Returns:
        CompiledGraph: 编译后的可执行图
    """
    workflow = StateGraph(AgentState)

    # --- 注册节点 ---
    workflow.add_node("planner", planner_node)
    workflow.add_node("multimodal_parser", multimodal_parser_node)
    workflow.add_node("search_node", search_node)
    workflow.add_node("browser_node", browser_node)
    workflow.add_node("document_node", document_node)
    workflow.add_node("synthesizer", synthesizer_node)

    # --- 入口 ---
    workflow.add_edge(START, "planner")

    # --- planner 的条件路由 ---
    workflow.add_conditional_edges(
        "planner",
        route_from_planner,
        {
            "multimodal_parser": "multimodal_parser",
            "search": "search_node",
            "browser": "browser_node",
            "document": "document_node",
            "synthesize": "synthesizer",
            "end": END,
        },
    )

    # --- worker 节点回到 planner（supervisor 模式）---
    workflow.add_edge("multimodal_parser", "planner")
    workflow.add_edge("search_node", "planner")
    workflow.add_edge("browser_node", "planner")
    workflow.add_edge("document_node", "planner")

    # --- 综合输出后终止 ---
    workflow.add_edge("synthesizer", END)

    # --- 编译 ---
    compiled = workflow.compile(checkpointer=checkpointer)

    ckp_name = type(checkpointer).__name__ if checkpointer else "None"
    logger.info(f"Agent 图编译完成（checkpointer={ckp_name}）")

    return compiled