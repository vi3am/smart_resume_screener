"""Phase 2C integration and smoke-CLI regression tests (AUD-18).

Covers:
- AUD-18-A (Scenario #1): Zero-organization registration -> organization request ->
  Platform Admin approval -> re-login -> GET /auth/me (1 org, owner) -> POST /jobs/.
- AUD-18-B (Scenario #3): Zero-org user submits request -> Platform Admin rejects ->
  user resubmits (201) -> new request pending while rejected request history remains intact.
- AUD-18-C (Scenario #13): Active member removed via DELETE /organizations/{id}/members/{id}
  immediately receives 403 on GET /jobs/ and GET /organizations/{id}/members using their
  existing access token while their User account remains active.
- AUD-18-D (Scenario #17):
    Case 1: Deactivated invitee rejected with 401 on invitation preview and accept.
    Case 2: Active Platform Admin rejects an inactive requester's pending request (200).
    Case 3: Inactive requester rejected with 401 when attempting to cancel own request.
- Section 3C: Smoke-test CLI environment-variable validation, argument parsing,
  local base-url configuration, and safe failure when backend is unreachable.
"""
from fastapi.testclient import TestClient
import httpx
import pytest

from app.database import SessionLocal
from app.models.models import (
    JobPosting,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationRequest,
    User,
)
from main import app
import scripts.smoke_test as smoke_test
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    create_platform_admin,
    register_account,
    register_org_owner,
    unique_email,
)


client = TestClient(app)


# ---------------------------------------------------------------------------
# AUD-18-A — Scenario #1: Zero-org registration -> request -> approve -> job
# ---------------------------------------------------------------------------


def test_scenario_1_zero_org_registration_to_request_approval_and_job_creation():
    pa_email = unique_email("p2c_s1_pa")
    pa_id, _, _ = create_platform_admin(pa_email, password=DEFAULT_TEST_PASSWORD)

    # 1. Register a brand-new user via public registration
    user_email = unique_email("p2c_s1_user")
    reg_res = client.post(
        "/auth/register",
        json={
            "email": user_email,
            "password": DEFAULT_TEST_PASSWORD,
            "full_name": "Scenario One Founder",
        },
    )
    assert reg_res.status_code == 200, reg_res.text
    initial_user_token = reg_res.json()["access_token"]
    initial_user_headers = {"Authorization": f"Bearer {initial_user_token}"}

    # 2. Verify zero organizations and zero memberships in API and DB
    me_initial = client.get("/auth/me", headers=initial_user_headers)
    assert me_initial.status_code == 200, me_initial.text
    user_id = me_initial.json()["id"]
    assert me_initial.json()["organizations"] == []

    db = SessionLocal()
    try:
        assert db.query(Organization).filter(Organization.created_by == user_id).count() == 0
        assert (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == user_id)
            .count()
            == 0
        )
    finally:
        db.close()

    # 3. Submit an organization-creation request
    requested_org_name = f"Scenario 1 Hiring Org {user_id}"
    req_res = client.post(
        "/organization-requests/",
        json={
            "organization_name": requested_org_name,
            "justification": "Launching new engineering recruiting workspace",
        },
        headers=initial_user_headers,
    )
    assert req_res.status_code == 201, req_res.text
    request_id = req_res.json()["id"]
    assert req_res.json()["status"] == "pending"
    assert req_res.json()["organization_id"] is None

    # 4. Authenticate as active Platform Admin through /auth/login
    pa_login = client.post(
        "/auth/login",
        json={"email": pa_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert pa_login.status_code == 200, pa_login.text
    pa_headers = {"Authorization": f"Bearer {pa_login.json()['access_token']}"}

    # 5. Approve the request
    approve_res = client.post(
        f"/organization-requests/{request_id}/approve",
        json={"review_note": "Approved for Scenario 1 end-to-end journey"},
        headers=pa_headers,
    )
    assert approve_res.status_code == 200, approve_res.text
    approved_body = approve_res.json()
    assert approved_body["status"] == "approved"
    assert approved_body["reviewed_by"] == pa_id
    approved_org_id = approved_body["organization_id"]
    assert isinstance(approved_org_id, int) and approved_org_id > 0

    # 6. Authenticate again as the original user via /auth/login
    user_login = client.post(
        "/auth/login",
        json={"email": user_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert user_login.status_code == 200, user_login.text
    relogin_token = user_login.json()["access_token"]
    relogin_headers = {"Authorization": f"Bearer {relogin_token}"}

    # 7-9. Call GET /auth/me and verify exactly one organization with role "owner"
    me_after = client.get("/auth/me", headers=relogin_headers)
    assert me_after.status_code == 200, me_after.text
    assert me_after.json()["organizations"] == [
        {
            "id": approved_org_id,
            "name": requested_org_name,
            "role": "owner",
            "status": "active",
        }
    ]

    # 10-11. Submit POST /jobs/ as that user and verify successful job creation
    job_res = client.post(
        "/jobs/",
        json={
            "title": "Senior Backend Engineer",
            "description": "Design and maintain multi-tenant FastAPI and PostgreSQL services.",
            "required_skills": ["Python", "FastAPI", "PostgreSQL"],
            "min_years_experience": 3,
            "min_education_level": "bachelor",
        },
        headers={**relogin_headers, "X-Organization-ID": str(approved_org_id)},
    )
    assert job_res.status_code == 200, job_res.text
    job_body = job_res.json()
    assert job_body["organization_id"] == approved_org_id
    assert job_body["recruiter_id"] == user_id
    assert job_body["title"] == "Senior Backend Engineer"

    db = SessionLocal()
    try:
        persisted_job = db.get(JobPosting, job_body["id"])
        assert persisted_job is not None
        assert persisted_job.organization_id == approved_org_id
        assert persisted_job.recruiter_id == user_id
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-18-B — Scenario #3: Rejected request can be resubmitted
# ---------------------------------------------------------------------------


def test_scenario_3_rejected_organization_request_can_be_resubmitted_preserving_history():
    pa_email = unique_email("p2c_s3_pa")
    pa_id, _, _ = create_platform_admin(pa_email, password=DEFAULT_TEST_PASSWORD)

    # 1. Register a new user with zero organizations
    user_email = unique_email("p2c_s3_user")
    user_id, user_token = register_account(user_email)
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # 2-3. Submit first organization-creation request -> HTTP 201
    first_res = client.post(
        "/organization-requests/",
        json={
            "organization_name": "Initial Draft Org",
            "justification": "Initial submission without department code",
        },
        headers=user_headers,
    )
    assert first_res.status_code == 201, first_res.text
    first_id = first_res.json()["id"]
    assert first_res.json()["status"] == "pending"

    # 4-6. Authenticate as active Platform Admin and reject the pending request
    pa_login = client.post(
        "/auth/login",
        json={"email": pa_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert pa_login.status_code == 200, pa_login.text
    pa_headers = {"Authorization": f"Bearer {pa_login.json()['access_token']}"}

    reject_res = client.post(
        f"/organization-requests/{first_id}/reject",
        json={"reason": "Please include your department cost center in the justification"},
        headers=pa_headers,
    )
    assert reject_res.status_code == 200, reject_res.text
    assert reject_res.json()["status"] == "rejected"
    assert reject_res.json()["reviewed_by"] == pa_id
    assert reject_res.json()["organization_id"] is None

    # 7-9. Authenticate as original requester and submit a second request -> HTTP 201
    requester_login = client.post(
        "/auth/login",
        json={"email": user_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert requester_login.status_code == 200, requester_login.text
    requester_headers = {"Authorization": f"Bearer {requester_login.json()['access_token']}"}

    second_res = client.post(
        "/organization-requests/",
        json={
            "organization_name": "Revised Recruiting Org",
            "justification": "Department cost center CC-402 included",
        },
        headers=requester_headers,
    )
    assert second_res.status_code == 201, second_res.text
    second_id = second_res.json()["id"]
    assert second_id != first_id
    assert second_res.json()["status"] == "pending"

    # While second request is pending, a third concurrent pending submission is still blocked (409)
    dup_res = client.post(
        "/organization-requests/",
        json={"organization_name": "Duplicate Pending Org"},
        headers=requester_headers,
    )
    assert dup_res.status_code == 409

    # 10. Verify new request is pending and old request remains rejected with intact history
    mine_res = client.get("/organization-requests/mine", headers=requester_headers)
    assert mine_res.status_code == 200, mine_res.text
    by_id = {item["id"]: item for item in mine_res.json()}
    assert set(by_id.keys()) == {first_id, second_id}
    assert by_id[first_id]["status"] == "rejected"
    assert by_id[first_id]["reviewed_by"] == pa_id
    assert by_id[first_id]["review_note"] == "Please include your department cost center in the justification"
    assert by_id[first_id]["organization_id"] is None
    assert by_id[second_id]["status"] == "pending"
    assert by_id[second_id]["reviewed_by"] is None

    db = SessionLocal()
    try:
        req1_row = db.get(OrganizationRequest, first_id)
        req2_row = db.get(OrganizationRequest, second_id)
        assert req1_row is not None and req1_row.status == "rejected" and req1_row.requested_by == user_id
        assert req2_row is not None and req2_row.status == "pending" and req2_row.requested_by == user_id
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-18-C — Scenario #13: Removed member immediately loses access
# ---------------------------------------------------------------------------


def test_scenario_13_removed_member_immediately_loses_access_with_existing_token():
    # 1. Create an active organization with an owner and a separate active member
    _, _, org_id, owner_headers = register_org_owner(
        unique_email("p2c_s13_owner"), "Scenario 13 Org"
    )
    member_email = unique_email("p2c_s13_member")
    member_user_id, membership_id, _, _ = add_member(org_id, member_email, "recruiter")

    # 2. Authenticate as the member via /auth/login and retain their access token
    member_login = client.post(
        "/auth/login",
        json={"email": member_email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert member_login.status_code == 200, member_login.text
    member_token = member_login.json()["access_token"]
    member_org_headers = {
        "Authorization": f"Bearer {member_token}",
        "X-Organization-ID": str(org_id),
    }

    # Member can access both endpoints before removal
    assert client.get("/jobs/", headers=member_org_headers).status_code == 200
    assert client.get(f"/organizations/{org_id}/members", headers=member_org_headers).status_code == 200

    # 3-4. Owner removes the member via DELETE /organizations/{organization_id}/members/{membership_id}
    rm_res = client.delete(
        f"/organizations/{org_id}/members/{membership_id}",
        headers=owner_headers,
    )
    assert rm_res.status_code == 200, rm_res.text
    assert rm_res.json() == {"deleted": True}

    # User record remains active in the database; only membership was removed
    db = SessionLocal()
    try:
        member_user = db.get(User, member_user_id)
        assert member_user is not None and member_user.is_active is True
        assert db.get(OrganizationMembership, membership_id) is None
    finally:
        db.close()

    # 5-8. Reuse original member token -> both GET /jobs/ and GET /organizations/{id}/members return 403
    jobs_after = client.get("/jobs/", headers=member_org_headers)
    assert jobs_after.status_code == 403
    assert jobs_after.json()["detail"] == "You are not a member of this organization"

    members_after = client.get(
        f"/organizations/{org_id}/members",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert members_after.status_code == 403
    assert members_after.json()["detail"] == "You are not a member of this organization"


# ---------------------------------------------------------------------------
# AUD-18-D — Scenario #17: Inactive user & request lifecycle authorization
# ---------------------------------------------------------------------------


def test_scenario_17_inactive_user_and_request_lifecycle_authorization():
    pa_id, _, pa_headers = create_platform_admin(unique_email("p2c_s17_pa"))
    _, _, org_id, owner_headers = register_org_owner(
        unique_email("p2c_s17_owner"), "Scenario 17 Org"
    )

    # --- Case 1: Deactivated invitee cannot preview or accept an invitation (HTTP 401) ---
    invitee_email = unique_email("p2c_s17_invitee")
    invitee_id, invitee_token = register_account(invitee_email)
    invitee_headers = {"Authorization": f"Bearer {invitee_token}"}

    inv_res = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers=owner_headers,
    )
    assert inv_res.status_code == 201, inv_res.text
    inv_id = inv_res.json()["id"]
    raw_invite_token = inv_res.json()["token"]

    db = SessionLocal()
    try:
        db.get(User, invitee_id).is_active = False
        db.commit()
    finally:
        db.close()

    preview_res = client.post(
        "/organizations/invitations/preview",
        json={"token": raw_invite_token},
        headers=invitee_headers,
    )
    assert preview_res.status_code == 401

    accept_res = client.post(
        "/organizations/invitations/accept",
        json={"token": raw_invite_token},
        headers=invitee_headers,
    )
    assert accept_res.status_code == 401

    db = SessionLocal()
    try:
        inv_row = db.get(OrganizationInvitation, inv_id)
        assert inv_row is not None and inv_row.status == "pending" and inv_row.accepted_at is None
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == invitee_id,
            )
            .count()
            == 0
        )
    finally:
        db.close()

    # --- Case 2: Platform Admin can reject an inactive requester's pending request (HTTP 200) ---
    req2_user_id, req2_token = register_account(unique_email("p2c_s17_req_reject"))
    req2_created = client.post(
        "/organization-requests/",
        json={"organization_name": "Inactive Requester Reject Org"},
        headers={"Authorization": f"Bearer {req2_token}"},
    )
    assert req2_created.status_code == 201, req2_created.text
    req2_id = req2_created.json()["id"]

    db = SessionLocal()
    try:
        db.get(User, req2_user_id).is_active = False
        db.commit()
    finally:
        db.close()

    pa_reject = client.post(
        f"/organization-requests/{req2_id}/reject",
        json={"reason": "Requester account deactivated prior to review"},
        headers=pa_headers,
    )
    assert pa_reject.status_code == 200, pa_reject.text
    assert pa_reject.json()["status"] == "rejected"
    assert pa_reject.json()["reviewed_by"] == pa_id
    assert pa_reject.json()["review_note"] == "Requester account deactivated prior to review"
    assert pa_reject.json()["organization_id"] is None

    db = SessionLocal()
    try:
        req2_row = db.get(OrganizationRequest, req2_id)
        assert req2_row is not None and req2_row.status == "rejected"
    finally:
        db.close()

    # --- Case 3: Inactive requester cannot cancel their pending request (HTTP 401) ---
    req3_user_id, req3_token = register_account(unique_email("p2c_s17_req_cancel"))
    req3_headers = {"Authorization": f"Bearer {req3_token}"}
    req3_created = client.post(
        "/organization-requests/",
        json={"organization_name": "Inactive Requester Cancel Org"},
        headers=req3_headers,
    )
    assert req3_created.status_code == 201, req3_created.text
    req3_id = req3_created.json()["id"]

    db = SessionLocal()
    try:
        db.get(User, req3_user_id).is_active = False
        db.commit()
    finally:
        db.close()

    cancel_res = client.post(
        f"/organization-requests/{req3_id}/cancel",
        headers=req3_headers,
    )
    assert cancel_res.status_code == 401

    db = SessionLocal()
    try:
        req3_row = db.get(OrganizationRequest, req3_id)
        assert req3_row is not None
        assert req3_row.status == "pending"
        assert req3_row.cancelled_at is None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Section 3C — Smoke-test CLI environment, argument, and unreachable API tests
# ---------------------------------------------------------------------------


def test_smoke_test_cli_environment_argument_and_unreachable_server_handling(
    monkeypatch, capsys
):
    # 1. Missing or blank Platform Admin environment variables -> exit code 1 before any HTTP call
    for email_val, pw_val in (("", ""), ("   ", "secret"), ("admin@example.com", "")):
        monkeypatch.setenv("SMOKE_PLATFORM_ADMIN_EMAIL", email_val)
        monkeypatch.setenv("SMOKE_PLATFORM_ADMIN_PASSWORD", pw_val)
        monkeypatch.setattr("sys.argv", ["smoke_test.py"])
        assert smoke_test.main() == 1
        out = capsys.readouterr().out
        assert "Missing Platform Admin credentials" in out

    # 2. --help exits cleanly with code 0
    monkeypatch.setattr("sys.argv", ["smoke_test.py", "--help"])
    with pytest.raises(SystemExit) as help_exc:
        smoke_test.main()
    assert help_exc.value.code == 0
    capsys.readouterr()

    # 3. Unreachable local backend (--base-url) fails safely with exit code 1 and cleans up
    monkeypatch.setenv("SMOKE_PLATFORM_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("SMOKE_PLATFORM_ADMIN_PASSWORD", "Smoke-Admin-Pass-123!")
    custom_local_url = "http://127.0.0.1:18999"
    monkeypatch.setattr("sys.argv", ["smoke_test.py", "--base-url", custom_local_url])

    observed_base_urls: list[str] = []

    class FakeUnreachableClient:
        def __init__(self, *, base_url: str, timeout: int):
            observed_base_urls.append(str(base_url))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, path: str, **kwargs):
            raise httpx.ConnectError("Simulated connection failure")

        def post(self, path: str, **kwargs):
            raise httpx.ConnectError("Simulated logout failure")

    monkeypatch.setattr(smoke_test.httpx, "Client", FakeUnreachableClient)
    assert smoke_test.main() == 1
    out = capsys.readouterr().out
    assert "Cannot reach the backend" in out
    assert observed_base_urls == [custom_local_url, custom_local_url, custom_local_url]

    # 4. DOCX builder and no-op cleanup helper behave deterministically
    docx_bytes = smoke_test.make_docx(["Line 1", "Line 2"])
    assert docx_bytes.startswith(b"PK\x03\x04")
    smoke_test.cleanup_smoke_job(None, None, None)
