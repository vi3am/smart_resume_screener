from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


OrganizationRequestStatus = Literal["pending", "approved", "rejected", "cancelled"]


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class OrganizationRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_name: str = Field(min_length=1, max_length=160)
    justification: str | None = Field(default=None, max_length=1000)

    @field_validator("organization_name")
    @classmethod
    def clean_organization_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Organization name must not be blank")
        return stripped

    @field_validator("justification")
    @classmethod
    def clean_justification(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class OrganizationRequestApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_note: str | None = Field(default=None, max_length=500)

    @field_validator("review_note")
    @classmethod
    def clean_review_note(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class OrganizationRequestReject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class OrganizationRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    requested_by: int
    organization_name: str
    justification: str | None = None
    status: OrganizationRequestStatus
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    cancelled_at: datetime | None = None
    organization_id: int | None = None
    created_at: datetime
