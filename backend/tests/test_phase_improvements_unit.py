"""Pure unit tests for Phase 1-3 improvements (no PostgreSQL or Redis required)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

import main as main_module
from app.core.deps import get_current_user
from app.core.organization_access import OrganizationAccess, get_organization_access
from app.core.security import create_access_token
from app.database import get_db
from app.models.models import JobPosting, ScoringRun
from app.schemas.decision import CandidateDecisionUpsert
from app.schemas.scoring import ScoringRunCreate
from app.services import email as email_service
from app.services import matcher


def test_scoring_run_create_validates_and_normalizes_weights():
    valid = ScoringRunCreate(
        weights={"skills": 0.55, "experience": 0.2, "education": 0.05, "semantic": 0.2}
    )
    assert valid.weights is not None
    assert abs(sum(valid.weights.values()) - 1.0) < 1e-9

    with pytest.raises(ValidationError):
        ScoringRunCreate(weights={"skills": 0.5})

    with pytest.raises(ValidationError):
        ScoringRunCreate(
            weights={"skills": 0.5, "experience": 0.2, "education": 0.2, "semantic": 0.2}
        )

    with pytest.raises(ValidationError):
        ScoringRunCreate(
            weights={"skills": -0.1, "experience": 0.5, "education": 0.3, "semantic": 0.3}
        )


def test_candidate_decision_upsert_validation():
    parsed = CandidateDecisionUpsert(stage="shortlisted", notes="   Strong backend skills   ")
    assert parsed.stage == "shortlisted"
    assert parsed.notes == "Strong backend skills"

    blank = CandidateDecisionUpsert(stage="interview", notes="   ")
    assert blank.notes is None

    with pytest.raises(ValidationError):
        CandidateDecisionUpsert(stage="invalid_stage")


def test_send_invitation_email_is_best_effort(monkeypatch):
    monkeypatch.setattr(email_service.settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(email_service.settings, "DEBUG", False)
    monkeypatch.setattr(email_service.settings, "ALLOW_CONSOLE_OTP", None)

    assert (
        email_service.send_invitation_email(
            to_email="invitee@example.com",
            organization_name="Acme Corp",
            role="recruiter",
            invite_url="http://localhost:5173/invitations/accept?token=tok",
            inviter_name="Owner",
            expires_days=7,
        )
        is False
    )

    monkeypatch.setattr(email_service.settings, "ALLOW_CONSOLE_OTP", True)
    assert (
        email_service.send_invitation_email(
            to_email="invitee@example.com",
            organization_name="Acme Corp",
            role="recruiter",
            invite_url="http://localhost:5173/invitations/accept?token=tok",
        )
        is True
    )


def test_get_current_user_rejects_mismatched_token_version(monkeypatch):
    fake_user = SimpleNamespace(
        id=7,
        email="recruiter@example.com",
        is_active=True,
        token_version=2,
    )

    class FakeQuery:
        def filter(self, *_args):
            return self

        def first(self):
            return fake_user

    class FakeDb:
        def query(self, _model):
            return FakeQuery()

    monkeypatch.setattr("app.core.deps.is_ops_actor_email", lambda _e: False)

    stale_token = create_access_token({"sub": "recruiter@example.com", "tv": 1})
    with pytest.raises(Exception) as stale_exc:
        get_current_user(token=stale_token, db=FakeDb())
    assert getattr(stale_exc.value, "status_code", None) == 401

    bool_token = create_access_token({"sub": "recruiter@example.com", "tv": True})
    with pytest.raises(Exception) as bool_exc:
        get_current_user(token=bool_token, db=FakeDb())
    assert getattr(bool_exc.value, "status_code", None) == 401

    fresh_token = create_access_token({"sub": "recruiter@example.com", "tv": 2})
    assert get_current_user(token=fresh_token, db=FakeDb()) is fake_user


def test_score_resumes_batch_encodes_once_and_handles_empty(monkeypatch):
    encode_calls = []

    def fake_encode(texts, *, normalize_embeddings=True):
        assert normalize_embeddings is True
        encode_calls.append(texts)
        return [
            [1.0, 0.0],
            [0.8, 0.6],
            [0.0, 1.0],
        ]

    monkeypatch.setattr(matcher, "encode_texts", fake_encode)
    scores = matcher.score_resumes_batch(
        "Python FastAPI role",
        ["Python FastAPI dev", "   ", "Chef cook"],
    )
    assert len(encode_calls) == 1
    assert encode_calls[0] == ["Python FastAPI role", "Python FastAPI dev", "Chef cook"]
    assert scores == [80.0, 0.0, 0.0]


def test_latest_scoring_run_include_stale_flag(monkeypatch):
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    fake_job = SimpleNamespace(id=10, organization_id=1, updated_at=now)
    fake_run = SimpleNamespace(
        id=5,
        job_id=10,
        method="hybrid_v2",
        weights={"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3},
        resume_count=1,
        created_at=now - timedelta(hours=1),
    )
    fake_user = SimpleNamespace(id=1, email="recruiter@example.com", full_name="Recruiter")
    fake_org = SimpleNamespace(id=1, name="Acme", status="active")
    fake_access = OrganizationAccess(
        organization=fake_org,
        membership=SimpleNamespace(role="recruiter"),
        user=fake_user,
    )

    class QueryStub:
        def __init__(self, model):
            self.model = model

        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def first(self):
            if self.model is JobPosting:
                return fake_job
            if self.model is ScoringRun:
                return fake_run
            return None

    class DbStub:
        def query(self, model):
            return QueryStub(model)

    monkeypatch.setattr(
        "app.routers.scoring.compute_run_staleness",
        lambda _db, _job, _run: "Job requirements changed. Run scoring again.",
    )
    monkeypatch.setattr(
        "app.routers.scoring.run_out",
        lambda _db, run, is_stale=False, stale_reason=None: {
            "id": run.id,
            "job_id": run.job_id,
            "method": run.method,
            "weights": run.weights,
            "created_at": run.created_at,
            "is_stale": is_stale,
            "stale_reason": stale_reason,
            "results": [],
        },
    )

    prev_db_override = main_module.app.dependency_overrides.get(get_db)
    prev_org_override = main_module.app.dependency_overrides.get(get_organization_access)
    main_module.app.dependency_overrides[get_db] = lambda: DbStub()
    main_module.app.dependency_overrides[get_organization_access] = lambda: fake_access
    try:
        client = TestClient(main_module.app)
        default_res = client.get("/jobs/10/scoring-runs/latest")
        assert default_res.status_code == 404
        assert default_res.json()["detail"] == "Job requirements changed. Run scoring again."

        stale_res = client.get("/jobs/10/scoring-runs/latest?include_stale=true")
        assert stale_res.status_code == 200
        body = stale_res.json()
        assert body["is_stale"] is True
        assert body["stale_reason"] == "Job requirements changed. Run scoring again."
    finally:
        if prev_db_override is None:
            main_module.app.dependency_overrides.pop(get_db, None)
        else:
            main_module.app.dependency_overrides[get_db] = prev_db_override
        if prev_org_override is None:
            main_module.app.dependency_overrides.pop(get_organization_access, None)
        else:
            main_module.app.dependency_overrides[get_organization_access] = prev_org_override
