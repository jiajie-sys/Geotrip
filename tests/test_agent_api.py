import time

import pytest
from fastapi.testclient import TestClient

import app.agent.nodes as nodes
import app.agent.repository as repository
import app.agent.tools as tools
import app.agent_api as agent_api


def wait_for_status(client, thread_id, expected, user_id="test-user"):
    for _ in range(100):
        response = client.get(
            f"/api/v1/agent/runs/{thread_id}", headers={"X-User-ID": user_id}
        )
        assert response.status_code == 200
        run = response.json()
        # Nodes publish the waiting status before AgentService flushes the
        # graph state. Wait for that snapshot before asserting its fields.
        if run["status"] == expected and run.get("state") is not None:
            return run
        if run["status"] == "failed":
            raise AssertionError(run.get("error"))
        time.sleep(0.05)
    raise AssertionError(f"run did not reach {expected}")


def fake_itinerary(state, feedback=""):
    budget = float(state["budget"])
    return {
        "destination": state["destination"],
        "summary": "test itinerary",
        "days": [
            {
                "day": day,
                "title": f"Day {day}",
                "pace": "balanced",
                "activities": [
                    {
                        "time": "09:00",
                        "title": "Nature walk",
                        "description": "Test activity",
                        "location": state["destination"],
                        "duration_hours": 2,
                        "transport": "verify before departure",
                        "estimated_cost": 100,
                        "data_status": "estimate",
                    }
                ],
                "daily_cost": 100,
                "notes": [],
            }
            for day in range(1, int(state["travel_days"]) + 1)
        ],
        "budget": {
            "total_budget": budget,
            "estimated_total": min(budget, state["travel_days"] * 100),
            "transport": 60,
            "accommodation": 105,
            "food": 60,
            "activities": 45,
            "contingency": 30,
            "currency": "CNY",
            "note": "estimate",
        },
        "sources": [],
        "data_notes": ["test"],
    }


def fake_tool(state, name, arguments):
    if name == "get_user_preferences":
        return {}
    if name == "retrieve_travel_knowledge":
        return {"documents": [], "count": 0, "realtime": False}
    if name == "search_destination":
        return {"available": True}
    if name == "search_attractions":
        return {"items": [], "count": 0, "source": "test"}
    if name == "calculate_trip_budget":
        return tools.calculate_trip_budget(**arguments)
    if name == "get_weather":
        return {"available": False, "reason": "test", "realtime": False}
    if name == "validate_itinerary":
        return tools.validate_itinerary(**arguments)
    if name == "save_trip":
        return tools.save_trip(**arguments)
    raise AssertionError(name)


def test_api_interrupt_ownership_resume_and_idempotent_save(tmp_path, monkeypatch):
    monkeypatch.setattr(repository, "BUSINESS_DATABASE_PATH", tmp_path / "business.db")
    monkeypatch.setattr(agent_api, "CHECKPOINT_DATABASE_PATH", tmp_path / "checkpoints.db")
    monkeypatch.setattr(nodes, "generate_agent_itinerary", fake_itinerary)
    monkeypatch.setattr(nodes, "_invoke_tool", fake_tool)

    with TestClient(agent_api.app) as client:
        incomplete = client.post(
            "/api/v1/agent/runs",
            headers={"X-User-ID": "test-user"},
            json={"original_request": "help me plan a trip"},
        )
        assert incomplete.status_code == 202
        incomplete_run = wait_for_status(
            client, incomplete.json()["thread_id"], "waiting_input"
        )
        assert set(incomplete_run["interrupt"][0]["missing_fields"]) == {
            "destination",
            "travel_days",
            "budget",
        }

        created = client.post(
            "/api/v1/agent/runs",
            headers={"X-User-ID": "test-user"},
            json={
                "original_request": "3 days in Iceland",
                "destination": "Iceland",
                "travel_days": 3,
                "budget": 2000,
            },
        )
        thread_id = created.json()["thread_id"]
        waiting = wait_for_status(client, thread_id, "waiting_approval")
        assert waiting["state"]["validation_result"]["passed"] is True
        assert client.get(
            f"/api/v1/agent/runs/{thread_id}", headers={"X-User-ID": "other-user"}
        ).status_code == 404

        resumed = client.post(
            f"/api/v1/agent/runs/{thread_id}/resume",
            headers={"X-User-ID": "test-user"},
            json={"action": "approve", "feedback": "", "updates": {}},
        )
        assert resumed.status_code == 202
        completed = wait_for_status(client, thread_id, "completed")
        assert completed["itinerary"]["itinerary"]["destination"] == "Iceland"
        saved_id = completed["itinerary"]["id"]

        # The repository upsert proves checkpoint replay cannot duplicate a trip.
        tools.save_trip(
            thread_id,
            "test-user",
            completed["itinerary"]["itinerary"],
            completed["itinerary"]["validation"],
        )
        assert repository.get_itinerary(thread_id, "test-user")["id"] == saved_id


@pytest.fixture
def agent_client(tmp_path, monkeypatch):
    monkeypatch.setattr(repository, "BUSINESS_DATABASE_PATH", tmp_path / "business.db")
    monkeypatch.setattr(agent_api, "CHECKPOINT_DATABASE_PATH", tmp_path / "checkpoints.db")
    monkeypatch.setattr(nodes, "generate_agent_itinerary", fake_itinerary)
    monkeypatch.setattr(nodes, "_invoke_tool", fake_tool)
    with TestClient(agent_api.app) as client:
        yield client


@pytest.mark.parametrize("request_text", [None, "", " \n\t "])
def test_structured_only_request_reaches_approval(agent_client, request_text):
    # Reproduce the user's seven-day Beijing form, including their model choice.
    payload = {
        "destination": "北京", "travel_days": 7, "budget": 10000,
        "travelers": 2, "travel_preferences": ["历史文化", "摄影", "博物馆"],
        "constraints": {"pace": "balanced"}, "start_date": None,
        "ai_provider": "ollama", "ai_model": "gemma4:e4b-it-q4_K_M",
    }
    if request_text is not None:
        payload["original_request"] = request_text
    response = agent_client.post(
        "/api/v1/agent/runs", headers={"X-User-ID": "test-user"}, json=payload
    )
    assert response.status_code == 202, response.text
    run = wait_for_status(agent_client, response.json()["thread_id"], "waiting_approval")
    state = run["state"]
    assert "北京" in state["original_request"]
    assert "7天" in state["original_request"]
    assert "10000元" in state["original_request"]
    assert "2人" in state["original_request"]
    for field, value in payload.items():
        if field != "original_request":
            assert state[field] == value
    assert len(state["itinerary_draft"]["days"]) == 7
    # Creating a task must still not bypass the user's approval.
    assert run["itinerary"] is None


def test_partial_structured_request_asks_for_missing_fields(agent_client):
    response = agent_client.post(
        "/api/v1/agent/runs",
        headers={"X-User-ID": "test-user"},
        json={"destination": " 北京 ", "start_date": "2027-01-02"},
    )
    assert response.status_code == 202
    run = wait_for_status(agent_client, response.json()["thread_id"], "waiting_input")
    assert set(run["interrupt"][0]["missing_fields"]) == {"travel_days", "budget"}
    assert run["state"]["start_date"] == "2027-01-02"
    assert run["state"]["destination"] == "北京"


@pytest.mark.parametrize("payload", [
    {},
    {"original_request": " \t ", "destination": " ", "constraints": {"pace": "balanced"}},
    {"original_request": "旅行", "travel_days": 31},
    {"destination": "北京", "budget": -1},
    {"destination": "北京", "original_request": "旅" * 4001},
])
def test_invalid_request_does_not_create_a_task(agent_client, payload):
    response = agent_client.post(
        "/api/v1/agent/runs", headers={"X-User-ID": "test-user"}, json=payload
    )
    assert response.status_code == 422
    assert agent_client.get(
        "/api/v1/agent/runs", headers={"X-User-ID": "test-user"}
    ).json()["runs"] == []

