from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.config import settings
from app.ops_admin.router import router as ops_admin_router
from app.routers import auth, jobs, organization_requests, organizations, resumes, scoring, resume_batch
from app.database import get_db


app = FastAPI(title=settings.APP_NAME)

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
