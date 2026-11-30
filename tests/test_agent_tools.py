from app.agent.tools import calculate_trip_budget, validate_itinerary


def sample_itinerary(days=3, estimated_total=900):
    return {
        "destination": "Beijing",
        "summary": "History trip",
        "days": [
            {
                "day": day,
                "title": f"Day {day}",
                "pace": "balanced",
                "activities": [
                    {
                        "time": "09:00",
                        "title": "历史文化参观",
                        "description": "Museum",
                        "location": "Beijing",
                        "duration_hours": 3,
                        "transport": "需出发前核实",
                        "estimated_cost": 100,
                        "data_status": "estimate",
                    }
                ],
                "daily_cost": estimated_total / days,
                "notes": [],
            }
            for day in range(1, days + 1)
        ],
        "budget": {
            "total_budget": 2000,
            "estimated_total": estimated_total,
            "transport": 180,
            "accommodation": 315,
            "food": 180,
            "activities": 135,
            "contingency": 90,
            "currency": "CNY",
            "note": "estimate",
        },
        "sources": [],
        "data_notes": [],
    }


def test_budget_tool_returns_explicit_estimate():
    result = calculate_trip_budget(5000, 5, 2)
    assert result["estimated_total"] is None
    assert result["entered_subtotal"] == 0
    assert result["pending_count"] == 6
    assert all(row["amount"] is None for row in result["line_items"])
    assert "allocation" not in result


def test_validation_passes_reasonable_plan_and_rejects_budget_overrun():
    valid = validate_itinerary(sample_itinerary(), 3, 2000, ["历史文化"])
    assert valid["passed"] is True
    over_budget = validate_itinerary(sample_itinerary(estimated_total=2500), 3, 2000, [])
    assert over_budget["passed"] is False
    assert any("超过预算" in issue for issue in over_budget["issues"])

