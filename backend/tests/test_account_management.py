"""Tests for user profile update, password change, forgot/reset password, and account deletion."""
from datetime import datetime, timedelta, timezone
import re

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.config import settings
from app.core.security import hash_password
from app.database import SessionLocal
from app.models.models import (
    AuthOtpChallenge,
    JobPosting,
    OrganizationMembership,
    OrganizationRequest,
    RefreshToken,
    User,
    UserOAuthAccount,
)
from app.ops_admin import auth as ops_auth
from app.routers import auth as auth_router
from app.services import otp as otp_service
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    isolated_migration_schema,
    register_account,
    register_org_owner,
    unique_email,
)


client = TestClient(app)
OPS_USER = "ops-account-mgmt"
OPS_PASS = "Ops-Account-Secret-123!"
OPS_PASS_HASH = hash_password(OPS_PASS)


def _login_ops_client(monkeypatch) -> tuple[TestClient, str]:
    ops_auth.clear_ops_login_rate_limits()
    monkeypatch.setattr(settings, "OPS_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "OPS_ADMIN_USERNAME", OPS_USER)
    monkeypatch.setattr(settings, "OPS_ADMIN_PASSWORD_HASH", OPS_PASS_HASH)
    monkeypatch.setattr(settings, "OPS_ADMIN_LOGIN_MAX_ATTEMPTS", 5)

    ops_client = TestClient(app, base_url="https://testserver")
    resp = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/login",
        data={"username": OPS_USER, "password": OPS_PASS},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    dash = ops_client.get(f"{settings.OPS_ADMIN_PATH}/")
    assert dash.status_code == 200
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', dash.text)
    assert match
    return ops_client, match.group(1)


def test_migration_b2c3d4e5f7a8_round_trip(monkeypatch):
    with isolated_migration_schema(monkeypatch, "usr_del_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        cols_up = {c["name"] for c in inspect(isolated_engine).get_columns("users", schema=schema_name)}
        assert "deleted_at" in cols_up

        command.downgrade(alembic_cfg, "a1b2c3d4e6f7")
        isolated_engine.dispose()

        cols_down = {c["name"] for c in inspect(isolated_engine).get_columns("users", schema=schema_name)}
        assert "deleted_at" not in cols_down

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()
        cols_reup = {c["name"] for c in inspect(isolated_engine).get_columns("users", schema=schema_name)}
        assert "deleted_at" in cols_reup


def test_update_user_profile_full_name():
    email = unique_email("profile_upd")
    user_id, token = register_account(email)
    headers = {"Authorization": f"Bearer {token}"}

    # Unauthenticated rejected
    assert client.patch("/auth/me", json={"full_name": "Anon"}).status_code == 401

    # Validation checks
    assert client.patch("/auth/me", json={"full_name": "A" * 161}, headers=headers).status_code == 422
    assert client.patch("/auth/me", json={"email": "hack@example.com"}, headers=headers).status_code == 422

    # Update & trim full name
    ok = client.patch("/auth/me", json={"full_name": "  Taylor Recruiter  "}, headers=headers)
    assert ok.status_code == 200, ok.text
    assert ok.json()["id"] == user_id
    assert ok.json()["email"] == email
    assert ok.json()["full_name"] == "Taylor Recruiter"

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["full_name"] == "Taylor Recruiter"

    # Blank string clears full_name to None
    cleared = client.patch("/auth/me", json={"full_name": "   "}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["full_name"] is None


def test_change_password_verifies_current_and_revokes_other_sessions():
    email = unique_email("pwd_chg")
    _, token = register_account(email)
    headers = {"Authorization": f"Bearer {token}"}

    # Create two refresh sessions via login
    session1 = TestClient(app)
    r1 = session1.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD})
    assert r1.status_code == 200

    session2 = TestClient(app)
    r2 = session2.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD})
    assert r2.status_code == 200

    # Wrong current password -> 401
    bad = session1.post(
        "/auth/password/change",
        json={"current_password": "WrongPassword123!", "new_password": "NewStrongPassword123!"},
        headers=headers,
    )
    assert bad.status_code == 401

    # Same password -> 400
    same = session1.post(
        "/auth/password/change",
        json={"current_password": DEFAULT_TEST_PASSWORD, "new_password": DEFAULT_TEST_PASSWORD},
        headers=headers,
    )
    assert same.status_code == 400

    # Too short -> 422
    short = session1.post(
        "/auth/password/change",
        json={"current_password": DEFAULT_TEST_PASSWORD, "new_password": "short"},
        headers=headers,
    )
    assert short.status_code == 422

    # Valid change in session1 keeps session1 refresh valid and revokes session2 refresh
    new_pw = "UpdatedStrongPassword456!"
    ok = session1.post(
        "/auth/password/change",
        json={"current_password": DEFAULT_TEST_PASSWORD, "new_password": new_pw},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["has_password"] is True

    assert session1.post("/auth/refresh").status_code == 200
    assert session2.post("/auth/refresh").status_code == 401

    # Old password fails, new password succeeds
    assert client.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": new_pw}).status_code == 200


def test_forgot_and_reset_password_anti_enumeration_and_session_revocation(monkeypatch):
    auth_router.clear_login_rate_limits()
    otp_service.clear_otp_ip_rate_limits()

    sent_emails: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        otp_service,
        "send_otp_email",
        lambda to_email, code, purpose, expires_minutes: sent_emails.append((to_email, code, purpose)),
    )

    # Unknown email returns 200 and sends NO email
    unknown_resp = client.post("/auth/password/forgot", json={"email": unique_email("ghost_reset")})
    assert unknown_resp.status_code == 200
    assert len(sent_emails) == 0

    # Active user requests reset
    email = unique_email("pwd_reset")
    user_id, _ = register_account(email)

    login_client = TestClient(app)
    assert login_client.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD}).status_code == 200

    req_resp = client.post("/auth/password/forgot", json={"email": f"  {email.upper()}  "})
    assert req_resp.status_code == 200
    assert len(sent_emails) == 1
    assert sent_emails[0][0] == email
    assert sent_emails[0][2] == otp_service.PURPOSE_PASSWORD_RESET
    otp_code = sent_emails[0][1]

    # Wrong code fails
    bad_reset = client.post(
        "/auth/password/reset",
        json={"email": email, "code": "000000", "new_password": "ResetPassword789!"},
    )
    assert bad_reset.status_code == 401

    # Valid code resets password and revokes existing refresh sessions
    new_pw = "ResetPassword789!"
    ok_reset = client.post(
        "/auth/password/reset",
        json={"email": email, "code": otp_code, "new_password": new_pw},
    )
    assert ok_reset.status_code == 200, ok_reset.text
    assert ok_reset.json() == {"reset": True}

    # Code cannot be reused
    reuse = client.post(
        "/auth/password/reset",
        json={"email": email, "code": otp_code, "new_password": "AnotherPassword999!"},
    )
    assert reuse.status_code == 401

    # Refresh token from before reset is revoked
    assert login_client.post("/auth/refresh").status_code == 401

    # Old password fails, new password works
    assert client.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": new_pw}).status_code == 200


def test_forgot_password_two_step_otp_verify_and_reset_token(monkeypatch):
    auth_router.clear_login_rate_limits()
    otp_service.clear_otp_ip_rate_limits()

    sent_emails: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        otp_service,
        "send_otp_email",
        lambda to_email, code, purpose, expires_minutes: sent_emails.append((to_email, code, purpose)),
    )

    ghost_email = unique_email("ghost_two_step")
    assert client.post("/auth/password/forgot", json={"email": ghost_email}).status_code == 200
    assert len(sent_emails) == 0
    assert (
        client.post(
            "/auth/password/verify-otp",
            json={"email": ghost_email, "code": "123456"},
        ).status_code
        == 401
    )

    email = unique_email("two_step_reset")
    register_account(email)

    login_client = TestClient(app)
    assert login_client.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD}).status_code == 200

    assert client.post("/auth/password/forgot", json={"email": f"  {email.upper()}  "}).status_code == 200
    assert len(sent_emails) == 1
    first_code = sent_emails[0][1]
    wrong_code = "999999" if first_code != "999999" else "000000"

    # Wrong OTP fails without breaking valid code on next try
    assert (
        client.post("/auth/password/verify-otp", json={"email": email, "code": wrong_code}).status_code
        == 401
    )

    # Valid OTP issues single-use reset_token and consumes the OTP
    verify_resp = client.post("/auth/password/verify-otp", json={"email": email, "code": first_code})
    assert verify_resp.status_code == 200, verify_resp.text
    verify_body = verify_resp.json()
    assert verify_body["verified"] is True
    first_reset_token = verify_body["reset_token"]
    assert first_reset_token

    # OTP cannot be verified a second time
    assert (
        client.post("/auth/password/verify-otp", json={"email": email, "code": first_code}).status_code
        == 401
    )

    # Issuing a new forgot-password OTP invalidates any unconsumed reset_token
    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == email).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=2)}
        )
        db.commit()
    finally:
        db.close()

    assert client.post("/auth/password/forgot", json={"email": email}).status_code == 200
    assert len(sent_emails) == 2
    second_code = sent_emails[1][1]

    stale_reset = client.post(
        "/auth/password/reset",
        json={"reset_token": first_reset_token, "new_password": "ShouldNotWork123!"},
    )
    assert stale_reset.status_code == 401

    verify_second = client.post("/auth/password/verify-otp", json={"email": email, "code": second_code})
    assert verify_second.status_code == 200
    second_reset_token = verify_second.json()["reset_token"]

    # Completing reset with reset_token succeeds, revokes sessions, and blocks replay
    new_pw = "TwoStepResetPass789!"
    ok_reset = client.post(
        "/auth/password/reset",
        json={"reset_token": second_reset_token, "new_password": new_pw},
    )
    assert ok_reset.status_code == 200, ok_reset.text
    assert ok_reset.json() == {"reset": True}

    assert (
        client.post(
            "/auth/password/reset",
            json={"reset_token": second_reset_token, "new_password": "ReplayPassword123!"},
        ).status_code
        == 401
    )
    assert login_client.post("/auth/refresh").status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": DEFAULT_TEST_PASSWORD}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": new_pw}).status_code == 200


def test_delete_account_owner_guard_password_verification_and_tombstone(monkeypatch):
    # 1. Owner cannot delete account while still owning an organization
    owner_email = unique_email("del_owner_blk")
    owner_id, owner_token, org_id, owner_headers = register_org_owner(owner_email, "Owned Workspace")
    owner_blk = client.request(
        "DELETE",
        "/auth/me",
        json={"password": DEFAULT_TEST_PASSWORD},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert owner_blk.status_code == 409
    assert "Owned Workspace" in owner_blk.json()["detail"]

    # 2. Non-owner member (recruiter) who created a job and has a pending org request
    member_email = unique_email("del_member")
    member_id, _, _, member_headers = add_member(org_id, member_email, "recruiter")

    member_client = TestClient(app)
    login_resp = member_client.post("/auth/login", json={"email": member_email, "password": DEFAULT_TEST_PASSWORD})
    assert login_resp.status_code == 200
    member_access = login_resp.json()["access_token"]
    member_auth_headers = {"Authorization": f"Bearer {member_access}"}

    job_resp = member_client.post(
        "/jobs/",
        json={
            "title": "QA Engineer",
            "description": "Automated testing",
            "required_skills": ["Python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers={"Authorization": f"Bearer {member_access}", "X-Organization-ID": str(org_id)},
    )
    assert job_resp.status_code == 200
    job_id = job_resp.json()["id"]

    req_resp = member_client.post(
        "/organization-requests/",
        json={"organization_name": "Member Future Org"},
        headers=member_auth_headers,
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]

    db = SessionLocal()
    try:
        db.add(
            UserOAuthAccount(
                user_id=member_id,
                provider="google",
                provider_user_id=f"sub_{member_id}",
                provider_email=member_email,
            )
        )
        db.commit()
    finally:
        db.close()

    # Missing password -> 400
    assert (
        member_client.request("DELETE", "/auth/me", json={}, headers=member_auth_headers).status_code
        == 400
    )

    # Wrong password -> 401 and account remains active
    assert (
        member_client.request(
            "DELETE",
            "/auth/me",
            json={"password": "WrongPassword123!"},
            headers=member_auth_headers,
        ).status_code
        == 401
    )
    assert member_client.get("/auth/me", headers=member_auth_headers).status_code == 200

    # Valid password -> 200, PII scrubbed, cookie cleared, memberships/tokens/oauth removed
    ok_del = member_client.request(
        "DELETE",
        "/auth/me",
        json={"password": DEFAULT_TEST_PASSWORD},
        headers=member_auth_headers,
    )
    assert ok_del.status_code == 200, ok_del.text
    assert ok_del.json() == {"deleted": True}

    # Old access token and refresh cookie are rejected
    assert member_client.get("/auth/me", headers=member_auth_headers).status_code == 401
    assert member_client.post("/auth/refresh").status_code == 401

    db = SessionLocal()
    try:
        scrubbed = db.get(User, member_id)
        assert scrubbed is not None
        assert scrubbed.is_active is False
        assert scrubbed.deleted_at is not None
        assert scrubbed.full_name is None
        assert scrubbed.hashed_password is None
        assert scrubbed.email_verified_at is None
        assert scrubbed.two_factor_enabled is False
        assert scrubbed.email.startswith(f"deleted-user-{member_id}-")
        assert scrubbed.email.endswith("@deleted.invalid")

        assert db.query(RefreshToken).filter(RefreshToken.user_id == member_id).count() == 0
        assert db.query(UserOAuthAccount).filter(UserOAuthAccount.user_id == member_id).count() == 0
        assert db.query(OrganizationMembership).filter(OrganizationMembership.user_id == member_id).count() == 0
        assert db.query(AuthOtpChallenge).filter(AuthOtpChallenge.user_id == member_id).count() == 0

        # Pending request was cancelled and existing job remains intact
        req_row = db.get(OrganizationRequest, req_id)
        assert req_row is not None and req_row.status == "cancelled"
        assert db.get(JobPosting, job_id) is not None
    finally:
        db.close()

    # Original email can re-register cleanly
    re_id, _ = register_account(member_email)
    assert re_id != member_id

    # Ops Admin cannot reactivate a deleted user account
    ops_client, csrf_token = _login_ops_client(monkeypatch)
    toggle_resp = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/users/{member_id}/toggle-active",
        data={"csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert toggle_resp.status_code == 200
    assert "Cannot reactivate a deleted user account" in toggle_resp.text


def test_delete_passwordless_account_with_otp(monkeypatch):
    otp_service.clear_otp_ip_rate_limits()
    sent_codes: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        otp_service,
        "send_otp_email",
        lambda to_email, code, purpose, expires_minutes: sent_codes.append((to_email, code, purpose)),
    )

    email = unique_email("del_otp_user")
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=None,
            full_name="Passwordless User",
            is_active=True,
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    finally:
        db.close()

    from app.core.security import create_access_token

    headers = {"Authorization": f"Bearer {create_access_token({'sub': email})}"}
    req = client.post("/auth/account/delete/request", headers=headers)
    assert req.status_code == 200, req.text
    challenge_token = req.json()["challenge_token"]
    assert len(sent_codes) == 1
    assert sent_codes[0][2] == otp_service.PURPOSE_DELETE_ACCOUNT

    del_resp = client.request(
        "DELETE",
        "/auth/me",
        json={"challenge_token": challenge_token, "code": sent_codes[0][1]},
        headers=headers,
    )
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json() == {"deleted": True}

    db = SessionLocal()
    try:
        user_after = db.get(User, user_id)
        assert user_after is not None and user_after.deleted_at is not None and user_after.is_active is False
    finally:
        db.close()
