    
    
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str((Path(__file__).resolve().parent.parent / ".env")),
        extra="ignore",
    )
    
    APP_NAME : str = "Smart Resume Screener"
    DEBUG: bool = False
    JWT_SECRET_KEY: str
    DATABASE_URL: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    INVITE_DAYS: int = Field(default=7, gt=0)
    RESUME_RETENTION_DAYS: int = Field(default=180, gt=0)
    RESUME_QUEUE_REDIS_URL: str = "redis://localhost:6379/0"
    RESUME_QUEUE_NAME: str = "resume-processing"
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
    CORS_ORIGINS: str = "http://localhost:5173"
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
    
    
    
    # class Config:
    #     env_file = ".env"
    #     extra="ignore"
        
        

settings = Settings()
