from datetime import datetime

from pydantic import BaseModel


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


class ScoringRunOut(BaseModel):
    id: int
    job_id: int
    method: str
    weights: dict[str, float]
    created_at: datetime
    results: list[ScoredResumeOut]
