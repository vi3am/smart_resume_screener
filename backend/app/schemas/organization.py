from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator

from app.core.security import normalize_email


OrganizationRole = Literal["owner", "admin", "recruiter", "viewer"]
InviteRole = Literal["admin", "recruiter", "viewer"]
OrganizationStatus = Literal["active", "suspended"]


class OrganizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    owner_email: EmailStr | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name must not be blank")
        return value

    @field_validator("owner_email", mode="before")
    @classmethod
    def strip_owner_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("owner_email", mode="after")
    @classmethod
    def normalize_owner_email(cls, value: EmailStr | None) -> str | None:
        return normalize_email(str(value)) if value is not None else None


class OrganizationOut(BaseModel):
    id: int
    name: str
    role: OrganizationRole
    status: OrganizationStatus = "active"
    created_at: datetime


class OrganizationQuotaOut(BaseModel):
    owned_count: int
    max_owned: int
    remaining: int | None = None
    is_exempt: bool = False
    can_create: bool


class OrganizationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name must not be blank")
        return value


class OrganizationDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_name: str = Field(min_length=1, max_length=160)

    @field_validator("confirm_name")
    @classmethod
    def clean_confirm_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Confirmation name must not be blank")
        return value


class OrganizationDeleteOut(BaseModel):
    id: int
    name: str
    deleted: bool = True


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
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: InviteRole


class InviteAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=128)


class InvitePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=128)


class InvitePreviewOut(BaseModel):
    organization_name: str
    organization_status: OrganizationStatus
    email: EmailStr
    role: InviteRole
    expires_at: datetime
    valid: bool = True


class InviteRevokeOut(BaseModel):
    id: str
    status: Literal["revoked"] = "revoked"
    revoked_at: datetime
    revoked: bool = True
    deleted: bool = True


class InviteOut(BaseModel):
    id: str
    email: EmailStr
    role: InviteRole
    token: str
    expires_at: datetime
    email_sent: bool = False


class PendingInviteOut(BaseModel):
    id: str
    email: EmailStr
    role: InviteRole
    created_at: datetime
    expires_at: datetime


class OwnershipTransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_owner_user_id: int = Field(gt=0)


class OwnershipTransferOut(BaseModel):
    organization_id: int
    previous_owner_user_id: int
    previous_owner_role: OrganizationRole
    new_owner_user_id: int
    new_owner_role: OrganizationRole


class LeaveOrganizationOut(BaseModel):
    organization_id: int
    left: bool = True


class OrganizationStatusOut(BaseModel):
    id: int
    name: str
    status: OrganizationStatus
    suspended_at: datetime | None = None
    suspended_by: int | None = None
    reactivated_at: datetime | None = None
    reactivated_by: int | None = None
    current_owner_user_id: int | None = None
    current_owner_is_active: bool | None = None
    created_at: datetime


class OwnershipRecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_owner_user_id: int = Field(gt=0)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class OwnershipRecoveryOut(BaseModel):
    id: int
    organization_id: int
    previous_owner_user_id: int
    previous_owner_role: OrganizationRole
    new_owner_user_id: int
    new_owner_role: OrganizationRole
    recovered_by: int
    reason: str | None = None
    recovered_at: datetime
