import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session, defer

from app.database import get_db
from app.models.models import Resume, ResumeBatchItem
from app.schemas.resume import ResumeOut, ResumeSkillsUpdate, ResumeTextOut
from app.services.parser import parse_resume, reconcile_parse_warnings_after_skill_review
from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.schemas.match import RankedCandidate
from app.services.matcher import ModelInferenceError, score_resumes_batch
from app.services.resume_retention import (
    delete_job_batches,
    delete_resume_data,
    delete_resumes_data,
)
from app.services.resume_processing import (
    cancel_queued_resume,
    cancel_queued_resumes_for_job,
    remove_upload_files,
)
from app.services.resume_uploads import UPLOAD_DIR as UPLOAD_DIR, submit_resume_batch

router = APIRouter(prefix="/jobs/{job_id}/resumes", tags=["resumes"])


def _candidate_name(parsed_data: str | None) -> str | None:
    if not parsed_data:
        return None
    try:
        parsed = json.loads(parsed_data)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        name = parsed.get("name")
        return name if isinstance(name, str) else None
    return None


@router.post("/", response_model=ResumeOut, status_code=status.HTTP_202_ACCEPTED)
def upload_resume(
    job_id: int,
    file: UploadFile,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    batch = submit_resume_batch([file], job, db, strict=True)
    item = db.query(ResumeBatchItem).filter(
        ResumeBatchItem.batch_id == batch.id,
    ).first()
    if item is None or item.resume is None:
        raise HTTPException(500, "Resume upload could not be recorded")
    return ResumeOut.model_validate(item.resume).model_copy(update={"batch_id": batch.id})


@router.delete("/")
def delete_all_resumes(
    job_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)

    # Lock ResumeBatchItem rows BEFORE Resume to preserve the global lock order.
    paths_to_remove = cancel_queued_resumes_for_job(db, job_id)
    resumes = (
        db.query(Resume)
        .filter(Resume.job_id == job_id)
        .order_by(Resume.id.asc())
        .with_for_update()
        .all()
    )
    deleted_count = delete_resumes_data(db, resumes)
    deleted_batches = delete_job_batches(db, job_id)
    db.commit()
    remove_upload_files(paths_to_remove)
    return {
        "deleted": True,
        "deleted_count": deleted_count,
        "deleted_batches": deleted_batches,
    }


@router.delete("/{resume_id}")
def delete_resume(
    job_id: int,
    resume_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    resume = (
        db.query(Resume)
        .filter(
            Resume.id == resume_id,
            Resume.job_id == job_id,
        )
        .first()
    )
    if resume is None:
        raise HTTPException(404, "Resume not found")

    # Lock ResumeBatchItem rows BEFORE Resume to preserve the global lock order
    # used by process_resume, mark_item_failed, and retry_resume_batch_item.
    paths_to_remove = cancel_queued_resume(db, resume)
    resume = (
        db.query(Resume)
        .filter(
            Resume.id == resume_id,
            Resume.job_id == job_id,
        )
        .with_for_update()
        .first()
    )
    if resume is None:
        db.rollback()
        raise HTTPException(404, "Resume not found")

    delete_resume_data(db, resume)
    db.commit()
    remove_upload_files(paths_to_remove)
    return {"deleted": True}


@router.get("/", response_model=list[ResumeOut])
def list_resumes(
    job_id: int,
    response: Response,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    base_query = db.query(Resume).filter(Resume.job_id == job_id)
    response.headers["X-Total-Count"] = str(base_query.count())
    return (
        base_query.options(defer(Resume.raw_text))
        .order_by(Resume.id.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/{resume_id}/text", response_model=ResumeTextOut)
def get_resume_text(
    job_id: int,
    resume_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    resume = db.query(Resume).filter(
        Resume.id == resume_id,
        Resume.job_id == job_id,
    ).first()
    if resume is None:
        raise HTTPException(404, "Resume not found")
    if resume.status != "done" or resume.raw_text is None:
        raise HTTPException(409, "Resume text is not available until processing finishes")
    return ResumeTextOut(
        resume_id=resume.id,
        filename=resume.filename,
        text=resume.raw_text,
    )


@router.post("/{resume_id}/reparse", response_model=ResumeOut)
def reparse_resume(
    job_id: int,
    resume_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)

    resume = (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.job_id == job_id)
        .with_for_update()
        .first()
    )
    if not resume:
        raise HTTPException(404, "Resume not found")
    if resume.status != "done" or resume.raw_text is None:
        raise HTTPException(409, "Only processed resumes with extracted text can be reparsed")

    parsed = parse_resume(resume.raw_text)
    resume.parsed_data = json.dumps(parsed)
    resume.status = "done"
    resume.failure_reason = None
    resume.updated_at = func.now()
    db.commit()
    db.refresh(resume)

    return ResumeOut.model_validate(resume)


@router.put("/{resume_id}/skills", response_model=ResumeOut)
def update_resume_skills(
    job_id: int,
    resume_id: int,
    payload: ResumeSkillsUpdate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    resume = (
        db.query(Resume)
        .filter(Resume.id == resume_id, Resume.job_id == job_id)
        .with_for_update()
        .first()
    )
    if resume is None:
        raise HTTPException(404, "Resume not found")
    if resume.status != "done":
        raise HTTPException(409, "Skills can only be reviewed after resume processing finishes")
    try:
        parsed = json.loads(resume.parsed_data) if resume.parsed_data else None
    except (TypeError, ValueError):
        parsed = None
    if not isinstance(parsed, dict):
        raise HTTPException(409, "This resume has no parsed data to update")

    parsed["skills"] = payload.skills
    parsed["skills_reviewed"] = True
    parsed["parse_warnings"] = reconcile_parse_warnings_after_skill_review(
        parsed, resume.raw_text
    )
    resume.parsed_data = json.dumps(parsed)
    resume.updated_at = func.now()
    db.commit()
    db.refresh(resume)
    return ResumeOut.model_validate(resume)


@router.get(
    "/rankings",
    response_model=list[RankedCandidate],
    deprecated=True,
    summary="Rank resumes by semantic similarity (legacy, read-only)",
    description=(
        "Legacy read-only endpoint that scores each completed resume against the job description "
        "using semantic similarity only. Superseded by POST/GET /jobs/{job_id}/scoring-runs/. "
        "Structured skills, experience, and education criteria are not included in this score. "
        "Resumes that are still processing or failed to parse are omitted."
    ),
)
def rank_resumes(
    job_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)

    resumes = db.query(Resume).filter(
        Resume.job_id == job_id, Resume.status == "done"
    ).all()

    try:
        scores = score_resumes_batch(
            job.description,
            [resume.raw_text or "" for resume in resumes],
        )
    except ModelInferenceError as exc:
        raise HTTPException(
            503,
            "Scoring service is temporarily unavailable. Try again later.",
        ) from exc

    results = [
        RankedCandidate(
            resume_id=resume.id,
            filename=resume.filename,
            candidate_name=_candidate_name(resume.parsed_data),
            overall_score=score_value,
        )
        for resume, score_value in zip(resumes, scores, strict=True)
    ]

    results.sort(key=lambda r: r.overall_score, reverse=True)

    return results[offset : offset + limit]
