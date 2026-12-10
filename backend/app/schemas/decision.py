from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CandidateStage = Literal["unreviewed", "shortlisted", "interview", "rejected", "hired"]


class CandidateDecisionUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: CandidateStage
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CandidateDecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    resume_id: int
    stage: CandidateStage
    notes: str | None
    updated_by: int | None
    updated_by_name: str | None = None
    created_at: datetime
    updated_at: datetime
