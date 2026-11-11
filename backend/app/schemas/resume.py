import json
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.services.skill_dictionary import normalize_skill_list


class ParsedResumeData(BaseModel):
    """Shape of the JSON stored in Resume.parsed_data — matches parse_resume()."""
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    skills: list[str] | None = None
    skills_reviewed: bool = False
    years_experience: float | None = None
    education_level: str | None = None
    education_in_progress: str | None = None


class ResumeSkillsUpdate(BaseModel):
    skills: list[str] = Field(max_length=50)

    @field_validator("skills", mode="before")
    @classmethod
    def clean_skills(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        if len(value) > 50:
            raise ValueError("A maximum of 50 skills can be saved")
        cleaned = []
        for skill in value:
            if not isinstance(skill, str):
                raise ValueError("Each skill must be text")
            skill = skill.strip()
            if not skill:
                raise ValueError("Skills cannot be blank")
            if len(skill) > 80:
                raise ValueError("Each skill must be 80 characters or fewer")
            cleaned.append(skill)
        return normalize_skill_list(cleaned)


class ResumeTextOut(BaseModel):
    resume_id: int
    filename: str
    text: str


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    batch_id: str | None = None
    filename: str
    parsed_data: ParsedResumeData | None = None
    status: str
    failure_reason: str | None = None
    uploaded_at: datetime

    @field_validator("parsed_data", mode="before")
    @classmethod
    def decode_parsed_data(cls, value: object) -> object:
        if value is None or value == "":
            return None
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return None
        return value


class ResumeUploadResponse(BaseModel):
    id: int
    filename: str
    parsed: ParsedResumeData
