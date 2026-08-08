from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FlightEvent(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    event_id: str = Field(min_length=3, max_length=100)
    flight_id: str = Field(min_length=2, max_length=20)
    airline: str = Field(min_length=2, max_length=80)
    origin: str = Field(min_length=3, max_length=4)
    destination: str = Field(min_length=3, max_length=4)
    event_type: Literal["scheduled", "departed", "arrived", "delayed", "cancelled"]
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    departure_delay_minutes: int = Field(default=0, ge=0, le=1440)
    weather_severity: float = Field(default=0.0, ge=0.0, le=1.0)
    airport_congestion: float = Field(default=0.0, ge=0.0, le=1.0)
    aircraft_turnaround_minutes: int = Field(default=60, ge=0, le=600)

    @field_validator("origin", "destination")
    @classmethod
    def normalize_airport_code(cls, value: str) -> str:
        return value.upper()

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at must include a timezone")
        return value.astimezone(timezone.utc)


class StoredFlightEvent(FlightEvent):
    stored_at: datetime


class IngestResponse(BaseModel):
    created: bool
    event: StoredFlightEvent


class RiskFactor(BaseModel):
    name: str
    contribution: float
    explanation: str


class DelayRisk(BaseModel):
    flight_id: str
    score: float = Field(ge=0.0, le=1.0)
    level: Literal["low", "medium", "high"]
    factors: list[RiskFactor]
    model_version: str = "baseline-rules-v1"


class OperationsSummary(BaseModel):
    total_events: int
    distinct_flights: int
    delayed_events: int
    cancelled_events: int
    high_risk_flights: int
