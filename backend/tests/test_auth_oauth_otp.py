from datetime import datetime, timedelta, timezone
import ssl
import time
import uuid

from alembic import command
from fastapi.testclient import TestClient
from joserfc import jwt as jose_jwt
from joserfc.jwk import RSAKey
import pytest
from sqlalchemy import func, text

from app.config import settings
from app.core.security import normalize_email
from app.database import SessionLocal
from app.models.models import AuthOtpChallenge, User
from app.services import email as email_service
from app.services import google_oauth as google_oauth_service
from app.services import otp as otp_service
from main import app
from tests.org_helpers import isolated_migration_schema, provision_owner_organization


client = TestClient(app)
PASSWORD = "Auth-OAuth-Otp-Password-123!"

_TEST_RSA_KEY = RSAKey.generate_key(2048, parameters={"kid": "google-test-kid", "use": "sig"})
_TEST_JWKS = {"keys": [_TEST_RSA_KEY.as_dict(private=False)]}


@pytest.fixture(autouse=True)
def _reset_otp_ip_rate_limits():
    from app.routers.auth import clear_login_rate_limits

    otp_service.clear_otp_ip_rate_limits()
    clear_login_rate_limits()
    yield
    otp_service.clear_otp_ip_rate_limits()
    clear_login_rate_limits()


@pytest.fixture
def captured_otps(monkeypatch):
    sent: list[dict] = []

    def _fake_send(to_email: str, code: str, purpose: str, expires_minutes: int) -> None:
        sent.append(
            {
                "to_email": to_email,
                "code": code,
                "purpose": purpose,
                "expires_minutes": expires_minutes,
            }
        )

    monkeypatch.setattr(otp_service, "send_otp_email", _fake_send)
    return sent


@pytest.fixture
def google_mock(monkeypatch):
    google_oauth_service.clear_google_jwks_cache()
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-google-client-secret")

    code_tokens: dict[str, str] = {}

    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self) -> dict:
            return self._payload

    def _fake_get(url: str, timeout: float = 10.0):
        assert url == google_oauth_service.GOOGLE_JWKS_URL
        return _FakeResponse(200, _TEST_JWKS)

    def _fake_post(url: str, data: dict | None = None, timeout: float = 10.0):
        assert url == google_oauth_service.GOOGLE_TOKEN_URL
        assert data is not None
        code = data.get("code", "")
        if code not in code_tokens:
            return _FakeResponse(400, {"error": "invalid_grant"})
        return _FakeResponse(200, {"id_token": code_tokens[code]})

    monkeypatch.setattr(google_oauth_service.httpx, "get", _fake_get)
    monkeypatch.setattr(google_oauth_service.httpx, "post", _fake_post)

    def _issue_google_id_token(
        *,
        sub: str,
        email: str,
        email_verified: bool = True,
        name: str | None = "Google Recruiter",
    ) -> str:
        now_ts = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": settings.GOOGLE_CLIENT_ID,
            "sub": sub,
            "email": email,
            "email_verified": email_verified,
            "iat": now_ts,
            "exp": now_ts + 300,
        }
        if name is not None:
            claims["name"] = name
        return jose_jwt.encode({"alg": "RS256", "kid": "google-test-kid"}, claims, _TEST_RSA_KEY)

    def _issue_google_code(
        *,
        sub: str,
        email: str,
        email_verified: bool = True,
        name: str | None = "Google Recruiter",
    ) -> str:
        id_token = _issue_google_id_token(
            sub=sub,
            email=email,
            email_verified=email_verified,
            name=name,
        )
        auth_code = f"code_{uuid.uuid4().hex}"
        code_tokens[auth_code] = id_token
        return auth_code

    _issue_google_code.issue_id_token = _issue_google_id_token  # type: ignore[attr-defined]
    yield _issue_google_code
    google_oauth_service.clear_google_jwks_cache()


def test_auth_config_endpoint_reflects_google_settings(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", None)
    disabled = client.get("/auth/config")
    assert disabled.status_code == 200
    assert disabled.json() == {
        "google_enabled": False,
        "google_client_id": None,
        "otp_enabled": True,
        "require_email_verification_on_register": True,
    }

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "  cid-123  ")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "  sec-456  ")
    enabled = client.get("/auth/config")
    assert enabled.status_code == 200
    assert enabled.json()["google_enabled"] is True
    assert enabled.json()["google_client_id"] == "cid-123"


def test_google_oauth_returns_503_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", None)
    resp = client.post("/auth/google", json={"code": "fake-code"})
    assert resp.status_code == 503


def test_google_oauth_register_login_link_and_safety_checks(google_mock, captured_otps):
    uid = uuid.uuid4().hex
    email = f"Google.User_{uid}@Example.COM"
    canonical = normalize_email(email)
    sub = f"google-sub-{uid}"

    code1 = google_mock(sub=sub, email=email, email_verified=True, name="Google User")
    reg_resp = client.post("/auth/google", json={"code": code1})
    assert reg_resp.status_code == 200, reg_resp.text
    token = reg_resp.json()["access_token"]
    assert reg_resp.cookies.get("refresh_token")

    # Password login against Google-only user must cleanly return 401 (never 500)
    pw_attempt = client.post("/auth/login", json={"email": canonical, "password": PASSWORD})
    assert pw_attempt.status_code == 401
    assert pw_attempt.json() == {"detail": "Invalid credentials"}

    # Check /auth/me and /auth/security
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == canonical
    assert me.json()["full_name"] == "Google User"

    sec = client.get("/auth/security", headers={"Authorization": f"Bearer {token}"})
    assert sec.status_code == 200
    sec_data = sec.json()
    assert sec_data["email_verified"] is True
    assert sec_data["has_password"] is False
    assert sec_data["two_factor_enabled"] is False
    assert sec_data["oauth_providers"] == ["google"]

    # Subsequent sign-in with same Google sub works
    code2 = google_mock(sub=sub, email=canonical, email_verified=True)
    login_again = client.post("/auth/google", json={"code": code2})
    assert login_again.status_code == 200

    # Existing email-verified password user links by verified email and keeps password
    pw_email = f"pw_link_{uid}@example.com"
    pw_start = client.post(
        "/auth/register/start",
        json={"email": pw_email, "password": PASSWORD, "full_name": "PW User"},
    )
    assert pw_start.status_code == 200
    pw_verify = client.post(
        "/auth/register/verify",
        json={
            "challenge_token": pw_start.json()["challenge_token"],
            "code": captured_otps[-1]["code"],
        },
    )
    assert pw_verify.status_code == 200
    pw_sub = f"google-pw-sub-{uid}"
    link_code = google_mock(sub=pw_sub, email=pw_email.upper(), email_verified=True)
    linked = client.post("/auth/google", json={"code": link_code})
    assert linked.status_code == 200
    linked_sec = client.get(
        "/auth/security",
        headers={"Authorization": f"Bearer {linked.json()['access_token']}"},
    ).json()
    assert linked_sec["has_password"] is True
    assert linked_sec["email_verified"] is True
    assert linked_sec["oauth_providers"] == ["google"]

    # Mismatched Google sub for same email -> 409 conflict
    different_sub_code = google_mock(sub=f"other-sub-{uid}", email=pw_email, email_verified=True)
    conflict = client.post("/auth/google", json={"code": different_sub_code})
    assert conflict.status_code == 409

    # Unverified Google email -> 400
    unverified_code = google_mock(
        sub=f"unverified-{uid}",
        email=f"unverified_{uid}@example.com",
        email_verified=False,
    )
    unverified_resp = client.post("/auth/google", json={"code": unverified_code})
    assert unverified_resp.status_code == 400

    # Inactive user -> 401
    db = SessionLocal()
    try:
        user_row = db.query(User).filter(User.email == canonical).one()
        user_row.is_active = False
        db.commit()
    finally:
        db.close()

    inactive_code = google_mock(sub=sub, email=canonical, email_verified=True)
    inactive_resp = client.post("/auth/google", json={"code": inactive_code})
    assert inactive_resp.status_code == 401


def test_passwordless_email_otp_register_login_security_and_anti_enumeration(captured_otps):
    uid = uuid.uuid4().hex
    email = f"OtpUser_{uid}@Example.COM"
    canonical = normalize_email(email)

    # Anti-enumeration on unknown login email: returns generic 200 and sends NO email
    unknown_req = client.post("/auth/otp/request", json={"email": email, "purpose": "login"})
    assert unknown_req.status_code == 200
    assert len(captured_otps) == 0

    # Register via passwordless OTP
    reg_req = client.post("/auth/otp/request", json={"email": email, "purpose": "register"})
    assert reg_req.status_code == 200
    assert len(captured_otps) == 1
    code = captured_otps[-1]["code"]
    assert captured_otps[-1]["to_email"] == canonical

    # Immediate resend hits 429 cooldown
    cooldown_hit = client.post("/auth/otp/request", json={"email": email, "purpose": "register"})
    assert cooldown_hit.status_code == 429

    # Verify register OTP -> creates passwordless verified user and sets cookie
    reg_verify = client.post(
        "/auth/otp/verify",
        json={
            "email": email,
            "code": code,
            "purpose": "register",
            "full_name": "OTP Recruiter",
        },
    )
    assert reg_verify.status_code == 200, reg_verify.text
    assert reg_verify.cookies.get("refresh_token")

    # Single-use replay rejected
    replay = client.post(
        "/auth/otp/verify",
        json={"email": email, "code": code, "purpose": "register"},
    )
    assert replay.status_code == 401

    # Duplicate passwordless register rejected cleanly
    dup_req = client.post("/auth/otp/request", json={"email": canonical, "purpose": "register"})
    assert dup_req.status_code == 400

    # Passwordless login: request OTP, check lockout after OTP_MAX_ATTEMPTS wrong guesses
    login_req = client.post("/auth/otp/request", json={"email": email, "purpose": "login"})
    assert login_req.status_code == 200
    assert len(captured_otps) == 2
    login_code = captured_otps[-1]["code"]
    wrong_code = "999999" if login_code != "999999" else "000000"

    for _ in range(settings.OTP_MAX_ATTEMPTS):
        bad = client.post(
            "/auth/otp/verify",
            json={"email": canonical, "code": wrong_code, "purpose": "login"},
        )
        assert bad.status_code == 401

    # Even the real code is now locked out / consumed
    after_lockout = client.post(
        "/auth/otp/verify",
        json={"email": canonical, "code": login_code, "purpose": "login"},
    )
    assert after_lockout.status_code == 401

    # Simulate cooldown elapsed in DB, issue new OTP, test expiry & fresh login
    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == canonical).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=5)}
        )
        db.commit()
    finally:
        db.close()

    login_req2 = client.post("/auth/otp/request", json={"email": canonical, "purpose": "login"})
    assert login_req2.status_code == 200
    expired_code = captured_otps[-1]["code"]

    db = SessionLocal()
    try:
        latest_row = (
            db.query(AuthOtpChallenge)
            .filter(AuthOtpChallenge.email == canonical, AuthOtpChallenge.consumed_at.is_(None))
            .one()
        )
        latest_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        latest_row.created_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()

    expired_resp = client.post(
        "/auth/otp/verify",
        json={"email": canonical, "code": expired_code, "purpose": "login"},
    )
    assert expired_resp.status_code == 401

    # Fresh request succeeds
    login_req3 = client.post("/auth/otp/request", json={"email": canonical, "purpose": "login"})
    assert login_req3.status_code == 200
    good_code = captured_otps[-1]["code"]
    login_ok = client.post(
        "/auth/otp/verify",
        json={"email": canonical, "code": good_code, "purpose": "login"},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["access_token"]

    # Inactive user login OTP request sends NO email
    db = SessionLocal()
    try:
        user_row = db.query(User).filter(User.email == canonical).one()
        user_row.is_active = False
        db.commit()
    finally:
        db.close()

    before_count = len(captured_otps)
    inactive_req = client.post("/auth/otp/request", json={"email": canonical, "purpose": "login"})
    assert inactive_req.status_code == 200
    assert len(captured_otps) == before_count


def test_verified_password_registration_with_otp_and_resend(captured_otps):
    uid = uuid.uuid4().hex
    email = f"VerifiedReg_{uid}@Example.COM"
    canonical = normalize_email(email)

    start = client.post(
        "/auth/register/start",
        json={"email": email, "password": PASSWORD, "full_name": "Verified Recruiter"},
    )
    assert start.status_code == 200, start.text
    start_body = start.json()
    assert start_body["requires_otp"] is True
    assert start_body["challenge_token"]
    assert len(captured_otps) == 1
    first_code = captured_otps[-1]["code"]

    # User must NOT exist before OTP verification, and challenge payload must NOT contain plaintext password
    db = SessionLocal()
    try:
        assert db.query(User).filter(func.lower(User.email) == canonical).first() is None
        row = db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == canonical).one()
        assert row.payload_json["hashed_password"] != PASSWORD
        assert row.payload_json["hashed_password"].startswith("$2b$")
    finally:
        db.close()

    # Immediate resend hits cooldown 429
    too_soon = client.post(
        "/auth/register/resend",
        json={"challenge_token": start_body["challenge_token"]},
    )
    assert too_soon.status_code == 429

    # Age challenge past cooldown and resend
    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == canonical).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=2)}
        )
        db.commit()
    finally:
        db.close()

    resent = client.post(
        "/auth/register/resend",
        json={"challenge_token": start_body["challenge_token"]},
    )
    assert resent.status_code == 200
    resent_body = resent.json()
    assert len(captured_otps) == 2
    second_code = captured_otps[-1]["code"]

    # Old challenge/code is invalidated
    old_verify = client.post(
        "/auth/register/verify",
        json={"challenge_token": start_body["challenge_token"], "code": first_code},
    )
    assert old_verify.status_code == 401

    # New challenge/code activates verified user and sets cookie
    verified = client.post(
        "/auth/register/verify",
        json={"challenge_token": resent_body["challenge_token"], "code": second_code},
    )
    assert verified.status_code == 200, verified.text
    assert verified.cookies.get("refresh_token")

    sec = client.get(
        "/auth/security",
        headers={"Authorization": f"Bearer {verified.json()['access_token']}"},
    ).json()
    assert sec["email_verified"] is True
    assert sec["has_password"] is True

    # Password login works normally
    pw_login = client.post("/auth/login", json={"email": canonical, "password": PASSWORD})
    assert pw_login.status_code == 200
    assert "access_token" in pw_login.json()


def test_email_2fa_enable_login_challenge_resend_disable_and_global_default(captured_otps, monkeypatch):
    uid = uuid.uuid4().hex
    email = f"twofa_{uid}@example.com"
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "2FA Recruiter"},
    )
    assert reg.status_code == 200
    access_token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    # Enable 2FA flow
    req_enable = client.post("/auth/2fa/enable/request", headers=headers)
    assert req_enable.status_code == 200
    enable_token = req_enable.json()["challenge_token"]
    enable_code = captured_otps[-1]["code"]

    verify_enable = client.post(
        "/auth/2fa/enable/verify",
        json={"challenge_token": enable_token, "code": enable_code},
        headers=headers,
    )
    assert verify_enable.status_code == 200
    assert verify_enable.json()["two_factor_enabled"] is True
    assert verify_enable.json()["email_verified"] is True

    # Password login now issues 2FA challenge WITHOUT setting refresh cookie
    login_step1 = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login_step1.status_code == 200
    body = login_step1.json()
    assert body["requires_otp"] is True
    assert body["challenge_token"]
    assert "access_token" not in body
    assert not login_step1.cookies.get("refresh_token")

    # Challenge token must NOT authenticate protected endpoints
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {body['challenge_token']}"}).status_code
        == 401
    )

    # Resend respects cooldown, then works after cooldown
    assert (
        client.post("/auth/login/resend-otp", json={"challenge_token": body["challenge_token"]}).status_code
        == 429
    )

    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == email).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=2)}
        )
        db.commit()
    finally:
        db.close()

    resent_login = client.post(
        "/auth/login/resend-otp",
        json={"challenge_token": body["challenge_token"]},
    )
    assert resent_login.status_code == 200
    login_code = captured_otps[-1]["code"]

    login_step2 = client.post(
        "/auth/login/verify-otp",
        json={"challenge_token": resent_login.json()["challenge_token"], "code": login_code},
    )
    assert login_step2.status_code == 200
    assert login_step2.json()["access_token"]
    assert login_step2.cookies.get("refresh_token")

    # Disabling 2FA requires password
    assert client.post("/auth/2fa/disable", json={}, headers=headers).status_code == 400
    assert client.post("/auth/2fa/disable", json={"password": "wrong-password"}, headers=headers).status_code == 401
    disabled = client.post("/auth/2fa/disable", json={"password": PASSWORD}, headers=headers)
    assert disabled.status_code == 200
    assert disabled.json()["two_factor_enabled"] is False

    # Direct login returns Token again
    direct_login = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert direct_login.status_code == 200
    assert "access_token" in direct_login.json()

    # Global AUTH_REQUIRE_2FA_DEFAULT=True forces 2FA even when user.two_factor_enabled is False
    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == email).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=2)}
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(settings, "AUTH_REQUIRE_2FA_DEFAULT", True)
    forced_2fa = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert forced_2fa.status_code == 200
    assert forced_2fa.json()["requires_otp"] is True


def test_google_oauth_evicts_unverified_pre_account_takeover(google_mock, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ALLOW_UNVERIFIED_REGISTER", True)
    uid = uuid.uuid4().hex
    victim_email = f"victim_{uid}@example.com"

    # Attacker pre-registers victim email without verifying email ownership.
    squatter_reg = client.post(
        "/auth/register",
        json={"email": victim_email, "password": PASSWORD, "full_name": "Squatter"},
    )
    assert squatter_reg.status_code == 200
    squatter_refresh = squatter_reg.cookies.get("refresh_token")
    assert squatter_refresh

    # Real owner signs in via Google OAuth; unverified password and sessions must be evicted.
    owner_code = google_mock(
        sub=f"real-owner-{uid}",
        email=victim_email,
        email_verified=True,
        name="Real Owner",
    )
    google_resp = client.post("/auth/google", json={"code": owner_code})
    assert google_resp.status_code == 200
    owner_token = google_resp.json()["access_token"]

    sec = client.get("/auth/security", headers={"Authorization": f"Bearer {owner_token}"}).json()
    assert sec["has_password"] is False
    assert sec["email_verified"] is True
    assert sec["oauth_providers"] == ["google"]

    assert (
        client.post("/auth/login", json={"email": victim_email, "password": PASSWORD}).status_code
        == 401
    )
    assert (
        client.post("/auth/refresh", cookies={"refresh_token": squatter_refresh}).status_code
        == 401
    )


def test_unverified_register_gating_and_invitation_verification(monkeypatch, captured_otps):
    uid = uuid.uuid4().hex
    owner_email = f"org_owner_{uid}@example.com"
    invitee_email = f"invitee_{uid}@example.com"

    # Legacy /auth/register is blocked when AUTH_ALLOW_UNVERIFIED_REGISTER is False.
    monkeypatch.setattr(settings, "AUTH_ALLOW_UNVERIFIED_REGISTER", False)
    blocked_reg = client.post(
        "/auth/register",
        json={"email": invitee_email, "password": PASSWORD},
    )
    assert blocked_reg.status_code == 403

    # Verified owner creates org and invites invitee.
    owner_start = client.post(
        "/auth/register/start",
        json={"email": owner_email, "password": PASSWORD},
    )
    assert owner_start.status_code == 200
    owner_verify = client.post(
        "/auth/register/verify",
        json={
            "challenge_token": owner_start.json()["challenge_token"],
            "code": captured_otps[-1]["code"],
        },
    )
    assert owner_verify.status_code == 200
    owner_token = owner_verify.json()["access_token"]
    org_id = provision_owner_organization(owner_email, name=f"Verified Org {uid}")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers={"Authorization": f"Bearer {owner_token}", "X-Organization-ID": str(org_id)},
    )
    assert inv.status_code == 201
    invite_token = inv.json()["token"]

    # Temporarily create an unverified user (e.g. from legacy seed) and verify invite gating.
    monkeypatch.setattr(settings, "AUTH_ALLOW_UNVERIFIED_REGISTER", True)
    unverified_reg = client.post(
        "/auth/register",
        json={"email": invitee_email, "password": PASSWORD},
    )
    assert unverified_reg.status_code == 200
    unverified_headers = {"Authorization": f"Bearer {unverified_reg.json()['access_token']}"}

    monkeypatch.setattr(settings, "AUTH_ALLOW_UNVERIFIED_REGISTER", False)
    assert (
        client.post(
            "/organizations/invitations/preview",
            json={"token": invite_token},
            headers=unverified_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/organizations/invitations/accept",
            json={"token": invite_token},
            headers=unverified_headers,
        ).status_code
        == 403
    )


def test_2fa_enforcement_blocks_passwordless_bypass_and_secures_google_and_disable(
    google_mock, captured_otps, monkeypatch
):
    uid = uuid.uuid4().hex

    # 1. Password account with 2FA enabled cannot bypass password via /auth/otp/request + /verify.
    pw_email = f"pw2fa_{uid}@example.com"
    start = client.post("/auth/register/start", json={"email": pw_email, "password": PASSWORD})
    assert start.status_code == 200
    reg = client.post(
        "/auth/register/verify",
        json={"challenge_token": start.json()["challenge_token"], "code": captured_otps[-1]["code"]},
    )
    assert reg.status_code == 200
    pw_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    en_req = client.post("/auth/2fa/enable/request", headers=pw_headers)
    assert en_req.status_code == 200
    en_ver = client.post(
        "/auth/2fa/enable/verify",
        json={"challenge_token": en_req.json()["challenge_token"], "code": captured_otps[-1]["code"]},
        headers=pw_headers,
    )
    assert en_ver.status_code == 200

    before_otp_count = len(captured_otps)
    otp_req = client.post("/auth/otp/request", json={"email": pw_email, "purpose": "login"})
    assert otp_req.status_code == 200
    assert len(captured_otps) == before_otp_count
    assert (
        client.post(
            "/auth/otp/verify",
            json={"email": pw_email, "code": "123456", "purpose": "login"},
        ).status_code
        == 401
    )

    # 2. Google user with 2FA enabled must complete 2FA challenge before receiving tokens.
    g_email = f"g2fa_{uid}@example.com"
    g_sub = f"g2fa-sub-{uid}"
    g_resp = client.post(
        "/auth/google",
        json={"code": google_mock(sub=g_sub, email=g_email, email_verified=True)},
    )
    assert g_resp.status_code == 200
    g_headers = {"Authorization": f"Bearer {g_resp.json()['access_token']}"}

    g_en_req = client.post("/auth/2fa/enable/request", headers=g_headers)
    assert g_en_req.status_code == 200
    g_en_ver = client.post(
        "/auth/2fa/enable/verify",
        json={"challenge_token": g_en_req.json()["challenge_token"], "code": captured_otps[-1]["code"]},
        headers=g_headers,
    )
    assert g_en_ver.status_code == 200

    g_login_2fa = client.post(
        "/auth/google",
        json={"code": google_mock(sub=g_sub, email=g_email, email_verified=True)},
    )
    assert g_login_2fa.status_code == 200
    g_body = g_login_2fa.json()
    assert g_body["requires_otp"] is True
    assert "access_token" not in g_body
    assert not g_login_2fa.cookies.get("refresh_token")

    g_complete = client.post(
        "/auth/login/verify-otp",
        json={"challenge_token": g_body["challenge_token"], "code": captured_otps[-1]["code"]},
    )
    assert g_complete.status_code == 200
    assert g_complete.json()["access_token"]
    assert g_complete.cookies.get("refresh_token")

    # 3. Passwordless/Google user cannot disable 2FA with {} and must verify OTP challenge.
    assert client.post("/auth/2fa/disable", json={}, headers=g_headers).status_code == 400
    dis_req = client.post("/auth/2fa/disable/request", headers=g_headers)
    assert dis_req.status_code == 200
    dis_ok = client.post(
        "/auth/2fa/disable",
        json={
            "challenge_token": dis_req.json()["challenge_token"],
            "code": captured_otps[-1]["code"],
        },
        headers=g_headers,
    )
    assert dis_ok.status_code == 200
    assert dis_ok.json()["two_factor_enabled"] is False

    # Global AUTH_REQUIRE_2FA_DEFAULT=True also forces 2FA on Google sign-in.
    monkeypatch.setattr(settings, "AUTH_REQUIRE_2FA_DEFAULT", True)
    db = SessionLocal()
    try:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == g_email).update(
            {AuthOtpChallenge.created_at: datetime.now(timezone.utc) - timedelta(minutes=2)}
        )
        db.commit()
    finally:
        db.close()
    forced_g = client.post(
        "/auth/google",
        json={"code": google_mock(sub=g_sub, email=g_email, email_verified=True)},
    )
    assert forced_g.status_code == 200
    assert forced_g.json()["requires_otp"] is True


def test_google_redirect_uri_allowlist_id_token_replay_and_jwks_dos_guard(
    google_mock, monkeypatch
):
    uid = uuid.uuid4().hex
    email = f"gsecurity_{uid}@example.com"
    sub = f"gsec-sub-{uid}"

    # Disallowed redirect_uri rejected before Google token exchange.
    bad_redirect = client.post(
        "/auth/google",
        json={"code": "unused-code", "redirect_uri": "https://evil.example/cb"},
    )
    assert bad_redirect.status_code == 400

    # Raw id_token accepted once and replay-rejected on second submission.
    id_token = google_mock.issue_id_token(sub=sub, email=email, email_verified=True)
    first_use = client.post("/auth/google", json={"id_token": id_token})
    assert first_use.status_code == 200
    replay = client.post("/auth/google", json={"id_token": id_token})
    assert replay.status_code == 401

    # JWKS cache-busting DoS guard: malformed tokens and bad sigs with known kid never refetch JWKS.
    jwks_calls = 0
    original_get = google_oauth_service.httpx.get

    def _counting_get(url: str, timeout: float = 10.0):
        nonlocal jwks_calls
        jwks_calls += 1
        return original_get(url, timeout=timeout)

    google_oauth_service.clear_google_jwks_cache()
    monkeypatch.setattr(google_oauth_service.httpx, "get", _counting_get)

    assert client.post("/auth/google", json={"id_token": "not-a-jwt"}).status_code == 401
    assert jwks_calls == 0

    # Populate cache once with valid token, then tamper signature (same kid) -> 0 extra fetches.
    valid_token = google_mock.issue_id_token(
        sub=sub,
        email=email,
        email_verified=True,
        name="Fresh Token",
    )
    assert client.post("/auth/google", json={"id_token": valid_token}).status_code == 200
    assert jwks_calls == 1

    header, payload, _ = valid_token.split(".")
    tampered = f"{header}.{payload}.tampered_sig"
    assert client.post("/auth/google", json={"id_token": tampered}).status_code == 401
    assert jwks_calls == 1

    # Unknown kid within cooldown window does not bust cache.
    other_key = RSAKey.generate_key(2048, parameters={"kid": "unknown-kid-1", "use": "sig"})
    unknown_kid_token = jose_jwt.encode(
        {"alg": "RS256", "kid": "unknown-kid-1"},
        {
            "iss": "https://accounts.google.com",
            "aud": settings.GOOGLE_CLIENT_ID,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "exp": int(time.time()) + 300,
        },
        other_key,
    )
    assert client.post("/auth/google", json={"id_token": unknown_kid_token}).status_code == 401
    assert jwks_calls == 1


def test_otp_anti_enumeration_ip_limit_payload_scrubbing_and_email_tls(
    captured_otps, monkeypatch
):
    uid = uuid.uuid4().hex
    unknown_email = f"missing_enum_{uid}@example.com"

    # Unknown email on /auth/otp/request (login) hits 429 cooldown just like real accounts, sending 0 emails.
    first = client.post("/auth/otp/request", json={"email": unknown_email, "purpose": "login"})
    assert first.status_code == 200
    second = client.post("/auth/otp/request", json={"email": unknown_email, "purpose": "login"})
    assert second.status_code == 429
    assert len(captured_otps) == 0

    # Payload scrubbing after /auth/register/verify.
    reg_email = f"scrub_{uid}@example.com"
    start = client.post("/auth/register/start", json={"email": reg_email, "password": PASSWORD})
    assert start.status_code == 200
    verify = client.post(
        "/auth/register/verify",
        json={"challenge_token": start.json()["challenge_token"], "code": captured_otps[-1]["code"]},
    )
    assert verify.status_code == 200
    db = SessionLocal()
    try:
        row = (
            db.query(AuthOtpChallenge)
            .filter(
                AuthOtpChallenge.email == reg_email,
                AuthOtpChallenge.purpose == otp_service.PURPOSE_REGISTER_VERIFY,
            )
            .one()
        )
        assert row.payload_json is None
    finally:
        db.close()

    # IP rate limit enforcement.
    monkeypatch.setattr(settings, "OTP_IP_MAX_REQUESTS_PER_WINDOW", 2)
    otp_service.clear_otp_ip_rate_limits()
    assert (
        client.post(
            "/auth/otp/request",
            json={"email": f"ip1_{uid}@example.com", "purpose": "login"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/auth/otp/request",
            json={"email": f"ip2_{uid}@example.com", "purpose": "login"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/auth/otp/request",
            json={"email": f"ip3_{uid}@example.com", "purpose": "login"},
        ).status_code
        == 429
    )

    # Console email provider refuses silent drops when DEBUG=False.
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(settings, "DEBUG", False)
    with pytest.raises(RuntimeError, match="console"):
        email_service.send_otp_email(reg_email, "123456", "login_2fa", 5)

    # SMTP starttls enforces certificate verification via ssl.SSLContext.
    captured_contexts: list[ssl.SSLContext | None] = []

    class _FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int = 10):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context=None):
            captured_contexts.append(context)

        def login(self, user: str, password: str):
            return None

        def send_message(self, message):
            return None

    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSmtp)
    email_service.send_otp_email(reg_email, "123456", "login_2fa", 5)
    assert len(captured_contexts) == 1
    assert isinstance(captured_contexts[0], ssl.SSLContext)
    assert captured_contexts[0].verify_mode == ssl.CERT_REQUIRED


def test_d8b4e1f62a90_downgrade_handles_passwordless_users_in_isolated_schema(monkeypatch):
    with isolated_migration_schema(monkeypatch, "oauth_otp_mig") as (
        _schema_name,
        alembic_cfg,
        isolated_engine,
    ):
        command.upgrade(alembic_cfg, "head")
        with isolated_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, is_active, is_platform_admin, two_factor_enabled) "
                    "VALUES (:email, NULL, true, false, false)"
                ),
                {"email": "oauth-only@example.com"},
            )

        command.downgrade(alembic_cfg, "c7f3a8e52d41")
        with isolated_engine.connect() as conn:
            stored_pw = conn.execute(
                text("SELECT hashed_password FROM users WHERE email = :email"),
                {"email": "oauth-only@example.com"},
            ).scalar_one()
            assert stored_pw == "!passwordless-downgraded"

        command.upgrade(alembic_cfg, "head")


def test_google_only_user_with_2fa_cannot_bypass_via_passwordless_otp(
    google_mock, captured_otps
):
    uid = uuid.uuid4().hex
    g_email = f"gonly_2fa_{uid}@example.com"
    g_sub = f"gonly-sub-{uid}"

    # Create a Google-only user (hashed_password is None) and enable 2FA.
    g_resp = client.post(
        "/auth/google",
        json={"code": google_mock(sub=g_sub, email=g_email, email_verified=True)},
    )
    assert g_resp.status_code == 200
    g_headers = {"Authorization": f"Bearer {g_resp.json()['access_token']}"}

    en_req = client.post("/auth/2fa/enable/request", headers=g_headers)
    assert en_req.status_code == 200
    en_ver = client.post(
        "/auth/2fa/enable/verify",
        json={"challenge_token": en_req.json()["challenge_token"], "code": captured_otps[-1]["code"]},
        headers=g_headers,
    )
    assert en_ver.status_code == 200
    assert en_ver.json()["two_factor_enabled"] is True

    # Passwordless OTP login request must suppress delivery for Google+2FA accounts.
    before_otp_count = len(captured_otps)
    otp_req = client.post("/auth/otp/request", json={"email": g_email, "purpose": "login"})
    assert otp_req.status_code == 200
    assert len(captured_otps) == before_otp_count

    # Even if an unused passwordless-login OTP existed prior to 2FA enablement, verify is rejected (403).
    from app.models.models import User

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == g_email).one()
        assert user.hashed_password is None
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.email == g_email).delete(
            synchronize_session=False
        )
        db.commit()
        otp_service.issue_otp_challenge(
            db,
            email=g_email,
            purpose=otp_service.PURPOSE_PASSWORDLESS_LOGIN,
            user_id=user.id,
        )
        valid_code = captured_otps[-1]["code"]
    finally:
        db.close()

    verify_res = client.post(
        "/auth/otp/verify",
        json={"email": g_email, "code": valid_code, "purpose": "login"},
    )
    assert verify_res.status_code == 403
    assert "two-factor" in verify_res.json()["detail"].lower()

