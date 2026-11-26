import hashlib
import json
import os
import stat
from pathlib import Path

import pytest
from sqlalchemy import func
from sqlalchemy.orm import sessionmaker

from app.core.security import normalize_email, verify_password
from app.database import Base
from app.models.models import (
    OrganizationInvitation,
    OrganizationRequest,
    Resume,
    ResumeBatchItem,
    ScoringRun,
    User,
)
from app.seed_demo import (
    DEFAULT_CREDENTIALS_PATH,
    DEMO_INVITATIONS,
    DEMO_USERS,
    REPO_ROOT,
    _det_uuid,
    parse_args,
    resolve_demo_secrets,
    seed_session,
    validate_credentials_path,
    validate_database_url,
    validate_password,
    verify_session_identity,
)
from app.services.scoring import DEFAULT_WEIGHTS
from app.services.scoring_runs import METHOD
from tests.org_helpers import isolated_migration_schema


def test_seed_demo_rejects_unauthorized_database_and_remote_host():
    with pytest.raises(ValueError, match="Unauthorized database"):
        validate_database_url("postgresql://admin:secret@localhost:5433/postgres", "postgres")

    with pytest.raises(ValueError, match="Refusing non-local database host"):
        validate_database_url(
            "postgresql://admin:secret@db.production.example.com:5433/resume_screener",
            "resume_screener",
        )

    with pytest.raises(ValueError, match="does not match expected target"):
        validate_database_url(
            "postgresql://admin:secret@localhost:5433/resume_screener_test",
            "resume_screener",
        )

    with pytest.raises(SystemExit):
        parse_args(["--database", "postgres", "--dry-run"])


def test_seed_demo_rejects_credentials_inside_repo():
    assert validate_credentials_path(DEFAULT_CREDENTIALS_PATH) == DEFAULT_CREDENTIALS_PATH.resolve()
    assert DEFAULT_CREDENTIALS_PATH.is_relative_to(Path.home())
    assert ".gemini/antigravity/brain" not in str(DEFAULT_CREDENTIALS_PATH)

    with pytest.raises(ValueError, match="inside repository root"):
        validate_credentials_path(REPO_ROOT / "demo_creds.json")

    with pytest.raises(ValueError, match="inside repository root"):
        validate_credentials_path(REPO_ROOT / "backend" / "demo_creds.json")


def test_seed_demo_password_length_validation():
    with pytest.raises(ValueError, match="at least 16"):
        validate_password("too-short-pw")

    with pytest.raises(ValueError, match="at most 72"):
        validate_password("a" * 73)

    assert validate_password("valid-demo-pass-16bytes") == "valid-demo-pass-16bytes"


def test_resolve_demo_secrets_restricts_file_permissions(tmp_path):
    creds_path = tmp_path / "restricted_dir" / "demo_credentials.json"
    bundle = resolve_demo_secrets(creds_path, persist=True)

    assert len(bundle["passwords"]) == len(DEMO_USERS)
    assert len(bundle["invite_tokens"]) == len(DEMO_INVITATIONS)

    dir_mode = stat.S_IMODE(os.stat(creds_path.parent).st_mode)
    file_mode = stat.S_IMODE(os.stat(creds_path).st_mode)
    md_mode = stat.S_IMODE(os.stat(creds_path.with_suffix(".md")).st_mode)

    assert dir_mode == 0o700
    assert file_mode == 0o600
    assert md_mode == 0o600

    # Plaintext secrets must persist only in external file, and subsequent load must reuse them
    second_bundle = resolve_demo_secrets(creds_path, persist=False)
    assert second_bundle == bundle


def test_seed_demo_dry_run_execute_and_idempotency_in_isolated_schema(monkeypatch, tmp_path):
    creds_path = Path(tmp_path) / "creds" / "demo_credentials.json"
    bundle = resolve_demo_secrets(creds_path, persist=True)

    with isolated_migration_schema(monkeypatch, "seed_demo") as (_, _, isolated_engine):
        Base.metadata.create_all(bind=isolated_engine)
        IsolatedSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_engine)
        db = IsolatedSession()
        try:
            with pytest.raises(RuntimeError, match="does not match expected"):
                verify_session_identity(db, "resume_screener")

            # 1. Dry-run plans full dataset without committing any rows
            dry_summary, _ = seed_session(
                db,
                expected_database="resume_screener_test",
                dry_run=True,
                secrets_bundle=bundle,
            )
            assert dry_summary.mode == "dry-run"
            assert dry_summary.counts["users"].created == 13
            assert dry_summary.counts["organizations"].created == 4
            assert dry_summary.counts["organization_memberships"].created == 12
            assert dry_summary.counts["organization_requests"].created == 4
            assert dry_summary.counts["organization_invitations"].created == 3
            assert dry_summary.counts["job_postings"].created == 6
            assert dry_summary.counts["resumes"].created == 24
            assert dry_summary.counts["resume_batches"].created == 8
            assert dry_summary.counts["resume_batch_items"].created == 25
            assert dry_summary.counts["scoring_runs"].created == 6
            assert dry_summary.counts["scoring_results"].created == 22
            for tbl, cnt in dry_summary.final_table_counts.items():
                if tbl != "alembic_version":
                    assert cnt == 0, f"Dry run left {cnt} rows in {tbl}"

            # 2. Execute inserts all seeded entities and runs real hybrid_v2 scoring
            exec_summary, org_map = seed_session(
                db,
                expected_database="resume_screener_test",
                dry_run=False,
                secrets_bundle=bundle,
            )
            assert len(org_map) == 4
            expected_counts = {
                "users": 13,
                "organizations": 4,
                "organization_memberships": 12,
                "organization_requests": 4,
                "organization_invitations": 3,
                "job_postings": 6,
                "resumes": 24,
                "resume_batches": 8,
                "resume_batch_items": 25,
                "scoring_runs": 6,
                "scoring_results": 22,
                "match_scores": 0,
                "refresh_tokens": 0,
                "organization_ownership_recoveries": 0,
                "alembic_version": 1,
            }
            assert exec_summary.final_table_counts == expected_counts

            # Verify password hashing, invitation token hashing, and zero queued/processing work
            for spec in DEMO_USERS:
                em = normalize_email(spec.email)
                user = db.query(User).filter(func.lower(User.email) == em).one()
                assert user.hashed_password != bundle["passwords"][em]
                assert verify_password(bundle["passwords"][em], user.hashed_password)

            for inv_spec in DEMO_INVITATIONS:
                inv_row = (
                    db.query(OrganizationInvitation)
                    .filter(OrganizationInvitation.id == _det_uuid(f"invitation:{inv_spec.key}"))
                    .one()
                )
                raw_tok = bundle["invite_tokens"][inv_spec.key]
                assert inv_row.token_hash == hashlib.sha256(raw_tok.encode("utf-8")).hexdigest()
                assert inv_row.token_hash != raw_tok

            req_statuses = {r.status for r in db.query(OrganizationRequest).all()}
            assert req_statuses == {"pending", "approved", "rejected", "cancelled"}

            assert db.query(Resume).filter(Resume.status.in_(("queued", "processing"))).count() == 0
            assert (
                db.query(ResumeBatchItem)
                .filter(ResumeBatchItem.status.in_(("queued", "processing")))
                .count()
                == 0
            )
            runs = db.query(ScoringRun).all()
            assert len(runs) == 6
            for run in runs:
                assert run.method == METHOD
                assert run.weights == DEFAULT_WEIGHTS

            # 3. Second execution is strictly idempotent (0 created, 0 updated, 100% reused)
            rerun_summary, _ = seed_session(
                db,
                expected_database="resume_screener_test",
                dry_run=False,
                secrets_bundle=bundle,
            )
            for bucket, ac in rerun_summary.counts.items():
                assert ac.created == 0, f"Unexpected create on rerun for {bucket}: {ac}"
                assert ac.updated == 0, f"Unexpected update on rerun for {bucket}: {ac}"
                assert ac.reused > 0, f"Expected reuse on rerun for {bucket}: {ac}"
            assert rerun_summary.final_table_counts == expected_counts
        finally:
            db.close()
