"""Domain service for organization creation requests and Platform Admin reviews."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.models import (
    Organization,
    OrganizationMembership,
    OrganizationRequest,
    User,
)
from app.schemas.organization_request import (
    OrganizationRequestOut,
    OrganizationRequestStatus,
)
from app.services.quotas import enforce_user_organization_ownership_limit


def _require_active_user(user: User | None) -> int:
    if user is None or user.is_active is not True:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Could not validate credentials",
        )
    return user.id


def _reload_active_user(db: Session, user_id: int) -> int:
    fresh_user = db.query(User).filter(User.id == user_id).first()
    return _require_active_user(fresh_user)


def _require_active_platform_admin(actor: User | None) -> int:
    actor_id = _require_active_user(actor)
    if actor.is_platform_admin is not True:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Platform administrator privileges are required",
        )
    return actor_id


def _reload_active_platform_admin(db: Session, actor_id: int) -> int:
    fresh_actor = db.query(User).filter(User.id == actor_id).first()
    return _require_active_platform_admin(fresh_actor)


def _lock_request(db: Session, request_id: int) -> OrganizationRequest:
    request_row = (
        db.query(OrganizationRequest)
        .filter(OrganizationRequest.id == request_id)
        .with_for_update()
        .first()
    )
    if request_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization request not found")
    # Discard pre-lock ORM state so re-reads see the latest committed status.
    db.expire_all()
    return db.query(OrganizationRequest).filter(OrganizationRequest.id == request_id).one()


def _ensure_reviewable(request_row: OrganizationRequest, reviewer_id: int) -> None:
    if request_row.requested_by == reviewer_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Platform administrators cannot review their own organization request",
        )
    if request_row.status != "pending":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Organization request is already {request_row.status}",
        )


def create_organization_request(
    db: Session,
    requester: User,
    organization_name: str,
    justification: str | None,
) -> OrganizationRequestOut:
    requester_id = _require_active_user(requester)
    _reload_active_user(db, requester_id)
    existing_pending = (
        db.query(OrganizationRequest.id)
        .filter(
            OrganizationRequest.requested_by == requester_id,
            OrganizationRequest.status == "pending",
        )
        .first()
    )
    if existing_pending is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You already have a pending organization request",
        )

    request_row = OrganizationRequest(
        requested_by=requester_id,
        organization_name=organization_name,
        justification=justification,
        status="pending",
    )
    db.add(request_row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You already have a pending organization request",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(request_row)
    return OrganizationRequestOut.model_validate(request_row)


def list_my_organization_requests(
    db: Session,
    requester: User,
) -> list[OrganizationRequestOut]:
    requester_id = _require_active_user(requester)
    _reload_active_user(db, requester_id)
    rows = (
        db.query(OrganizationRequest)
        .filter(OrganizationRequest.requested_by == requester_id)
        .order_by(OrganizationRequest.created_at.desc(), OrganizationRequest.id.desc())
        .all()
    )
    return [OrganizationRequestOut.model_validate(row) for row in rows]


def cancel_organization_request(
    db: Session,
    request_id: int,
    requester: User,
) -> OrganizationRequestOut:
    requester_id = _require_active_user(requester)
    request_row = _lock_request(db, request_id)
    _reload_active_user(db, requester_id)
    if request_row.requested_by != requester_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization request not found")
    if request_row.status != "pending":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Organization request is already {request_row.status}",
        )

    request_row.status = "cancelled"
    request_row.cancelled_at = datetime.now(timezone.utc)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(request_row)
    return OrganizationRequestOut.model_validate(request_row)


def list_organization_requests(
    db: Session,
    actor: User,
    status_filter: OrganizationRequestStatus | None = None,
) -> list[OrganizationRequestOut]:
    actor_id = _require_active_platform_admin(actor)
    _reload_active_platform_admin(db, actor_id)
    query = db.query(OrganizationRequest)
    if status_filter is not None:
        query = query.filter(OrganizationRequest.status == status_filter)
    rows = query.order_by(
        OrganizationRequest.created_at.desc(),
        OrganizationRequest.id.desc(),
    ).all()
    return [OrganizationRequestOut.model_validate(row) for row in rows]


def get_organization_request(
    db: Session,
    request_id: int,
    actor: User,
) -> OrganizationRequestOut:
    actor_id = _require_active_platform_admin(actor)
    _reload_active_platform_admin(db, actor_id)
    row = db.query(OrganizationRequest).filter(OrganizationRequest.id == request_id).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization request not found")
    return OrganizationRequestOut.model_validate(row)


def approve_organization_request(
    db: Session,
    request_id: int,
    reviewer: User,
    review_note: str | None,
) -> OrganizationRequestOut:
    reviewer_id = _require_active_platform_admin(reviewer)
    request_row = _lock_request(db, request_id)
    _reload_active_platform_admin(db, reviewer_id)
    _ensure_reviewable(request_row, reviewer_id)

    requester = (
        db.query(User)
        .populate_existing()
        .filter(User.id == request_row.requested_by)
        .with_for_update()
        .first()
    )
    if requester is None or not requester.is_active:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Requester account is inactive and cannot be assigned as initial owner",
        )
    enforce_user_organization_ownership_limit(db, requester, is_self=False)

    now = datetime.now(timezone.utc)
    organization = Organization(
        name=request_row.organization_name,
        created_by=reviewer_id,
        status="active",
    )
    try:
        db.add(organization)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=requester.id,
                role="owner",
            )
        )
        request_row.status = "approved"
        request_row.reviewed_by = reviewer_id
        request_row.reviewed_at = now
        request_row.review_note = review_note
        request_row.organization_id = organization.id
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(request_row)
    return OrganizationRequestOut.model_validate(request_row)


def reject_organization_request(
    db: Session,
    request_id: int,
    reviewer: User,
    reason: str | None,
) -> OrganizationRequestOut:
    reviewer_id = _require_active_platform_admin(reviewer)
    request_row = _lock_request(db, request_id)
    _reload_active_platform_admin(db, reviewer_id)
    _ensure_reviewable(request_row, reviewer_id)

    request_row.status = "rejected"
    request_row.reviewed_by = reviewer_id
    request_row.reviewed_at = datetime.now(timezone.utc)
    request_row.review_note = reason
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(request_row)
    return OrganizationRequestOut.model_validate(request_row)
