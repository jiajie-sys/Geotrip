from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class AgentRunCreate(BaseModel):
    original_request: str = Field(min_length=2, max_length=4000)
    destination: Optional[str] = Field(default=None, max_length=120)
    travel_days: Optional[int] = Field(default=None, ge=1, le=30)
    budget: Optional[float] = Field(default=None, gt=0)
    travelers: int = Field(default=1, ge=1, le=20)
    travel_preferences: list[str] = Field(default_factory=list, max_length=20)
    constraints: dict[str, Any] = Field(default_factory=dict)
    start_date: Optional[date] = None
    ai_model: Optional[str] = Field(default=None, max_length=120)
    ai_provider: Optional[Literal["ollama", "deepseek"]] = None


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
    estimated_cost: float = Field(default=0, ge=0)
    data_status: Literal["verified", "knowledge_base", "estimate", "unavailable"] = "estimate"


class AgentDayPlan(BaseModel):
    day: int = Field(ge=1)
    title: str
    pace: Literal["relaxed", "balanced", "intensive"] = "balanced"
    activities: list[ActivityItem]
    daily_cost: float = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list)


class BudgetSummary(BaseModel):
    total_budget: float = Field(ge=0)
    estimated_total: float = Field(ge=0)
    transport: float = Field(ge=0)
    accommodation: float = Field(ge=0)
    food: float = Field(ge=0)
    activities: float = Field(ge=0)
    contingency: float = Field(ge=0)
    currency: str = "CNY"
    note: str = "所有金额均为规划估算，不是实时报价。"


class SourceReference(BaseModel):
    title: str
    source: str
    category: str = "travel_knowledge"
    score: Optional[float] = None


class AgentItinerary(BaseModel):
    destination: str
    summary: str
    days: list[AgentDayPlan]
    budget: BudgetSummary
    sources: list[SourceReference] = Field(default_factory=list)
    data_notes: list[str] = Field(default_factory=list)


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
