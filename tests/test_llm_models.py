from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from app import database
from app.schemas import TripPlan, TripRequest
from app.services import llm


def test_selected_model_and_request_has_no_thinking_limits():
    fake_response = MagicMock()
    with patch.object(llm.client.chat.completions, "create", return_value=fake_response) as create:
        result = llm.create_chat_completion(
            [{"role": "user", "content": "hello"}],
            model="phi4-mini:latest",
            temperature=0.5,
        )
    assert result is fake_response
    assert create.call_args.kwargs == {
        "model": "phi4-mini:latest",
        "messages": [{"role": "user", "content": "hello"}],
        "temperature": 0.5,
    }


def test_deepseek_routes_to_original_service():
    fake_client = MagicMock()
    with patch.object(llm, "deepseek_client", fake_client):
        llm.create_chat_completion(
            [{"role": "user", "content": "plan a trip"}],
            provider="deepseek", model="deepseek-chat", temperature=0.7,
        )
    fake_client.chat.completions.create.assert_called_once_with(
        model="deepseek-flash",
        messages=[{"role": "user", "content": "plan a trip"}],
        temperature=0.7,
    )
    assert llm.resolve_model(None, "deepseek-chat") == ("deepseek", "deepseek-flash")
    assert llm.resolve_model("deepseek", "deepseek-v4-pro") == ("deepseek", "deepseek-v4-pro")


def test_trip_request_accepts_any_installed_model_name():
    request = TripRequest(
        destination="Reykjavik",
        days=1,
        budget=1000,
        transport="walking",
        interests=["nature"],
        travel_month=11,
        start_date="2026-11-24",
        ai_model="gemma4:e4b-it-q4_K_M",
    )
    assert request.ai_model == "gemma4:e4b-it-q4_K_M"


def test_json_parser_accepts_common_local_model_wrappers():
    content = '<think>private reasoning</think>```json\n{"destination":"上海","days":[]}\n```'
    assert llm.parse_json_response(content) == {
        "destination": "上海",
        "days": [],
    }


def test_trip_preserves_provider_for_weather_replanning():
    with TemporaryDirectory() as directory:
        with patch.object(database, "DATABASE_PATH", Path(directory) / "trip.db"):
            database.init_database()
            request = TripRequest(
                destination="Reykjavik", days=1, budget=1000,
                transport="walking", interests=["nature"],
                travel_month=11, start_date="2026-11-24",
                ai_provider="deepseek", ai_model="deepseek-chat",
            )
            plan = TripPlan.model_validate({
                "destination": "Reykjavik",
                "days": [{"day": 1, "title": "测试", "activities": ["散步"]}],
            })
            trip_id = database.save_trip(request, plan)
            saved = database.get_trip(trip_id)
            assert saved["ai_provider"] == "deepseek"
            assert saved["ai_model"] == "deepseek-chat"
