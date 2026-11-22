"""Asynchronous resume batch submission and progress polling."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.database import get_db
from app.models.models import ResumeBatch, ResumeBatchItem
from app.schemas.resume_batch import ResumeBatchItemOut, ResumeBatchOut
from app.services.resume_uploads import retry_resume_batch_item, submit_resume_batch

router = APIRouter(prefix="/jobs/{job_id}/resumes", tags=["resumes"])


def _batch_out(
    db: Session,
    batch: ResumeBatch,
    items: list[ResumeBatchItem] | None = None,
) -> ResumeBatchOut:
    if items is None:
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
                item_id=item.id,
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
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    batch = submit_resume_batch(files or [], job, db)
    return _batch_out(db, batch)


@router.post("/batches/{batch_id}/items/{item_id}/retry", response_model=ResumeBatchOut)
def retry_batch_item(
    job_id: int,
    batch_id: str,
    item_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    job = get_job_in_organization(db, job_id, access)
    batch = db.query(ResumeBatch).filter(
        ResumeBatch.id == batch_id,
        ResumeBatch.job_id == job_id,
    ).first()
    if batch is None:
        raise HTTPException(404, "Resume batch not found")
    item = db.query(ResumeBatchItem).filter(
        ResumeBatchItem.id == item_id,
        ResumeBatchItem.batch_id == batch.id,
    ).first()
    if item is None:
        raise HTTPException(404, "Resume batch item not found")
    retry_resume_batch_item(file, item, job, db)
    return _batch_out(db, batch)


@router.get("/batches", response_model=list[ResumeBatchOut])
def list_resume_batches(
    job_id: int,
    limit: int = Query(default=10, ge=1, le=20),
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    batches = (
        db.query(ResumeBatch)
        .filter(ResumeBatch.job_id == job_id)
        .order_by(ResumeBatch.created_at.desc(), ResumeBatch.id.desc())
        .limit(limit)
        .all()
    )
    if not batches:
        return []
    batch_ids = [batch.id for batch in batches]
    all_items = (
        db.query(ResumeBatchItem)
        .filter(ResumeBatchItem.batch_id.in_(batch_ids))
        .order_by(ResumeBatchItem.id)
        .all()
    )
    items_by_batch: dict[str, list[ResumeBatchItem]] = {batch_id: [] for batch_id in batch_ids}
    for item in all_items:
        if item.batch_id in items_by_batch:
            items_by_batch[item.batch_id].append(item)
    return [_batch_out(db, batch, items=items_by_batch[batch.id]) for batch in batches]


@router.get("/batches/{batch_id}", response_model=ResumeBatchOut)
def get_batch_progress(
    job_id: int,
    batch_id: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    batch = db.query(ResumeBatch).filter(
        ResumeBatch.id == batch_id,
        ResumeBatch.job_id == job_id,
    ).first()
    if batch is None:
        raise HTTPException(404, "Resume batch not found")
    return _batch_out(db, batch)