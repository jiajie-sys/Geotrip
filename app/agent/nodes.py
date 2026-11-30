"""LangGraph nodes for supervisor, research, planning, review, and approval."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from langgraph.types import interrupt

from app.agent import repository
from app.agent.state import GeoTripState
from app.agent.tools import TOOL_REGISTRY
from app.config import MAX_GRAPH_REVISIONS
from app.services.agent_planner import generate_agent_itinerary
from app.services.travel_evidence import ground_itinerary
from app.schemas import AgentRunCreate


STAGE_LABELS = {
    "parse_request": "正在理解旅行需求",
    "check_requirements": "正在检查必要信息",
    "request_user_input": "等待补充必要信息",
    "load_preferences": "正在读取旅行偏好",
    "retrieve_knowledge": "Research Agent 正在检索目的地资料",
    "gather_external_data": "Research Agent 正在获取可用外部信息",
    "generate_itinerary": "Planner Agent 正在生成行程",
    "validate_itinerary": "Reviewer Agent 正在检查合理性",
    "revise_itinerary": "Planner Agent 正在修正行程",
    "human_approval": "等待用户确认",
    "save_itinerary": "正在保存已确认行程",
    "final_response": "规划完成",
}


def _start(state: GeoTripState, stage: str) -> None:
    thread_id = state["thread_id"]
    repository.update_run(thread_id, status="running", current_stage=stage)
    repository.append_event(
        thread_id,
        "node_started",
        stage,
        {"message": STAGE_LABELS[stage]},
    )


def _complete(state: GeoTripState, stage: str, summary: dict[str, Any] | None = None) -> None:
    repository.append_event(
        state["thread_id"],
        "node_completed",
        stage,
        {"message": STAGE_LABELS[stage], **(summary or {})},
    )


def _invoke_tool(state: GeoTripState, name: str, arguments: dict[str, Any]) -> Any:
    thread_id = state["thread_id"]
    repository.append_event(thread_id, "tool_started", name, {"arguments": arguments})
    try:
        result = TOOL_REGISTRY[name].invoke(arguments)
    except Exception as error:
        repository.append_event(
            thread_id, "tool_failed", name, {"error": str(error)}
        )
        raise
    repository.append_event(
        thread_id,
        "tool_completed",
        name,
        {"result_summary": _summarize_tool_result(result)},
    )
    return result


def _summarize_tool_result(result: Any) -> Any:
    if not isinstance(result, dict):
        return str(result)[:300]
    allowed = {"count", "available", "source", "realtime", "note", "reason", "score", "passed"}
    summary = {key: value for key, value in result.items() if key in allowed}
    return summary or {"keys": sorted(result.keys())}


_CHINESE_NUMBERS = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def _parse_days(text: str) -> int | None:
    match = re.search(r"(\d{1,2})\s*天", text)
    if match:
        return int(match.group(1))
    match = re.search(r"([一二两三四五六七八九十])天", text)
    return _CHINESE_NUMBERS.get(match.group(1)) if match else None


def _parse_destination(text: str) -> str | None:
    day_token = r"(?:\d{1,2}|[一二两三四五六七八九十])"
    patterns = [
        rf"{day_token}\s*天(?:的)?\s*([\u4e00-\u9fffA-Za-z· -]{{2,30}}?)(?:旅行|旅游|行程)",
        r"(?:去|前往|到)\s*([\u4e00-\u9fffA-Za-z· -]{2,30}?)(?:旅行|旅游|玩|，|,|\s)",
        r"(?:trip to|travel to|visit)\s+([A-Za-z .-]{2,40})(?:\s|,|\.)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def parse_request(state: GeoTripState) -> dict:
    stage = "parse_request"
    _start(state, stage)
    text = state.get("original_request", "")
    update: dict[str, Any] = {"current_stage": stage, "revision_count": state.get("revision_count", 0)}
    if not state.get("destination"):
        destination = _parse_destination(text)
        if destination:
            update["destination"] = destination
    if not state.get("origin"):
        match = re.search(r"从\s*([\u4e00-\u9fffA-Za-z· -]{2,30}?)(?:出发|前往|去|到)", text)
        if match:
            update["origin"] = match.group(1).strip()
    if not state.get("travel_days"):
        days = _parse_days(text)
        if days and 1 <= days <= 30:
            update["travel_days"] = days
    if not state.get("budget"):
        match = re.search(r"预算(?:为|是)?\s*([0-9,.]+)", text)
        if match:
            parsed_budget = float(match.group(1).replace(",", ""))
            if parsed_budget > 0:
                update["budget"] = parsed_budget
    if not state.get("travelers"):
        match = re.search(r"(\d{1,2})\s*(?:人|位)", text)
        update["travelers"] = int(match.group(1)) if match else 1
    if not state.get("travel_preferences"):
        keywords = [
            "历史文化", "自然风光", "徒步", "摄影", "美食", "亲子", "博物馆",
            "户外", "休闲", "购物", "architecture", "hiking", "nature", "food",
        ]
        update["travel_preferences"] = [item for item in keywords if item.casefold() in text.casefold()]
    _complete(state, stage, {"parsed_fields": sorted(update.keys())})
    return update


def check_requirements(state: GeoTripState) -> dict:
    stage = "check_requirements"
    _start(state, stage)
    required = {
        "destination": state.get("destination"),
        "travel_days": state.get("travel_days"),
        "budget": state.get("budget"),
        "budget_scope": state.get("budget_scope"),
        "accommodation_level": state.get("accommodation_level"),
    }
    if state.get("budget_scope") == "whole_trip":
        required.update(origin=state.get("origin"), transport_mode=state.get("transport_mode"))
    if state.get("accommodation_level") not in (None, "none"):
        required.update(rooms=state.get("rooms"), nights=state.get("nights"))
    missing = [key for key, value in required.items() if value is None or value == "" or (key != "nights" and value == 0)]
    _complete(state, stage, {"missing": missing})
    return {"missing_requirements": missing, "current_stage": stage}


def route_requirements(state: GeoTripState) -> str:
    return "request_user_input" if state.get("missing_requirements") else "load_preferences"


def request_user_input(state: GeoTripState) -> dict:
    stage = "request_user_input"
    missing = state.get("missing_requirements", [])
    payload = {
        "type": "requirements",
        "message": "继续规划前需要补充必要信息。",
        "missing_fields": missing,
        "accepted_fields": ["destination", "travel_days", "budget", "travelers", "start_date", "travel_preferences", "constraints",
                            "origin", "budget_scope", "transport_mode", "accommodation_level", "rooms", "nights", "cost_assumptions"],
    }
    repository.update_run(
        state["thread_id"], status="waiting_input", current_stage=stage, interrupt=[payload]
    )
    repository.append_event(
        state["thread_id"], "approval_required", stage, payload,
        dedupe_key="requirements:" + ",".join(sorted(missing)),
    )
    response = interrupt(payload)
    updates = response.get("updates", response) if isinstance(response, dict) else {}
    allowed = set(payload["accepted_fields"])
    result = {key: value for key, value in updates.items() if key in allowed}
    validated = AgentRunCreate.model_validate({
        **{key: value for key, value in state.items() if key in AgentRunCreate.model_fields},
        **result,
    }).model_dump(mode="json")
    result = {key: validated[key] for key in result}
    result.update({"current_stage": stage, "missing_requirements": []})
    repository.update_run(state["thread_id"], status="running", current_stage=stage)
    repository.append_event(state["thread_id"], "run_resumed", stage, {"updated_fields": sorted(result)})
    return result


def load_preferences(state: GeoTripState) -> dict:
    stage = "load_preferences"
    _start(state, stage)
    preferences = _invoke_tool(state, "get_user_preferences", {"user_id": state["user_id"]})
    _complete(state, stage, {"has_preferences": bool(preferences)})
    return {"user_preferences": preferences, "current_stage": stage}


def retrieve_knowledge(state: GeoTripState) -> dict:
    stage = "retrieve_knowledge"
    _start(state, stage)
    try:
        result = _invoke_tool(state, "retrieve_travel_knowledge", {
            "query": state["original_request"],
            "destination": state.get("destination", ""),
            "theme": " ".join(state.get("travel_preferences", [])),
            "top_k": 4,
        })
    except Exception:
        result = {"documents": []}
    documents = result.get("documents", [])
    _complete(state, stage, {"document_count": len(documents)})
    return {"retrieved_documents": documents, "current_stage": stage}


def gather_external_data(state: GeoTripState) -> dict:
    stage = "gather_external_data"
    _start(state, stage)
    destination = state["destination"]
    destination_data = _invoke_tool(state, "search_destination", {"destination": destination})
    attractions = _invoke_tool(
        state, "search_attractions", {"destination": destination, "keyword": ""}
    )
    budget = _invoke_tool(
        state,
        "calculate_trip_budget",
        {
            "total_budget": state["budget"],
            "travel_days": state["travel_days"],
            "travelers": state.get("travelers", 1),
            "budget_scope": state.get("budget_scope"),
            "rooms": state.get("rooms"),
            "nights": 0 if state.get("accommodation_level") == "none" else state.get("nights"),
            "cost_assumptions": state.get("cost_assumptions") or {},
        },
    )
    online = _invoke_tool(state, "research_destination_online", {
        "destination": destination, "enabled": state.get("online_research", True),
    })
    weather = _invoke_tool(state, "get_trip_weather", {
        "destination": destination, "start_date": state.get("start_date"),
        "travel_days": state["travel_days"], "enabled": state.get("online_research", True),
    })
    external_data = {
        "destination": destination_data,
        "attractions": attractions,
        "budget": budget,
        "weather": weather,
        "online_places": online,
        "route": {"available": False, "reason": "未配置地图路线 API。"},
        "accommodation": {"available": False, "reason": "未配置住宿实时报价服务。"},
        "transport": {"available": False, "reason": "未配置车次、航班或路线报价服务；请在官方渠道按出发地和日期查询。",
                      "origin": state.get("origin"), "destination": destination,
                      "mode": state.get("transport_mode"), "departure_date": state.get("start_date"),
                      "official_channels": [
                          {"title": "铁路12306（自行输入路线与日期）", "url": "https://www.12306.cn/"},
                          {"title": "中国国航（自行输入路线与日期）", "url": "https://www.airchina.com.cn/"},
                      ]},
    }
    if state.get("online_research", True):
        from app.services import amap
        if amap.get_key():
            try:
                result = amap.research_route(
                    state.get("origin"), destination, state.get("transport_mode"),
                    state.get("start_date"), online.get("location"),
                )
                result["official_channels"] = external_data["transport"]["official_channels"]
                external_data["transport"] = result
            except amap.AmapError as error:
                external_data["transport"]["reason"] = str(error)
    _complete(
        state,
        stage,
        {"weather_available": weather.get("available", False), "attraction_count": attractions.get("count", 0)},
    )
    return {
        "external_data": external_data,
        "research_summary": {
            "documents": len(state.get("retrieved_documents", [])),
            "attractions": attractions.get("count", 0),
            "weather_available": weather.get("available", False),
        },
        "current_stage": stage,
    }


def generate_itinerary(state: GeoTripState) -> dict:
    stage = "generate_itinerary"
    _start(state, stage)
    itinerary = ground_itinerary(generate_agent_itinerary(state), state)
    _complete(state, stage, {"day_count": len(itinerary.get("days", []))})
    return {"itinerary_draft": itinerary, "current_stage": stage}


def validate_itinerary_node(state: GeoTripState) -> dict:
    stage = "validate_itinerary"
    _start(state, stage)
    result = _invoke_tool(
        state,
        "validate_itinerary",
        {
            "itinerary": state["itinerary_draft"],
            "travel_days": state["travel_days"],
            "budget": state["budget"],
            "preferences": state.get("travel_preferences", []),
        },
    )
    _complete(state, stage, {"passed": result["passed"], "score": result["score"]})
    return {"validation_result": result, "current_stage": stage}


def route_validation(state: GeoTripState) -> str:
    validation = state.get("validation_result", {})
    if validation.get("passed") or state.get("revision_count", 0) >= state.get("max_revisions", MAX_GRAPH_REVISIONS):
        return "human_approval"
    return "revise_itinerary"


def revise_itinerary(state: GeoTripState) -> dict:
    stage = "revise_itinerary"
    _start(state, stage)
    validation = state.get("validation_result", {})
    feedback = state.get("user_feedback", "").strip()
    if not feedback:
        feedback = "\n".join(validation.get("issues", []) + validation.get("suggestions", []))
    itinerary = ground_itinerary(generate_agent_itinerary(state, feedback=feedback), state)
    revision_count = state.get("revision_count", 0) + 1
    _complete(state, stage, {"revision_count": revision_count})
    return {
        "itinerary_draft": itinerary,
        "revision_count": revision_count,
        "user_feedback": "",
        "approval_status": "pending",
        "current_stage": stage,
    }


def human_approval(state: GeoTripState) -> dict:
    stage = "human_approval"
    revision = state.get("revision_count", 0)
    payload = {
        "type": "itinerary_approval",
        "message": "请确认行程草稿，或提交修改意见。",
        "itinerary": state.get("itinerary_draft"),
        "validation": state.get("validation_result"),
        "revision_count": revision,
    }
    repository.update_run(
        state["thread_id"], status="waiting_approval", current_stage=stage, interrupt=[payload]
    )
    repository.append_event(
        state["thread_id"],
        "approval_required",
        stage,
        {"message": payload["message"], "validation": payload["validation"]},
        dedupe_key=f"approval:{revision}",
    )
    response = interrupt(payload)
    if not isinstance(response, dict):
        response = {"action": "revise", "feedback": str(response)}
    action = response.get("action", "revise")
    repository.update_run(state["thread_id"], status="running", current_stage=stage)
    repository.append_event(
        state["thread_id"], "run_resumed", stage, {"action": action}
    )
    return {
        "approval_status": "approved" if action == "approve" else "revision_requested",
        "user_feedback": response.get("feedback", ""),
        "current_stage": stage,
    }


def route_approval(state: GeoTripState) -> str:
    return "save_itinerary" if state.get("approval_status") == "approved" else "revise_itinerary"


def save_itinerary(state: GeoTripState) -> dict:
    stage = "save_itinerary"
    _start(state, stage)
    result = _invoke_tool(
        state,
        "save_trip",
        {
            "thread_id": state["thread_id"],
            "user_id": state["user_id"],
            "itinerary": state["itinerary_draft"],
            "validation": state.get("validation_result"),
        },
    )
    _complete(state, stage, {"itinerary_id": result["itinerary_id"]})
    return {
        "saved_itinerary_id": result["itinerary_id"],
        "final_itinerary": state["itinerary_draft"],
        "current_stage": stage,
    }


def final_response(state: GeoTripState) -> dict:
    stage = "final_response"
    _start(state, stage)
    response = {
        "thread_id": state["thread_id"],
        "status": "completed",
        "itinerary_id": state.get("saved_itinerary_id"),
        "itinerary": state.get("final_itinerary"),
        "validation": state.get("validation_result"),
    }
    repository.update_run(state["thread_id"], status="completed", current_stage=stage)
    repository.append_event(
        state["thread_id"], "run_completed", stage,
        {"itinerary_id": state.get("saved_itinerary_id")},
        dedupe_key="run_completed",
    )
    _complete(state, stage)
    return {"final_response": response, "current_stage": stage}

