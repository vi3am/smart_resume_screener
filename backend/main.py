from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.config import settings
from app.ops_admin.router import router as ops_admin_router
from app.routers import auth, jobs, organization_requests, organizations, resumes, scoring, resume_batch
from app.database import get_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    provider = (settings.EMAIL_PROVIDER or "console").strip().lower()
    if provider == "console" and not settings.allow_console_otp:
        logger.warning(
            "EMAIL_PROVIDER='console' is active while DEBUG=False and "
            "ALLOW_CONSOLE_OTP is not enabled; OTP email flows will fail "
            "until 'smtp'/'resend' or ALLOW_CONSOLE_OTP=true is configured."
        )
    yield


_docs_enabled = settings.api_docs_enabled
app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-ID"],
)


app.include_router(auth.router)
app.include_router(organizations.router)
app.include_router(organization_requests.router)
app.include_router(jobs.router)
app.include_router(resumes.router)
app.include_router(scoring.router)
app.include_router(resume_batch.router)
app.include_router(ops_admin_router)


@app.get("/")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "disconnected"},
        )
