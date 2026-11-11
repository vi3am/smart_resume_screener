from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.organization_access import (
    MEMBER_MANAGEMENT_ROLES,
    OrganizationAccess,
    get_organization_access,
    require_organization_roles,
)
from app.database import get_db
from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from app.schemas.organization import (
    InviteAccept,
    InviteCreate,
    InviteOut,
    MemberOut,
    OrganizationCreate,
    OrganizationOut,
    PendingInviteOut,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])
INVITE_DAYS = 7


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _require_path_organization(
    organization_id: int,
    access: OrganizationAccess,
) -> None:
    if access.organization_id != organization_id:
        raise HTTPException(404, "Organization not found")


@router.get("/", response_model=list[OrganizationOut])
def list_organizations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(Organization, OrganizationMembership.role)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .filter(OrganizationMembership.user_id == current_user.id)
        .order_by(OrganizationMembership.id)
        .all()
    )
    return [
        OrganizationOut(
            id=organization.id,
            name=organization.name,
            role=role,
            created_at=organization.created_at,
        )
        for organization, role in rows
    ]


@router.post("/", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    organization = Organization(
        name=payload.name.strip(),
        created_by=current_user.id,
    )
    db.add(organization)
    db.flush()
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(membership)
    db.commit()
    db.refresh(organization)
    return OrganizationOut(
        id=organization.id,
        name=organization.name,
        role=membership.role,
        created_at=organization.created_at,
    )


@router.get("/{organization_id}/members", response_model=list[MemberOut])
def list_members(
    organization_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(get_organization_access),
):
    _require_path_organization(organization_id, access)
    rows = (
        db.query(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .filter(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.id)
        .all()
    )
    return [
        MemberOut(
            id=membership.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=membership.role,
            is_self=user.id == access.user.id,
            created_at=membership.created_at,
        )
        for membership, user in rows
    ]


@router.post("/{organization_id}/invitations", response_model=InviteOut, status_code=201)
def create_invitation(
    organization_id: int,
    payload: InviteCreate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    if access.role == "admin" and payload.role == "admin":
        raise HTTPException(403, "Only an owner can invite organization admins")

    email = str(payload.email).casefold()
    existing_user = db.query(User).filter(User.email.ilike(email)).first()
    if existing_user and db.query(OrganizationMembership.id).filter(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == existing_user.id,
    ).first():
        raise HTTPException(409, "This user is already an organization member")

    pending = db.query(OrganizationInvitation.id).filter(
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.email == email,
        OrganizationInvitation.accepted_at.is_(None),
        OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).first()
    if pending:
        raise HTTPException(409, "An active invitation already exists for this email")

    raw_token = secrets.token_urlsafe(36)
    invitation = OrganizationInvitation(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        email=email,
        role=payload.role,
        token_hash=_token_hash(raw_token),
        invited_by=access.user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=INVITE_DAYS),
    )
    db.add(invitation)
    db.commit()
    return InviteOut(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        token=raw_token,
        expires_at=invitation.expires_at,
    )


@router.get("/{organization_id}/invitations", response_model=list[PendingInviteOut])
def list_invitations(
    organization_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    return db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.accepted_at.is_(None),
        OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).order_by(OrganizationInvitation.created_at.desc()).all()


@router.delete("/{organization_id}/invitations/{invitation_id}")
def revoke_invitation(
    organization_id: int,
    invitation_id: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.id == invitation_id,
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.accepted_at.is_(None),
    ).first()
    if invitation is None:
        raise HTTPException(404, "Invitation not found")
    db.delete(invitation)
    db.commit()
    return {"deleted": True}


@router.post("/invitations/accept")
def accept_invitation(
    payload: InviteAccept,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.token_hash == _token_hash(payload.token)
    ).with_for_update().first()
    now = datetime.now(timezone.utc)
    if invitation is None or invitation.accepted_at is not None or invitation.expires_at <= now:
        raise HTTPException(400, "Invitation is invalid, expired, or already used")
    if invitation.email.casefold() != current_user.email.casefold():
        raise HTTPException(403, "Sign in with the email address that received this invitation")
    if db.query(OrganizationMembership.id).filter(
        OrganizationMembership.organization_id == invitation.organization_id,
        OrganizationMembership.user_id == current_user.id,
    ).first():
        raise HTTPException(409, "You are already a member of this organization")

    membership = OrganizationMembership(
        organization_id=invitation.organization_id,
        user_id=current_user.id,
        role=invitation.role,
    )
    invitation.accepted_at = now
    db.add(membership)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This invitation has already been accepted") from exc
    return {
        "organization_id": invitation.organization_id,
        "role": membership.role,
    }


@router.patch("/{organization_id}/members/{membership_id}", response_model=MemberOut)
def update_member_role(
    organization_id: int,
    membership_id: int,
    role: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    if role not in {"admin", "recruiter", "viewer"}:
        raise HTTPException(422, "Role must be admin, recruiter, or viewer")
    if access.role == "admin" and role == "admin":
        raise HTTPException(403, "Only an owner can assign the admin role")
    membership = db.query(OrganizationMembership).filter(
        OrganizationMembership.id == membership_id,
        OrganizationMembership.organization_id == organization_id,
    ).first()
    if membership is None:
        raise HTTPException(404, "Organization member not found")
    if membership.role == "owner":
        raise HTTPException(400, "The organization owner role cannot be changed")
    if access.role == "admin" and membership.role == "admin":
        raise HTTPException(403, "Admins cannot change another admin's role")
    if membership.user_id == access.user.id:
        raise HTTPException(400, "You cannot change your own organization role")

    membership.role = role
    db.commit()
    db.refresh(membership)
    user = db.query(User).filter(User.id == membership.user_id).first()
    return MemberOut(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        is_self=user.id == access.user.id,
        created_at=membership.created_at,
    )


@router.delete("/{organization_id}/members/{membership_id}")
def remove_member(
    organization_id: int,
    membership_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    membership = db.query(OrganizationMembership).filter(
        OrganizationMembership.id == membership_id,
        OrganizationMembership.organization_id == organization_id,
    ).first()
    if membership is None:
        raise HTTPException(404, "Organization member not found")
    if membership.role == "owner":
        raise HTTPException(400, "Transfer organization ownership before removing the owner")
    if access.role == "admin" and membership.role == "admin":
        raise HTTPException(403, "Admins cannot remove another admin")
    if membership.user_id == access.user.id:
        raise HTTPException(400, "Use a different organization owner or admin to remove your membership")
    db.delete(membership)
    db.commit()
    return {"deleted": True}
