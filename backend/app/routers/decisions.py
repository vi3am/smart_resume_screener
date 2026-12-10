from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.organization_access import (
    JOB_WRITE_ROLES,
    READ_ROLES,
    OrganizationAccess,
    get_job_in_organization,
    require_organization_roles,
)
from app.database import get_db
from app.models.models import CandidateDecision, Resume, User
from app.schemas.decision import CandidateDecisionOut, CandidateDecisionUpsert

router = APIRouter(prefix="/jobs/{job_id}", tags=["decisions"])


def _decision_out(decision: CandidateDecision, updater: User | None) -> CandidateDecisionOut:
    updated_by_name = None
    if updater is not None:
        updated_by_name = (updater.full_name or "").strip() or updater.email
    return CandidateDecisionOut(
        id=decision.id,
        job_id=decision.job_id,
        resume_id=decision.resume_id,
        stage=decision.stage,
        notes=decision.notes,
        updated_by=decision.updated_by,
        updated_by_name=updated_by_name,
        created_at=decision.created_at,
        updated_at=decision.updated_at,
    )


@router.get("/decisions/", response_model=list[CandidateDecisionOut])
def list_job_decisions(
    job_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*READ_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    rows = (
        db.query(CandidateDecision, User)
        .outerjoin(User, User.id == CandidateDecision.updated_by)
        .filter(CandidateDecision.job_id == job_id)
        .order_by(CandidateDecision.updated_at.desc(), CandidateDecision.id.desc())
        .all()
    )
    return [_decision_out(decision, updater) for decision, updater in rows]


@router.put("/resumes/{resume_id}/decision", response_model=CandidateDecisionOut)
def upsert_candidate_decision(
    job_id: int,
    resume_id: int,
    payload: CandidateDecisionUpsert,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_organization_roles(*JOB_WRITE_ROLES)),
):
    get_job_in_organization(db, job_id, access)
    resume = (
        db.query(Resume.id)
        .filter(Resume.id == resume_id, Resume.job_id == job_id)
        .first()
    )
    if resume is None:
        raise HTTPException(404, "Resume not found")

    stmt = (
        pg_insert(CandidateDecision)
        .values(
            job_id=job_id,
            resume_id=resume_id,
            stage=payload.stage,
            notes=payload.notes,
            updated_by=access.user.id,
        )
        .on_conflict_do_update(
            constraint="uq_candidate_decision_job_resume",
            set_={
                "stage": payload.stage,
                "notes": payload.notes,
                "updated_by": access.user.id,
                "updated_at": func.now(),
            },
        )
        .returning(CandidateDecision.id)
    )
    decision_id = db.execute(stmt).scalar_one()
    db.commit()
    decision = (
        db.query(CandidateDecision)
        .filter(CandidateDecision.id == decision_id)
        .one()
    )
    return _decision_out(decision, access.user)
