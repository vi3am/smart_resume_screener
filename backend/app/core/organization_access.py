from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header, HTTPException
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


def get_organization_access(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    organization_header_id: int | None = Header(default=None, alias="X-Organization-ID"),
) -> OrganizationAccess:
    query = db.query(OrganizationMembership).filter(
        OrganizationMembership.user_id == current_user.id
    )
    if organization_header_id is not None:
        query = query.filter(
            OrganizationMembership.organization_id == organization_header_id
        )
    membership = query.order_by(OrganizationMembership.id).first()
    if membership is None:
        raise HTTPException(403, "You are not a member of this organization")
    organization = db.query(Organization).filter(
        Organization.id == membership.organization_id
    ).first()
    if organization is None:
        raise HTTPException(403, "Organization is unavailable")
    return OrganizationAccess(organization, membership, current_user)


def require_organization_roles(*allowed_roles: str) -> Callable:
    allowed = frozenset(allowed_roles)

    def dependency(
        access: OrganizationAccess = Depends(get_organization_access),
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
