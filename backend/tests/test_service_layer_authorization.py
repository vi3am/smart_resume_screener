"""Direct service-layer authorization and active-account guard tests (AUD-04).

Verifies that domain services in `app.services.organization_lifecycle` and
`app.services.organization_requests` enforce Platform Admin and active-account
invariants directly — independent of FastAPI router dependencies — and never
mutate database state when a caller is unauthorized or inactive.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import uuid

from fastapi import HTTPException
import pytest

from app.core.security import hash_password
from app.database import SessionLocal
from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationOwnershipRecovery,
    OrganizationRequest,
    User,
)
from app.services.organization_lifecycle import (
    get_organization_status,
    reactivate_organization,
    recover_organization_ownership,
    revoke_invitation_as_platform_admin,
    suspend_organization,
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


PASSWORD = "Aud04-Strong-Password-123!"


def _create_user(
    db,
    prefix: str,
    *,
    is_active: bool = True,
    is_platform_admin: bool = False,
    legacy_role: str = "recruiter",
) -> User:
    user = User(
        email=f"{prefix}_{uuid.uuid4().hex}@example.com",
        hashed_password=hash_password(PASSWORD),
        full_name=f"User {prefix}",
        role=legacy_role,
        is_active=is_active,
        is_platform_admin=is_platform_admin,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create_org_with_owner(db, owner: User, name: str | None = None) -> Organization:
    org = Organization(
        name=name or f"Org {uuid.uuid4().hex[:8]}",
        created_by=owner.id,
        status="active",
    )
    db.add(org)
    db.flush()
    db.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=owner.id,
            role="owner",
        )
    )
    db.commit()
    db.refresh(org)
    return org


# ---------------------------------------------------------------------------
# A. organization_lifecycle.py direct service authorization tests
# ---------------------------------------------------------------------------


def test_lifecycle_service_rejects_non_admin_and_inactive_admin_without_mutating_state():
    db = SessionLocal()
    try:
        active_pa = _create_user(db, "aud04_lc_pa", is_active=True, is_platform_admin=True)
        inactive_pa = _create_user(db, "aud04_lc_inact_pa", is_active=False, is_platform_admin=True)
        # Org owner with legacy users.role='admin' must NOT be treated as Platform Admin.
        org_owner = _create_user(
            db, "aud04_lc_owner", is_active=True, is_platform_admin=False, legacy_role="admin"
        )
        org_admin = _create_user(
            db, "aud04_lc_admin", is_active=True, is_platform_admin=False, legacy_role="admin"
        )
        org = _create_org_with_owner(db, org_owner, name="Lifecycle Guard Org")
        db.add(OrganizationMembership(organization_id=org.id, user_id=org_admin.id, role="admin"))
        invitation = OrganizationInvitation(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            email=f"invitee_{uuid.uuid4().hex}@example.com",
            role="viewer",
            status="pending",
            token_hash=hashlib.sha256(uuid.uuid4().hex.encode()).hexdigest(),
            invited_by=org_owner.id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(invitation)
        db.commit()

        # 1. get_organization_status
        with pytest.raises(HTTPException) as exc_owner:
            get_organization_status(db, org.id, org_owner)
        assert exc_owner.value.status_code == 403

        with pytest.raises(HTTPException) as exc_inact:
            get_organization_status(db, org.id, inactive_pa)
        assert exc_inact.value.status_code == 401

        status_ok = get_organization_status(db, org.id, active_pa)
        assert status_ok.id == org.id and status_ok.status == "active"

        # 2. suspend_organization
        for bad_actor, expected_code in ((org_owner, 403), (org_admin, 403), (inactive_pa, 401)):
            with pytest.raises(HTTPException) as exc:
                suspend_organization(db, org.id, bad_actor)
            assert exc.value.status_code == expected_code
            db.expire_all()
            fresh_org = db.get(Organization, org.id)
            assert fresh_org.status == "active"
            assert fresh_org.suspended_at is None
            assert fresh_org.suspended_by is None

        suspended = suspend_organization(db, org.id, active_pa)
        assert suspended.status == "suspended"
        assert suspended.suspended_by == active_pa.id

        # 3. reactivate_organization
        for bad_actor, expected_code in ((org_owner, 403), (inactive_pa, 401)):
            with pytest.raises(HTTPException) as exc:
                reactivate_organization(db, org.id, bad_actor)
            assert exc.value.status_code == expected_code
            db.expire_all()
            assert db.get(Organization, org.id).status == "suspended"

        reactivated = reactivate_organization(db, org.id, active_pa)
        assert reactivated.status == "active"
        assert reactivated.reactivated_by == active_pa.id

        # 4. revoke_invitation_as_platform_admin
        for bad_actor, expected_code in ((org_owner, 403), (org_admin, 403), (inactive_pa, 401)):
            with pytest.raises(HTTPException) as exc:
                revoke_invitation_as_platform_admin(db, org.id, invitation.id, bad_actor)
            assert exc.value.status_code == expected_code
            db.expire_all()
            fresh_inv = db.get(OrganizationInvitation, invitation.id)
            assert fresh_inv.status == "pending" and fresh_inv.revoked_at is None

        revoked = revoke_invitation_as_platform_admin(db, org.id, invitation.id, active_pa)
        assert revoked.status == "revoked" and revoked.revoked is True

        # 5. recover_organization_ownership (deactivate owner first so only actor guard blocks)
        db.get(User, org_owner.id).is_active = False
        db.commit()

        for bad_actor, expected_code in ((org_admin, 403), (inactive_pa, 401)):
            with pytest.raises(HTTPException) as exc:
                recover_organization_ownership(
                    db, org.id, org_admin.id, "Unauthorized recovery", bad_actor
                )
            assert exc.value.status_code == expected_code
            db.expire_all()
            owner_row = (
                db.query(OrganizationMembership)
                .filter(
                    OrganizationMembership.organization_id == org.id,
                    OrganizationMembership.role == "owner",
                )
                .one()
            )
            assert owner_row.user_id == org_owner.id
            assert (
                db.query(OrganizationOwnershipRecovery)
                .filter(OrganizationOwnershipRecovery.organization_id == org.id)
                .count()
                == 0
            )

        recovered = recover_organization_ownership(
            db, org.id, org_admin.id, "Authorized recovery", active_pa
        )
        assert recovered.new_owner_user_id == org_admin.id
        assert recovered.recovered_by == active_pa.id
    finally:
        db.close()


def test_lifecycle_service_rejects_stale_actor_deactivated_in_another_session():
    db = SessionLocal()
    other_db = SessionLocal()
    try:
        pa = _create_user(db, "aud04_stale_pa", is_active=True, is_platform_admin=True)
        owner = _create_user(db, "aud04_stale_owner", is_active=True, is_platform_admin=False)
        org = _create_org_with_owner(db, owner, name="Stale Actor Org")

        # Deactivate Platform Admin in another session while `pa` in `db` still appears active
        other_pa = other_db.get(User, pa.id)
        other_pa.is_active = False
        other_db.commit()

        with pytest.raises(HTTPException) as exc:
            suspend_organization(db, org.id, pa)
        assert exc.value.status_code == 401

        db.expire_all()
        assert db.get(Organization, org.id).status == "active"
    finally:
        other_db.close()
        db.close()


# ---------------------------------------------------------------------------
# B. organization_requests.py direct service authorization tests
# ---------------------------------------------------------------------------


def test_requests_service_rejects_inactive_requesters_and_unauthorized_reviewers():
    db = SessionLocal()
    try:
        active_pa = _create_user(db, "aud04_req_pa", is_active=True, is_platform_admin=True)
        inactive_pa = _create_user(db, "aud04_req_inact_pa", is_active=False, is_platform_admin=True)
        active_user = _create_user(db, "aud04_req_user", is_active=True, is_platform_admin=False)
        inactive_user = _create_user(db, "aud04_req_inact_user", is_active=False, is_platform_admin=False)
        legacy_admin_user = _create_user(
            db, "aud04_req_legacy_admin", is_active=True, is_platform_admin=False, legacy_role="admin"
        )

        # 1. create_organization_request rejects inactive regular user and inactive PA
        for bad_requester in (inactive_user, inactive_pa):
            with pytest.raises(HTTPException) as exc:
                create_organization_request(db, bad_requester, "Blocked Org", "Should fail")
            assert exc.value.status_code == 401
            assert (
                db.query(OrganizationRequest)
                .filter(OrganizationRequest.requested_by == bad_requester.id)
                .count()
                == 0
            )

        # 2. list_my_organization_requests rejects inactive requester
        with pytest.raises(HTTPException) as exc_list_mine:
            list_my_organization_requests(db, inactive_user)
        assert exc_list_mine.value.status_code == 401

        # Active user can create and list own requests
        req1 = create_organization_request(db, active_user, "Valid Req Org 1", "Legitimate")
        assert req1.status == "pending"
        mine = list_my_organization_requests(db, active_user)
        assert [r.id for r in mine] == [req1.id]

        # 3. list_organization_requests & get_organization_request require active Platform Admin
        for bad_actor, expected_code in (
            (active_user, 403),
            (legacy_admin_user, 403),
            (inactive_pa, 401),
        ):
            with pytest.raises(HTTPException) as exc_l:
                list_organization_requests(db, bad_actor)
            assert exc_l.value.status_code == expected_code

            with pytest.raises(HTTPException) as exc_g:
                get_organization_request(db, req1.id, bad_actor)
            assert exc_g.value.status_code == expected_code

        assert any(r.id == req1.id for r in list_organization_requests(db, active_pa, status_filter="pending"))
        assert get_organization_request(db, req1.id, active_pa).id == req1.id

        # 4. approve_organization_request & reject_organization_request reject non-PA and inactive PA
        for bad_reviewer, expected_code in (
            (legacy_admin_user, 403),
            (active_user, 403),
            (inactive_pa, 401),
        ):
            with pytest.raises(HTTPException) as exc_app:
                approve_organization_request(db, req1.id, bad_reviewer, "Unauthorized approve")
            assert exc_app.value.status_code == expected_code

            with pytest.raises(HTTPException) as exc_rej:
                reject_organization_request(db, req1.id, bad_reviewer, "Unauthorized reject")
            assert exc_rej.value.status_code == expected_code

            db.expire_all()
            fresh_req = db.get(OrganizationRequest, req1.id)
            assert fresh_req.status == "pending"
            assert fresh_req.reviewed_by is None
            assert fresh_req.organization_id is None

        # 5. cancel_organization_request rejects deactivated requester without mutating request
        db.get(User, active_user.id).is_active = False
        db.commit()
        db.refresh(active_user)
        with pytest.raises(HTTPException) as exc_can:
            cancel_organization_request(db, req1.id, active_user)
        assert exc_can.value.status_code == 401
        db.expire_all()
        assert db.get(OrganizationRequest, req1.id).status == "pending"

        # Reactivate user -> cancel succeeds
        db.get(User, active_user.id).is_active = True
        db.commit()
        db.refresh(active_user)
        cancelled = cancel_organization_request(db, req1.id, active_user)
        assert cancelled.status == "cancelled"

        # 6. Active PA can approve and reject valid requests
        req2 = create_organization_request(db, active_user, "Approved Direct Org", "Valid")
        approved = approve_organization_request(db, req2.id, active_pa, "Looks good")
        assert approved.status == "approved"
        assert approved.reviewed_by == active_pa.id
        assert approved.organization_id is not None

        req3 = create_organization_request(db, active_user, "Rejected Direct Org", "Second")
        rejected = reject_organization_request(db, req3.id, active_pa, "Not now")
        assert rejected.status == "rejected"
        assert rejected.reviewed_by == active_pa.id
        assert rejected.organization_id is None
    finally:
        db.close()


def test_requests_service_rejects_stale_reviewer_and_requester_deactivated_in_another_session():
    db = SessionLocal()
    other_db = SessionLocal()
    try:
        pa = _create_user(db, "aud04_req_stale_pa", is_active=True, is_platform_admin=True)
        requester = _create_user(db, "aud04_req_stale_user", is_active=True, is_platform_admin=False)
        req = create_organization_request(db, requester, "Stale Request Guard Org", "Check reload")

        # Deactivate Platform Admin in another session while `pa` in `db` still appears active
        other_db.get(User, pa.id).is_active = False
        other_db.commit()

        with pytest.raises(HTTPException) as exc_pa:
            approve_organization_request(db, req.id, pa, "Should fail after reload")
        assert exc_pa.value.status_code == 401

        # Deactivate requester in another session while `requester` in `db` still appears active
        other_db.get(User, requester.id).is_active = False
        other_db.commit()

        with pytest.raises(HTTPException) as exc_req:
            cancel_organization_request(db, req.id, requester)
        assert exc_req.value.status_code == 401

        db.expire_all()
        fresh_req = db.get(OrganizationRequest, req.id)
        assert fresh_req.status == "pending"
        assert fresh_req.reviewed_by is None
        assert fresh_req.cancelled_at is None
        assert fresh_req.organization_id is None
    finally:
        other_db.close()
        db.close()
