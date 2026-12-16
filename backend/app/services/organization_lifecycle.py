"""Domain service for Platform Admin and owner organization lifecycle operations."""
from datetime import datetime, timezone
import logging

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.models import (
    CandidateDecision,
    JobPosting,
    MatchScore,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationOwnershipRecovery,
    OrganizationRequest,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    ScoringResult,
    ScoringRun,
    User,
)
from app.schemas.organization import (
    InviteRevokeOut,
    OrganizationDeleteOut,
    OrganizationOut,
    OrganizationStatusOut,
    OwnershipRecoveryOut,
)
from app.services.quotas import enforce_user_organization_ownership_limit
from app.services.resume_uploads import UPLOAD_DIR
from app.services.storage import get_storage_backend

logger = logging.getLogger(__name__)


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
    locked_target_user = (
        db.query(User)
        .populate_existing()
        .filter(User.id == target_user.id)
        .with_for_update()
        .first()
    )
    if locked_target_user is None or not locked_target_user.is_active:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Target user must be active to receive organization ownership",
        )
    enforce_user_organization_ownership_limit(db, locked_target_user, is_self=False)

    audit = OrganizationOwnershipRecovery(
        organization_id=organization_id,
        previous_owner_user_id=current_owner_user.id,
        new_owner_user_id=locked_target_user.id,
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


def _normalize_org_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned or len(cleaned) > 160:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Organization name must be 1-160 characters",
        )
    return cleaned


def _lock_organization_for_owner(
    db: Session,
    organization_id: int,
    actor: User | None,
) -> Organization:
    if actor is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not validate credentials")
    actor_id = actor.id
    organization = _lock_organization(db, organization_id)
    fresh_actor = (
        db.query(User)
        .populate_existing()
        .filter(User.id == actor_id)
        .with_for_update(read=True)
        .first()
    )
    if fresh_actor is None or not fresh_actor.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not validate credentials")
    if organization.status == "suspended":
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is suspended")
    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == actor_id,
        )
        .with_for_update(read=True)
        .first()
    )
    if membership is None or membership.role != "owner":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your organization role does not allow this action",
        )
    return organization


def _unlink_upload_keys(keys: set[str]) -> None:
    if not keys:
        return
    if settings.STORAGE_BACKEND == "s3":
        storage = get_storage_backend(UPLOAD_DIR)
        for raw_key in keys:
            key = (raw_key or "").strip()
            if not key or "/" in key or "\\" in key or ".." in key:
                continue
            try:
                storage.delete(key)
            except OSError as exc:
                logger.warning(
                    "Could not delete upload file %s during organization cleanup: %s",
                    key,
                    type(exc).__name__,
                )
        return
    upload_root = UPLOAD_DIR.resolve()
    for raw_key in keys:
        key = (raw_key or "").strip()
        if not key or "/" in key or "\\" in key or ".." in key:
            continue
        candidate = (UPLOAD_DIR / key).resolve()
        if candidate.parent != upload_root:
            continue
        try:
            candidate.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning(
                "Could not delete upload file %s during organization cleanup: %s",
                key,
                type(exc).__name__,
            )


def _delete_organization_records_in_tx(db: Session, organization: Organization) -> set[str]:
    job_ids = [
        job_id
        for (job_id,) in db.query(JobPosting.id)
        .filter(JobPosting.organization_id == organization.id)
        .all()
    ]
    upload_keys: set[str] = set()

    if job_ids:
        active_batch_items = (
            db.query(ResumeBatchItem.id)
            .join(ResumeBatch, ResumeBatch.id == ResumeBatchItem.batch_id)
            .filter(
                ResumeBatch.job_id.in_(job_ids),
                ResumeBatchItem.status.in_(("queued", "processing")),
            )
            .count()
        )
        if active_batch_items > 0:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Cannot delete organization while resume processing is still in progress. "
                "Wait for processing to finish.",
            )

        batch_rows = (
            db.query(ResumeBatch.id)
            .filter(ResumeBatch.job_id.in_(job_ids))
            .all()
        )
        batch_ids = [batch_id for (batch_id,) in batch_rows]

        if batch_ids:
            for (storage_key,) in (
                db.query(ResumeBatchItem.storage_key)
                .filter(
                    ResumeBatchItem.batch_id.in_(batch_ids),
                    ResumeBatchItem.storage_key.isnot(None),
                )
                .all()
            ):
                if storage_key:
                    upload_keys.add(storage_key)

        for (stored_filename,) in (
            db.query(Resume.stored_filename)
            .filter(Resume.job_id.in_(job_ids), Resume.stored_filename.isnot(None))
            .all()
        ):
            if stored_filename:
                upload_keys.add(stored_filename)

        resume_ids = [
            resume_id
            for (resume_id,) in db.query(Resume.id)
            .filter(Resume.job_id.in_(job_ids))
            .all()
        ]
        scoring_run_ids = [
            run_id
            for (run_id,) in db.query(ScoringRun.id)
            .filter(ScoringRun.job_id.in_(job_ids))
            .all()
        ]

        if resume_ids and scoring_run_ids:
            db.query(ScoringResult).filter(
                or_(
                    ScoringResult.resume_id.in_(resume_ids),
                    ScoringResult.scoring_run_id.in_(scoring_run_ids),
                )
            ).delete(synchronize_session=False)
        elif resume_ids:
            db.query(ScoringResult).filter(
                ScoringResult.resume_id.in_(resume_ids)
            ).delete(synchronize_session=False)
        elif scoring_run_ids:
            db.query(ScoringResult).filter(
                ScoringResult.scoring_run_id.in_(scoring_run_ids)
            ).delete(synchronize_session=False)

        if resume_ids:
            db.query(MatchScore).filter(
                MatchScore.resume_id.in_(resume_ids)
            ).delete(synchronize_session=False)

        db.query(CandidateDecision).filter(
            CandidateDecision.job_id.in_(job_ids)
        ).delete(synchronize_session=False)

        if batch_ids:
            db.query(ResumeBatchItem).filter(
                ResumeBatchItem.batch_id.in_(batch_ids)
            ).delete(synchronize_session=False)
            db.query(ResumeBatch).filter(
                ResumeBatch.id.in_(batch_ids)
            ).delete(synchronize_session=False)

        db.query(Resume).filter(Resume.job_id.in_(job_ids)).delete(synchronize_session=False)
        db.query(ScoringRun).filter(ScoringRun.job_id.in_(job_ids)).delete(synchronize_session=False)
        db.query(JobPosting).filter(
            JobPosting.organization_id == organization.id
        ).delete(synchronize_session=False)

    db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == organization.id
    ).delete(synchronize_session=False)
    db.query(OrganizationMembership).filter(
        OrganizationMembership.organization_id == organization.id
    ).delete(synchronize_session=False)
    db.query(OrganizationOwnershipRecovery).filter(
        OrganizationOwnershipRecovery.organization_id == organization.id
    ).delete(synchronize_session=False)
    db.query(OrganizationRequest).filter(
        OrganizationRequest.organization_id == organization.id
    ).update({OrganizationRequest.organization_id: None}, synchronize_session=False)

    db.delete(organization)
    return upload_keys


def update_organization_as_owner(
    db: Session,
    organization_id: int,
    name: str,
    actor: User,
) -> OrganizationOut:
    clean_name = _normalize_org_name(name)
    organization = _lock_organization_for_owner(db, organization_id, actor)
    organization.name = clean_name
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(organization)
    return OrganizationOut(
        id=organization.id,
        name=organization.name,
        role="owner",
        status=organization.status,
        created_at=organization.created_at,
    )


def delete_organization_as_owner(
    db: Session,
    organization_id: int,
    confirm_name: str,
    actor: User,
) -> OrganizationDeleteOut:
    organization = _lock_organization_for_owner(db, organization_id, actor)
    if (confirm_name or "").strip() != organization.name:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Confirmation name does not match the organization name",
        )
    org_id = organization.id
    org_name = organization.name
    try:
        upload_keys = _delete_organization_records_in_tx(db, organization)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise
    _unlink_upload_keys(upload_keys)
    return OrganizationDeleteOut(id=org_id, name=org_name, deleted=True)


def update_organization_as_platform_admin(
    db: Session,
    organization_id: int,
    name: str,
    actor: User,
) -> OrganizationStatusOut:
    clean_name = _normalize_org_name(name)
    actor_id = _require_active_platform_admin(actor)
    organization = _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)
    organization.name = clean_name
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(organization)
    return _build_status_out(db, organization)


def delete_organization_as_platform_admin(
    db: Session,
    organization_id: int,
    confirm_name: str,
    actor: User,
) -> OrganizationDeleteOut:
    actor_id = _require_active_platform_admin(actor)
    organization = _lock_organization(db, organization_id)
    _reload_active_platform_admin(db, actor_id)
    if (confirm_name or "").strip() != organization.name:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Confirmation name does not match the organization name",
        )
    org_id = organization.id
    org_name = organization.name
    try:
        upload_keys = _delete_organization_records_in_tx(db, organization)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise
    _unlink_upload_keys(upload_keys)
    return OrganizationDeleteOut(id=org_id, name=org_name, deleted=True)
