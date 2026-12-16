"""Shared quota counting and atomic enforcement for organizations and job descriptions."""
from fastapi import HTTPException, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.organization_access import JOB_WRITE_ROLES
from app.models.models import JobPosting, OrganizationMembership, User
from app.schemas.job import JobQuotaOut
from app.schemas.organization import OrganizationQuotaOut


def count_user_owned_organizations(db: Session, user_id: int) -> int:
    """Return the number of organizations (active or suspended) owned by user_id."""
    count = (
        db.query(func.count(OrganizationMembership.id))
        .filter(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role == "owner",
        )
        .scalar()
    )
    return int(count or 0)


def enforce_user_organization_ownership_limit(
    db: Session,
    target_user: User,
    *,
    is_self: bool = True,
) -> None:
    """Enforce the per-user owned organization limit for regular users.

    Caller MUST already hold an exclusive ``FOR UPDATE`` row lock on ``target_user``
    so concurrent creation, assignment, or ownership transfers are serialized.
    Platform Administrators remain exempt from the ownership limit.
    """
    if target_user.is_platform_admin is True:
        return

    owned_count = count_user_owned_organizations(db, target_user.id)
    max_owned = settings.USER_MAX_OWNED_ORGANIZATIONS
    if owned_count >= max_owned:
        unit = "organization" if max_owned == 1 else "organizations"
        if is_self:
            detail = (
                f"Organization ownership limit reached ({max_owned} {unit} maximum per user). "
                "Delete or transfer ownership of an existing organization to create a new one."
            )
        else:
            detail = (
                f"Target user has reached the organization ownership limit "
                f"({max_owned} {unit} maximum per regular user)."
            )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def get_user_organization_quota(db: Session, user: User) -> OrganizationQuotaOut:
    """Return the live organization ownership quota summary for the given user."""
    owned_count = count_user_owned_organizations(db, user.id)
    max_owned = settings.USER_MAX_OWNED_ORGANIZATIONS
    is_exempt = user.is_platform_admin is True
    remaining = None if is_exempt else max(0, max_owned - owned_count)
    can_create = True if is_exempt else owned_count < max_owned
    return OrganizationQuotaOut(
        owned_count=owned_count,
        max_owned=max_owned,
        remaining=remaining,
        is_exempt=is_exempt,
        can_create=can_create,
    )


def count_organization_jobs(db: Session, organization_id: int) -> tuple[int, int, int]:
    """Return (total_count, active_count, archived_count) of jobs in organization_id."""
    row = (
        db.query(
            func.count(JobPosting.id),
            func.coalesce(
                func.sum(case((JobPosting.is_archived.is_(False), 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((JobPosting.is_archived.is_(True), 1), else_=0)),
                0,
            ),
        )
        .filter(JobPosting.organization_id == organization_id)
        .one()
    )
    return int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)


def enforce_organization_job_limit(db: Session, organization_id: int) -> None:
    """Enforce the per-organization job description limit (active + archived).

    Caller MUST already hold an exclusive ``FOR UPDATE`` row lock on the parent
    ``Organization`` row so concurrent job creations across Owner, Admin, and
    Recruiter members are serialized. Platform Administrators are not exempt.
    """
    used_count, _, _ = count_organization_jobs(db, organization_id)
    max_jobs = settings.ORG_MAX_JOBS
    if used_count >= max_jobs:
        unit = "job description" if max_jobs == 1 else "job descriptions"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Job description limit reached ({max_jobs} {unit} maximum per organization). "
                "Delete an existing job to create a new one."
            ),
        )


def get_organization_job_quota(db: Session, organization_id: int, role: str) -> JobQuotaOut:
    """Return the live job description quota summary for an organization and caller role."""
    used_count, active_count, archived_count = count_organization_jobs(db, organization_id)
    max_jobs = settings.ORG_MAX_JOBS
    remaining = max(0, max_jobs - used_count)
    can_create = (role in JOB_WRITE_ROLES) and (used_count < max_jobs)
    return JobQuotaOut(
        used_count=used_count,
        active_count=active_count,
        archived_count=archived_count,
        max_jobs=max_jobs,
        remaining=remaining,
        can_create=can_create,
    )
