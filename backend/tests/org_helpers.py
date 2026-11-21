from contextlib import contextmanager
from pathlib import Path
import uuid

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, text
from sqlalchemy.engine import make_url

from app.config import settings
from app.core.security import create_access_token, hash_password, normalize_email
from app.database import SessionLocal, engine
from app.models.models import Organization, OrganizationMembership, User
from main import app


DEFAULT_TEST_PASSWORD = "OrgHelper-Strong-Password-123!"
_default_client = TestClient(app)


def unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}@example.com"


def register_account(
    email: str,
    *,
    password: str = DEFAULT_TEST_PASSWORD,
    test_client: TestClient = _default_client,
) -> tuple[int, str]:
    resp = test_client.post("/auth/register", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    normalized = normalize_email(email)
    db = SessionLocal()
    try:
        user_id = db.query(User.id).filter(func.lower(User.email) == normalized).scalar()
    finally:
        db.close()
    return user_id, token


def create_platform_admin(
    email: str | None = None,
    *,
    is_active: bool = True,
    password: str = DEFAULT_TEST_PASSWORD,
) -> tuple[int, str, dict[str, str]]:
    email = email or unique_email("pa")
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(password),
            full_name="Platform Admin",
            is_active=is_active,
            is_platform_admin=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    finally:
        db.close()
    token = create_access_token({"sub": email})
    return uid, token, {"Authorization": f"Bearer {token}"}


def register_org_owner(
    email: str,
    name: str | None = None,
    *,
    password: str = DEFAULT_TEST_PASSWORD,
    test_client: TestClient = _default_client,
) -> tuple[int, str, int, dict[str, str]]:
    user_id, token = register_account(email, password=password, test_client=test_client)
    org_id = provision_owner_organization(email, name=name)
    return (
        user_id,
        token,
        org_id,
        {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)},
    )


def add_member(
    org_id: int,
    email: str,
    role: str,
    *,
    is_active: bool = True,
    is_platform_admin: bool = False,
    legacy_role: str = "recruiter",
    password: str = DEFAULT_TEST_PASSWORD,
    test_client: TestClient = _default_client,
) -> tuple[int, int, str, dict[str, str]]:
    user_id, token = register_account(email, password=password, test_client=test_client)
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        user.is_active = is_active
        user.is_platform_admin = is_platform_admin
        user.role = legacy_role
        membership = OrganizationMembership(
            organization_id=org_id,
            user_id=user_id,
            role=role,
        )
        db.add(membership)
        db.commit()
        db.refresh(membership)
        membership_id = membership.id
    finally:
        db.close()
    return (
        user_id,
        membership_id,
        token,
        {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)},
    )


def owner_ids_in_org(org_id: int) -> list[int]:
    db = SessionLocal()
    try:
        return [
            row[0]
            for row in db.query(OrganizationMembership.user_id)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.role == "owner",
            )
            .all()
        ]
    finally:
        db.close()


def provision_owner_organization(email: str, name: str | None = None) -> int:
    """Provision an organization and owner membership directly in the test DB.

    Used by test fixtures that need an existing organization owner after ORG-T5
    separated public registration from automatic workspace creation, without
    making normal test users Platform Admins.
    """
    normalized = normalize_email(email)
    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == normalized).one()
        organization = Organization(
            name=name or f"{normalized.split('@', 1)[0]}'s test organization",
            created_by=user.id,
        )
        db.add(organization)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role="owner",
            )
        )
        db.commit()
        return organization.id
    finally:
        db.close()


@contextmanager
def isolated_migration_schema(monkeypatch, prefix: str):
    """Run Alembic upgrade/downgrade tests in a disposable schema inside resume_screener_test.

    Never touches resume_screener_test.public and reliably drops the temporary
    schema on exit, including when assertions fail.
    """
    base_url = make_url(settings.DATABASE_URL)
    assert base_url.get_backend_name() == "postgresql"
    assert base_url.database == "resume_screener_test", (
        f"Refusing isolated migration round-trip on {base_url.database}"
    )

    schema_name = f"{prefix}_{uuid.uuid4().hex[:12]}"
    isolated_url = base_url.update_query_dict({"options": f"-csearch_path={schema_name}"})
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))

    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))

    isolated_engine = create_engine(isolated_url)
    try:
        monkeypatch.setattr(
            settings,
            "DATABASE_URL",
            isolated_url.render_as_string(hide_password=False),
        )
        yield schema_name, alembic_cfg, isolated_engine
    finally:
        isolated_engine.dispose()
        monkeypatch.undo()
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
