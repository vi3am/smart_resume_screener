from datetime import datetime
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

WEIGHT_KEYS = ("skills", "experience", "education", "semantic")


class ScoringRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weights: dict[str, float] | None = None

    @field_validator("weights")
    @classmethod
    def validate_weights(cls, value: dict[str, float] | None) -> dict[str, float] | None:
        if value is None:
            return None
        if set(value) != set(WEIGHT_KEYS):
            raise ValueError(f"weights must have exactly these keys: {sorted(WEIGHT_KEYS)}")
        cleaned: dict[str, float] = {}
        for k in WEIGHT_KEYS:
            v = float(value[k])
            if not math.isfinite(v) or v < 0:
                raise ValueError("weights must be finite and non-negative")
            cleaned[k] = v
        total = sum(cleaned.values())
        if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-4):
            raise ValueError("weights must sum to 1.0 (100%)")
        return {k: cleaned[k] / total for k in WEIGHT_KEYS}


class ScoredResumeOut(BaseModel):
    rank: int
    resume_id: int
    filename: str
    candidate_name: str | None
    overall_score: float
    skills_score: float
    experience_score: float
    education_score: float
    semantic_score: float
    matched_skills: list[str]
    missing_skills: list[str]
    experience_years: float | None
    total_experience_years: float | None = None
    required_experience_years: int
    education_level: str | None
    education_in_progress: str | None
    required_education_level: str
    parse_warnings: list[str] = Field(default_factory=list)


class ScoringRunOut(BaseModel):
    id: int
    job_id: int
    method: str
    weights: dict[str, float]
    created_at: datetime
    is_stale: bool = False
    stale_reason: str | None = None
    results: list[ScoredResumeOut]


class ScoringRunSummaryOut(BaseModel):
    id: int
    job_id: int
    method: str
    weights: dict[str, float]
    resume_count: int
    created_at: datetime
    is_stale: bool = False
    stale_reason: str | None = None


class ScoringTaskStatusOut(BaseModel):
    task_id: str
    job_id: int
    status: Literal["queued", "processing", "done", "failed"]
    detail: str | None = None
    run: ScoringRunOut | None = None
