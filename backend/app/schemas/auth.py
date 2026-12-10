from datetime import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.security import normalize_email
from app.schemas.organization import OrganizationRole, OrganizationStatus

_OTP_CODE_RE = re.compile(r"^\d{6}$")


def _validate_otp_code(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Verification code must be 6 digits")
    cleaned = value.strip()
    if not _OTP_CODE_RE.match(cleaned):
        raise ValueError("Verification code must be 6 digits")
    return cleaned


def _validate_password_length(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 UTF-8 bytes")
    return value


def _strip_email(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str
    full_name: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password_length(v)

class UserLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))

    @field_validator("password")
    @classmethod
    def password_length(cls, v: str) -> str:
        return _validate_password_length(v)

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LogoutResponse(BaseModel):
    revoked: bool


class AuthOrganizationOut(BaseModel):
    id: int
    name: str
    role: OrganizationRole
    status: OrganizationStatus = "active"


class AuthMeOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str | None = None
    is_active: bool
    is_platform_admin: bool
    organizations: list[AuthOrganizationOut] = Field(default_factory=list)


class AuthConfigOut(BaseModel):
    google_enabled: bool
    google_client_id: str | None = None
    otp_enabled: bool = True
    require_email_verification_on_register: bool = True


class GoogleAuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = None
    id_token: str | None = None
    redirect_uri: str = "postmessage"

    @model_validator(mode="after")
    def require_code_or_id_token(self) -> "GoogleAuthRequest":
        code = self.code.strip() if isinstance(self.code, str) else ""
        id_token = self.id_token.strip() if isinstance(self.id_token, str) else ""
        if not code and not id_token:
            raise ValueError("Either code or id_token is required")
        self.code = code or None
        self.id_token = id_token or None
        self.redirect_uri = (self.redirect_uri or "postmessage").strip() or "postmessage"
        return self


class OtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    purpose: Literal["login", "register"]

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))


class OtpRequestResponse(BaseModel):
    message: str
    expires_in: int
    cooldown_seconds: int


class OtpVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    code: str
    purpose: Literal["login", "register"]
    full_name: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: object) -> str:
        return _validate_otp_code(v)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ChallengeIssuedResponse(BaseModel):
    requires_otp: bool = True
    challenge_token: str
    expires_in: int
    cooldown_seconds: int
    masked_email: str


class ChallengeVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_token: str
    code: str

    @field_validator("challenge_token")
    @classmethod
    def validate_challenge_token(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Challenge token is required")
        return cleaned

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: object) -> str:
        return _validate_otp_code(v)


class ChallengeResendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_token: str

    @field_validator("challenge_token")
    @classmethod
    def validate_challenge_token(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Challenge token is required")
        return cleaned


class AuthSecurityOut(BaseModel):
    email: EmailStr
    email_verified: bool
    email_verified_at: datetime | None = None
    has_password: bool
    two_factor_enabled: bool
    oauth_providers: list[str] = Field(default_factory=list)


class DisableTwoFactorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str | None = None
    challenge_token: str | None = None
    code: str | None = None

    @field_validator("challenge_token")
    @classmethod
    def clean_challenge_token(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_otp_code(v)


class UserProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=160)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str

    @field_validator("current_password", "new_password")
    @classmethod
    def password_length(cls, v: str) -> str:
        return _validate_password_length(v)


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))


class ForgotPasswordVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    code: str

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return normalize_email(str(v))

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: object) -> str:
        return _validate_otp_code(v)


class ForgotPasswordVerifyOut(BaseModel):
    verified: bool = True
    reset_token: str
    expires_in: int


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr | None = None
    code: str | None = None
    reset_token: str | None = None
    new_password: str

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: object) -> object:
        return _strip_email(v)

    @field_validator("email", mode="after")
    @classmethod
    def lowercase_email(cls, v: EmailStr | None) -> str | None:
        return normalize_email(str(v)) if v is not None else None

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_otp_code(v)

    @field_validator("reset_token")
    @classmethod
    def clean_reset_token(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Reset token is required")
        return cleaned

    @field_validator("new_password")
    @classmethod
    def password_length(cls, v: str) -> str:
        return _validate_password_length(v)

    @model_validator(mode="after")
    def require_reset_credentials(self) -> "ResetPasswordRequest":
        has_token = bool(self.reset_token)
        has_email_code = bool(self.email and self.code)
        if has_token and not self.email and not self.code:
            return self
        if has_email_code and not has_token:
            return self
        raise ValueError("Provide either reset_token or both email and code")


class PasswordResetOut(BaseModel):
    reset: bool = True


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str | None = None
    challenge_token: str | None = None
    code: str | None = None

    @field_validator("challenge_token")
    @classmethod
    def clean_challenge_token(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_otp_code(v)


class DeleteAccountOut(BaseModel):
    deleted: bool = True
