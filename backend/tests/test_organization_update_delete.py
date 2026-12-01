"""Tests for organization rename (update) and delete across API, DB, and Ops Admin."""
from datetime import datetime, timedelta, timezone
import re
import uuid

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.config import settings
from app.core.security import hash_password
from app.database import SessionLocal
from app.models.models import (
    JobPosting,
    MatchScore,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationOwnershipRecovery,
    OrganizationRequest,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    ScoringResult,
    ScoringRun,
    User,
)
from app.ops_admin import auth as ops_auth
from app.services.resume_uploads import UPLOAD_DIR
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    add_member,
    create_platform_admin,
    isolated_migration_schema,
    register_account,
    register_org_owner,
    unique_email,
)


client = TestClient(app)
OPS_USER = "ops-org-crud"
OPS_PASS = "Ops-Org-Crud-Secret-123!"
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


def _create_full_org_graph(owner_email: str, org_name: str, *, batch_status: str = "done"):
    owner_id, owner_token, org_id, owner_headers = register_org_owner(owner_email, org_name)
    admin_id, _, _, admin_headers = add_member(org_id, unique_email("org_crud_adm"), "admin")
    recruiter_id, _, _, recruiter_headers = add_member(org_id, unique_email("org_crud_rec"), "recruiter")
    viewer_id, _, _, viewer_headers = add_member(org_id, unique_email("org_crud_view"), "viewer")
    _, _, pa_headers = create_platform_admin()

    # Create a job posting via API
    job_resp = client.post(
        "/jobs/",
        json={
            "title": "Backend Engineer",
            "description": "Python and PostgreSQL",
            "required_skills": ["Python", "PostgreSQL"],
            "min_years_experience": 2,
            "min_education_level": "bachelor",
        },
        headers=owner_headers,
    )
    assert job_resp.status_code == 200, job_resp.text
    job_id = job_resp.json()["id"]

    # Create an invitation
    inv_resp = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("pending_inv"), "role": "recruiter"},
        headers=owner_headers,
    )
    assert inv_resp.status_code == 201, inv_resp.text
    invitation_id = inv_resp.json()["id"]

    # Create a real temporary file inside UPLOAD_DIR to verify disk cleanup
    UPLOAD_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    storage_key = f"{org_id}_{uuid.uuid4().hex}.pdf"
    stored_path = UPLOAD_DIR / storage_key
    stored_path.write_bytes(b"%PDF-1.4\n%test\n")

    batch_id = str(uuid.uuid4())
    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_id,
            filename="candidate.pdf",
            stored_filename=None,
            raw_text="Python developer",
            parsed_data='{"skills": ["Python"]}',
            status="done" if batch_status == "done" else "processing",
        )
        db.add(resume)
        db.flush()

        batch = ResumeBatch(id=batch_id, job_id=job_id)
        db.add(batch)
        db.flush()

        batch_item = ResumeBatchItem(
            batch_id=batch_id,
            resume_id=resume.id,
            filename="candidate.pdf",
            storage_key=storage_key,
            status=batch_status,
        )
        db.add(batch_item)

        db.add(
            MatchScore(
                resume_id=resume.id,
                overall_score=85.0,
                skills_score=90.0,
                experience_score=80.0,
            )
        )
        run = ScoringRun(
            job_id=job_id,
            method="hybrid_v2",
            weights={"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3},
            resume_count=1,
        )
        db.add(run)
        db.flush()
        db.add(
            ScoringResult(
                scoring_run_id=run.id,
                resume_id=resume.id,
                skills_score=90.0,
                experience_score=80.0,
                education_score=100.0,
                semantic_score=75.0,
                overall_score=85.0,
                matched_skills=["Python"],
                missing_skills=["PostgreSQL"],
            )
        )
        db.add(
            OrganizationOwnershipRecovery(
                organization_id=org_id,
                previous_owner_user_id=admin_id,
                new_owner_user_id=owner_id,
                recovered_by=owner_id,
                reason="Test audit row",
            )
        )
        req = OrganizationRequest(
            requested_by=viewer_id,
            organization_name=org_name,
            status="approved",
            reviewed_by=owner_id,
            reviewed_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            organization_id=org_id,
        )
        db.add(req)
        db.commit()
        req_id = req.id
        resume_id = resume.id
        run_id = run.id
    finally:
        db.close()

    return {
        "org_id": org_id,
        "org_name": org_name,
        "owner_id": owner_id,
        "owner_headers": owner_headers,
        "admin_headers": admin_headers,
        "recruiter_headers": recruiter_headers,
        "viewer_headers": viewer_headers,
        "pa_headers": pa_headers,
        "job_id": job_id,
        "resume_id": resume_id,
        "batch_id": batch_id,
        "run_id": run_id,
        "invitation_id": invitation_id,
        "req_id": req_id,
        "stored_path": stored_path,
    }


def test_migration_a1b2c3d4e6f7_round_trip(monkeypatch):
    with isolated_migration_schema(monkeypatch, "org_del_mig") as (schema_name, alembic_cfg, isolated_engine):
        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        insp_up = inspect(isolated_engine)
        req_fk = next(
            fk
            for fk in insp_up.get_foreign_keys("organization_requests", schema=schema_name)
            if fk["constrained_columns"] == ["organization_id"]
        )
        assert req_fk.get("options", {}).get("ondelete") == "SET NULL"

        rec_fk = next(
            fk
            for fk in insp_up.get_foreign_keys("organization_ownership_recoveries", schema=schema_name)
            if fk["constrained_columns"] == ["organization_id"]
        )
        assert rec_fk.get("options", {}).get("ondelete") == "CASCADE"

        command.downgrade(alembic_cfg, "f1b2c3d4e5f6")
        isolated_engine.dispose()

        insp_down = inspect(isolated_engine)
        req_fk_down = next(
            fk
            for fk in insp_down.get_foreign_keys("organization_requests", schema=schema_name)
            if fk["constrained_columns"] == ["organization_id"]
        )
        assert req_fk_down.get("options", {}).get("ondelete") == "RESTRICT"

        rec_fk_down = next(
            fk
            for fk in insp_down.get_foreign_keys("organization_ownership_recoveries", schema=schema_name)
            if fk["constrained_columns"] == ["organization_id"]
        )
        assert rec_fk_down.get("options", {}).get("ondelete") == "RESTRICT"

        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()
        assert insp_up.get_table_names(schema=schema_name)


def test_owner_update_organization_validation_and_authorization():
    _, _, org_id, owner_headers = register_org_owner(unique_email("upd_owner"), "Original Org")
    _, _, _, admin_headers = add_member(org_id, unique_email("upd_admin"), "admin")
    _, _, _, recruiter_headers = add_member(org_id, unique_email("upd_rec"), "recruiter")
    _, _, _, viewer_headers = add_member(org_id, unique_email("upd_view"), "viewer")
    _, outsider_token = register_account(unique_email("upd_outsider"))
    outsider_headers = {"Authorization": f"Bearer {outsider_token}"}
    _, _, pa_headers = create_platform_admin()

    # Non-owners and outsiders cannot rename via owner endpoint
    for headers in (admin_headers, recruiter_headers, viewer_headers, outsider_headers):
        resp = client.patch(
            f"/organizations/{org_id}",
            json={"name": "Unauthorized Rename"},
            headers=headers,
        )
        assert resp.status_code == 403

    # Mismatched X-Organization-ID header rejected
    _, _, other_org_id, _ = register_org_owner(unique_email("upd_other"), "Other Org")
    mismatch = client.patch(
        f"/organizations/{org_id}",
        json={"name": "Mismatch"},
        headers={"Authorization": owner_headers["Authorization"], "X-Organization-ID": str(other_org_id)},
    )
    assert mismatch.status_code == 400

    # Validation errors (blank, >160 chars, extra fields)
    for bad_payload in (
        {"name": "   "},
        {"name": "A" * 161},
        {"name": "Valid", "extra": "nope"},
    ):
        bad = client.patch(f"/organizations/{org_id}", json=bad_payload, headers=owner_headers)
        assert bad.status_code == 422

    # Nonexistent org
    missing = client.patch(
        "/organizations/99999999",
        json={"name": "Ghost"},
        headers={"Authorization": owner_headers["Authorization"]},
    )
    assert missing.status_code == 404

    # Owner rename succeeds and trims whitespace
    ok = client.patch(
        f"/organizations/{org_id}",
        json={"name": "  Renamed Workspace  "},
        headers=owner_headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["name"] == "Renamed Workspace"
    assert ok.json()["role"] == "owner"

    orgs_resp = client.get("/organizations/", headers={"Authorization": owner_headers["Authorization"]})
    assert orgs_resp.status_code == 200
    assert any(o["id"] == org_id and o["name"] == "Renamed Workspace" for o in orgs_resp.json())

    me_resp = client.get("/auth/me", headers={"Authorization": owner_headers["Authorization"]})
    assert me_resp.status_code == 200
    assert any(o["id"] == org_id and o["name"] == "Renamed Workspace" for o in me_resp.json()["organizations"])

    # Suspended organization rejects owner update with 409
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
    sus_resp = client.patch(
        f"/organizations/{org_id}",
        json={"name": "While Suspended"},
        headers=owner_headers,
    )
    assert sus_resp.status_code == 409


def test_owner_delete_organization_guards_and_full_cascade():
    ctx = _create_full_org_graph(unique_email("del_owner"), "Cascade Delete Org", batch_status="done")
    org_id = ctx["org_id"]
    org_name = ctx["org_name"]

    try:
        # Non-owners cannot delete
        for headers in (ctx["admin_headers"], ctx["recruiter_headers"], ctx["viewer_headers"]):
            resp = client.request(
                "DELETE",
                f"/organizations/{org_id}",
                json={"confirm_name": org_name},
                headers=headers,
            )
            assert resp.status_code == 403

        # Wrong confirmation name returns 400 and preserves organization
        wrong_confirm = client.request(
            "DELETE",
            f"/organizations/{org_id}",
            json={"confirm_name": "Wrong Org Name"},
            headers=ctx["owner_headers"],
        )
        assert wrong_confirm.status_code == 400
        assert ctx["stored_path"].exists()

        # Suspended organization rejects owner delete with 409
        assert client.post(f"/organizations/{org_id}/suspend", headers=ctx["pa_headers"]).status_code == 200
        sus_del = client.request(
            "DELETE",
            f"/organizations/{org_id}",
            json={"confirm_name": org_name},
            headers=ctx["owner_headers"],
        )
        assert sus_del.status_code == 409
        assert client.post(f"/organizations/{org_id}/reactivate", headers=ctx["pa_headers"]).status_code == 200

        # Active processing batch item blocks deletion with 409
        db = SessionLocal()
        try:
            item = db.query(ResumeBatchItem).filter(ResumeBatchItem.batch_id == ctx["batch_id"]).one()
            item.status = "processing"
            db.commit()
        finally:
            db.close()

        busy_del = client.request(
            "DELETE",
            f"/organizations/{org_id}",
            json={"confirm_name": org_name},
            headers=ctx["owner_headers"],
        )
        assert busy_del.status_code == 409

        # Finish processing and delete organization cleanly
        db = SessionLocal()
        try:
            item = db.query(ResumeBatchItem).filter(ResumeBatchItem.batch_id == ctx["batch_id"]).one()
            item.status = "done"
            db.commit()
        finally:
            db.close()

        ok_del = client.request(
            "DELETE",
            f"/organizations/{org_id}",
            json={"confirm_name": f"  {org_name}  "},
            headers=ctx["owner_headers"],
        )
        assert ok_del.status_code == 200, ok_del.text
        assert ok_del.json() == {"id": org_id, "name": org_name, "deleted": True}

        # Disk upload file was cleaned up
        assert not ctx["stored_path"].exists()

        # Verify all org-scoped rows deleted while user & request audit history preserved
        db = SessionLocal()
        try:
            assert db.get(Organization, org_id) is None
            assert db.get(JobPosting, ctx["job_id"]) is None
            assert db.get(Resume, ctx["resume_id"]) is None
            assert db.get(ResumeBatch, ctx["batch_id"]) is None
            assert db.get(ScoringRun, ctx["run_id"]) is None
            assert db.query(ScoringResult).filter(ScoringResult.resume_id == ctx["resume_id"]).count() == 0
            assert db.query(MatchScore).filter(MatchScore.resume_id == ctx["resume_id"]).count() == 0
            assert db.get(OrganizationInvitation, ctx["invitation_id"]) is None
            assert (
                db.query(OrganizationMembership)
                .filter(OrganizationMembership.organization_id == org_id)
                .count()
                == 0
            )
            assert (
                db.query(OrganizationOwnershipRecovery)
                .filter(OrganizationOwnershipRecovery.organization_id == org_id)
                .count()
                == 0
            )

            # Request history preserved with organization_id set to NULL, and user preserved
            req_row = db.get(OrganizationRequest, ctx["req_id"])
            assert req_row is not None
            assert req_row.status == "approved"
            assert req_row.organization_id is None
            assert db.get(User, ctx["owner_id"]) is not None
        finally:
            db.close()

        # Subsequent calls using deleted org ID return 404
        after_jobs = client.get("/jobs/", headers=ctx["owner_headers"])
        assert after_jobs.status_code == 404
    finally:
        ctx["stored_path"].unlink(missing_ok=True)


def test_platform_admin_and_ops_admin_update_and_delete_active_and_suspended(monkeypatch):
    _, _, org_id, owner_headers = register_org_owner(unique_email("pa_crud_owner"), "PA Target Org")
    _, _, pa_headers = create_platform_admin()

    # Non-platform-admin (even owner) gets 403 on /admin endpoints
    assert (
        client.patch(
            f"/organizations/{org_id}/admin",
            json={"name": "Nope"},
            headers={"Authorization": owner_headers["Authorization"]},
        ).status_code
        == 403
    )
    assert (
        client.request(
            "DELETE",
            f"/organizations/{org_id}/admin",
            json={"confirm_name": "PA Target Org"},
            headers={"Authorization": owner_headers["Authorization"]},
        ).status_code
        == 403
    )

    # Suspend org, then Platform Admin can rename and delete even while suspended
    assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
    pa_rename = client.patch(
        f"/organizations/{org_id}/admin",
        json={"name": "PA Renamed Suspended Org"},
        headers=pa_headers,
    )
    assert pa_rename.status_code == 200, pa_rename.text
    assert pa_rename.json()["name"] == "PA Renamed Suspended Org"
    assert pa_rename.json()["status"] == "suspended"

    pa_del = client.request(
        "DELETE",
        f"/organizations/{org_id}/admin",
        json={"confirm_name": "PA Renamed Suspended Org"},
        headers=pa_headers,
    )
    assert pa_del.status_code == 200, pa_del.text
    assert pa_del.json()["deleted"] is True

    # Ops Admin rename & delete with CSRF + flash verification
    _, _, ops_org_id, _ = register_org_owner(unique_email("ops_crud_owner"), "Ops Target Org")
    assert client.post(f"/organizations/{ops_org_id}/suspend", headers=pa_headers).status_code == 200

    ops_client, csrf_token = _login_ops_client(monkeypatch)
    rename_resp = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/{ops_org_id}/rename",
        data={"csrf_token": csrf_token, "name": "Ops Renamed Org"},
        follow_redirects=True,
    )
    assert rename_resp.status_code == 200
    assert "Renamed organization" in rename_resp.text
    assert "Ops Renamed Org" in rename_resp.text

    bad_del = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/{ops_org_id}/delete",
        data={"csrf_token": csrf_token, "confirm_name": "Wrong Name"},
        follow_redirects=True,
    )
    assert bad_del.status_code == 200
    assert "Confirmation name does not match" in bad_del.text

    good_del = ops_client.post(
        f"{settings.OPS_ADMIN_PATH}/organizations/{ops_org_id}/delete",
        data={"csrf_token": csrf_token, "confirm_name": "Ops Renamed Org"},
        follow_redirects=True,
    )
    assert good_del.status_code == 200
    assert "Deleted organization" in good_del.text

    db = SessionLocal()
    try:
        assert db.get(Organization, ops_org_id) is None
    finally:
        db.close()
