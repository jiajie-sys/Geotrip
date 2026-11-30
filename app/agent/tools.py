"""Validated travel tools shared by LangGraph nodes and future agents."""
from __future__ import annotations

from datetime import date
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.agent import repository
from app.rag.faiss_store import retrieve_travel_documents
from app.schemas import AgentItinerary
from app.tools.places import load_places, search_places
from app.tools.weather import get_city_weather, should_use_weather_tool
from app.schemas import CostAssumptions
from app.services.travel_evidence import calculate_budget, research_destination, research_weather


class DestinationInput(BaseModel):
    destination: str = Field(min_length=1, max_length=120)


class AttractionInput(DestinationInput):
    keyword: str = Field(default="", max_length=120)


class KnowledgeInput(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    destination: str = Field(default="", max_length=120)
    theme: str = Field(default="", max_length=120)
    top_k: int = Field(default=4, ge=1, le=10)


class PreferenceInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=120)


class BudgetInput(BaseModel):
    total_budget: float = Field(gt=0)
    travel_days: int = Field(ge=1, le=30)
    travelers: int = Field(default=1, ge=1, le=20)
    budget_scope: str | None = None
    rooms: int | None = Field(default=None, ge=1, le=20)
    nights: int | None = Field(default=None, ge=0, le=30)
    cost_assumptions: CostAssumptions = Field(default_factory=CostAssumptions)


class OnlineDestinationInput(DestinationInput):
    enabled: bool = True


class TripWeatherInput(DestinationInput):
    start_date: str | None = None
    travel_days: int = Field(ge=1, le=30)
    enabled: bool = True


class ValidationInput(BaseModel):
    itinerary: dict[str, Any]
    travel_days: int = Field(ge=1, le=30)
    budget: float = Field(gt=0)
    preferences: list[str] = Field(default_factory=list)


class TripDetailInput(BaseModel):
    thread_id: str
    user_id: str


class SaveTripInput(TripDetailInput):
    itinerary: dict[str, Any]
    validation: dict[str, Any] | None = None


class WeatherInput(BaseModel):
    city: str
    target_date: date


def search_destination(destination: str) -> dict[str, Any]:
    countries = sorted({str(item.get("country", "")) for item in load_places() if item.get("country")})
    matches = [country for country in countries if destination.casefold() in country.casefold()]
    return {
        "query": destination,
        "known_destinations": matches,
        "available": bool(matches),
        "data_scope": "GeoTrip 本地结构化景点数据",
    }


def search_attractions(destination: str, keyword: str = "") -> dict[str, Any]:
    places = search_places(country=destination, keyword=keyword)
    return {
        "destination": destination,
        "keyword": keyword,
        "items": places,
        "count": len(places),
        "source": "data/places/attractions.json",
    }


def retrieve_travel_knowledge(
    query: str,
    destination: str = "",
    theme: str = "",
    top_k: int = 4,
) -> dict[str, Any]:
    expanded_query = " ".join(part for part in (destination, theme, query) if part)
    results = retrieve_travel_documents(expanded_query, top_k=top_k)
    # A Beijing request must not cite unrelated Iceland/Japan articles as
    # evidence. Universal advice is explicitly allowed as static background.
    results = [r for r in results if not destination or
               str(r.get("metadata", {}).get("destination", "")).casefold()
               in {destination.casefold(), "universal"}]
    for result in results:
        meta = result.get("metadata", {}).copy()
        meta["file_modified_at"] = meta.get("file_modified_at") or meta.pop("updated_at", None)
        meta["content_updated_at"] = None
        meta["freshness"] = "unverified_static"
        result["metadata"] = meta
    return {
        "query": expanded_query,
        "documents": results,
        "count": len(results),
        "realtime": False,
    }


def get_user_preferences(user_id: str) -> dict[str, Any]:
    return repository.get_user_preferences(user_id)


def calculate_trip_budget(
    total_budget: float,
    travel_days: int,
    travelers: int = 1,
    budget_scope: str | None = None,
    rooms: int | None = None,
    nights: int | None = None,
    cost_assumptions: dict | CostAssumptions | None = None,
) -> dict[str, Any]:
    assumptions = cost_assumptions.model_dump() if isinstance(cost_assumptions, CostAssumptions) else cost_assumptions
    return calculate_budget(total_budget, travel_days, travelers, budget_scope, rooms, nights, assumptions)


def research_destination_online(destination: str, enabled: bool = True) -> dict:
    return research_destination(destination, enabled)


def get_trip_weather(destination: str, travel_days: int, start_date: str | None = None,
                     enabled: bool = True) -> dict:
    return research_weather(destination, start_date, travel_days, enabled)


def validate_itinerary(
    itinerary: dict[str, Any],
    travel_days: int,
    budget: float,
    preferences: list[str] | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    suggestions: list[str] = []
    score = 100
    try:
        parsed = AgentItinerary.model_validate(itinerary)
    except Exception as error:
        return {
            "passed": False,
            "score": 0,
            "issues": [f"行程结构校验失败：{error}"],
            "suggestions": ["重新生成符合 AgentItinerary Schema 的结构化行程。"],
        }

    if len(parsed.days) != travel_days:
        issues.append(f"要求 {travel_days} 天，草稿实际包含 {len(parsed.days)} 天。")
        score -= 35
    actual_days = [day.day for day in parsed.days]
    expected_days = list(range(1, len(parsed.days) + 1))
    if actual_days != expected_days:
        issues.append("每日编号不连续或重复。")
        score -= 20
    for day in parsed.days:
        duration = sum(activity.duration_hours for activity in day.activities)
        if duration > 12:
            issues.append(f"第 {day.day} 天活动时长 {duration:.1f} 小时，安排过满。")
            score -= 12
        if len(day.activities) > 5:
            suggestions.append(f"第 {day.day} 天景点较多，建议降低节奏。")
            score -= 5
    if parsed.budget.estimated_total is not None and parsed.budget.estimated_total > budget:
        issues.append(
            f"估算总额 {parsed.budget.estimated_total:.0f} 元超过预算 {budget:.0f} 元。"
        )
        score -= 30
    day_cost = sum(day.daily_cost or 0 for day in parsed.days)
    if day_cost and parsed.budget.estimated_total is not None and abs(day_cost - parsed.budget.estimated_total) > max(100, budget * 0.15):
        suggestions.append("每日费用合计与预算摘要差异较大，请统一口径。")
        score -= 8
    if parsed.budget.estimated_total is None:
        suggestions.append("费用信息不完整，不能判断整个行程是否在预算内；待查询不等于0元。")
    if parsed.budget.entered_subtotal > budget:
        issues.append("已填写参考金额的小计已超过预算。")
        score -= 30
    searchable = str(parsed.model_dump()).casefold()
    missing_preferences = [p for p in preferences or [] if p.casefold() not in searchable]
    if missing_preferences:
        suggestions.append("偏好体现不足：" + "、".join(missing_preferences))
        score -= min(15, len(missing_preferences) * 5)
    score = max(0, score)
    return {
        "passed": not issues and score >= 70,
        "score": score,
        "issues": issues,
        "suggestions": suggestions,
        "assessment": "rules_only",
        "price_complete": parsed.budget.estimated_total is not None,
        "fact_verification": "未进行官方地点、营业状态与实时报价核验",
    }


def get_trip_detail(thread_id: str, user_id: str) -> dict[str, Any]:
    result = repository.get_itinerary(thread_id, user_id)
    return result or {"error": "未找到已保存的 Agent 行程"}


def save_trip(
    thread_id: str,
    user_id: str,
    itinerary: dict[str, Any],
    validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    itinerary_id = repository.save_itinerary_idempotent(
        thread_id, user_id, itinerary, validation
    )
    return {"itinerary_id": itinerary_id, "saved": True, "idempotent_key": thread_id}


def get_weather(city: str, target_date: date) -> dict[str, Any]:
    if not should_use_weather_tool(target_date):
        return {
            "available": False,
            "reason": "目标日期不在 Open-Meteo 当前 16 天预报范围内。",
            "realtime": False,
        }
    result = get_city_weather(city, target_date)
    return {"available": True, "realtime": True, "source": "Open-Meteo", **result}


def build_tool_registry() -> dict[str, StructuredTool]:
    definitions = [
        (search_destination, DestinationInput, "查询本地数据是否包含目的地。"),
        (search_attractions, AttractionInput, "查询本地结构化景点数据。"),
        (retrieve_travel_knowledge, KnowledgeInput, "从 GeoTrip FAISS 知识库检索旅行资料。"),
        (get_user_preferences, PreferenceInput, "读取用户长期旅行偏好。"),
        (calculate_trip_budget, BudgetInput, "生成非实时报价的旅行预算分配。"),
        (research_destination_online, OnlineDestinationInput, "在线获取带来源和时间的酒店、景点地图候选；不提供实时报价。"),
        (get_trip_weather, TripWeatherInput, "查询覆盖旅行日期的天气预报，明确未覆盖日期。"),
        (validate_itinerary, ValidationInput, "确定性校验结构化行程。"),
        (get_trip_detail, TripDetailInput, "读取当前用户已保存的 Agent 行程。"),
        (save_trip, SaveTripInput, "使用 thread_id 幂等保存已确认行程。"),
        (get_weather, WeatherInput, "查询 Open-Meteo 可用范围内的真实天气预报。"),
    ]
    return {
        function.__name__: StructuredTool.from_function(
            func=function,
            name=function.__name__,
            description=description,
            args_schema=args_schema,
        )
        for function, args_schema, description in definitions
    }


TOOL_REGISTRY = build_tool_registry()

