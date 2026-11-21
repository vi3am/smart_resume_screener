from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_platform_admin
from app.database import get_db
from app.models.models import User
from app.schemas.organization_request import (
    OrganizationRequestApprove,
    OrganizationRequestCreate,
    OrganizationRequestOut,
    OrganizationRequestReject,
    OrganizationRequestStatus,
)
from app.services.organization_requests import (
    approve_organization_request,
    cancel_organization_request,
    create_organization_request,
    get_organization_request,
    list_my_organization_requests,
    list_organization_requests,
    reject_organization_request,
)

router = APIRouter(prefix="/organization-requests", tags=["organization-requests"])


@router.post("/", response_model=OrganizationRequestOut, status_code=status.HTTP_201_CREATED)
def submit_organization_request(
    payload: OrganizationRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return create_organization_request(
        db,
        current_user,
        payload.organization_name,
        payload.justification,
    )


@router.get("/mine", response_model=list[OrganizationRequestOut])
def get_my_organization_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_my_organization_requests(db, current_user)


@router.post("/{request_id}/cancel", response_model=OrganizationRequestOut)
def cancel_my_organization_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return cancel_organization_request(db, request_id, current_user)


@router.get("/", response_model=list[OrganizationRequestOut])
def list_all_organization_requests(
    status_filter: OrganizationRequestStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return list_organization_requests(db, current_admin, status_filter=status_filter)


@router.get("/{request_id}", response_model=OrganizationRequestOut)
def get_organization_request_detail(
    request_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    return get_organization_request(db, request_id, current_admin)


@router.post("/{request_id}/approve", response_model=OrganizationRequestOut)
def approve_organization_request_endpoint(
    request_id: int,
    payload: OrganizationRequestApprove | None = None,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    review_note = payload.review_note if payload is not None else None
    return approve_organization_request(db, request_id, current_admin, review_note)


@router.post("/{request_id}/reject", response_model=OrganizationRequestOut)
def reject_organization_request_endpoint(
    request_id: int,
    payload: OrganizationRequestReject | None = None,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_platform_admin),
):
    reason = payload.reason if payload is not None else None
    return reject_organization_request(db, request_id, current_admin, reason)
