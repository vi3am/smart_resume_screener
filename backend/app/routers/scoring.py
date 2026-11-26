import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.database import get_db
from app.models.models import Resume, ScoringResult, ScoringRun
from app.schemas.scoring import ScoringRunOut
from app.services.matcher import ModelInferenceError
from app.services.scoring_runs import (
    METHOD,
    ScoringConcurrencyError,
    create_run,
    run_out,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jobs/{job_id}/scoring-runs", tags=["scoring"])


@router.post("/", response_model=ScoringRunOut, status_code=201)
def create_scoring_run(job_id: int, db: Session = Depends(get_db),
                    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES))):
    job = get_job_in_organization(db, job_id, access)
    resumes = (db.query(Resume)
            .filter(Resume.job_id == job_id, Resume.status == "done")
            .order_by(Resume.id).all())
    if not resumes:
        raise HTTPException(400, "No processed résumés to score for this job")
    try:
        run = create_run(db, job, resumes)
    except ScoringConcurrencyError as exc:
        raise HTTPException(
            409,
            "Resumes changed while scoring was in progress. Please run scoring again.",
        ) from exc
    except ModelInferenceError as exc:
        logger.error("Scoring failed for job_id=%s error=%s", job_id, type(exc).__name__)
        raise HTTPException(
            503,
            "Scoring service is temporarily unavailable. Try again later.",
        ) from exc
    return run_out(db, run)


@router.get("/latest", response_model=ScoringRunOut)
def latest_scoring_run(job_id: int, db: Session = Depends(get_db),
            access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES))):
    job = get_job_in_organization(db, job_id, access)
    run = (db.query(ScoringRun).filter(ScoringRun.job_id == job_id)
            .order_by(ScoringRun.id.desc()).first())
    if not run:
        raise HTTPException(404, "No scoring run yet for this job")
    if run.method != METHOD:
        raise HTTPException(404, "Scoring method changed. Run scoring again.")
    if job.updated_at and run.created_at < job.updated_at:
        raise HTTPException(404, "Job requirements changed. Run scoring again.")
    latest_resume_update = db.query(func.max(Resume.updated_at)).filter(
        Resume.job_id == job_id,
        Resume.status == "done",
    ).scalar()
    if latest_resume_update and run.created_at < latest_resume_update:
        raise HTTPException(404, "Resume skills or content changed. Run scoring again.")
    current_resume_count = db.query(Resume).filter(
        Resume.job_id == job_id,
        Resume.status == "done",
    ).count()
    if current_resume_count != run.resume_count:
        raise HTTPException(404, "Resume list changed. Run scoring again.")
    scored_resume_count = db.query(ScoringResult).filter(
        ScoringResult.scoring_run_id == run.id,
    ).count()
    if current_resume_count != scored_resume_count:
        raise HTTPException(404, "Resume list changed. Run scoring again.")
    return run_out(db, run)
