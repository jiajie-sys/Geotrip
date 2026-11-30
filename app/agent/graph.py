"""GeoTrip supervisor graph and specialist subgraphs."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agent.nodes import (
    check_requirements,
    final_response,
    gather_external_data,
    generate_itinerary,
    human_approval,
    load_preferences,
    parse_request,
    request_user_input,
    retrieve_knowledge,
    revise_itinerary,
    route_approval,
    route_requirements,
    route_validation,
    save_itinerary,
    validate_itinerary_node,
)
from app.agent.state import GeoTripState


def build_research_subgraph():
    graph = StateGraph(GeoTripState)
    graph.add_node("retrieve_knowledge", retrieve_knowledge)
    graph.add_node("gather_external_data", gather_external_data)
    graph.add_edge(START, "retrieve_knowledge")
    graph.add_edge("retrieve_knowledge", "gather_external_data")
    graph.add_edge("gather_external_data", END)
    return graph.compile(name="research_agent")


def build_planner_subgraph():
    graph = StateGraph(GeoTripState)
    graph.add_node("generate_itinerary", generate_itinerary)
    graph.add_edge(START, "generate_itinerary")
    graph.add_edge("generate_itinerary", END)
    return graph.compile(name="planner_agent")


def build_reviewer_subgraph():
    graph = StateGraph(GeoTripState)
    graph.add_node("validate_itinerary", validate_itinerary_node)
    graph.add_edge(START, "validate_itinerary")
    graph.add_edge("validate_itinerary", END)
    return graph.compile(name="reviewer_agent")


def build_geotrip_graph(checkpointer=None):
    """Compile the persistent supervisor graph.

    Specialist agents are explicit subgraphs with a shared structured state.
    """
    graph = StateGraph(GeoTripState)
    graph.add_node("parse_request", parse_request)
    graph.add_node("check_requirements", check_requirements)
    graph.add_node("request_user_input", request_user_input)
    graph.add_node("load_preferences", load_preferences)
    graph.add_node("research_agent", build_research_subgraph())
    graph.add_node("planner_agent", build_planner_subgraph())
    graph.add_node("reviewer_agent", build_reviewer_subgraph())
    graph.add_node("revise_itinerary", revise_itinerary)
    graph.add_node("human_approval", human_approval)
    graph.add_node("save_itinerary", save_itinerary)
    graph.add_node("final_response", final_response)

    graph.add_edge(START, "parse_request")
    graph.add_edge("parse_request", "check_requirements")
    graph.add_conditional_edges(
        "check_requirements",
        route_requirements,
        {
            "request_user_input": "request_user_input",
            "load_preferences": "load_preferences",
        },
    )
    graph.add_edge("request_user_input", "check_requirements")
    graph.add_edge("load_preferences", "research_agent")
    graph.add_edge("research_agent", "planner_agent")
    graph.add_edge("planner_agent", "reviewer_agent")
    graph.add_conditional_edges(
        "reviewer_agent",
        route_validation,
        {
            "revise_itinerary": "revise_itinerary",
            "human_approval": "human_approval",
        },
    )
    graph.add_edge("revise_itinerary", "reviewer_agent")
    graph.add_conditional_edges(
        "human_approval",
        route_approval,
        {
            "save_itinerary": "save_itinerary",
            "revise_itinerary": "revise_itinerary",
        },
    )
    graph.add_edge("save_itinerary", "final_response")
    graph.add_edge("final_response", END)
    return graph.compile(checkpointer=checkpointer, name="geotrip_supervisor")

