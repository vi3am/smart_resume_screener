import json
from datetime import datetime, timezone

from fastapi import APIRouter, UploadFile, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import MatchScore, Resume, ResumeBatchItem
from app.schemas.resume import ResumeOut, ResumeSkillsUpdate, ResumeTextOut
from app.services.parser import parse_resume
from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.schemas.match import RankedCandidate
from app.services.matcher import score_resume
from app.services.resume_retention import delete_resume_data
from app.services.resume_processing import cancel_queued_resume
from app.services.resume_uploads import MAX_FILE_SIZE, UPLOAD_DIR, submit_resume_batch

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


@router.delete("/{resume_id}")
def delete_resume(
    job_id: int,
    resume_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    resume = db.query(Resume).filter(
        Resume.id == resume_id,
        Resume.job_id == job_id,
    ).first()
    if resume is None:
        raise HTTPException(404, "Resume not found")

    cancel_queued_resume(db, resume)
    delete_resume_data(db, resume)
    db.commit()
    return {"deleted": True}


@router.get("/", response_model=list[ResumeOut])
def list_resumes(
    job_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    return db.query(Resume).filter(Resume.job_id == job_id).all()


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

    resume = db.query(Resume).filter(Resume.id == resume_id, Resume.job_id == job_id).first()
    if not resume:
        raise HTTPException(404, "Resume not found")
    if resume.status != "done" or resume.raw_text is None:
        raise HTTPException(409, "Only processed resumes with extracted text can be reparsed")

    parsed = parse_resume(resume.raw_text)
    resume.parsed_data = json.dumps(parsed)
    resume.status = "done"
    resume.failure_reason = None
    resume.updated_at = datetime.now(timezone.utc)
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
    resume = db.query(Resume).filter(Resume.id == resume_id, Resume.job_id == job_id).first()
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
    resume.parsed_data = json.dumps(parsed)
    resume.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(resume)
    return ResumeOut.model_validate(resume)


@router.get(
    "/rankings",
    response_model=list[RankedCandidate],
    summary="Rank resumes by semantic similarity",
    description=(
        "Scores each completed resume against the job description using semantic similarity. "
        "Structured skills, experience, and education criteria are not included in this score. "
        "Resumes that are still processing or failed to parse are omitted."
    ),
)
def rank_resumes(
    job_id: int,
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)

    resumes = db.query(Resume).filter(
        Resume.job_id == job_id, Resume.status == "done"
    ).all()

    results = []
    for resume in resumes:
        score_value = score_resume(job.description, resume.raw_text or "")

        existing = db.query(MatchScore).filter(MatchScore.resume_id == resume.id).first()
        if existing:
            existing.overall_score = score_value
        else:
            db.add(MatchScore(resume_id=resume.id, overall_score=score_value))

        results.append(RankedCandidate(
            resume_id=resume.id,
            filename=resume.filename,
            candidate_name=_candidate_name(resume.parsed_data),
            overall_score=score_value,
        ))

    db.commit()
    results.sort(key=lambda r: r.overall_score, reverse=True)

    return results[offset : offset + limit]
