from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid

from alembic import command
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, func, inspect
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, engine
from app.models.models import Organization, OrganizationMembership, OrganizationRequest, User
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    create_platform_admin,
    provision_owner_organization,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


def register_account(email: str) -> tuple[int, str, dict[str, str]]:
    resp = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    db = SessionLocal()
    try:
        user_id = db.query(User.id).filter(func.lower(User.email) == email).scalar()
    finally:
        db.close()
    return user_id, token, {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# A. Creation, validation, Option A pending uniqueness & privacy
# ---------------------------------------------------------------------------


def test_request_creation_validation_uniqueness_and_privacy():
    pa_id, _, pa_headers = create_platform_admin()
    _, _, inactive_pa_headers = create_platform_admin(is_active=False)

    user_a_id, _, user_a_headers = register_account(unique_email("t10_user_a"))
    user_b_id, _, user_b_headers = register_account(unique_email("t10_user_b"))

    # Existing org owner (with legacy users.role='admin') still cannot review requests
    owner_email = unique_email("t10_org_owner")
    owner_id, _, owner_headers = register_account(owner_email)
    provision_owner_organization(owner_email, name="Existing Org")
    db = SessionLocal()
    try:
        db.get(User, owner_id).role = "admin"
        db.commit()
    finally:
        db.close()

    # Unauthenticated & inactive -> 401
    assert client.post("/organization-requests/", json={"organization_name": "No Auth"}).status_code == 401
    assert client.get("/organization-requests/mine").status_code == 401
    assert (
        client.post(
            "/organization-requests/",
            json={"organization_name": "Inactive PA"},
            headers=inactive_pa_headers,
        ).status_code
        == 401
    )

    # Validation: blank name and unexpected fields rejected (422)
    assert (
        client.post(
            "/organization-requests/",
            json={"organization_name": "   "},
            headers=user_a_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/organization-requests/",
            json={"organization_name": "Strict Req", "status": "approved"},
            headers=user_a_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/organization-requests/",
            json={"organization_name": "Strict Req", "requested_by": user_b_id},
            headers=user_a_headers,
        ).status_code
        == 422
    )

    # Zero-org user A submits a valid request -> 201
    created = client.post(
        "/organization-requests/",
        json={"organization_name": "  Alpha Hiring  ", "justification": "New recruiting team"},
        headers=user_a_headers,
    )
    assert created.status_code == 201, created.text
    req_a = created.json()
    req_a_id = req_a["id"]
    assert req_a["requested_by"] == user_a_id
    assert req_a["organization_name"] == "Alpha Hiring"
    assert req_a["justification"] == "New recruiting team"
    assert req_a["status"] == "pending"
    assert req_a["reviewed_by"] is None
    assert req_a["organization_id"] is None

    # Option A: second pending request by same user -> 409 Conflict
    dup = client.post(
        "/organization-requests/",
        json={"organization_name": "Second Pending Org"},
        headers=user_a_headers,
    )
    assert dup.status_code == 409

    # User B can independently submit their own pending request -> 201
    created_b = client.post(
        "/organization-requests/",
        json={"organization_name": "Beta Recruiting"},
        headers=user_b_headers,
    )
    assert created_b.status_code == 201
    req_b_id = created_b.json()["id"]

    # Privacy: /mine returns ONLY caller's requests
    mine_a = client.get("/organization-requests/mine", headers=user_a_headers)
    assert mine_a.status_code == 200
    assert [r["id"] for r in mine_a.json()] == [req_a_id]
    mine_b = client.get("/organization-requests/mine", headers=user_b_headers)
    assert [r["id"] for r in mine_b.json()] == [req_b_id]

    # Privacy: User B cannot cancel User A's request -> 404 (no ID existence leak)
    assert client.post(f"/organization-requests/{req_a_id}/cancel", headers=user_b_headers).status_code == 404
    # Platform Admin cannot cancel User A's request via /cancel -> 404
    assert client.post(f"/organization-requests/{req_a_id}/cancel", headers=pa_headers).status_code == 404

    # Non-Platform-Admin cannot access Platform Admin queue/detail/approve/reject -> 403
    for hdrs in (user_a_headers, owner_headers):
        assert client.get("/organization-requests/", headers=hdrs).status_code == 403
        assert client.get(f"/organization-requests/{req_a_id}", headers=hdrs).status_code == 403
        assert client.post(f"/organization-requests/{req_a_id}/approve", json={}, headers=hdrs).status_code == 403
        assert client.post(f"/organization-requests/{req_a_id}/reject", json={}, headers=hdrs).status_code == 403

    # Platform Admin can inspect queue with status filter and single detail
    queue = client.get("/organization-requests/", params={"status": "pending"}, headers=pa_headers)
    assert queue.status_code == 200
    queue_ids = {r["id"] for r in queue.json()}
    assert {req_a_id, req_b_id} <= queue_ids
    detail = client.get(f"/organization-requests/{req_a_id}", headers=pa_headers)
    assert detail.status_code == 200 and detail.json()["id"] == req_a_id
    assert client.get("/organization-requests/999999999", headers=pa_headers).status_code == 404
    assert client.get("/organization-requests/", params={"status": "bogus"}, headers=pa_headers).status_code == 422

    # User A cancels own pending request -> 200 (history preserved), and can submit a new one
    cancelled = client.post(f"/organization-requests/{req_a_id}/cancel", headers=user_a_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancelled_at"] is not None
    # Terminal state rejects repeat cancel / approve / reject -> 409
    assert client.post(f"/organization-requests/{req_a_id}/cancel", headers=user_a_headers).status_code == 409
    assert client.post(f"/organization-requests/{req_a_id}/approve", json={}, headers=pa_headers).status_code == 409
    assert client.post(f"/organization-requests/{req_a_id}/reject", json={}, headers=pa_headers).status_code == 409

    # After cancel, user A may submit another request
    resubmitted = client.post(
        "/organization-requests/",
        json={"organization_name": "Alpha Hiring v2"},
        headers=user_a_headers,
    )
    assert resubmitted.status_code == 201
    assert len(client.get("/organization-requests/mine", headers=user_a_headers).json()) == 2


# ---------------------------------------------------------------------------
# B. Approval, rejection, inactive requester & Decision 3 (no self-review)
# ---------------------------------------------------------------------------


def test_approval_creates_org_atomically_rejection_and_no_platform_admin_self_review():
    from app.models.models import OrganizationRequest

    pa1_id, _, pa1_headers = create_platform_admin(unique_email("t10_pa1"))
    pa2_id, _, pa2_headers = create_platform_admin(unique_email("t10_pa2"))

    # 1. Ordinary user with existing non-owner membership -> approved by PA1 for their 1st owned org
    req_user_email = unique_email("t10_requester")
    req_user_id, req_user_token, req_user_headers = register_account(req_user_email)
    other_owner_email = unique_email("t10_other_owner")
    register_account(other_owner_email)
    existing_org_id = provision_owner_organization(other_owner_email, name="Pre-existing Org")
    db = SessionLocal()
    try:
        db.add(
            OrganizationMembership(
                organization_id=existing_org_id,
                user_id=req_user_id,
                role="recruiter",
            )
        )
        db.commit()
    finally:
        db.close()

    r1 = client.post(
        "/organization-requests/",
        json={"organization_name": "Approved Corp", "justification": "Scaling up"},
        headers=req_user_headers,
    )
    assert r1.status_code == 201
    r1_id = r1.json()["id"]

    approved = client.post(
        f"/organization-requests/{r1_id}/approve",
        json={"review_note": "Verified business entity"},
        headers=pa1_headers,
    )
    assert approved.status_code == 200, approved.text
    app_body = approved.json()
    new_org_id = app_body["organization_id"]
    assert app_body["status"] == "approved"
    assert app_body["reviewed_by"] == pa1_id
    assert app_body["reviewed_at"] is not None
    assert app_body["review_note"] == "Verified business entity"
    assert new_org_id is not None

    # Verify DB state: org created with created_by=pa1, sole owner=requester, PA1 not member, requester not PA
    db = SessionLocal()
    try:
        org = db.get(Organization, new_org_id)
        assert org is not None
        assert org.name == "Approved Corp"
        assert org.status == "active"
        assert org.created_by == pa1_id

        memberships = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == new_org_id)
            .all()
        )
        assert len(memberships) == 1
        assert memberships[0].user_id == req_user_id
        assert memberships[0].role == "owner"

        assert db.get(User, req_user_id).is_platform_admin is False
        assert db.get(OrganizationRequest, r1_id).status == "approved"
    finally:
        db.close()

    # Requester sees BOTH pre-existing org (recruiter) and newly approved org (owner) in /auth/me and can use new org
    me = client.get("/auth/me", headers=req_user_headers).json()
    org_roles = {o["id"]: o["role"] for o in me["organizations"]}
    assert org_roles[existing_org_id] == "recruiter"
    assert org_roles[new_org_id] == "owner"
    assert (
        client.get(
            "/jobs/",
            headers={**req_user_headers, "X-Organization-ID": str(new_org_id)},
        ).status_code
        == 200
    )

    # Repeat approve/reject/cancel on approved request -> 409
    assert client.post(f"/organization-requests/{r1_id}/approve", json={}, headers=pa2_headers).status_code == 409
    assert client.post(f"/organization-requests/{r1_id}/reject", json={}, headers=pa2_headers).status_code == 409
    assert client.post(f"/organization-requests/{r1_id}/cancel", headers=req_user_headers).status_code == 409

    # After approval, requester can submit a new request -> rejected by PA1 with reason
    r2 = client.post(
        "/organization-requests/",
        json={"organization_name": "Rejected Corp"},
        headers=req_user_headers,
    )
    assert r2.status_code == 201
    r2_id = r2.json()["id"]
    rejected = client.post(
        f"/organization-requests/{r2_id}/reject",
        json={"reason": "Insufficient business details"},
        headers=pa1_headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["reviewed_by"] == pa1_id
    assert rejected.json()["review_note"] == "Insufficient business details"
    assert rejected.json()["organization_id"] is None

    # 2. Decision 3: Platform Admin submits request -> CANNOT approve/reject own request -> 403
    pa_req = client.post(
        "/organization-requests/",
        json={"organization_name": "PA Requested Org"},
        headers=pa1_headers,
    )
    assert pa_req.status_code == 201
    pa_req_id = pa_req.json()["id"]

    assert (
        client.post(
            f"/organization-requests/{pa_req_id}/approve",
            json={},
            headers=pa1_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/organization-requests/{pa_req_id}/reject",
            json={"reason": "Self reject"},
            headers=pa1_headers,
        ).status_code
        == 403
    )
    # Request remains pending and can be approved by a DIFFERENT active Platform Admin (PA2)
    pa2_approved = client.post(
        f"/organization-requests/{pa_req_id}/approve",
        json={"review_note": "Reviewed by second admin"},
        headers=pa2_headers,
    )
    assert pa2_approved.status_code == 200
    assert pa2_approved.json()["status"] == "approved"
    assert pa2_approved.json()["reviewed_by"] == pa2_id
    assert pa2_approved.json()["organization_id"] is not None

    # 3. Inactive requester cannot be approved as initial owner -> 409, zero org created
    inact_id, _, inact_headers = register_account(unique_email("t10_inact_req"))
    r_inact = client.post(
        "/organization-requests/",
        json={"organization_name": f"Inactive Req Org {uuid.uuid4().hex}"},
        headers=inact_headers,
    )
    assert r_inact.status_code == 201
    r_inact_id = r_inact.json()["id"]
    inact_org_name = r_inact.json()["organization_name"]
    db = SessionLocal()
    try:
        db.get(User, inact_id).is_active = False
        db.commit()
    finally:
        db.close()
    assert client.post(f"/organization-requests/{r_inact_id}/approve", json={}, headers=pa1_headers).status_code == 409
    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == inact_org_name).first() is None
        assert db.get(OrganizationRequest, r_inact_id).status == "pending"
    finally:
        db.close()


def test_approval_membership_failure_rolls_back_organization_and_request():
    from app.models.models import OrganizationRequest

    _, _, pa_headers = create_platform_admin()
    _, _, user_headers = register_account(unique_email("t10_rollback_user"))
    org_name = f"Rollback Request Org {uuid.uuid4().hex}"
    req = client.post(
        "/organization-requests/",
        json={"organization_name": org_name},
        headers=user_headers,
    )
    assert req.status_code == 201
    req_id = req.json()["id"]

    no_raise_client = TestClient(app, raise_server_exceptions=False)

    def fail_membership(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO organization_memberships" in statement:
            raise IntegrityError(statement, parameters, Exception("simulated membership failure"))

    event.listen(engine, "before_cursor_execute", fail_membership)
    try:
        resp = no_raise_client.post(
            f"/organization-requests/{req_id}/approve",
            json={},
            headers=pa_headers,
        )
        assert resp.status_code == 500
    finally:
        event.remove(engine, "before_cursor_execute", fail_membership)

    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.name == org_name).first() is None
        row = db.get(OrganizationRequest, req_id)
        assert row is not None and row.status == "pending" and row.organization_id is None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# C. Database constraints & migration round-trip
# ---------------------------------------------------------------------------


def test_database_constraints_and_migration_round_trip(monkeypatch):
    from app.models.models import OrganizationRequest
    from tests.org_helpers import isolated_migration_schema

    user_id, _, user_headers = register_account(unique_email("t10_db_user"))
    req = client.post(
        "/organization-requests/",
        json={"organization_name": "DB Constraint Org"},
        headers=user_headers,
    )
    assert req.status_code == 201
    req_id = req.json()["id"]

    # DB enforces ON DELETE SET NULL on organization_id to preserve request audit history
    fks = inspect(engine).get_foreign_keys("organization_requests")
    org_fk = next(fk for fk in fks if fk["constrained_columns"] == ["organization_id"])
    assert org_fk["referred_table"] == "organizations"
    assert org_fk.get("options", {}).get("ondelete") == "SET NULL"

    # DB rejects self-review (reviewed_by == requested_by) and contradictory status
    db = SessionLocal()
    try:
        row = db.get(OrganizationRequest, req_id)
        row.status = "rejected"
        row.reviewed_by = user_id
        row.reviewed_at = func.now()
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        row = db.get(OrganizationRequest, req_id)
        row.status = "invalid_status"
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()

    # Migration downgrade -> re-upgrade round-trip in an isolated disposable schema
    with isolated_migration_schema(monkeypatch, "t10_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()
        assert "organization_requests" in inspect(isolated_engine).get_table_names(schema=schema_name)

        command.downgrade(alembic_cfg, "b6e2f9c41d30")
        isolated_engine.dispose()
        assert "organization_requests" not in inspect(isolated_engine).get_table_names(schema=schema_name)

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        assert "organization_requests" in inspect(isolated_engine).get_table_names(schema=schema_name)
        idx_names = {
            idx["name"]
            for idx in inspect(isolated_engine).get_indexes("organization_requests", schema=schema_name)
        }
        assert "uq_org_requests_pending_requester" in idx_names
        assert "uq_org_requests_organization_id" in idx_names


# ---------------------------------------------------------------------------
# D. PostgreSQL-backed concurrency tests
# ---------------------------------------------------------------------------


def test_concurrent_duplicate_request_submissions_create_at_most_one_pending():
    from app.models.models import OrganizationRequest

    user_id, _, user_headers = register_account(unique_email("t10_conc_dup"))
    barrier = Barrier(2)

    def submit(idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                "/organization-requests/",
                json={"organization_name": f"Concurrent Org {idx}"},
                headers=user_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(submit, (1, 2)))

    assert statuses == [201, 409]
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationRequest)
            .filter(
                OrganizationRequest.requested_by == user_id,
                OrganizationRequest.status == "pending",
            )
            .count()
            == 1
        )
    finally:
        db.close()


def test_concurrent_approvals_create_strictly_one_organization():
    from app.models.models import OrganizationRequest

    _, _, pa1_headers = create_platform_admin(unique_email("t10_conc_ap1"))
    _, _, pa2_headers = create_platform_admin(unique_email("t10_conc_ap2"))
    req_user_id, _, user_headers = register_account(unique_email("t10_conc_ap_user"))
    org_name = f"Concurrent Approved {uuid.uuid4().hex}"
    req_id = client.post(
        "/organization-requests/",
        json={"organization_name": org_name},
        headers=user_headers,
    ).json()["id"]

    barrier = Barrier(2)

    def approve(hdrs: dict[str, str]) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organization-requests/{req_id}/approve",
                json={},
                headers=hdrs,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(approve, (pa1_headers, pa2_headers)))

    assert statuses == [200, 409]
    db = SessionLocal()
    try:
        orgs = db.query(Organization).filter(Organization.name == org_name).all()
        assert len(orgs) == 1
        row = db.get(OrganizationRequest, req_id)
        assert row.status == "approved" and row.organization_id == orgs[0].id
        memberships = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == orgs[0].id)
            .all()
        )
        assert len(memberships) == 1 and memberships[0].user_id == req_user_id and memberships[0].role == "owner"
    finally:
        db.close()


def test_concurrent_approve_vs_reject_and_approve_vs_cancel_stay_consistent():
    from app.models.models import OrganizationRequest

    _, _, pa1_headers = create_platform_admin(unique_email("t10_conc_ar1"))
    _, _, pa2_headers = create_platform_admin(unique_email("t10_conc_ar2"))

    # 1. Approve vs Reject
    _, _, u1_headers = register_account(unique_email("t10_conc_ar_u1"))
    org_ar = f"ApproveVsReject {uuid.uuid4().hex}"
    req_ar_id = client.post(
        "/organization-requests/",
        json={"organization_name": org_ar},
        headers=u1_headers,
    ).json()["id"]

    b1 = Barrier(2)

    def run_ar(action: str, hdrs: dict[str, str]) -> int:
        with TestClient(app) as local_client:
            b1.wait(timeout=10)
            return local_client.post(
                f"/organization-requests/{req_ar_id}/{action}",
                json={},
                headers=hdrs,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_a = pool.submit(run_ar, "approve", pa1_headers)
        f_r = pool.submit(run_ar, "reject", pa2_headers)
        st_a, st_r = f_a.result(), f_r.result()

    assert sorted((st_a, st_r)) == [200, 409]
    db = SessionLocal()
    try:
        row = db.get(OrganizationRequest, req_ar_id)
        org_count = db.query(Organization).filter(Organization.name == org_ar).count()
        if st_a == 200:
            assert row.status == "approved" and row.organization_id is not None and org_count == 1
        else:
            assert row.status == "rejected" and row.organization_id is None and org_count == 0
    finally:
        db.close()

    # 2. Approve vs Cancel
    _, _, u2_headers = register_account(unique_email("t10_conc_ac_u2"))
    org_ac = f"ApproveVsCancel {uuid.uuid4().hex}"
    req_ac_id = client.post(
        "/organization-requests/",
        json={"organization_name": org_ac},
        headers=u2_headers,
    ).json()["id"]

    b2 = Barrier(2)

    def do_approve() -> int:
        with TestClient(app) as local_client:
            b2.wait(timeout=10)
            return local_client.post(
                f"/organization-requests/{req_ac_id}/approve",
                json={},
                headers=pa1_headers,
            ).status_code

    def do_cancel() -> int:
        with TestClient(app) as local_client:
            b2.wait(timeout=10)
            return local_client.post(
                f"/organization-requests/{req_ac_id}/cancel",
                headers=u2_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_app = pool.submit(do_approve)
        f_can = pool.submit(do_cancel)
        st_app, st_can = f_app.result(), f_can.result()

    assert sorted((st_app, st_can)) == [200, 409]
    db = SessionLocal()
    try:
        row = db.get(OrganizationRequest, req_ac_id)
        org_count = db.query(Organization).filter(Organization.name == org_ac).count()
        if st_app == 200:
            assert row.status == "approved" and row.organization_id is not None and org_count == 1
        else:
            assert row.status == "cancelled" and row.organization_id is None and org_count == 0
    finally:
        db.close()


def test_approve_organization_request_enforces_ownership_limit_for_regular_requester():
    _, _, pa_headers = create_platform_admin()
    req_email = unique_email("t10_limit_req")
    _, _, req_headers = register_account(req_email)

    created_req = client.post(
        "/organization-requests/",
        json={"organization_name": "Pending Before Self Org"},
        headers=req_headers,
    )
    assert created_req.status_code == 201, created_req.text
    req_id = created_req.json()["id"]

    # Requester creates their own 1st organization directly
    self_org = client.post(
        "/organizations/",
        json={"name": "Self Created First Org"},
        headers=req_headers,
    )
    assert self_org.status_code == 201, self_org.text

    # Approving the earlier pending request now exceeds the 1-org limit -> 403
    approve_resp = client.post(
        f"/organization-requests/{req_id}/approve",
        json={"review_note": "Would exceed limit"},
        headers=pa_headers,
    )
    assert approve_resp.status_code == 403
    assert "limit" in approve_resp.json()["detail"].lower()

    db = SessionLocal()
    try:
        req_row = db.get(OrganizationRequest, req_id)
        assert req_row.status == "pending"
        assert req_row.organization_id is None
    finally:
        db.close()
