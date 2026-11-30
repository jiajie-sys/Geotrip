import time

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
        if run["status"] == expected:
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

