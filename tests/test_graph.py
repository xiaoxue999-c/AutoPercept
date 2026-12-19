"""
Agent 图流程测试。

验证图的结构正确性：节点注册、路由逻辑、边界条件。
"""

import pytest
from core.graph import route_from_planner, build_graph


def test_route_valid_actions():
    """测试有效路由指令返回正确的节点名称。"""
    test_cases = [
        ({"next_action": "search"}, "search"),
        ({"next_action": "browser"}, "browser"),
        ({"next_action": "document"}, "document"),
        ({"next_action": "multimodal_parser"}, "multimodal_parser"),
        ({"next_action": "synthesize"}, "synthesize"),
        ({"next_action": "end"}, "end"),
    ]
    for state, expected in test_cases:
        assert route_from_planner(state) == expected


def test_route_invalid_action_falls_back():
    """测试无效路由指令回退到 synthesize。"""
    assert route_from_planner({"next_action": "invalid_tool"}) == "synthesize"
    assert route_from_planner({}) == "synthesize"


def test_graph_builds_successfully():
    """测试图能正常编译。"""
    graph = build_graph()
    assert graph is not None