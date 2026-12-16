from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user, require_platform_admin
from app.core.security import normalize_email
from app.core.organization_access import (
    MEMBER_MANAGEMENT_ROLES,
    OrganizationAccess,
    get_path_organization_access,
    require_path_organization_roles,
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
    InvitePreviewOut,
    InvitePreviewRequest,
    InviteRevokeOut,
    LeaveOrganizationOut,
    MemberOut,
    OrganizationCreate,
    OrganizationDeleteOut,
    OrganizationDeleteRequest,
    OrganizationOut,
    OrganizationQuotaOut,
    OrganizationStatusOut,
    OrganizationUpdate,
    OwnershipRecoveryOut,
    OwnershipRecoveryRequest,
    OwnershipTransferOut,
    OwnershipTransferRequest,
    PendingInviteOut,
)
from app.services.email import send_invitation_email
from app.services.organization_lifecycle import (
    delete_organization_as_owner,
    delete_organization_as_platform_admin,
    get_organization_status,
    reactivate_organization,
    recover_organization_ownership,
    revoke_invitation_as_platform_admin,
    suspend_organization,
    update_organization_as_owner,
    update_organization_as_platform_admin,
)
from app.services.quotas import (
    enforce_user_organization_ownership_limit,
    get_user_organization_quota,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _require_path_organization(
    organization_id: int,
    access: OrganizationAccess,
) -> None:
    if access.organization_id != organization_id:
        raise HTTPException(404, "Organization not found")


def _lock_organization_for_membership_change(
    db: Session,
    organization_id: int,
    caller_user_id: int | None = None,
) -> Organization:
    """Acquire the canonical Organization row lock and verify caller & active org status.

    Canonical lock order across organization lifecycle, membership, and
    invitation operations:
      1. Organization (FOR UPDATE)
      2. OrganizationInvitation (FOR UPDATE), when mutating a specific invite
      3. OrganizationMembership / User (FOR SHARE) reads and writes
    """
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .with_for_update()
        .first()
    )
    if organization is None:
        raise HTTPException(404, "Organization not found")
    # Discard pre-lock ORM state so subsequent reads reflect the latest committed rows.
    db.expire_all()
    if caller_user_id is not None:
        caller = (
            db.query(User)
            .populate_existing()
            .filter(User.id == caller_user_id)
            .with_for_update(read=True)
            .first()
        )
        if caller is None or not caller.is_active:
            raise HTTPException(401, "Could not validate credentials")
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .one()
    )
    if organization.status == "suspended":
        raise HTTPException(409, "Organization is suspended")
    return organization


@router.get("/quota", response_model=OrganizationQuotaOut)
def get_organization_quota(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_user_organization_quota(db, current_user)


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
            status=organization.status,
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
    if payload.owner_email is not None:
        if current_user.is_platform_admin is not True:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only platform administrators can assign an initial owner by email",
            )
        owner_email = normalize_email(payload.owner_email)
        initial_owner = (
            db.query(User)
            .populate_existing()
            .filter(func.lower(User.email) == owner_email)
            .with_for_update()
            .first()
        )
        if initial_owner is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Initial owner user not found",
            )
        if not initial_owner.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Initial owner user must be active",
            )
        enforce_user_organization_ownership_limit(db, initial_owner, is_self=False)
    else:
        initial_owner = (
            db.query(User)
            .populate_existing()
            .filter(User.id == current_user.id)
            .with_for_update()
            .first()
        )
        if initial_owner is None or not initial_owner.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
            )
        enforce_user_organization_ownership_limit(db, initial_owner, is_self=True)

    organization = Organization(
        name=payload.name.strip(),
        created_by=current_user.id,
    )
    try:
        db.add(organization)
        db.flush()
        membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=initial_owner.id,
            role="owner",
        )
        db.add(membership)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(organization)
    return OrganizationOut(
        id=organization.id,
        name=organization.name,
        role=membership.role,
        status=organization.status,
        created_at=organization.created_at,
    )


@router.patch("/{organization_id}", response_model=OrganizationOut)
def update_organization_endpoint(
    organization_id: int,
    payload: OrganizationUpdate,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_path_organization_roles("owner")),
):
    _require_path_organization(organization_id, access)
    return update_organization_as_owner(db, organization_id, payload.name, access.user)


@router.delete("/{organization_id}", response_model=OrganizationDeleteOut)
def delete_organization_endpoint(
    organization_id: int,
    payload: OrganizationDeleteRequest,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_path_organization_roles("owner")),
):
    _require_path_organization(organization_id, access)
    return delete_organization_as_owner(db, organization_id, payload.confirm_name, access.user)


@router.get("/{organization_id}/members", response_model=list[MemberOut])
def list_members(
    organization_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(get_path_organization_access),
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
        require_path_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    caller_user_id = access.user.id

    organization = _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    caller_membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if caller_membership is None or caller_membership.role not in MEMBER_MANAGEMENT_ROLES:
        raise HTTPException(403, "Your organization role does not allow this action")
    if caller_membership.role == "admin" and payload.role == "admin":
        raise HTTPException(403, "Only an owner can invite organization admins")

    email = normalize_email(str(payload.email))
    existing_user = db.query(User).filter(func.lower(User.email) == email).first()
    if existing_user and db.query(OrganizationMembership.id).filter(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == existing_user.id,
    ).first():
        raise HTTPException(409, "This user is already an organization member")

    now = datetime.now(timezone.utc)
    # Transition any expired pending invitations for this (org, email) so they
    # no longer block a replacement under uq_org_invitation_pending_email.
    db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == organization_id,
        func.lower(OrganizationInvitation.email) == email,
        OrganizationInvitation.status == "pending",
        OrganizationInvitation.expires_at <= now,
    ).update({OrganizationInvitation.status: "expired"}, synchronize_session=False)

    pending = db.query(OrganizationInvitation.id).filter(
        OrganizationInvitation.organization_id == organization_id,
        func.lower(OrganizationInvitation.email) == email,
        OrganizationInvitation.status == "pending",
    ).first()
    if pending:
        db.commit()
        raise HTTPException(409, "An active invitation already exists for this email")

    raw_token = secrets.token_urlsafe(36)
    invitation = OrganizationInvitation(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        email=email,
        role=payload.role,
        status="pending",
        token_hash=_token_hash(raw_token),
        invited_by=caller_user_id,
        expires_at=now + timedelta(days=settings.INVITE_DAYS),
    )
    invite_id = invitation.id
    invite_email = invitation.email
    invite_role = invitation.role
    invite_expires_at = invitation.expires_at
    org_name = organization.name
    inviter_name = access.user.full_name or access.user.email
    db.add(invitation)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "An active invitation already exists for this email") from exc

    invite_url = f"{settings.frontend_base_url}/invitations/accept?token={raw_token}"
    email_sent = send_invitation_email(
        to_email=invite_email,
        organization_name=org_name,
        role=invite_role,
        invite_url=invite_url,
        inviter_name=inviter_name,
        expires_days=settings.INVITE_DAYS,
    )
    return InviteOut(
        id=invite_id,
        email=invite_email,
        role=invite_role,
        token=raw_token,
        expires_at=invite_expires_at,
        email_sent=email_sent,
    )


@router.get("/{organization_id}/invitations", response_model=list[PendingInviteOut])
def list_invitations(
    organization_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_path_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    return db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == organization_id,
        OrganizationInvitation.status == "pending",
        OrganizationInvitation.accepted_at.is_(None),
        OrganizationInvitation.revoked_at.is_(None),
        OrganizationInvitation.expires_at > datetime.now(timezone.utc),
    ).order_by(OrganizationInvitation.created_at.desc()).all()


@router.delete("/{organization_id}/invitations/{invitation_id}", response_model=InviteRevokeOut)
def revoke_invitation(
    organization_id: int,
    invitation_id: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_path_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    caller_user_id = access.user.id

    # Lock order: 1. Organization (active check + expire_all), 2. OrganizationInvitation.
    _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    caller_membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if caller_membership is None or caller_membership.role not in MEMBER_MANAGEMENT_ROLES:
        raise HTTPException(403, "Your organization role does not allow this action")

    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.id == invitation_id,
        OrganizationInvitation.organization_id == organization_id,
    ).with_for_update().first()
    if invitation is None:
        raise HTTPException(404, "Invitation not found")
    if caller_membership.role == "admin" and invitation.role == "admin":
        raise HTTPException(403, "Only an owner can revoke organization admin invitations")
    if invitation.status == "accepted" or invitation.accepted_at is not None:
        raise HTTPException(409, "Invitation has already been accepted")
    if invitation.status == "revoked" or invitation.revoked_at is not None:
        raise HTTPException(409, "Invitation has already been revoked")

    now = datetime.now(timezone.utc)
    if invitation.status == "expired" or invitation.expires_at <= now:
        if invitation.status == "pending":
            invitation.status = "expired"
            db.commit()
        raise HTTPException(409, "Invitation has expired")

    invitation.status = "revoked"
    invitation.revoked_at = now
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return InviteRevokeOut(
        id=invitation.id,
        status="revoked",
        revoked_at=invitation.revoked_at,
        revoked=True,
        deleted=True,
    )


@router.post("/invitations/preview", response_model=InvitePreviewOut)
def preview_invitation(
    payload: InvitePreviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    row = (
        db.query(OrganizationInvitation, Organization)
        .join(Organization, Organization.id == OrganizationInvitation.organization_id)
        .filter(OrganizationInvitation.token_hash == _token_hash(payload.token))
        .first()
    )
    now = datetime.now(timezone.utc)
    if row is None:
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")
    invitation, organization = row
    if (
        invitation.status != "pending"
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
    ):
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")
    if normalize_email(invitation.email) != normalize_email(current_user.email):
        raise HTTPException(403, "Sign in with the email address that received this invitation")
    if not settings.allow_unverified_register and current_user.email_verified_at is None:
        raise HTTPException(403, "Verify your email address before accepting an organization invitation")
    return InvitePreviewOut(
        organization_name=organization.name,
        organization_status=organization.status,
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
        valid=organization.status == "active",
    )


@router.post("/invitations/accept")
def accept_invitation(
    payload: InviteAccept,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    caller_user_id = current_user.id
    token_hash = _token_hash(payload.token)

    # Preliminary unlocked locator read only; all authorization and lifecycle checks
    # are revalidated after acquiring locks in canonical order:
    #   1. Organization (FOR UPDATE) -> 2. OrganizationInvitation (FOR UPDATE).
    locator = (
        db.query(OrganizationInvitation.id, OrganizationInvitation.organization_id)
        .filter(OrganizationInvitation.token_hash == token_hash)
        .first()
    )
    if locator is None:
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")
    invitation_id, organization_id = locator

    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .with_for_update()
        .first()
    )
    if organization is None:
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")
    db.expire_all()
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .first()
    )
    if organization is None:
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")

    invitation = (
        db.query(OrganizationInvitation)
        .filter(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.token_hash == token_hash,
        )
        .with_for_update()
        .first()
    )
    now = datetime.now(timezone.utc)
    if (
        invitation is None
        or invitation.status != "pending"
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
    ):
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")
    if invitation.expires_at <= now:
        invitation.status = "expired"
        db.commit()
        raise HTTPException(400, "Invitation is invalid, expired, revoked, or already used")

    caller_user = db.query(User).filter(User.id == caller_user_id).first()
    if caller_user is None or not caller_user.is_active:
        raise HTTPException(401, "Could not validate credentials")
    if normalize_email(invitation.email) != normalize_email(caller_user.email):
        raise HTTPException(403, "Sign in with the email address that received this invitation")
    if not settings.allow_unverified_register and caller_user.email_verified_at is None:
        raise HTTPException(403, "Verify your email address before accepting an organization invitation")
    if organization.status == "suspended":
        raise HTTPException(409, "Organization is suspended")
    if db.query(OrganizationMembership.id).filter(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == caller_user_id,
    ).first():
        raise HTTPException(409, "You are already a member of this organization")

    membership = OrganizationMembership(
        organization_id=organization_id,
        user_id=caller_user_id,
        role=invitation.role,
    )
    invitation.status = "accepted"
    invitation.accepted_at = now
    db.add(membership)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This invitation has already been accepted") from exc
    return {
        "organization_id": organization_id,
        "role": membership.role,
    }


@router.post(
    "/{organization_id}/transfer-ownership",
    response_model=OwnershipTransferOut,
)
def transfer_ownership(
    organization_id: int,
    payload: OwnershipTransferRequest,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(require_path_organization_roles("owner")),
):
    _require_path_organization(organization_id, access)
    caller_user_id = access.user.id

    _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    caller_membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if caller_membership is None or caller_membership.role != "owner":
        raise HTTPException(403, "Only the organization owner can transfer ownership")

    if payload.new_owner_user_id == caller_user_id:
        raise HTTPException(400, "You are already the owner of this organization")

    target_row = (
        db.query(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == payload.new_owner_user_id,
        )
        .first()
    )
    if target_row is None:
        raise HTTPException(404, "Target user is not a member of this organization")
    target_membership, target_user = target_row
    if not target_user.is_active:
        raise HTTPException(400, "Target user must be active to receive organization ownership")
    if target_membership.role == "owner":
        raise HTTPException(400, "Target user is already the owner of this organization")

    locked_target_user = (
        db.query(User)
        .populate_existing()
        .filter(User.id == target_user.id)
        .with_for_update()
        .first()
    )
    if locked_target_user is None or not locked_target_user.is_active:
        raise HTTPException(400, "Target user must be active to receive organization ownership")
    enforce_user_organization_ownership_limit(db, locked_target_user, is_self=False)

    try:
        # Demote current owner and flush before promoting target so uq_org_single_owner holds
        # at every point within the single atomic transaction.
        caller_membership.role = "admin"
        db.flush()
        target_membership.role = "owner"
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return OwnershipTransferOut(
        organization_id=organization_id,
        previous_owner_user_id=caller_user_id,
        previous_owner_role="admin",
        new_owner_user_id=locked_target_user.id,
        new_owner_role="owner",
    )


@router.delete("/{organization_id}/leave", response_model=LeaveOrganizationOut)
def leave_organization(
    organization_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(get_path_organization_access),
):
    _require_path_organization(organization_id, access)
    caller_user_id = access.user.id

    _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if membership is None:
        raise HTTPException(404, "Organization membership not found")
    if membership.role == "owner":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Transfer organization ownership before leaving the organization",
        )

    try:
        db.delete(membership)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return LeaveOrganizationOut(organization_id=organization_id, left=True)


@router.patch("/{organization_id}/members/{membership_id}", response_model=MemberOut)
def update_member_role(
    organization_id: int,
    membership_id: int,
    role: str,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_path_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    if role not in {"admin", "recruiter", "viewer"}:
        raise HTTPException(422, "Role must be admin, recruiter, or viewer")

    caller_user_id = access.user.id
    _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    caller_membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if caller_membership is None or caller_membership.role not in MEMBER_MANAGEMENT_ROLES:
        raise HTTPException(403, "Your organization role does not allow this action")

    membership = db.query(OrganizationMembership).filter(
        OrganizationMembership.id == membership_id,
        OrganizationMembership.organization_id == organization_id,
    ).first()
    if membership is None:
        raise HTTPException(404, "Organization member not found")
    if membership.role == "owner":
        raise HTTPException(400, "The organization owner role cannot be changed")
    if membership.user_id == caller_user_id:
        raise HTTPException(400, "You cannot change your own organization role")
    if caller_membership.role == "admin" and role == "admin":
        raise HTTPException(403, "Only an owner can assign the admin role")
    if caller_membership.role == "admin" and membership.role == "admin":
        raise HTTPException(403, "Admins cannot change another admin's role")

    try:
        membership.role = role
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(membership)
    user = db.query(User).filter(User.id == membership.user_id).first()
    return MemberOut(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        is_self=user.id == caller_user_id,
        created_at=membership.created_at,
    )


@router.delete("/{organization_id}/members/{membership_id}")
def remove_member(
    organization_id: int,
    membership_id: int,
    db: Session = Depends(get_db),
    access: OrganizationAccess = Depends(
        require_path_organization_roles(*MEMBER_MANAGEMENT_ROLES)
    ),
):
    _require_path_organization(organization_id, access)
    caller_user_id = access.user.id
    _lock_organization_for_membership_change(db, organization_id, caller_user_id)

    caller_membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == caller_user_id,
        )
        .first()
    )
    if caller_membership is None or caller_membership.role not in MEMBER_MANAGEMENT_ROLES:
        raise HTTPException(403, "Your organization role does not allow this action")

    membership = db.query(OrganizationMembership).filter(
        OrganizationMembership.id == membership_id,
        OrganizationMembership.organization_id == organization_id,
    ).first()
    if membership is None:
        raise HTTPException(404, "Organization member not found")
    if membership.role == "owner":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Transfer organization ownership before removing the owner",
        )
    if membership.user_id == caller_user_id:
        raise HTTPException(400, "Use a different organization owner or admin to remove your membership")
    if caller_membership.role == "admin" and membership.role == "admin":
        raise HTTPException(403, "Admins cannot remove another admin")
    try:
        db.delete(membership)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return {"deleted": True}


@router.get("/{organization_id}/status", response_model=OrganizationStatusOut)
def get_organization_lifecycle_status(
    organization_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return get_organization_status(db, organization_id, current_admin)


@router.post("/{organization_id}/suspend", response_model=OrganizationStatusOut)
def suspend_organization_endpoint(
    organization_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return suspend_organization(db, organization_id, current_admin)


@router.post("/{organization_id}/reactivate", response_model=OrganizationStatusOut)
def reactivate_organization_endpoint(
    organization_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return reactivate_organization(db, organization_id, current_admin)


@router.post(
    "/{organization_id}/recover-ownership",
    response_model=OwnershipRecoveryOut,
)
def recover_ownership_endpoint(
    organization_id: int,
    payload: OwnershipRecoveryRequest,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return recover_organization_ownership(
        db,
        organization_id,
        payload.new_owner_user_id,
        payload.reason,
        current_admin,
    )


@router.delete(
    "/{organization_id}/admin/invitations/{invitation_id}",
    response_model=InviteRevokeOut,
)
def admin_revoke_invitation_endpoint(
    organization_id: int,
    invitation_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return revoke_invitation_as_platform_admin(db, organization_id, invitation_id, current_admin)


@router.patch(
    "/{organization_id}/admin",
    response_model=OrganizationStatusOut,
)
def admin_update_organization_endpoint(
    organization_id: int,
    payload: OrganizationUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return update_organization_as_platform_admin(
        db,
        organization_id,
        payload.name,
        current_admin,
    )


@router.delete(
    "/{organization_id}/admin",
    response_model=OrganizationDeleteOut,
)
def admin_delete_organization_endpoint(
    organization_id: int,
    payload: OrganizationDeleteRequest,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return delete_organization_as_platform_admin(
        db,
        organization_id,
        payload.confirm_name,
        current_admin,
    )
