from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, settings
from app.core.security import create_access_token, hash_password
from app.database import SessionLocal
from app.models.models import (
    AuthOtpChallenge,
    JobPosting,
    Organization,
    OrganizationMembership,
    OrganizationRequest,
    RefreshToken,
    Resume,
    ScoringResult,
    ScoringRun,
    User,
    UserOAuthAccount,
)
from app.ops_admin import auth as ops_auth
from app.ops_admin import hash_password as ops_hash_cli
from app.ops_admin import queries as ops_queries
from app.ops_admin import router as ops_router
from app.routers import auth as auth_router
from main import app
from tests.org_helpers import create_platform_admin, unique_email

VALID_SECRET = "ops-admin-test-secret-key-at-least-32-chars!"
OPS_USER = "ops-operator"
OPS_PASS = "Ops-Operator-Secret-123!"
OPS_PASS_HASH = hash_password(OPS_PASS)


def _enable_ops_admin(monkeypatch) -> None:
    ops_auth.clear_ops_login_rate_limits()
    monkeypatch.setattr(settings, "OPS_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "OPS_ADMIN_USERNAME", OPS_USER)
    monkeypatch.setattr(settings, "OPS_ADMIN_PASSWORD_HASH", OPS_PASS_HASH)
    monkeypatch.setattr(settings, "OPS_ADMIN_LOGIN_MAX_ATTEMPTS", 5)


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "Expected CSRF token hidden input in ops admin HTML"
    return match.group(1)


def _login_ops_client(monkeypatch) -> tuple[TestClient, str]:
    _enable_ops_admin(monkeypatch)
    ops_client = TestClient(app, base_url="https://testserver")
    resp = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/login",
        data={"username": OPS_USER, "password": OPS_PASS},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    dash = ops_client.get(f"{settings.OPS_ADMIN_PATH}/")
    assert dash.status_code == 200
    return ops_client, _extract_csrf(dash.text)


def test_ops_admin_disabled_by_default_and_excluded_from_openapi():
    anon = TestClient(app)
    assert anon.get(settings.OPS_ADMIN_PATH).status_code == 404
    assert anon.get(f"{settings.OPS_ADMIN_PATH}/login").status_code == 404
    assert anon.post(f"{settings.OPS_ADMIN_PATH}/login", data={"username": "x", "password": "y"}).status_code == 404

    paths = app.openapi()["paths"]
    assert not any(path.startswith(settings.OPS_ADMIN_PATH) for path in paths)


def test_ops_admin_config_validation_and_hash_cli(monkeypatch, capsys):
    import io
    import sys
    with pytest.raises(ValidationError, match="OPS_ADMIN_USERNAME"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            OPS_ADMIN_ENABLED=True,
            OPS_ADMIN_USERNAME="",
            OPS_ADMIN_PASSWORD_HASH=OPS_PASS_HASH,
        )

    with pytest.raises(ValidationError, match="bcrypt"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            OPS_ADMIN_ENABLED=True,
            OPS_ADMIN_USERNAME=OPS_USER,
            OPS_ADMIN_PASSWORD_HASH="plaintext-not-bcrypt",
        )

    with pytest.raises(ValidationError, match="conflicts"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            OPS_ADMIN_PATH="/auth",
        )

    for bad_path in ("/docs", "/redoc", "/openapi.json", "/ops admin", "/ops?x=1", "/ops#frag", "/ops/../admin"):
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                JWT_SECRET_KEY=VALID_SECRET,
                DATABASE_URL="postgresql://localhost/resume_screener_test",
                OPS_ADMIN_PATH=bad_path,
            )

    for bad_actor in ("", "   ", "not-an-email", "@domain.local"):
        with pytest.raises(ValidationError, match="OPS_ADMIN_ACTOR_EMAIL"):
            Settings(
                _env_file=None,
                JWT_SECRET_KEY=VALID_SECRET,
                DATABASE_URL="postgresql://localhost/resume_screener_test",
                OPS_ADMIN_ACTOR_EMAIL=bad_actor,
            )

    assert ops_hash_cli._validate_ops_password("valid-ops-password-12") == "valid-ops-password-12"
    with pytest.raises(ValueError, match="at least 12"):
        ops_hash_cli._validate_ops_password("too-short")
    monkeypatch.setattr(sys, "stdin", io.StringIO("valid-ops-password-12\n"))
    assert ops_hash_cli.main(["--stdin"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip().startswith("$2b$")


def test_ops_admin_rejects_frontend_platform_admin_jwt_and_enforces_rate_limit(monkeypatch):
    _enable_ops_admin(monkeypatch)
    _, _, pa_headers = create_platform_admin(unique_email("frontend_pa_ops"))
    anon = TestClient(app)

    # Even a frontend User with is_platform_admin=True is rejected by /ops-admin
    get_res = anon.get(
        f"{settings.OPS_ADMIN_PATH}/",
        headers=pa_headers,
        follow_redirects=False,
    )
    assert get_res.status_code == 303
    assert get_res.headers["location"].endswith(f"{settings.OPS_ADMIN_PATH}/login")

    post_res = anon.post(
        f"{settings.OPS_ADMIN_PATH}/users/1/revoke-sessions",
        headers=pa_headers,
        follow_redirects=False,
    )
    assert post_res.status_code == 401

    # Brute-force login protection
    for _ in range(settings.OPS_ADMIN_LOGIN_MAX_ATTEMPTS):
        bad = anon.post(
            f"{settings.OPS_ADMIN_PATH}/login",
            data={"username": OPS_USER, "password": "wrong-password-123"},
        )
        assert bad.status_code == 401

    locked = anon.post(
        f"{settings.OPS_ADMIN_PATH}/login",
        data={"username": OPS_USER, "password": OPS_PASS},
    )
    assert locked.status_code == 429
    ops_auth.clear_ops_login_rate_limits()


def test_ops_admin_session_security_csrf_and_logout(monkeypatch):
    ops_client, csrf_token = _login_ops_client(monkeypatch)

    overview = ops_client.get(f"{settings.OPS_ADMIN_PATH}/")
    assert overview.status_code == 200
    assert overview.headers["cache-control"] == "no-store"
    assert overview.headers["x-frame-options"] == "DENY"
    assert overview.headers["x-content-type-options"] == "nosniff"
    assert "System Overview" in overview.text

    # Mutating POST without valid CSRF token fails with 403
    bad_csrf = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/logout",
        data={"csrf_token": "invalid-token"},
        follow_redirects=False,
    )
    assert bad_csrf.status_code == 403

    # Logout clears ops session
    logout_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/logout",
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert logout_res.status_code == 303

    after_logout = ops_client.get(f"{settings.OPS_ADMIN_PATH}/", follow_redirects=False)
    assert after_logout.status_code == 303
    assert after_logout.headers["location"].endswith(f"{settings.OPS_ADMIN_PATH}/login")


def test_ops_admin_redacts_secrets_and_candidate_pii(monkeypatch):
    ops_client, _ = _login_ops_client(monkeypatch)

    secret_password_sentinel = "SuperSecretHashSentinel!"
    otp_code_hash_sentinel = "c" * 64
    otp_payload_sentinel = "SENSITIVE_OAUTH_PAYLOAD_SECRET"
    cv_raw_sentinel = "PRIVATE_CANDIDATE_RESUME_TEXT_SENTINEL"
    cv_parsed_sentinel = "PRIVATE_CANDIDATE_PARSED_SENTINEL"
    user_email = unique_email("ops_redact")

    with SessionLocal() as db:
        owner = User(
            email=user_email,
            hashed_password=hash_password(secret_password_sentinel),
            full_name="Redaction Target",
            is_active=True,
        )
        db.add(owner)
        db.flush()
        db.add(
            AuthOtpChallenge(
                id=str(uuid.uuid4()),
                email=user_email,
                user_id=owner.id,
                purpose="login_2fa",
                code_hash=otp_code_hash_sentinel,
                payload_json={"secret": otp_payload_sentinel},
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )
        )
        org = Organization(name="Redaction Org", created_by=owner.id, status="active")
        db.add(org)
        db.flush()
        job = JobPosting(
            organization_id=org.id,
            recruiter_id=owner.id,
            title="Engineer",
            description="Test",
            required_skills=["Python"],
            min_years_experience=1,
            min_education_level="bachelor",
        )
        db.add(job)
        db.flush()
        res = Resume(
            job_id=job.id,
            filename="candidate_secret.pdf",
            raw_text=cv_raw_sentinel,
            parsed_data=f'{{"name": "{cv_parsed_sentinel}"}}',
            status="done",
        )
        db.add(res)
        db.flush()
        run = ScoringRun(
            job_id=job.id,
            method="hybrid_v2",
            weights={"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3},
            resume_count=1,
        )
        db.add(run)
        db.flush()
        db.add(
            ScoringResult(
                scoring_run_id=run.id,
                resume_id=res.id,
                skills_score=100.0,
                experience_score=100.0,
                education_score=100.0,
                semantic_score=80.0,
                overall_score=94.0,
                matched_skills=["Python"],
                missing_skills=[],
            )
        )
        db.commit()

    users_html = ops_client.get(f"{settings.OPS_ADMIN_PATH}/users").text
    assert user_email in users_html
    assert "$2b$" not in users_html
    assert otp_code_hash_sentinel not in users_html
    assert otp_payload_sentinel not in users_html

    pipeline_html = ops_client.get(f"{settings.OPS_ADMIN_PATH}/pipeline").text
    assert "candidate_secret.pdf" in pipeline_html
    assert cv_raw_sentinel not in pipeline_html
    assert cv_parsed_sentinel not in pipeline_html

    scoring_html = ops_client.get(f"{settings.OPS_ADMIN_PATH}/scoring").text
    assert "hybrid_v2" in scoring_html
    assert cv_raw_sentinel not in scoring_html
    assert cv_parsed_sentinel not in scoring_html


def test_ops_admin_safe_user_org_request_and_pipeline_actions(monkeypatch):
    ops_client, csrf_token = _login_ops_client(monkeypatch)
    owner_email = unique_email("ops_owner")
    requester_email = unique_email("ops_req")

    with SessionLocal() as db:
        owner = User(
            email=owner_email,
            hashed_password=hash_password("Owner-Pass-123!"),
            full_name="Ops Target Owner",
            is_active=True,
        )
        requester = User(
            email=requester_email,
            hashed_password=hash_password("Requester-Pass-123!"),
            full_name="Ops Requester",
            is_active=True,
        )
        db.add_all([owner, requester])
        db.flush()
        db.add(
            RefreshToken(
                user_id=owner.id,
                token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                family_id=str(uuid.uuid4()),
                expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            )
        )
        req_row = OrganizationRequest(
            requested_by=requester.id,
            organization_name="Approved From Ops Org",
            justification="Need workspace",
            status="pending",
        )
        db.add(req_row)
        db.commit()
        owner_id = owner.id
        req_id = req_row.id

    # 1. Create organization from /ops-admin
    org_name = f"Ops Provisioned Workspace {uuid.uuid4().hex[:8]}"
    create_org = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/create",
        data={
            "csrf_token": csrf_token,
            "name": org_name,
            "owner_email": owner_email,
        },
        follow_redirects=False,
    )
    assert create_org.status_code == 303

    with SessionLocal() as db:
        org = db.query(Organization).filter(Organization.name == org_name).one()
        org_id = org.id
        membership = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == org_id, OrganizationMembership.user_id == owner_id)
            .one()
        )
        assert membership.role == "owner"

    # 2. Suspend & reactivate organization
    suspend_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/{org_id}/suspend",
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert suspend_res.status_code == 303
    with SessionLocal() as db:
        assert db.query(Organization).filter(Organization.id == org_id).one().status == "suspended"

    reactivate_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/{org_id}/reactivate",
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert reactivate_res.status_code == 303
    with SessionLocal() as db:
        assert db.query(Organization).filter(Organization.id == org_id).one().status == "active"

    # 3. Approve pending organization request
    approve_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organization-requests/{req_id}/approve",
        data={"csrf_token": csrf_token, "review_note": "Approved via backend ops panel"},
        follow_redirects=False,
    )
    assert approve_res.status_code == 303
    with SessionLocal() as db:
        approved = db.query(OrganizationRequest).filter(OrganizationRequest.id == req_id).one()
        assert approved.status == "approved"
        assert approved.organization_id is not None

    # 4. Deactivate user & verify refresh token revocation
    toggle_off = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/users/{owner_id}/toggle-active",
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert toggle_off.status_code == 303
    with SessionLocal() as db:
        assert db.query(User).filter(User.id == owner_id).one().is_active is False
        active_tokens = (
            db.query(RefreshToken)
            .filter(RefreshToken.user_id == owner_id, RefreshToken.revoked_at.is_(None))
            .count()
        )
        assert active_tokens == 0

    # 5. Queue reconciliation & retention controls
    class _IdleRedis:
        def ttl(self, _key: str) -> int:
            return -2

    monkeypatch.setattr(ops_router, "get_redis_connection", lambda: _IdleRedis())
    monkeypatch.setattr(ops_router, "enqueue_pending_resume_items", lambda: 3)
    monkeypatch.setattr(ops_router, "fail_interrupted_resume_items", lambda: 2)
    monkeypatch.setattr(ops_router, "delete_expired_upload_files", lambda _d: 0)

    assert (
        ops_client.post(
            f"{settings.OPS_ADMIN_PATH}/pipeline/reconcile-queued",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        ).status_code
        == 303
    )
    assert (
        ops_client.post(
            f"{settings.OPS_ADMIN_PATH}/pipeline/fail-interrupted",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        ).status_code
        == 303
    )
    assert (
        ops_client.post(
            f"{settings.OPS_ADMIN_PATH}/pipeline/run-retention",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        ).status_code
        == 303
    )


def test_ops_actor_blocked_from_frontend_auth_and_org_ownership(monkeypatch):
    ops_client, csrf_token = _login_ops_client(monkeypatch)
    actor_email = f"ops_actor_{uuid.uuid4().hex[:8]}@example.com"
    monkeypatch.setattr(settings, "OPS_ADMIN_ACTOR_EMAIL", actor_email)

    with SessionLocal() as db:
        actor = ops_auth.get_or_create_ops_actor(db)
        db.commit()
        actor_id = actor.id

    anon = TestClient(app)
    assert anon.post("/auth/register", json={"email": actor_email, "password": "Valid-Password-123!"}).status_code == 400
    assert anon.post("/auth/login", json={"email": actor_email, "password": "Valid-Password-123!"}).status_code == 401
    forged_jwt = create_access_token({"sub": actor_email})
    assert anon.get("/auth/me", headers={"Authorization": f"Bearer {forged_jwt}"}).status_code == 401
    assert anon.post("/auth/otp/request", json={"email": actor_email, "purpose": "register"}).status_code == 400

    # OPS_ADMIN_ACTOR_EMAIL cannot be assigned as an org owner
    create_org = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/create",
        data={
            "csrf_token": csrf_token,
            "name": f"Blocked Actor Org {uuid.uuid4().hex[:6]}",
            "owner_email": actor_email,
        },
        follow_redirects=True,
    )
    assert "Cannot assign the system ops actor as an organization owner" in create_org.text

    # OAuth-linked account matching OPS_ADMIN_ACTOR_EMAIL cannot be hijacked as ops actor
    oauth_email = unique_email("ops_oauth_collision")
    with SessionLocal() as db:
        external = User(
            email=oauth_email,
            hashed_password=None,
            full_name="External OAuth User",
            is_platform_admin=False,
            is_active=True,
        )
        db.add(external)
        db.flush()
        db.add(
            UserOAuthAccount(
                user_id=external.id,
                provider="google",
                provider_user_id=f"sub-{uuid.uuid4().hex}",
                provider_email=oauth_email,
            )
        )
        db.commit()

    monkeypatch.setattr(settings, "OPS_ADMIN_ACTOR_EMAIL", oauth_email)
    with SessionLocal() as db:
        with pytest.raises(ops_auth.OpsActorConflictError):
            ops_auth.get_or_create_ops_actor(db)
        db.rollback()

    # Concurrent first-time ops actor resolution does not raise IntegrityError
    fresh_actor_email = unique_email("ops_concurrent_actor")
    monkeypatch.setattr(settings, "OPS_ADMIN_ACTOR_EMAIL", fresh_actor_email)

    def resolve_once() -> int:
        with SessionLocal() as thread_db:
            resolved = ops_auth.get_or_create_ops_actor(thread_db)
            thread_db.commit()
            return resolved.id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _i: resolve_once(), range(2)))
    assert len(set(ids)) == 1
    assert actor_id > 0
    auth_router.clear_login_rate_limits()


def test_ops_admin_password_rotation_worker_lock_and_db_disconnect_resilience(monkeypatch):
    ops_client, csrf_token = _login_ops_client(monkeypatch)
    assert ops_client.get(f"{settings.OPS_ADMIN_PATH}/").status_code == 200

    # Rotating OPS_ADMIN_PASSWORD_HASH immediately invalidates existing session cookies
    monkeypatch.setattr(settings, "OPS_ADMIN_PASSWORD_HASH", hash_password("Rotated-Ops-Secret-456!"))
    after_rotate = ops_client.get(f"{settings.OPS_ADMIN_PATH}/", follow_redirects=False)
    assert after_rotate.status_code == 303
    assert after_rotate.headers["location"].endswith(f"{settings.OPS_ADMIN_PATH}/login")

    # Re-login with current hash and test fail-interrupted worker lock safety
    ops_client_2, csrf_2 = _login_ops_client(monkeypatch)

    called = {"count": 0}
    monkeypatch.setattr(
        ops_router,
        "fail_interrupted_resume_items",
        lambda: called.__setitem__("count", called["count"] + 1) or 1,
    )

    class _ActiveWorkerRedis:
        def ttl(self, _key: str) -> int:
            return 45

    monkeypatch.setattr(ops_router, "get_redis_connection", lambda: _ActiveWorkerRedis())
    blocked = ops_client_2.post(
        f"{settings.OPS_ADMIN_PATH}/pipeline/fail-interrupted",
        data={"csrf_token": csrf_2},
        follow_redirects=True,
    )
    assert "while a resume worker is actively running" in blocked.text
    assert called["count"] == 0

    class _FailingRedis:
        def ttl(self, _key: str) -> int:
            raise RedisError("down")

    monkeypatch.setattr(ops_router, "get_redis_connection", lambda: _FailingRedis())
    redis_err = ops_client_2.post(
        f"{settings.OPS_ADMIN_PATH}/pipeline/fail-interrupted",
        data={"csrf_token": csrf_2},
        follow_redirects=True,
    )
    assert "Redis is unavailable" in redis_err.text
    assert called["count"] == 0

    # Disconnected DB returns zeroed overview without crashing
    class _BrokenDb:
        def __init__(self):
            self.rolled_back = False

        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("connection lost")

        def rollback(self):
            self.rolled_back = True

    monkeypatch.setattr(ops_queries, "_redis_status", lambda: {"status": "unavailable", "worker_lock_active": False, "worker_lock_ttl": None, "queued_jobs": None, "started_jobs": None, "failed_jobs": None})
    broken = _BrokenDb()
    overview = ops_queries.get_system_overview(broken)
    assert broken.rolled_back is True
    assert overview["database_status"] == "disconnected"
    assert overview["counts"]["total_users"] == 0
    assert csrf_token  # keep lint happy


def test_ops_admin_create_organization_enforces_regular_owner_limit(monkeypatch):
    ops_client, csrf_token = _login_ops_client(monkeypatch)
    owner_email = unique_email("ops_limit_owner")

    with SessionLocal() as db:
        user = User(
            email=owner_email,
            hashed_password=hash_password("Ops-Limit-Pass-123!"),
            full_name="Ops Limit User",
            is_active=True,
            is_platform_admin=False,
        )
        db.add(user)
        db.commit()

    first_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/create",
        data={"csrf_token": csrf_token, "name": "Ops First Org", "owner_email": owner_email},
        follow_redirects=True,
    )
    assert first_res.status_code == 200
    assert "Created organization" in first_res.text

    blocked_name = f"Ops Blocked Org {uuid.uuid4().hex[:8]}"
    second_res = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/create",
        data={"csrf_token": csrf_token, "name": blocked_name, "owner_email": owner_email},
        follow_redirects=True,
    )
    assert second_res.status_code == 200
    assert "ownership limit" in second_res.text.lower()

    with SessionLocal() as db:
        assert db.query(Organization).filter(Organization.name == blocked_name).first() is None
