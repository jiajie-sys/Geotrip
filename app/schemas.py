from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class CostAssumptions(BaseModel):
    round_trip_per_person: Optional[float] = Field(default=None, ge=0, le=10000000)
    hotel_per_room_night: Optional[float] = Field(default=None, ge=0, le=10000000)
    food_per_person_day: Optional[float] = Field(default=None, ge=0, le=10000000)
    local_transport_per_person_day: Optional[float] = Field(default=None, ge=0, le=10000000)
    activities_per_person_total: Optional[float] = Field(default=None, ge=0, le=10000000)
    contingency_total: Optional[float] = Field(default=None, ge=0, le=10000000)
    basis: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def require_basis(self):
        if any(v is not None for k, v in self.model_dump().items() if k != "basis"):
            if not self.basis.strip():
                raise ValueError("填写参考单价时，请说明价格依据，例如查到的平台、日期或个人预估")
        return self


class AgentRunCreate(BaseModel):
    original_request: str = Field(default="", max_length=4000)
    destination: Optional[str] = Field(default=None, max_length=120)
    travel_days: Optional[int] = Field(default=None, ge=1, le=30)
    budget: Optional[float] = Field(default=None, gt=0)
    travelers: int = Field(default=1, ge=1, le=20)
    travel_preferences: list[str] = Field(default_factory=list, max_length=20)
    constraints: dict[str, Any] = Field(default_factory=dict)
    start_date: Optional[date] = None
    origin: Optional[str] = Field(default=None, max_length=120)
    budget_scope: Optional[Literal["whole_trip", "destination_only"]] = None
    transport_mode: Optional[Literal["train", "flight", "driving", "other"]] = None
    accommodation_level: Optional[Literal["budget", "midrange", "upscale", "none"]] = None
    rooms: Optional[int] = Field(default=None, ge=1, le=20)
    nights: Optional[int] = Field(default=None, ge=0, le=30)
    online_research: bool = True
    cost_assumptions: CostAssumptions = Field(default_factory=CostAssumptions)
    ai_model: Optional[str] = Field(default=None, max_length=120)
    ai_provider: Optional[Literal["ollama", "deepseek"]] = None

    @field_validator("original_request", "destination", "origin")
    @classmethod
    def strip_request_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def normalize_request(self):
        self.destination = self.destination or None
        self.origin = self.origin or None
        if self.accommodation_level == "none":
            self.nights = 0
            self.rooms = None
        if not self.original_request:
            if not any((
                self.destination, self.travel_days, self.budget,
                self.travel_preferences, self.start_date, self.origin,
            )):
                raise ValueError("请填写旅行需求，或至少填写目的地、天数、预算等一项旅行条件")
            # Persist a readable request for history and the Planner even when
            # the user only fills the structured form. Missing fields still
            # go through the Graph's existing follow-up interrupt.
            parts = ["请规划一次旅行"]
            if self.destination:
                parts.append(f"目的地：{self.destination}")
            if self.travel_days:
                parts.append(f"天数：{self.travel_days}天")
            if self.budget:
                parts.append(f"总预算：{self.budget:g}元")
            parts.append(f"人数：{self.travelers}人")
            if self.travel_preferences:
                parts.append("偏好：" + "、".join(self.travel_preferences))
            if self.start_date:
                parts.append(f"出发日期：{self.start_date.isoformat()}")
            self.original_request = "；".join(parts)
        elif len(self.original_request) < 2:
            raise ValueError("旅行需求请至少填写两个字，也可以留空并填写下方旅行条件")
        return self


class AgentResumeRequest(BaseModel):
    action: Literal["approve", "revise", "provide_info"]
    feedback: str = Field(default="", max_length=4000)
    updates: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_payload(self):
        if self.action == "revise" and not self.feedback.strip():
            raise ValueError("修改行程时必须填写反馈")
        if self.action == "provide_info" and not self.updates:
            raise ValueError("补充信息时必须提供 updates")
        return self


class ActivityItem(BaseModel):
    time: str = Field(default="待确认")
    title: str
    description: str = ""
    location: str = ""
    duration_hours: float = Field(default=1.0, gt=0, le=24)
    transport: str = "待确认"
    estimated_cost: Optional[float] = Field(default=None, ge=0)
    source_url: Optional[str] = None
    data_status: Literal["verified", "knowledge_base", "estimate", "unavailable"] = "estimate"


class AgentDayPlan(BaseModel):
    day: int = Field(ge=1)
    title: str
    pace: Literal["relaxed", "balanced", "intensive"] = "balanced"
    activities: list[ActivityItem]
    daily_cost: Optional[float] = Field(default=None, ge=0)
    notes: list[str] = Field(default_factory=list)


class BudgetSummary(BaseModel):
    total_budget: float = Field(ge=0)
    estimated_total: Optional[float] = Field(default=None, ge=0)
    transport: Optional[float] = Field(default=None, ge=0)
    accommodation: Optional[float] = Field(default=None, ge=0)
    food: Optional[float] = Field(default=None, ge=0)
    activities: Optional[float] = Field(default=None, ge=0)
    contingency: Optional[float] = Field(default=None, ge=0)
    entered_subtotal: float = Field(default=0, ge=0)
    pending_count: int = Field(default=0, ge=0)
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    completeness: Literal["incomplete", "user_estimate"] = "incomplete"
    currency: str = "CNY"
    note: str = "缺少价格依据的项目为待查询；用户参考单价不是供应商实时报价。"


class SourceReference(BaseModel):
    title: str
    source: str
    category: str = "travel_knowledge"
    score: Optional[float] = None
    retrieved_at: Optional[str] = None
    content_updated_at: Optional[str] = None
    freshness: str = "unverified"


class AgentItinerary(BaseModel):
    destination: str
    summary: str
    days: list[AgentDayPlan]
    budget: BudgetSummary
    sources: list[SourceReference] = Field(default_factory=list)
    data_notes: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    trip_context: dict[str, Any] = Field(default_factory=dict)


class ItineraryValidation(BaseModel):
    passed: bool
    score: int = Field(ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


# Legacy data models remain importable for reading the old database and running
# migration checks. They are no longer exposed by the HTTP API.

class TripRequest(BaseModel):
    destination: str
    days: int
    budget: float
    transport: str
    interests: list[str]
    travel_month: int = Field(ge=1, le=12)
    start_date: date
    ai_model: Optional[str] = None
    ai_provider: Optional[Literal["ollama", "deepseek"]] = None

class DayPlan(BaseModel):
    day: int
    title: str
    activities: list[str]


class TripPlan(BaseModel):
    destination: str
    days: list[DayPlan]


class BudgetUpdate(BaseModel):
    budget: float = Field(gt=0)

class ReplanRequest(BaseModel):
    precipitation_probability: float = Field(ge=0, le=100)
    wind_speed_max: float = Field(ge=0)
    temperature_min: float
    temperature_max: float
