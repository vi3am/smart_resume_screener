from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator


OrganizationRole = Literal["owner", "admin", "recruiter", "viewer"]
InviteRole = Literal["admin", "recruiter", "viewer"]


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name must not be blank")
        return value


class OrganizationOut(BaseModel):
    id: int
    name: str
    role: OrganizationRole
    created_at: datetime


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    email: EmailStr
    full_name: str | None
    role: OrganizationRole
    is_self: bool
    created_at: datetime


class InviteCreate(BaseModel):
    email: EmailStr
    role: InviteRole


class InviteAccept(BaseModel):
    token: str = Field(min_length=32, max_length=128)


class InviteOut(BaseModel):
    id: str
    email: EmailStr
    role: InviteRole
    token: str
    expires_at: datetime


class PendingInviteOut(BaseModel):
    id: str
    email: EmailStr
    role: InviteRole
    created_at: datetime
    expires_at: datetime
