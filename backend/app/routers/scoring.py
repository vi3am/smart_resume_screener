import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from redis.exceptions import RedisError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.database import get_db
from app.models.models import Resume, ScoringResult, ScoringRun
from app.schemas.scoring import ScoringRunOut, ScoringTaskStatusOut
from app.services.matcher import ModelInferenceError
from app.services.resume_queue import enqueue_scoring_run, fetch_scoring_task
from app.services.scoring_runs import (
    METHOD,
    ScoringConcurrencyError,
    create_run,
    run_out,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jobs/{job_id}/scoring-runs", tags=["scoring"])


@router.post("/", response_model=ScoringRunOut | ScoringTaskStatusOut, status_code=201)
def create_scoring_run(
    job_id: int,
    response: Response,
    background: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    resumes = (db.query(Resume)
            .filter(Resume.job_id == job_id, Resume.status == "done")
            .order_by(Resume.id).all())
    if not resumes:
        raise HTTPException(400, "No processed résumés to score for this job")

    use_async = settings.SCORING_ASYNC_ENABLED if background is None else background
    if use_async:
        try:
            task_id = enqueue_scoring_run(job_id)
        except RedisError as exc:
            logger.error("Scoring queue unavailable for job_id=%s error=%s", job_id, type(exc).__name__)
            raise HTTPException(
                503,
                "Scoring queue is temporarily unavailable. Try again later.",
            ) from exc
        response.status_code = 202
        return ScoringTaskStatusOut(
            task_id=task_id,
            job_id=job_id,
            status="queued",
        )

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
    response.status_code = 201
    return run_out(db, run)


@router.get("/tasks/{task_id}", response_model=ScoringTaskStatusOut)
def get_scoring_task_status(
    job_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    try:
        rq_job = fetch_scoring_task(task_id)
    except RedisError as exc:
        logger.error(
            "Could not inspect scoring task job_id=%s task_id=%s error=%s",
            job_id,
            task_id,
            type(exc).__name__,
        )
        raise HTTPException(
            503,
            "Scoring queue is temporarily unavailable. Try again later.",
        ) from exc

    meta = getattr(rq_job, "meta", None) if rq_job is not None else None
    if rq_job is None or not isinstance(meta, dict) or meta.get("job_id") != job_id:
        raise HTTPException(404, "Scoring task not found")

    rq_status = str(rq_job.get_status() or "").lower()
    if rq_status in {"queued", "deferred", "scheduled"}:
        return ScoringTaskStatusOut(task_id=task_id, job_id=job_id, status="queued")
    if rq_status == "started":
        return ScoringTaskStatusOut(task_id=task_id, job_id=job_id, status="processing")
    if rq_status == "finished":
        outcome = (
            rq_job.return_value()
            if callable(getattr(rq_job, "return_value", None))
            else getattr(rq_job, "result", None)
        )
        if isinstance(outcome, dict) and outcome.get("ok") is True and outcome.get("scoring_run_id"):
            run = (
                db.query(ScoringRun)
                .filter(ScoringRun.id == outcome["scoring_run_id"], ScoringRun.job_id == job_id)
                .first()
            )
            if run is not None:
                return ScoringTaskStatusOut(
                    task_id=task_id,
                    job_id=job_id,
                    status="done",
                    run=run_out(db, run),
                )
            return ScoringTaskStatusOut(
                task_id=task_id,
                job_id=job_id,
                status="failed",
                detail="Scoring run is no longer available. Please run scoring again.",
            )
        detail = (
            outcome.get("detail")
            if isinstance(outcome, dict) and outcome.get("detail")
            else "Scoring service is temporarily unavailable. Try again later."
        )
        return ScoringTaskStatusOut(
            task_id=task_id,
            job_id=job_id,
            status="failed",
            detail=detail,
        )

    return ScoringTaskStatusOut(
        task_id=task_id,
        job_id=job_id,
        status="failed",
        detail="Scoring service is temporarily unavailable. Try again later.",
    )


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
