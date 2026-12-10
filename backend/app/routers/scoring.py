import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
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
from app.models.models import JobPosting, Resume, ScoringRun
from app.schemas.scoring import (
    ScoringRunCreate,
    ScoringRunOut,
    ScoringRunSummaryOut,
    ScoringTaskStatusOut,
)
from app.services.matcher import ModelInferenceError
from app.services.resume_queue import (
    ScoringWeightsConflictError,
    enqueue_scoring_run,
    fetch_scoring_task,
)
from app.services.scoring_runs import (
    ScoringConcurrencyError,
    compute_run_staleness,
    compute_runs_staleness,
    create_run,
    run_out,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jobs/{job_id}/scoring-runs", tags=["scoring"])


@router.post("/", response_model=ScoringRunOut | ScoringTaskStatusOut, status_code=201)
def create_scoring_run(
    job_id: int,
    response: Response,
    payload: ScoringRunCreate | None = Body(default=None),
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

    weights = payload.weights if payload is not None else None
    if settings.SCORING_ASYNC_ENABLED and not settings.DEBUG:
        if background is False:
            raise HTTPException(
                400,
                "Synchronous scoring is disabled when async scoring is enabled.",
            )
        use_async = True
    else:
        use_async = settings.SCORING_ASYNC_ENABLED if background is None else background
    if use_async:
        try:
            task_id = enqueue_scoring_run(job_id, weights=weights)
        except ScoringWeightsConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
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
        run = create_run(db, job, resumes, weights=weights)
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
    fresh_job = db.query(JobPosting).filter(JobPosting.id == job_id).first() or job
    stale_reason = compute_run_staleness(db, fresh_job, run)
    return run_out(db, run, is_stale=bool(stale_reason), stale_reason=stale_reason)


@router.get("/tasks/{task_id}", response_model=ScoringTaskStatusOut)
def get_scoring_task_status(
    job_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    try:
        rq_job = fetch_scoring_task(task_id)
        meta = getattr(rq_job, "meta", None) if rq_job is not None else None
        if rq_job is None or not isinstance(meta, dict) or meta.get("job_id") != job_id:
            raise HTTPException(404, "Scoring task not found")

        raw_status = rq_job.get_status()
        if isinstance(raw_status, bytes):
            raw_status = raw_status.decode("utf-8", errors="ignore")
        rq_status = str(getattr(raw_status, "value", raw_status) or "").lower()
        outcome = None
        if rq_status == "finished":
            outcome = (
                rq_job.return_value()
                if callable(getattr(rq_job, "return_value", None))
                else getattr(rq_job, "result", None)
            )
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

    if rq_status in {"queued", "deferred", "scheduled"}:
        return ScoringTaskStatusOut(task_id=task_id, job_id=job_id, status="queued")
    if rq_status == "started":
        return ScoringTaskStatusOut(task_id=task_id, job_id=job_id, status="processing")
    if rq_status == "finished":
        if isinstance(outcome, dict) and outcome.get("ok") is True and outcome.get("scoring_run_id"):
            run = (
                db.query(ScoringRun)
                .filter(ScoringRun.id == outcome["scoring_run_id"], ScoringRun.job_id == job_id)
                .first()
            )
            if run is not None:
                stale_reason = compute_run_staleness(db, job, run)
                return ScoringTaskStatusOut(
                    task_id=task_id,
                    job_id=job_id,
                    status="done",
                    run=run_out(
                        db,
                        run,
                        is_stale=bool(stale_reason),
                        stale_reason=stale_reason,
                    ),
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


@router.get("/", response_model=list[ScoringRunSummaryOut])
def list_scoring_runs(
    job_id: int,
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    runs = (
        db.query(ScoringRun)
        .filter(ScoringRun.job_id == job_id)
        .order_by(ScoringRun.id.desc())
        .limit(limit)
        .all()
    )
    staleness_by_run_id = compute_runs_staleness(db, job, runs)
    summaries: list[ScoringRunSummaryOut] = []
    for idx, run in enumerate(runs):
        stale_reason = staleness_by_run_id.get(run.id)
        if idx > 0 and not stale_reason:
            stale_reason = "Superseded by a newer scoring run."
        summaries.append(
            ScoringRunSummaryOut(
                id=run.id,
                job_id=run.job_id,
                method=run.method,
                weights=dict(run.weights or {}),
                resume_count=run.resume_count,
                created_at=run.created_at,
                is_stale=bool(stale_reason),
                stale_reason=stale_reason,
            )
        )
    return summaries


@router.get("/latest", response_model=ScoringRunOut)
def latest_scoring_run(
    job_id: int,
    include_stale: bool = Query(default=False),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    run = (
        db.query(ScoringRun)
        .filter(ScoringRun.job_id == job_id)
        .order_by(ScoringRun.id.desc())
        .first()
    )
    if not run:
        raise HTTPException(404, "No scoring run yet for this job")
    stale_reason = compute_run_staleness(db, job, run)
    if stale_reason:
        if include_stale:
            return run_out(db, run, is_stale=True, stale_reason=stale_reason)
        raise HTTPException(404, stale_reason)
    return run_out(db, run, is_stale=False, stale_reason=None)


@router.get("/{run_id}", response_model=ScoringRunOut)
def get_scoring_run(
    job_id: int,
    run_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    run = (
        db.query(ScoringRun)
        .filter(ScoringRun.id == run_id, ScoringRun.job_id == job_id)
        .first()
    )
    if not run:
        raise HTTPException(404, "Scoring run not found")
    latest_id = (
        db.query(func.max(ScoringRun.id))
        .filter(ScoringRun.job_id == job_id)
        .scalar()
    )
    stale_reason = compute_run_staleness(db, job, run)
    if not stale_reason and latest_id is not None and run.id < latest_id:
        stale_reason = "Viewing historical scoring run."
    return run_out(
        db,
        run,
        is_stale=bool(stale_reason),
        stale_reason=stale_reason,
    )
