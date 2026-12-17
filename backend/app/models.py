from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class IncidentInput(StrictModel):
    title: str = Field(min_length=5, max_length=160)
    service: str = Field(min_length=2, max_length=80)
    severity: Literal["critical", "high", "medium", "low"] = "high"
    environment: Literal["production", "staging", "development"] = "production"
    description: str = Field(min_length=10, max_length=8000)
    logs: str = Field(default="", max_length=20000)


class FeedbackInput(StrictModel):
    outcome: Literal["resolved", "failed"]
    root_cause: str = Field(min_length=5, max_length=2000)
    resolution: str = Field(min_length=5, max_length=4000)
    failed_attempts: str = Field(default="", max_length=4000)
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=100000)
    version: int = Field(ge=1)


class CompareInput(StrictModel):
    incident_id: str = Field(min_length=1, max_length=80)


class Plan(StrictModel):
    summary: str = Field(min_length=5, max_length=3000)
    hypothesis: str = Field(min_length=5, max_length=3000)
    steps: list[str] = Field(min_length=1, max_length=8)
    cautions: list[str] = Field(default_factory=list, max_length=8)

    evidence_refs: list[str] = Field(default_factory=list, max_length=20)
    alternative_hypotheses: list[str] = Field(default_factory=list, max_length=2)

    @field_validator("steps", "cautions", "alternative_hypotheses", "evidence_refs")
    @classmethod
    def bounded_items(cls, values):
        if any(not v.strip() or len(v) > 2000 for v in values):
            raise ValueError("Plan items must be 1 to 2000 characters")
        return values
