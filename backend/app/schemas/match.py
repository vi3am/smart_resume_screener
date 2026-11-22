from datetime import datetime
from pydantic import BaseModel, ConfigDict


class MatchScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resume_id: int
    overall_score: float
    skills_score: float | None
    experience_score: float | None
    scored_at: datetime


class RankedCandidate(BaseModel):
    """Resume fields and semantic-only overall score returned by the ranking endpoint."""
    model_config = ConfigDict(from_attributes=True)

    resume_id: int
    filename: str
    candidate_name: str | None
    overall_score: float