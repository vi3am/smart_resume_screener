from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.config import settings
from app.core.logging_config import (
    REQUEST_ID_HEADER,
    configure_logging,
    request_id_var,
    resolve_request_id,
)
from app.ops_admin.router import router as ops_admin_router
from app.routers import auth, decisions, jobs, organization_requests, organizations, resumes, scoring, resume_batch
from app.database import get_db
from app.services.storage import close_storage_backends

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging(json_logs=settings.LOG_JSON)
    provider = (settings.EMAIL_PROVIDER or "console").strip().lower()
    if provider == "console" and not settings.allow_console_otp:
        logger.warning(
            "EMAIL_PROVIDER='console' is active while DEBUG=False and "
            "ALLOW_CONSOLE_OTP is not enabled; OTP email flows will fail "
            "until 'smtp'/'resend' or ALLOW_CONSOLE_OTP=true is configured."
        )
    try:
        yield
    finally:
        close_storage_backends()


_docs_enabled = settings.api_docs_enabled
app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)


def _apply_baseline_headers(response, request_id: str):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


@app.middleware("http")
async def request_context_and_security_headers(request: Request, call_next):
    req_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
    request.state.request_id = req_id
    token = request_id_var.set(req_id)
    try:
        response = await call_next(request)
        return _apply_baseline_headers(response, req_id)
    finally:
        request_id_var.reset(token)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", None) or resolve_request_id(
        request.headers.get(REQUEST_ID_HEADER)
    )
    logger.exception(
        "Unhandled server error path=%s method=%s request_id=%s error=%s",
        request.url.path,
        request.method,
        req_id,
        type(exc).__name__,
    )
    response = JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": req_id},
    )
    return _apply_baseline_headers(response, req_id)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-ID", "X-Request-ID"],
    expose_headers=["X-Request-ID", "X-Total-Count"],
)


app.include_router(auth.router)
app.include_router(organizations.router)
app.include_router(organization_requests.router)
app.include_router(jobs.router)
app.include_router(resumes.router)
app.include_router(decisions.router)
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


@app.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)):
    db_ok = False
    redis_ok = False
    worker_active = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    try:
        from app.services.resume_queue import get_redis_connection, get_worker_fleet_status

        conn = get_redis_connection()
        conn.ping()
        redis_ok = True
        worker_active = bool(get_worker_fleet_status(conn)["active"])
    except Exception:
        pass

    healthy = db_ok and redis_ok
    payload = {
        "status": "ok" if healthy else "degraded",
        "database": "connected" if db_ok else "disconnected",
        "redis": "connected" if redis_ok else "disconnected",
        "worker_active": worker_active,
    }
    return JSONResponse(status_code=200 if healthy else 503, content=payload)
