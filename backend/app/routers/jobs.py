from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from app.database import get_db
from app.models.models import JobPosting, Resume, ResumeBatch, ResumeBatchItem
from app.schemas.job import (
    JobArchiveUpdate,
    JobCreate,
    JobOut,
    JobSkillExtractOut,
    JobSkillExtractRequest,
)
from app.services.skill_dictionary import extract_skills
from app.core.organization_access import (
    JOB_DELETE_ROLES,
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)


router = APIRouter(prefix="/jobs", tags=["jobs"])

@router.post("/", response_model=JobOut)
def create_job(
    job: JobCreate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    new_job = JobPosting(
        **job.model_dump(),
        organization_id=access.organization_id,
        recruiter_id=access.user.id,
    )
    db.add(new_job)
    db.commit()
    db.refresh(new_job)
    return new_job

@router.get("/", response_model=list[JobOut])
def list_jobs(
    response: Response,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    base_query = db.query(JobPosting).filter(
        JobPosting.organization_id == access.organization_id
    )
    response.headers["X-Total-Count"] = str(base_query.count())
    return (
        base_query.order_by(JobPosting.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.post("/extract-skills", response_model=JobSkillExtractOut)
def extract_job_skills(
    payload: JobSkillExtractRequest,
    _access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    combined = "\n".join(
        part.strip() for part in (payload.title, payload.description) if part.strip()
    )
    return JobSkillExtractOut(skills=extract_skills(combined) if combined else [])


@router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    return get_job_in_organization(db, job_id, access)

@router.put("/{job_id}", response_model=JobOut)
def update_job(
    job_id: int,
    updates: JobCreate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    for key, value in updates.model_dump().items():
        setattr(job, key, value)
    db.commit()
    db.refresh(job)
    return job


@router.patch("/{job_id}/archive", response_model=JobOut)
def set_job_archived(
    job_id: int,
    update: JobArchiveUpdate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    job.is_archived = update.is_archived
    # Archive state does not change scoring requirements. Preserve updated_at,
    # which the scoring API uses to detect requirement changes.
    flag_modified(job, "updated_at")
    db.commit()
    db.refresh(job)
    return job

@router.delete("/{job_id}")
def delete_job(
    job_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_DELETE_ROLES)),
):
    job = (
        db.query(JobPosting)
        .filter(
            JobPosting.id == job_id,
            JobPosting.organization_id == access.organization_id,
        )
        .with_for_update()
        .first()
    )
    if job is None:
        raise HTTPException(404, "Job not found")

    resume_count = db.query(Resume).filter(Resume.job_id == job_id).count()
    if resume_count > 0:
        raise HTTPException(
            400,
            f"Cannot delete job with {resume_count} resume(s) attached. Delete the resumes first."
        )

    active_batch_items = (
        db.query(ResumeBatchItem.id)
        .join(ResumeBatch, ResumeBatch.id == ResumeBatchItem.batch_id)
        .filter(
            ResumeBatch.job_id == job_id,
            ResumeBatchItem.status.in_(("queued", "processing")),
        )
        .count()
    )
    if active_batch_items > 0:
        raise HTTPException(
            409,
            "Cannot delete job while resume processing is still in progress. Wait for processing to finish.",
        )

    db.delete(job)
    db.commit()
    return {"deleted": True}
