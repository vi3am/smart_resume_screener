"""Domain service for Platform Admin organization lifecycle and ownership recovery."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationOwnershipRecovery,
    User,
)
from app.schemas.organization import (
    InviteRevokeOut,
    OrganizationStatusOut,
    OwnershipRecoveryOut,
)


def _require_active_platform_admin(actor: User | None) -> int:
    if actor is None or actor.is_active is not True:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Could not validate credentials",
        )
    if actor.is_platform_admin is not True:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Platform administrator privileges are required",
        )
    return actor.id


def _reload_active_platform_admin(db: Session, actor_id: int) -> int:
    fresh_actor = db.query(User).filter(User.id == actor_id).first()
    return _require_active_platform_admin(fresh_actor)


def _lock_organization(db: Session, organization_id: int) -> Organization:
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .with_for_update()
        .first()
    )
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    # Discard pre-lock ORM state so subsequent queries see committed rows.
    db.expire_all()
    return db.query(Organization).filter(Organization.id == organization_id).one()


def _current_owner_pair(
    db: Session,
    organization_id: int,
) -> tuple[OrganizationMembership, User] | None:
    return (
        db.query(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == "owner",
        )
        .first()
    )


def _build_status_out(db: Session, organization: Organization) -> OrganizationStatusOut:
    owner_pair = _current_owner_pair(db, organization.id)
    owner_user = owner_pair[1] if owner_pair is not None else None
    return OrganizationStatusOut(
        id=organization.id,
        name=organization.name,
        status=organization.status,
        suspended_at=organization.suspended_at,
        suspended_by=organization.suspended_by,
        reactivated_at=organization.reactivated_at,
        reactivated_by=organization.reactivated_by,
        current_owner_user_id=owner_user.id if owner_user is not None else None,
        current_owner_is_active=owner_user.is_active if owner_user is not None else None,
        created_at=organization.created_at,
    )


def get_organization_status(
    db: Session,
    organization_id: int,
    actor: User,
) -> OrganizationStatusOut:
    actor_id = _require_active_platform_admin(actor)
    _reload_active_platform_admin(db, actor_id)
    organization = db.query(Organization).filter(Organization.id == organization_id).first()
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return _build_status_out(db, organization)


def suspend_organization(
    db: Session,
    organization_id: int,
    actor: User,
) -> OrganizationStatusOut:
    actor_id = _require_active_platform_admin(actor)
    organization = _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)
    if organization.status == "suspended":
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is already suspended")

    organization.status = "suspended"
    organization.suspended_at = datetime.now(timezone.utc)
    organization.suspended_by = actor_id
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(organization)
    return _build_status_out(db, organization)


def reactivate_organization(
    db: Session,
    organization_id: int,
    actor: User,
) -> OrganizationStatusOut:
    actor_id = _require_active_platform_admin(actor)
    organization = _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)
    if organization.status == "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is already active")

    organization.status = "active"
    organization.suspended_at = None
    organization.suspended_by = None
    organization.reactivated_at = datetime.now(timezone.utc)
    organization.reactivated_by = actor_id
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(organization)
    return _build_status_out(db, organization)


def _validate_recovery_target(
    db: Session,
    organization_id: int,
    current_owner_user_id: int,
    new_owner_user_id: int,
) -> tuple[OrganizationMembership, User]:
    if new_owner_user_id == current_owner_user_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Target user is already the owner of this organization",
        )
    target_pair = (
        db.query(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == new_owner_user_id,
        )
        .first()
    )
    if target_pair is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Target user is not a member of this organization",
        )
    target_membership, target_user = target_pair
    if not target_user.is_active:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Target user must be active to receive organization ownership",
        )
    return target_membership, target_user


def recover_organization_ownership(
    db: Session,
    organization_id: int,
    new_owner_user_id: int,
    reason: str | None,
    actor: User,
) -> OwnershipRecoveryOut:
    actor_id = _require_active_platform_admin(actor)
    _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)

    owner_pair = _current_owner_pair(db, organization_id)
    if owner_pair is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Organization has no current owner membership to recover",
        )
    current_owner_membership, current_owner_user = owner_pair
    if current_owner_user.is_active:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Current organization owner is active; use standard ownership transfer",
        )

    target_membership, target_user = _validate_recovery_target(
        db, organization_id, current_owner_user.id, new_owner_user_id
    )

    audit = OrganizationOwnershipRecovery(
        organization_id=organization_id,
        previous_owner_user_id=current_owner_user.id,
        new_owner_user_id=target_user.id,
        recovered_by=actor_id,
        reason=reason,
        recovered_at=datetime.now(timezone.utc),
    )
    try:
        # Preserve inactive owner membership as admin and flush before promoting target
        # so uq_org_single_owner remains satisfied throughout the atomic transaction.
        current_owner_membership.role = "admin"
        db.flush()
        target_membership.role = "owner"
        db.add(audit)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(audit)

    return OwnershipRecoveryOut(
        id=audit.id,
        organization_id=audit.organization_id,
        previous_owner_user_id=audit.previous_owner_user_id,
        previous_owner_role="admin",
        new_owner_user_id=audit.new_owner_user_id,
        new_owner_role="owner",
        recovered_by=audit.recovered_by,
        reason=audit.reason,
        recovered_at=audit.recovered_at,
    )


def revoke_invitation_as_platform_admin(
    db: Session,
    organization_id: int,
    invitation_id: str,
    actor: User,
) -> InviteRevokeOut:
    actor_id = _require_active_platform_admin(actor)
    # Follow canonical lock order (1. Organization -> 2. OrganizationInvitation)
    # so concurrent acceptance or member revocation cannot deadlock. Platform Admins
    # may revoke invitations on both active and suspended organizations.
    _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)

    invitation = (
        db.query(OrganizationInvitation)
        .filter(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
        .with_for_update()
        .first()
    )
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    if invitation.status == "accepted" or invitation.accepted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation has already been accepted")
    if invitation.status == "revoked" or invitation.revoked_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation has already been revoked")

    now = datetime.now(timezone.utc)
    if invitation.status == "expired" or invitation.expires_at <= now:
        if invitation.status == "pending":
            invitation.status = "expired"
            db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation has expired")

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
