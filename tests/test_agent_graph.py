from app.agent.graph import build_geotrip_graph
from app.agent.nodes import _parse_days, _parse_destination


def test_natural_language_helpers_cover_required_scenarios():
    text = "规划五天云南旅行，预算五千元，偏好自然风光和徒步"
    assert _parse_days(text) == 5
    assert _parse_destination(text) == "云南"


def test_supervisor_graph_contains_specialist_subgraphs_and_approval():
    graph = build_geotrip_graph().get_graph()
    assert {"research_agent", "planner_agent", "reviewer_agent", "human_approval"}.issubset(
        graph.nodes
    )

