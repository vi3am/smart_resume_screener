from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.models import JobPosting, Organization, OrganizationMembership, User

READ_ROLES = frozenset({"owner", "admin", "recruiter", "viewer"})
JOB_WRITE_ROLES = frozenset({"owner", "admin", "recruiter"})
JOB_DELETE_ROLES = frozenset({"owner", "admin"})
MEMBER_MANAGEMENT_ROLES = frozenset({"owner", "admin"})


@dataclass(frozen=True)
class OrganizationAccess:
    organization: Organization
    membership: OrganizationMembership
    user: User

    @property
    def organization_id(self) -> int:
        return self.organization.id

    @property
    def role(self) -> str:
        return self.membership.role


def _parse_organization_header(raw_header: str | None) -> int | None:
    if raw_header is None:
        return None
    stripped = raw_header.strip()
    if not stripped:
        raise HTTPException(400, "X-Organization-ID header is required")
    try:
        organization_id = int(stripped)
    except ValueError as exc:
        raise HTTPException(400, "X-Organization-ID header must be a positive integer") from exc
    if organization_id <= 0:
        raise HTTPException(400, "X-Organization-ID header must be a positive integer")
    return organization_id


def _resolve_organization_access(
    db: Session,
    current_user: User,
    organization_id: int,
) -> OrganizationAccess:
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .first()
    )
    if organization is None:
        raise HTTPException(404, "Organization not found")
    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
        .first()
    )
    if membership is None:
        raise HTTPException(403, "You are not a member of this organization")
    if organization.status == "suspended":
        raise HTTPException(409, "Organization is suspended")
    return OrganizationAccess(organization, membership, current_user)


def get_organization_access(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    raw_organization_header: str | None = Header(default=None, alias="X-Organization-ID"),
) -> OrganizationAccess:
    organization_id = _parse_organization_header(raw_organization_header)
    if organization_id is None:
        raise HTTPException(400, "X-Organization-ID header is required")
    return _resolve_organization_access(db, current_user, organization_id)


def get_path_organization_access(
    organization_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    raw_organization_header: str | None = Header(default=None, alias="X-Organization-ID"),
) -> OrganizationAccess:
    header_organization_id = _parse_organization_header(raw_organization_header)
    if header_organization_id is not None and header_organization_id != organization_id:
        raise HTTPException(
            400,
            "X-Organization-ID header does not match the organization_id path parameter",
        )
    return _resolve_organization_access(db, current_user, organization_id)


def require_organization_roles(*allowed_roles: str) -> Callable:
    allowed = frozenset(allowed_roles)

    def dependency(
        access: OrganizationAccess = Depends(get_organization_access),
    ) -> OrganizationAccess:
        if access.role not in allowed:
            raise HTTPException(403, "Your organization role does not allow this action")
        return access

    return dependency


def require_path_organization_roles(*allowed_roles: str) -> Callable:
    allowed = frozenset(allowed_roles)

    def dependency(
        access: OrganizationAccess = Depends(get_path_organization_access),
    ) -> OrganizationAccess:
        if access.role not in allowed:
            raise HTTPException(403, "Your organization role does not allow this action")
        return access

    return dependency


def require_organization_member(
    organization_id: int,
    access: OrganizationAccess,
) -> None:
    if access.organization_id != organization_id:
        raise HTTPException(404, "Organization not found")


def get_job_in_organization(
    db: Session,
    job_id: int,
    access: OrganizationAccess,
) -> JobPosting:
    job = db.query(JobPosting).filter(
        JobPosting.id == job_id,
        JobPosting.organization_id == access.organization_id,
    ).first()
    if job is None:
        raise HTTPException(404, "Job not found")
    return job
