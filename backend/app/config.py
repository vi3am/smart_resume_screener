    
    
from pathlib import Path
import re

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
ALLOWED_EMAIL_PROVIDERS = frozenset({"console", "smtp", "resend"})
VALID_EMBEDDING_DEVICE_RE = re.compile(r"^(cpu|cuda|mps|auto|cuda:\d+)$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str((Path(__file__).resolve().parent.parent / ".env")),
        extra="ignore",
    )
    
    APP_NAME : str = "Smart Resume Screener"
    DEBUG: bool = False
    LOG_JSON: bool = False
    COOKIE_SECURE: bool | None = None
    ALLOW_CONSOLE_OTP: bool | None = None
    ENABLE_API_DOCS: bool | None = None
    JWT_SECRET_KEY: str
    DATABASE_URL: str
    DB_POOL_SIZE: int = Field(default=10, gt=0, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=200)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=30, gt=0)
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=10, gt=0)
    DB_STATEMENT_TIMEOUT_MS: int = Field(default=30000, ge=0)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    INVITE_DAYS: int = Field(default=7, gt=0)
    USER_MAX_OWNED_ORGANIZATIONS: int = Field(default=1, gt=0)
    ORG_MAX_JOBS: int = Field(default=3, gt=0)
    RESUME_RETENTION_DAYS: int = Field(default=180, gt=0)
    RESUME_ORPHAN_UPLOAD_HOURS: int = Field(default=24, gt=0)
    RETENTION_SWEEP_INTERVAL_SECONDS: int = Field(default=3600, ge=0)
    RESUME_QUEUE_REDIS_URL: str = "redis://localhost:6379/0"
    RESUME_QUEUE_NAME: str = "resume-processing"
    SCORING_QUEUE_NAME: str = "scoring-runs"
    RESUME_QUEUE_SOCKET_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0)
    RESUME_BATCH_MAX_FILES: int = Field(default=100, gt=0, le=100)
    RESUME_BATCH_MAX_BYTES: int = Field(
        default=100 * 1024 * 1024,
        gt=0,
        le=100 * 1024 * 1024,
    )
    RESUME_BATCH_CHUNK_SIZE: int = Field(default=10, gt=0, le=10)
    RESUME_MAX_UPLOAD_FILES_PER_MINUTE: int = Field(default=100, gt=0, le=100)
    RESUME_MAX_PENDING_PER_RECRUITER: int = Field(default=500, gt=0)
    RESUME_PROCESSING_TIMEOUT_SECONDS: int = Field(default=120, gt=0)
    RESUME_OCR_ENABLED: bool = False
    RESUME_OCR_MAX_PAGES: int = Field(default=5, gt=0)
    RESUME_OCR_PAGE_TIMEOUT_SECONDS: int = Field(default=15, gt=0)
    STORAGE_BACKEND: str = "local"
    S3_BUCKET_NAME: str | None = None
    S3_ENDPOINT_URL: str | None = None
    S3_REGION: str = "us-east-1"
    S3_ACCESS_KEY_ID: str | None = None
    S3_SECRET_ACCESS_KEY: str | None = None
    S3_PREFIX: str = "resumes/"
    S3_FORCE_PATH_STYLE: bool = True
    SCORING_ASYNC_ENABLED: bool = False
    SCORING_JOB_TIMEOUT_SECONDS: int = Field(default=180, gt=0)
    EMBEDDING_DEVICE: str = "cpu"
    FRONTEND_URL: str | None = None
    CORS_ORIGINS: str = "http://localhost:5173"
    AUTH_ALLOW_UNVERIFIED_REGISTER: bool | None = None
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URIS: str = "postmessage"

    OTP_EXPIRE_SECONDS: int = Field(default=300, gt=0)
    OTP_MAX_ATTEMPTS: int = Field(default=5, gt=0)
    OTP_RESEND_COOLDOWN_SECONDS: int = Field(default=60, ge=0)
    OTP_MAX_REQUESTS_PER_WINDOW: int = Field(default=5, gt=0)
    OTP_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=900, gt=0)
    OTP_IP_MAX_REQUESTS_PER_WINDOW: int = Field(default=50, gt=0)
    AUTH_LOGIN_MAX_ATTEMPTS: int = Field(default=10, gt=0)
    AUTH_LOGIN_IP_MAX_ATTEMPTS: int = Field(default=100, gt=0)
    AUTH_LOGIN_WINDOW_SECONDS: int = Field(default=900, gt=0)

    EMAIL_PROVIDER: str = "console"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = Field(default=587, gt=0)
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_USE_TLS: bool = True
    RESEND_API_KEY: str | None = None
    EMAIL_FROM: str = "no-reply@smart-resume-screener.local"
    AUTH_REQUIRE_2FA_DEFAULT: bool = False

    OPS_ADMIN_ENABLED: bool = False
    OPS_ADMIN_PATH: str = "/admin"
    OPS_ADMIN_USERNAME: str | None = None
    OPS_ADMIN_PASSWORD_HASH: str | None = None
    OPS_ADMIN_SESSION_MAX_AGE_SECONDS: int = Field(default=3600, gt=0, le=86400)
    OPS_ADMIN_LOGIN_MAX_ATTEMPTS: int = Field(default=10, gt=0)
    OPS_ADMIN_LOGIN_WINDOW_SECONDS: int = Field(default=900, gt=0)
    OPS_ADMIN_ACTOR_EMAIL: str = "ops-admin@system.local"

    @property
    def cookie_secure(self) -> bool:
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return not self.DEBUG

    @property
    def allow_unverified_register(self) -> bool:
        if self.AUTH_ALLOW_UNVERIFIED_REGISTER is not None:
            return self.AUTH_ALLOW_UNVERIFIED_REGISTER
        return bool(self.DEBUG)

    @property
    def allow_console_otp(self) -> bool:
        if self.ALLOW_CONSOLE_OTP is not None:
            return self.ALLOW_CONSOLE_OTP
        return bool(self.DEBUG)

    @property
    def api_docs_enabled(self) -> bool:
        if self.ENABLE_API_DOCS is not None:
            return self.ENABLE_API_DOCS
        return bool(self.DEBUG)

    @property
    def google_allowed_redirect_uris(self) -> set[str]:
        return {"postmessage"} | {
            uri.strip() for uri in self.GOOGLE_REDIRECT_URIS.split(",") if uri.strip()
        }

    @property
    def google_oauth_enabled(self) -> bool:
        return bool(
            (self.GOOGLE_CLIENT_ID or "").strip()
            and (self.GOOGLE_CLIENT_SECRET or "").strip()
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def frontend_base_url(self) -> str:
        explicit = (self.FRONTEND_URL or "").strip().rstrip("/")
        if explicit:
            return explicit
        origins = self.cors_origins_list
        if origins:
            return origins[0].rstrip("/")
        return "http://localhost:5173"

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def _validate_jwt_algorithm(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT_ALGORITHM {value!r}; allowed: {sorted(ALLOWED_JWT_ALGORITHMS)}"
            )
        return normalized

    @field_validator("CORS_ORIGINS")
    @classmethod
    def _validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS cannot contain '*' when credentials are enabled")
        return value

    @field_validator("OPS_ADMIN_PATH")
    @classmethod
    def _validate_ops_admin_path(cls, value: str) -> str:
        stripped = value.strip()
        if any(ch.isspace() for ch in stripped) or any(tok in stripped for tok in ("?", "#", "..")):
            raise ValueError(
                f"OPS_ADMIN_PATH {value!r} contains invalid URL characters"
            )
        normalized = "/" + stripped.strip("/")
        reserved_prefixes = (
            "/",
            "/auth",
            "/jobs",
            "/organizations",
            "/organization-requests",
            "/health",
            "/docs",
            "/redoc",
            "/openapi.json",
        )
        if normalized in reserved_prefixes or any(
            normalized.startswith(f"{prefix}/")
            for prefix in (
                "/auth",
                "/jobs",
                "/organizations",
                "/organization-requests",
                "/health",
                "/docs",
                "/redoc",
                "/openapi.json",
            )
        ):
            raise ValueError(
                f"OPS_ADMIN_PATH {value!r} conflicts with application API routes"
            )
        return normalized

    @field_validator("OPS_ADMIN_ACTOR_EMAIL")
    @classmethod
    def _validate_ops_admin_actor_email(cls, value: str) -> str:
        stripped = value.strip().lower()
        local, sep, domain = stripped.partition("@")
        if not sep or not local or not domain or any(ch.isspace() for ch in stripped):
            raise ValueError(
                "OPS_ADMIN_ACTOR_EMAIL must be a valid non-blank email address"
            )
        return stripped

    @field_validator("STORAGE_BACKEND")
    @classmethod
    def _validate_storage_backend(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"local", "s3"}:
            raise ValueError("STORAGE_BACKEND must be 'local' or 's3'")
        return normalized

    @field_validator("EMAIL_PROVIDER")
    @classmethod
    def _validate_email_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_EMAIL_PROVIDERS:
            raise ValueError(
                f"Unsupported EMAIL_PROVIDER {value!r}; allowed: {sorted(ALLOWED_EMAIL_PROVIDERS)}"
            )
        return normalized

    @field_validator("EMBEDDING_DEVICE")
    @classmethod
    def _validate_embedding_device(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not VALID_EMBEDDING_DEVICE_RE.match(normalized):
            raise ValueError(
                f"Invalid EMBEDDING_DEVICE {value!r}; allowed: 'cpu', 'cuda', 'cuda:<index>', 'mps', or 'auto'"
            )
        return normalized

    @model_validator(mode="after")
    def _validate_jwt_secret(self) -> "Settings":
        secret = self.JWT_SECRET_KEY.strip()
        if not secret:
            raise ValueError("JWT_SECRET_KEY must not be blank")
        if not self.DEBUG and len(secret) < 32:
            raise ValueError(
                "JWT_SECRET_KEY must be at least 32 characters when DEBUG is False"
            )
        if self.STORAGE_BACKEND == "s3":
            if not (self.S3_BUCKET_NAME or "").strip():
                raise ValueError("S3_BUCKET_NAME must be set when STORAGE_BACKEND is 's3'")
            if not (self.S3_ACCESS_KEY_ID or "").strip() or not (self.S3_SECRET_ACCESS_KEY or "").strip():
                raise ValueError(
                    "S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must be set when STORAGE_BACKEND is 's3'"
                )
        if self.OPS_ADMIN_ENABLED:
            username = (self.OPS_ADMIN_USERNAME or "").strip()
            pw_hash = (self.OPS_ADMIN_PASSWORD_HASH or "").strip()
            if not username:
                raise ValueError("OPS_ADMIN_USERNAME must be set when OPS_ADMIN_ENABLED is True")
            if not pw_hash.startswith(("$2a$", "$2b$", "$2y$")):
                raise ValueError(
                    "OPS_ADMIN_PASSWORD_HASH must be a valid bcrypt hash when OPS_ADMIN_ENABLED is True"
                )
        if not self.DEBUG and self.EMAIL_PROVIDER == "resend":
            if not (self.RESEND_API_KEY or "").strip():
                raise ValueError(
                    "RESEND_API_KEY must be set when EMAIL_PROVIDER is 'resend' and DEBUG is False"
                )
            if not (self.EMAIL_FROM or "").strip():
                raise ValueError(
                    "EMAIL_FROM must be set when EMAIL_PROVIDER is 'resend' and DEBUG is False"
                )
        return self


settings = Settings()
