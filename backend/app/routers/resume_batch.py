"""Asynchronous resume batch submission and progress polling."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.models import JobPosting, ResumeBatch, ResumeBatchItem, User
from app.schemas.resume_batch import ResumeBatchItemOut, ResumeBatchOut
from app.services.resume_uploads import submit_resume_batch

router = APIRouter(prefix="/jobs/{job_id}/resumes", tags=["resumes"])


def _owned_job(db: Session, job_id: int, recruiter_id: int) -> JobPosting:
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.recruiter_id == recruiter_id,
    ).first()
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


def _batch_out(db: Session, batch: ResumeBatch) -> ResumeBatchOut:
    items = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.batch_id == batch.id)
        .order_by(ResumeBatchItem.id)
        .all()
    )
    counts = {
        state: sum(1 for item in items if item.status == state)
        for state in ("queued", "processing", "done", "failed")
    }
    if counts["queued"] or counts["processing"]:
        batch_status = "processing" if counts["processing"] else "queued"
    elif counts["done"]:
        batch_status = "done"
    else:
        batch_status = "failed"
    return ResumeBatchOut(
        batch_id=batch.id,
        status=batch_status,
        total=len(items),
        created_at=batch.created_at,
        **counts,
        results=[
            ResumeBatchItemOut(
                filename=item.filename,
                status=item.status,
                resume_id=item.resume_id,
                failure_reason=item.failure_reason,
            )
            for item in items
        ],
    )


@router.post("/batch", response_model=ResumeBatchOut, status_code=status.HTTP_202_ACCEPTED)
def upload_batch(
    job_id: int,
    files: list[UploadFile] | None = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = _owned_job(db, job_id, current_user.id)
    batch = submit_resume_batch(files or [], job, db)
    return _batch_out(db, batch)


@router.get("/batches/{batch_id}", response_model=ResumeBatchOut)
def get_batch_progress(
    job_id: int,
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _owned_job(db, job_id, current_user.id)
    batch = db.query(ResumeBatch).filter(
        ResumeBatch.id == batch_id,
        ResumeBatch.job_id == job_id,
    ).first()
    if batch is None:
        raise HTTPException(404, "Resume batch not found")
    return _batch_out(db, batch)