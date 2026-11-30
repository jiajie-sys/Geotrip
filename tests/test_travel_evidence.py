from datetime import date, timedelta
from unittest.mock import Mock

import pytest
import requests

from app.schemas import AgentRunCreate, CostAssumptions
from app.services import travel_evidence as evidence
from test_agent_tools import sample_itinerary


@pytest.fixture(autouse=True)
def isolate_optional_amap_configuration(monkeypatch):
    from app.services import amap
    monkeypatch.setattr(amap, "get_key", lambda: "")


def test_room_nights_and_budget_scope_no_unknown_zero():
    assumptions = {"hotel_per_room_night": 450, "food_per_person_day": 100, "basis": "个人预估"}
    budget = evidence.calculate_budget(8000, 5, 2, "whole_trip", 2, 4, assumptions)
    assert budget["accommodation"] == 450 * 2 * 4
    assert budget["food"] == 100 * 2 * 5
    assert budget["estimated_total"] is None
    assert budget["entered_subtotal"] == 4600
    assert budget["transport"] is None
    rows = {r["category"]: r for r in budget["line_items"]}
    assert rows["round_trip"]["amount"] is None
    assert rows["accommodation"]["status"] == "user_estimate"
    excluded = evidence.calculate_budget(8000, 5, 2, "destination_only", 1, 0, {})
    rows = {r["category"]: r for r in excluded["line_items"]}
    assert rows["round_trip"]["status"] == "excluded"
    assert rows["accommodation"]["amount"] == 0
    assert excluded["estimated_total"] is None


def test_complete_user_assumptions_are_not_live_quotes():
    values = CostAssumptions(
        round_trip_per_person=500, hotel_per_room_night=300,
        food_per_person_day=100, local_transport_per_person_day=20,
        activities_per_person_total=100, contingency_total=200, basis="个人预估",
    ).model_dump()
    budget = evidence.calculate_budget(8000, 5, 2, "whole_trip", 1, 4, values)
    assert budget["estimated_total"] == 3800
    assert budget["pending_count"] == 0
    assert budget["completeness"] == "user_estimate"
    assert not any(row["status"] == "verified" for row in budget["line_items"])
    with pytest.raises(ValueError):
        CostAssumptions(hotel_per_room_night=300)
    with pytest.raises(ValueError):
        AgentRunCreate(destination="北京", nights=-1)


def test_model_cannot_forge_prices_addresses_or_sources():
    plan = sample_itinerary()
    plan["days"][0]["activities"][0].update(
        data_status="verified", source_url="https://fake.example/price", location="杜撰地址",
    )
    plan["sources"] = [{"title": "fake", "source": "https://fake.example"}]
    result = evidence.ground_itinerary(plan, {
        "budget": 8000, "travel_days": 3, "travelers": 2,
        "budget_scope": "whole_trip", "origin": "上海",
        "external_data": {"online_places": {"available": False}},
    })
    assert result["budget"]["estimated_total"] is None
    activity = result["days"][0]["activities"][0]
    assert activity["estimated_cost"] is None
    assert activity["data_status"] == "unavailable"
    assert activity["source_url"] is None
    assert activity["location"] == "具体地址待地图核实"
    assert result["sources"] == []
    assert result["days"][0]["daily_cost"] is None


def test_online_records_provenance_cache_and_no_price(monkeypatch):
    evidence._cache.clear()
    monkeypatch.setattr(evidence, "get_coordinates", lambda _: {"name": "北京", "latitude": 39.9, "longitude": 116.4})
    response = Mock()
    response.json.return_value = {
        "osm3s": {"timestamp_osm_base": "2026-11-30T00:00:00Z"},
        "elements": [{"type": "node", "id": 1, "timestamp": "2020-01-01T00:00:00Z",
                      "lat": 39.9, "lon": 116.4, "tags": {"name": "测试酒店", "tourism": "hotel",
                      "website": "javascript:alert(1)", "addr:street": "测试路"}}],
    }
    post = Mock(return_value=response)
    monkeypatch.setattr(evidence.requests, "post", post)
    first = evidence.research_destination("测试城市")
    second = evidence.research_destination("测试城市")
    assert first["hotels"][0]["price"] is None
    assert first["hotels"][0]["website"] is None
    assert first["hotels"][0]["source_url"] == "https://www.openstreetmap.org/node/1"
    assert first["hotels"][0]["content_updated_at"].startswith("2020")
    assert first["retrieved_at"] != first["hotels"][0]["content_updated_at"]
    assert first["realtime"] is False
    assert second["cached"] is True
    assert post.call_count == 1
    evidence._cache.clear()
    monkeypatch.setattr(evidence.requests, "post", Mock(side_effect=requests.Timeout()))
    assert evidence.research_destination("故障测试")["available"] is False


def test_weather_reports_whole_trip_and_uncovered_days(monkeypatch):
    today = date.today()
    monkeypatch.setattr(evidence, "get_coordinates", lambda _: {"latitude": 39.9, "longitude": 116.4})
    monkeypatch.setattr(evidence, "get_weather", lambda *_: {"daily": {
        "time": [(today + timedelta(days=i)).isoformat() for i in range(16)],
        "temperature_2m_max": [20] * 16,
        "temperature_2m_min": [10] * 16,
        "precipitation_probability_max": [20] * 16,
        "wind_speed_10m_max": [10] * 16,
    }})
    full = evidence.research_weather("北京", today.isoformat(), 7)
    assert len(full["days"]) == 7
    assert full["coverage"] == "full"
    partial = evidence.research_weather("北京", (today + timedelta(days=14)).isoformat(), 5)
    assert len(partial["days"]) == 2
    assert len(partial["missing_dates"]) == 3
    assert partial["coverage"] == "partial"
    assert evidence.research_weather("北京", (today + timedelta(days=16)).isoformat(), 3)["available"] is False
    assert evidence.research_weather("北京", None, 3)["available"] is False
