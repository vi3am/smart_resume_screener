import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database import SessionLocal
from app.models.models import Organization, OrganizationMembership, RefreshToken, User
from app.routers import auth as auth_router
from app.routers.auth import _token_hash
from main import app


client = TestClient(app)


def register(email: str, **extra):
    payload = {"email": email, "password": "Auth-Test-Password-123!", **extra}
    return client.post("/auth/register", json=payload)


def test_password_hashing_and_generic_login_failures():
    email = f"security_{uuid.uuid4().hex}@example.com"
    password = "Auth-Test-Password-123!"
    response = register(email)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type"}
    assert password not in response.text
    raw_refresh_token = response.cookies.get("refresh_token")
    assert raw_refresh_token
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie and "path=/auth" in set_cookie

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        assert user.hashed_password != password
        assert user.hashed_password.startswith("$2b$")
        refresh_row = db.query(RefreshToken).filter(
            RefreshToken.token_hash == _token_hash(raw_refresh_token)
        ).one()
        assert raw_refresh_token not in refresh_row.token_hash
    finally:
        db.close()

    wrong_password = client.post("/auth/login", json={"email": email, "password": "Wrong-Password-123!"})
    unknown_email = client.post(
        "/auth/login",
        json={"email": f"missing_{uuid.uuid4().hex}@example.com", "password": "Wrong-Password-123!"},
    )
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "Invalid credentials"}


def test_password_validation_and_role_input_rejected():
    email = f"escalation_{uuid.uuid4().hex}@example.com"
    too_long = client.post(
        "/auth/register",
        json={"email": email, "password": "a" * 73},
    )
    assert too_long.status_code == 422

    role_injection = register(email, role="admin", is_admin=True)
    assert role_injection.status_code == 422
    db = SessionLocal()
    try:
        assert db.query(User).filter(User.email == email).first() is None
    finally:
        db.close()


def test_expired_and_tampered_access_tokens_are_rejected():
    email = f"expired_{uuid.uuid4().hex}@example.com"
    assert register(email).status_code == 200
    expired = create_access_token({"sub": email}, expires_delta=timedelta(seconds=-1))

    expired_response = client.get("/jobs/", headers={"Authorization": f"Bearer {expired}"})
    assert expired_response.status_code == 401

    valid = client.post("/auth/login", json={"email": email, "password": "Auth-Test-Password-123!"}).json()["access_token"]
    header, payload, signature = valid.split(".")
    signature_bytes = bytearray(
        base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    )
    signature_bytes[0] ^= 1
    tampered_signature = base64.urlsafe_b64encode(signature_bytes).decode().rstrip("=")
    tampered = f"{header}.{payload}.{tampered_signature}"
    tampered_response = client.get("/jobs/", headers={"Authorization": f"Bearer {tampered}"})
    assert tampered_response.status_code == 401


def test_refresh_rotation_reuse_detection_and_logout_revocation():
    email = f"refresh_{uuid.uuid4().hex}@example.com"
    initial_response = register(email)
    tokens = initial_response.json()
    initial_refresh = initial_response.cookies.get("refresh_token")
    assert initial_refresh

    rotated_response = client.post("/auth/refresh", cookies={"refresh_token": initial_refresh})
    assert rotated_response.status_code == 200
    rotated = rotated_response.json()
    assert rotated["access_token"] != tokens["access_token"]
    rotated_refresh = rotated_response.cookies.get("refresh_token")
    assert rotated_refresh and rotated_refresh != initial_refresh
    assert "refresh_token" not in rotated

    replay = client.post("/auth/refresh", cookies={"refresh_token": initial_refresh})
    assert replay.status_code == 401
    family_revoked = client.post("/auth/refresh", cookies={"refresh_token": rotated_refresh})
    assert family_revoked.status_code == 401

    fresh_login_response = client.post("/auth/login", json={"email": email, "password": "Auth-Test-Password-123!"})
    fresh_login = fresh_login_response.json()
    fresh_refresh = fresh_login_response.cookies.get("refresh_token")
    logout = client.post(
        "/auth/logout",
        cookies={"refresh_token": fresh_refresh},
    )
    assert logout.status_code == 200
    after_logout = client.post("/auth/refresh", cookies={"refresh_token": fresh_refresh})
    assert after_logout.status_code == 401

    expiring_response = register(f"refresh_expiry_{uuid.uuid4().hex}@example.com")
    expiring_token = expiring_response.cookies.get("refresh_token")
    db = SessionLocal()
    try:
        row = db.query(RefreshToken).filter(RefreshToken.token_hash == _token_hash(expiring_token)).one()
        row.expires_at -= timedelta(days=60)
        db.commit()
    finally:
        db.close()
    expired_refresh = client.post("/auth/refresh", cookies={"refresh_token": expiring_token})
    assert expired_refresh.status_code == 401


def test_unauthorized_and_cross_recruiter_requests_are_denied():
    no_token = client.get("/jobs/")
    assert no_token.status_code == 401

    owner_email = f"owner_{uuid.uuid4().hex}@example.com"
    other_email = f"other_{uuid.uuid4().hex}@example.com"
    owner_tokens = register(owner_email).json()
    other_tokens = register(other_email).json()
    from tests.org_helpers import provision_owner_organization

    owner_org_id = provision_owner_organization(owner_email)
    other_org_id = provision_owner_organization(other_email)
    other_job_response = client.post(
        "/jobs/",
        json={"title": "Private role", "description": "Owned by another recruiter"},
        headers={
            "Authorization": f"Bearer {other_tokens['access_token']}",
            "X-Organization-ID": str(other_org_id),
        },
    )
    assert other_job_response.status_code == 200
    other_job_id = other_job_response.json()["id"]

    # Even a validly signed token with a forged role claim still resolves identity
    # from the database and cannot cross the recruiter ownership boundary.
    forged_role_token = create_access_token({"sub": owner_email, "role": "admin"})
    denied = client.get(
        f"/jobs/{other_job_id}",
        headers={
            "Authorization": f"Bearer {forged_role_token}",
            "X-Organization-ID": str(owner_org_id),
        },
    )
    assert denied.status_code == 404

    db = SessionLocal()
    try:
        owner = db.query(User).filter(User.email == owner_email).one()
        assert owner.role == "recruiter"
    finally:
        db.close()


def test_refresh_token_cannot_authenticate_protected_endpoint():
    email = f"refresh_auth_{uuid.uuid4().hex}@example.com"
    response = register(email)
    tokens = response.json()
    assert "refresh_token" not in tokens
    refresh_token = response.cookies.get("refresh_token")
    response = client.get("/jobs/", headers={"Authorization": f"Bearer {refresh_token}"})
    assert response.status_code == 401


@pytest.mark.parametrize(
    "email_variant_factory",
    [
        lambda uid: f"lower_{uid}@example.com",
        lambda uid: f"UPPER_{uid}@EXAMPLE.COM",
        lambda uid: f"  Mixed.Case_{uid}@Example.Com  ",
    ],
)
def test_registration_and_login_normalize_email_and_block_case_duplicates(email_variant_factory):
    uid = uuid.uuid4().hex
    raw_email = email_variant_factory(uid)
    canonical = raw_email.strip().lower()
    password = "Auth-Test-Password-123!"

    registered = client.post("/auth/register", json={"email": raw_email, "password": password})
    assert registered.status_code == 200, registered.text

    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == canonical).one()
        assert user.email == canonical
    finally:
        db.close()

    # Duplicate registrations with different capitalization must fail cleanly.
    for duplicate_email in (
        canonical,
        canonical.upper(),
        canonical[0].upper() + canonical[1:],
    ):
        duplicate = client.post("/auth/register", json={"email": duplicate_email, "password": password})
        assert duplicate.status_code == 400, duplicate.text
        assert duplicate.json() == {"detail": "Email already registered"}

    # Login must work regardless of capitalization and produce usable access tokens.
    for login_email in (
        canonical,
        canonical.upper(),
        canonical[0].upper() + canonical[1:],
        f" {canonical.upper()} ",
    ):
        logged_in = client.post("/auth/login", json={"email": login_email, "password": password})
        assert logged_in.status_code == 200, logged_in.text
        token = logged_in.json()["access_token"]
        me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200, me.text
        assert me.json()["email"] == canonical
        assert me.json()["organizations"] == []

    # Password verification must remain strictly case-sensitive.
    wrong_case_password = client.post(
        "/auth/login",
        json={"email": canonical, "password": password.swapcase()},
    )
    assert wrong_case_password.status_code == 401
    assert wrong_case_password.json() == {"detail": "Invalid credentials"}


def test_existing_mixed_case_user_compatibility_and_db_uniqueness_enforcement():
    uid = uuid.uuid4().hex
    legacy_email = f"Legacy.User_{uid}@Example.COM"
    canonical = legacy_email.lower()
    password = "Legacy-Password-123!"

    db = SessionLocal()
    try:
        legacy_user = User(
            email=legacy_email,
            hashed_password=hash_password(password),
            full_name="Legacy User",
        )
        db.add(legacy_user)
        db.flush()
        org = Organization(name="Legacy workspace", created_by=legacy_user.id)
        db.add(org)
        db.flush()
        legacy_org_id = org.id
        db.add(OrganizationMembership(organization_id=org.id, user_id=legacy_user.id, role="owner"))
        db.commit()

        # Database functional unique index must reject case-variant inserts directly.
        db.add(User(email=canonical, hashed_password=hash_password(password)))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    finally:
        db.close()

    # Existing legacy mixed-case user can log in with any email capitalization.
    for candidate_email in (canonical, legacy_email, canonical.upper()):
        resp = client.post("/auth/login", json={"email": candidate_email, "password": password})
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        assert (
            client.get(
                "/jobs/",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Organization-ID": str(legacy_org_id),
                },
            ).status_code
            == 200
        )

    # Active JWTs carrying a mixed-case sub claim remain valid.
    mixed_sub_token = create_access_token({"sub": legacy_email})
    assert (
        client.get(
            "/jobs/",
            headers={
                "Authorization": f"Bearer {mixed_sub_token}",
                "X-Organization-ID": str(legacy_org_id),
            },
        ).status_code
        == 200
    )

    # Registering a normalized duplicate against the legacy row is rejected.
    dup = client.post("/auth/register", json={"email": canonical, "password": password})
    assert dup.status_code == 400
    assert dup.json() == {"detail": "Email already registered"}


def test_concurrent_case_variant_registration_creates_single_account():
    uid = uuid.uuid4().hex
    variants = [
        f"Concurrent_{uid}@example.com",
        f"concurrent_{uid}@EXAMPLE.COM",
    ]
    canonical = variants[0].lower()
    barrier = Barrier(len(variants))

    def attempt_register(email_value: str) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            resp = local_client.post(
                "/auth/register",
                json={"email": email_value, "password": "Concurrent-Pass-123!"},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(attempt_register, variants))

    assert statuses == [200, 400]
    db = SessionLocal()
    try:
        count = db.query(User).filter(func.lower(User.email) == canonical).count()
        assert count == 1
    finally:
        db.close()


def test_login_rate_limits_repeated_failures_and_resets_on_success():
    email = f"ratelimit_{uuid.uuid4().hex}@example.com"
    password = "Auth-Test-Password-123!"
    assert register(email).status_code == 200
    auth_router.clear_login_rate_limits()
    try:
        for _ in range(settings.AUTH_LOGIN_MAX_ATTEMPTS):
            res = client.post(
                "/auth/login",
                json={"email": email, "password": "Wrong-Password-123!"},
            )
            assert res.status_code == 401

        blocked = client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        assert blocked.status_code == 429

        # Once cleared, valid login succeeds cleanly
        auth_router.clear_login_rate_limits()
        for _ in range(settings.AUTH_LOGIN_MAX_ATTEMPTS - 1):
            assert (
                client.post(
                    "/auth/login",
                    json={"email": email, "password": "Wrong-Password-123!"},
                ).status_code
                == 401
            )
        assert (
            client.post("/auth/login", json={"email": email, "password": password}).status_code
            == 200
        )
        # Counter reset on success allows normal retries afterward
        assert (
            client.post(
                "/auth/login",
                json={"email": email, "password": "Wrong-Password-123!"},
            ).status_code
            == 401
        )
    finally:
        auth_router.clear_login_rate_limits()

