"""Shared state schema for the GeoTrip supervisor and specialist subgraphs."""
from __future__ import annotations

from typing import Any, TypedDict


class GeoTripState(TypedDict, total=False):
    thread_id: str
    user_id: str
    request_id: str

    original_request: str
    destination: str
    travel_days: int
    budget: float
    travelers: int
    travel_preferences: list[str]
    constraints: dict[str, Any]
    start_date: str
    origin: str
    budget_scope: str
    transport_mode: str
    accommodation_level: str
    rooms: int
    nights: int
    online_research: bool
    cost_assumptions: dict[str, Any]
    ai_model: str
    ai_provider: str
    missing_requirements: list[str]

    user_preferences: dict[str, Any]
    retrieved_documents: list[dict[str, Any]]
    external_data: dict[str, Any]
    research_summary: dict[str, Any]

    itinerary_draft: dict[str, Any]
    validation_result: dict[str, Any]
    revision_count: int
    max_revisions: int

    approval_status: str
    user_feedback: str
    final_itinerary: dict[str, Any]
    saved_itinerary_id: int

    current_stage: str
    errors: list[dict[str, Any]]
    final_response: dict[str, Any]

