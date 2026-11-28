from datetime import timedelta
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.core.deps import require_platform_admin
from app.core.security import create_access_token, hash_password
from app.database import SessionLocal, engine
from app.models.models import Organization, OrganizationMembership, RefreshToken, User
from app.promote_platform_admin import build_parser, promote_platform_admin
from main import app
from tests.org_helpers import unique_email


client = TestClient(app)
PASSWORD = "OrgT3-Strong-Password-123!"

_probe_app = FastAPI()


@_probe_app.get("/_test-platform-admin")
def _platform_admin_probe(admin: User = Depends(require_platform_admin)):
    return {"id": admin.id, "email": admin.email}


probe_client = TestClient(_probe_app)


def register_user(email: str, password: str = PASSWORD) -> tuple[str, str]:
    response = client.post("/auth/register", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"], response.cookies.get("refresh_token") or ""


def create_db_user(
    email: str,
    *,
    is_active: bool = True,
    is_platform_admin: bool = False,
    legacy_role: str = "recruiter",
) -> int:
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name="Test User",
            role=legacy_role,
            is_active=is_active,
            is_platform_admin=is_platform_admin,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id
    finally:
        db.close()


# ---------------------------------------------------------------------------
# A. ORM and migration tests
# ---------------------------------------------------------------------------


def test_user_model_columns_and_safe_defaults():
    inspector = inspect(engine)
    columns = {col["name"]: col for col in inspector.get_columns("users")}

    assert "is_platform_admin" in columns
    assert "is_active" in columns
    assert columns["is_platform_admin"]["nullable"] is False
    assert columns["is_active"]["nullable"] is False

    email = unique_email("defaults")
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=hash_password(PASSWORD))
        db.add(user)
        db.commit()
        db.refresh(user)
        assert user.is_platform_admin is False
        assert user.is_active is True
    finally:
        db.close()


def test_org_t3_migration_downgrade_and_reupgrade_preserves_existing_users(monkeypatch):
    from sqlalchemy import text
    from tests.org_helpers import isolated_migration_schema

    existing_email = unique_email("mig_roundtrip")

    with isolated_migration_schema(monkeypatch, "t3_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "e7a9c4b21f08")
        isolated_engine.dispose()

        with isolated_engine.begin() as conn:
            user_id = conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, full_name, is_active, is_platform_admin) "
                    "VALUES (:email, :pw, 'Test User', true, false) RETURNING id"
                ),
                {"email": existing_email, "pw": hash_password(PASSWORD)},
            ).scalar_one()

        command.downgrade(alembic_cfg, "d4e8b2f19a37")
        isolated_engine.dispose()

        cols_after_downgrade = {
            col["name"]
            for col in inspect(isolated_engine).get_columns("users", schema=schema_name)
        }
        assert "is_platform_admin" not in cols_after_downgrade
        assert "is_active" not in cols_after_downgrade
        assert {"id", "email", "hashed_password", "full_name", "role", "created_at"} <= cols_after_downgrade

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        cols_after_reupgrade = {
            col["name"]: col
            for col in inspect(isolated_engine).get_columns("users", schema=schema_name)
        }
        assert cols_after_reupgrade["is_platform_admin"]["nullable"] is False
        assert cols_after_reupgrade["is_active"]["nullable"] is False

        with isolated_engine.connect() as conn:
            row = conn.execute(
                text("SELECT email, is_platform_admin, is_active FROM users WHERE id = :uid"),
                {"uid": user_id},
            ).one()
            assert row[0] == existing_email
            assert row[1] is False
            assert row[2] is True


# ---------------------------------------------------------------------------
# B. Platform Admin dependency tests
# ---------------------------------------------------------------------------


def test_require_platform_admin_enforces_exact_authorization_matrix():
    # 1. Unauthenticated -> 401
    assert probe_client.get("/_test-platform-admin").status_code == 401
    assert (
        probe_client.get(
            "/_test-platform-admin",
            headers={"Authorization": "Bearer invalid-token"},
        ).status_code
        == 401
    )

    # 2. Active normal user (no org membership) -> 403
    normal_email = unique_email("pa_normal")
    create_db_user(normal_email, is_active=True, is_platform_admin=False)
    normal_token = create_access_token({"sub": normal_email})
    assert (
        probe_client.get(
            "/_test-platform-admin",
            headers={"Authorization": f"Bearer {normal_token}"},
        ).status_code
        == 403
    )

    # 3. Active organization owner -> 403
    from tests.org_helpers import provision_owner_organization

    owner_email = unique_email("pa_org_owner")
    owner_token, _ = register_user(owner_email)
    org_id = provision_owner_organization(owner_email)
    assert (
        probe_client.get(
            "/_test-platform-admin",
            headers={"Authorization": f"Bearer {owner_token}"},
        ).status_code
        == 403
    )

    # 4. Active organization admin -> 403
    org_admin_email = unique_email("pa_org_admin")
    org_admin_id = create_db_user(
        org_admin_email,
        is_active=True,
        is_platform_admin=False,
        legacy_role="admin",
    )
    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=org_id, user_id=org_admin_id, role="admin"))
        db.commit()
    finally:
        db.close()
    org_admin_token = create_access_token({"sub": org_admin_email})
    assert (
        probe_client.get(
            "/_test-platform-admin",
            headers={"Authorization": f"Bearer {org_admin_token}"},
        ).status_code
        == 403
    )

    # 5. Active Platform Admin -> Authorized (200)
    pa_email = unique_email("pa_active_admin")
    pa_id = create_db_user(pa_email, is_active=True, is_platform_admin=True)
    pa_token = create_access_token({"sub": pa_email})
    ok = probe_client.get(
        "/_test-platform-admin",
        headers={"Authorization": f"Bearer {pa_token}"},
    )
    assert ok.status_code == 200
    assert ok.json() == {"id": pa_id, "email": pa_email}

    # 6. Inactive Platform Admin -> 401
    inactive_pa_email = unique_email("pa_inactive_admin")
    create_db_user(inactive_pa_email, is_active=False, is_platform_admin=True)
    inactive_pa_token = create_access_token({"sub": inactive_pa_email})
    assert (
        probe_client.get(
            "/_test-platform-admin",
            headers={"Authorization": f"Bearer {inactive_pa_token}"},
        ).status_code
        == 401
    )


# ---------------------------------------------------------------------------
# C. Login tests
# ---------------------------------------------------------------------------


def test_login_active_and_inactive_users_normalization_and_password_case():
    active_email = unique_email("login_active")
    create_db_user(active_email, is_active=True, is_platform_admin=False)
    active_resp = client.post(
        "/auth/login",
        json={"email": f"  {active_email.upper()}  ", "password": PASSWORD},
    )
    assert active_resp.status_code == 200
    assert active_resp.json()["access_token"]
    assert active_resp.cookies.get("refresh_token")

    # Password remains case-sensitive
    wrong_case = client.post(
        "/auth/login",
        json={"email": active_email, "password": PASSWORD.lower()},
    )
    assert wrong_case.status_code == 401
    assert wrong_case.json() == {"detail": "Invalid credentials"}

    # Active Platform Admin can log in and /auth/me reflects is_platform_admin=True
    pa_email = unique_email("login_pa")
    create_db_user(pa_email, is_active=True, is_platform_admin=True)
    pa_resp = client.post("/auth/login", json={"email": pa_email, "password": PASSWORD})
    assert pa_resp.status_code == 200
    me_resp = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {pa_resp.json()['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["is_active"] is True
    assert me_resp.json()["is_platform_admin"] is True

    # Inactive user cannot log in; generic failure; no tokens or DB refresh rows issued
    inactive_email = unique_email("login_inactive")
    inactive_id = create_db_user(inactive_email, is_active=False, is_platform_admin=False)
    inactive_resp = client.post("/auth/login", json={"email": inactive_email, "password": PASSWORD})
    assert inactive_resp.status_code == 401
    assert inactive_resp.json() == {"detail": "Invalid credentials"}
    assert "access_token" not in inactive_resp.text
    assert inactive_resp.cookies.get("refresh_token") is None
    assert "set-cookie" not in {k.lower() for k in inactive_resp.headers}

    db = SessionLocal()
    try:
        token_count = db.query(RefreshToken).filter(RefreshToken.user_id == inactive_id).count()
        assert token_count == 0
    finally:
        db.close()


# ---------------------------------------------------------------------------
# D. Access-token enforcement tests
# ---------------------------------------------------------------------------


def test_deactivating_user_immediately_invalidates_existing_access_token():
    from tests.org_helpers import provision_owner_organization

    email = unique_email("deactivate_jwt")
    token, _ = register_user(email)
    org_id = provision_owner_organization(email)
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}

    assert client.get("/auth/me", headers=headers).status_code == 200
    assert client.get("/organizations/", headers=headers).status_code == 200
    assert client.get("/jobs/", headers=headers).status_code == 200

    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == email).one()
        user.is_active = False
        db.commit()
    finally:
        db.close()

    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/organizations/", headers=headers).status_code == 401
    assert client.get("/jobs/", headers=headers).status_code == 401

    # Expired token still rejected
    expired = create_access_token({"sub": email}, expires_delta=timedelta(seconds=-1))
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


# ---------------------------------------------------------------------------
# E. Refresh-token enforcement tests
# ---------------------------------------------------------------------------


def test_inactive_user_refresh_revokes_family_and_blocks_reentry():
    email = unique_email("refresh_inactive")
    _, initial_refresh = register_user(email)
    assert initial_refresh

    refresh_client = TestClient(app, base_url="https://testserver")
    refresh_client.cookies.set("refresh_token", initial_refresh)

    # Active user can rotate cleanly
    rotated = refresh_client.post("/auth/refresh")
    assert rotated.status_code == 200
    active_refresh = rotated.cookies.get("refresh_token")
    assert active_refresh and active_refresh != initial_refresh

    # Deactivate user
    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == email).one()
        user.is_active = False
        user_id = user.id
        db.commit()
    finally:
        db.close()

    # Inactive user cannot refresh or rotate
    refresh_client.cookies.set("refresh_token", active_refresh)
    denied = refresh_client.post("/auth/refresh")
    assert denied.status_code == 401
    assert denied.cookies.get("refresh_token") is None
    assert "access_token" not in denied.text

    # Entire refresh family is revoked in DB
    db = SessionLocal()
    try:
        unrevoked = (
            db.query(RefreshToken)
            .filter(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .count()
        )
        assert unrevoked == 0

        # Even if reactivated later, the revoked cookie cannot restore access
        user = db.get(User, user_id)
        user.is_active = True
        db.commit()
    finally:
        db.close()

    refresh_client.cookies.set("refresh_token", active_refresh)
    still_denied = refresh_client.post("/auth/refresh")
    assert still_denied.status_code == 401


# ---------------------------------------------------------------------------
# F. Platform Admin bootstrap CLI tests
# ---------------------------------------------------------------------------


def test_cli_promotes_active_user_with_confirmation_and_email_normalization():
    email = unique_email("cli_promote")
    user_id = create_db_user(email, is_active=True, is_platform_admin=False)
    messages: list[str] = []
    prompts: list[str] = []

    def fake_input(prompt: str) -> str:
        prompts.append(prompt)
        return "yes"

    code = promote_platform_admin(
        f"  {email.upper()}  ",
        input_fn=fake_input,
        output_fn=messages.append,
    )
    assert code == 0
    assert len(prompts) == 1
    assert email in prompts[0]
    assert any("Promoted" in msg for msg in messages)

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        assert user is not None and user.is_platform_admin is True
    finally:
        db.close()

    # Running again reports already-admin safely without prompting
    again_messages: list[str] = []
    again_prompts: list[str] = []
    code_again = promote_platform_admin(
        email,
        input_fn=lambda p: (again_prompts.append(p), "yes")[1],
        output_fn=again_messages.append,
    )
    assert code_again == 0
    assert again_prompts == []
    assert any("already a Platform Admin" in msg for msg in again_messages)


def test_cli_refuses_nonexistent_inactive_and_unconfirmed_promotions():
    # 1. Nonexistent user -> refused and never created
    missing_email = unique_email("cli_missing")
    missing_msgs: list[str] = []
    assert promote_platform_admin(
        missing_email,
        input_fn=lambda _: "yes",
        output_fn=missing_msgs.append,
    ) == 1
    db = SessionLocal()
    try:
        assert db.query(User).filter(func.lower(User.email) == missing_email).first() is None
    finally:
        db.close()

    # 2. Inactive user -> refused
    inactive_email = unique_email("cli_inactive")
    inactive_id = create_db_user(inactive_email, is_active=False, is_platform_admin=False)
    inactive_msgs: list[str] = []
    assert promote_platform_admin(
        inactive_email,
        input_fn=lambda _: "yes",
        output_fn=inactive_msgs.append,
    ) == 1
    db = SessionLocal()
    try:
        assert db.get(User, inactive_id).is_platform_admin is False
    finally:
        db.close()

    # 3. Declined confirmation or EOF -> no changes
    declined_email = unique_email("cli_declined")
    declined_id = create_db_user(declined_email, is_active=True, is_platform_admin=False)
    assert promote_platform_admin(
        declined_email,
        input_fn=lambda _: "no",
        output_fn=lambda _: None,
    ) == 1

    def raise_eof(_: str) -> str:
        raise EOFError

    assert promote_platform_admin(
        declined_email,
        input_fn=raise_eof,
        output_fn=lambda _: None,
    ) == 1

    db = SessionLocal()
    try:
        assert db.get(User, declined_id).is_platform_admin is False
    finally:
        db.close()


def test_cli_handles_db_error_without_exposing_credentials_and_rejects_secret_flags():
    secret_dsn = "postgresql://secret_user:SuperSecretPass!@db.internal:5432/prod"
    messages: list[str] = []

    def broken_session():
        raise OperationalError("SELECT 1", {}, Exception(f"connection failed: {secret_dsn}"))

    code = promote_platform_admin(
        "admin@example.com",
        session_factory=broken_session,
        input_fn=lambda _: "yes",
        output_fn=messages.append,
    )
    assert code == 1
    combined = "\n".join(messages)
    assert "SuperSecretPass!" not in combined
    assert "secret_user" not in combined
    assert "postgresql://" not in combined

    # Parser accepts only --email, never passwords/secrets
    parser = build_parser()
    parsed = parser.parse_args(["--email", "admin@example.com"])
    assert parsed.email == "admin@example.com"
    with pytest.raises(SystemExit):
        parser.parse_args(["--email", "admin@example.com", "--password", "secret"])
