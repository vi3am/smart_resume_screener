from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal
from app.models.models import (
    OrganizationMembership,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    ScoringResult,
    ScoringRun,
    User,
)
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    provision_owner_organization,
    register_account,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


def register_org_owner(email: str, name: str) -> tuple[int, str, int]:
    user_id, token = register_account(email)
    org_id = provision_owner_organization(email, name=name)
    return user_id, token, org_id


def headers_for(token: str, org_id: int | str | None = None) -> dict[str, str]:
    hdrs = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        hdrs["X-Organization-ID"] = str(org_id)
    return hdrs


def create_job(token: str, org_id: int, title: str) -> dict:
    resp = client.post(
        "/jobs/",
        json={
            "title": title,
            "description": f"Job description for {title}.",
            "required_skills": ["python", "sql"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        },
        headers=headers_for(token, org_id),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# A. Missing and malformed X-Organization-ID header
# ---------------------------------------------------------------------------


def test_missing_and_malformed_organization_header_rejected_without_fallback():
    # Single-organization user
    _, single_token, single_org_id = register_org_owner(unique_email("t8_single"), "Single Org")
    job = create_job(single_token, single_org_id, "Single Org Job")

    # Multi-organization user
    multi_id, multi_token, multi_org_a = register_org_owner(unique_email("t8_multi"), "Multi Org A")
    _, _, multi_org_b = register_org_owner(unique_email("t8_multi_b_owner"), "Multi Org B")
    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=multi_org_b, user_id=multi_id, role="recruiter"))
        db.commit()
    finally:
        db.close()

    # Zero-organization user
    _, zero_token = register_account(unique_email("t8_zero"))

    # Unauthenticated request without header still receives 401 (auth runs first)
    assert client.get("/jobs/").status_code == 401

    # Missing header returns 400 for single-org, multi-org, and zero-org users
    for token in (single_token, multi_token, zero_token):
        no_hdr = headers_for(token)
        res_get = client.get("/jobs/", headers=no_hdr)
        assert res_get.status_code == 400
        assert res_get.json()["detail"] == "X-Organization-ID header is required"

        assert (
            client.post(
                "/jobs/",
                json={"title": "No Header", "description": "Missing context"},
                headers=no_hdr,
            ).status_code
            == 400
        )
        assert client.get(f"/jobs/{job['id']}", headers=no_hdr).status_code == 400
        assert (
            client.put(
                f"/jobs/{job['id']}",
                json={"title": "No Header", "description": "Missing context"},
                headers=no_hdr,
            ).status_code
            == 400
        )
        assert (
            client.patch(
                f"/jobs/{job['id']}/archive",
                json={"is_archived": True},
                headers=no_hdr,
            ).status_code
            == 400
        )
        assert client.delete(f"/jobs/{job['id']}", headers=no_hdr).status_code == 400
        assert client.get(f"/jobs/{job['id']}/resumes/", headers=no_hdr).status_code == 400
        assert client.get(f"/jobs/{job['id']}/resumes/batches", headers=no_hdr).status_code == 400
        assert client.get(f"/jobs/{job['id']}/scoring-runs/latest", headers=no_hdr).status_code == 400

    # Malformed headers return consistent 400
    for bad_header in ("", "   ", "abc", "0", "-5", "1.5"):
        assert client.get("/jobs/", headers=headers_for(single_token, bad_header)).status_code == 400

    # Unknown organization ID returns 404
    unknown = client.get("/jobs/", headers=headers_for(single_token, 999_999_999))
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Organization not found"

    # Special global endpoints continue working without X-Organization-ID
    assert client.get("/auth/me", headers=headers_for(zero_token)).status_code == 200
    assert client.get("/organizations/", headers=headers_for(zero_token)).json() == []


# ---------------------------------------------------------------------------
# B. Explicit multi-organization selection & per-org role enforcement
# ---------------------------------------------------------------------------


def test_multi_org_user_selects_organizations_explicitly_with_isolated_data_and_roles():
    user_id, token, org_a = register_org_owner(unique_email("t8_sel_user"), "Select Org A")
    _, owner_b_token, org_b = register_org_owner(unique_email("t8_sel_b_owner"), "Select Org B")
    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=org_b, user_id=user_id, role="viewer"))
        db.commit()
    finally:
        db.close()

    job_a = create_job(token, org_a, "Org A Backend Role")
    job_b = create_job(owner_b_token, org_b, "Org B Data Role")

    # Selecting Org A returns only Org A's jobs and allows owner writes
    jobs_a = client.get("/jobs/", headers=headers_for(token, org_a))
    assert jobs_a.status_code == 200
    assert [j["id"] for j in jobs_a.json()] == [job_a["id"]]
    assert client.get(f"/jobs/{job_b['id']}", headers=headers_for(token, org_a)).status_code == 404

    # Selecting Org B returns only Org B's jobs and enforces viewer read-only role
    jobs_b = client.get("/jobs/", headers=headers_for(token, org_b))
    assert jobs_b.status_code == 200
    assert [j["id"] for j in jobs_b.json()] == [job_b["id"]]
    assert client.get(f"/jobs/{job_a['id']}", headers=headers_for(token, org_b)).status_code == 404
    assert (
        client.post(
            "/jobs/",
            json={"title": "Denied Viewer Write", "description": "Viewers cannot create jobs"},
            headers=headers_for(token, org_b),
        ).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# C. Unauthorized selection (other-org user, Platform Admin, creator, inactive)
# ---------------------------------------------------------------------------


def test_unauthorized_organization_selection_denied_including_platform_admin_and_creator():
    # Create an active Platform Admin who creates Org A for a different owner
    pa_email = unique_email("t8_pa_creator")
    db = SessionLocal()
    try:
        pa = User(
            email=pa_email,
            hashed_password=hash_password(PASSWORD),
            is_active=True,
            is_platform_admin=True,
        )
        db.add(pa)
        db.commit()
    finally:
        db.close()
    pa_token = create_access_token({"sub": pa_email})

    owner_a_email = unique_email("t8_org_a_owner")
    owner_a_id, owner_a_token = register_account(owner_a_email)
    created = client.post(
        "/organizations/",
        json={"name": "PA Created Org A", "owner_email": owner_a_email},
        headers=headers_for(pa_token),
    )
    assert created.status_code == 201, created.text
    org_a = created.json()["id"]
    create_job(owner_a_token, org_a, "Confidential Org A Role")

    # Separate Org B member
    _, user_b_token, _ = register_org_owner(unique_email("t8_org_b_user"), "Org B")

    # 1. User belonging only to Org B cannot select Org A -> 403
    assert client.get("/jobs/", headers=headers_for(user_b_token, org_a)).status_code == 403

    # 2. Platform Admin who is ALSO historical created_by of Org A (no membership) -> 403
    assert client.get("/jobs/", headers=headers_for(pa_token, org_a)).status_code == 403
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(pa_token)).status_code == 403

    # 3. Inactive member of Org A -> 401
    db = SessionLocal()
    try:
        owner_a = db.get(User, owner_a_id)
        owner_a.is_active = False
        db.commit()
    finally:
        db.close()
    assert client.get("/jobs/", headers=headers_for(owner_a_token, org_a)).status_code == 401
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(owner_a_token)).status_code == 401


# ---------------------------------------------------------------------------
# D. Path-based organization endpoints
# ---------------------------------------------------------------------------


def test_path_based_org_endpoints_use_path_context_and_reject_conflicting_headers():
    user_id, token, org_a = register_org_owner(unique_email("t8_path_user"), "Path Org A")
    _, _, org_b = register_org_owner(unique_email("t8_path_b_owner"), "Path Org B")
    _, non_member_token = register_account(unique_email("t8_path_nonmember"))

    db = SessionLocal()
    try:
        db.add(OrganizationMembership(organization_id=org_b, user_id=user_id, role="viewer"))
        db.commit()
    finally:
        db.close()

    # Valid member accesses path org WITHOUT needing X-Organization-ID header
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(token)).status_code == 200
    assert client.get(f"/organizations/{org_b}/members", headers=headers_for(token)).status_code == 200

    # Valid member with MATCHING header succeeds
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(token, org_a)).status_code == 200

    # Conflicting X-Organization-ID header is rejected with 400 (never silently overridden)
    conflict = client.get(f"/organizations/{org_a}/members", headers=headers_for(token, org_b))
    assert conflict.status_code == 400
    assert "does not match" in conflict.json()["detail"]
    assert (
        client.post(
            f"/organizations/{org_a}/invitations",
            json={"email": unique_email("t8_conf_inv"), "role": "viewer"},
            headers=headers_for(token, org_b),
        ).status_code
        == 400
    )

    # Malformed header on path endpoint -> 400
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(token, "bad")).status_code == 400

    # Non-member on existing path org -> 403; unknown path org -> 404
    assert client.get(f"/organizations/{org_a}/members", headers=headers_for(non_member_token)).status_code == 403
    assert client.get("/organizations/999999999/members", headers=headers_for(token)).status_code == 404

    # Role hierarchy still enforced per path org (owner in A can invite; viewer in B gets 403)
    assert (
        client.post(
            f"/organizations/{org_a}/invitations",
            json={"email": unique_email("t8_ok_inv"), "role": "viewer"},
            headers=headers_for(token),
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/organizations/{org_b}/invitations",
            json={"email": unique_email("t8_no_inv"), "role": "viewer"},
            headers=headers_for(token),
        ).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# E. Cross-organization nested resource isolation (jobs, resumes, batches, scoring)
# ---------------------------------------------------------------------------


def test_cross_organization_nested_resources_are_strictly_isolated():
    _, owner_a_token, org_a = register_org_owner(unique_email("t8_iso_a"), "Isolated A")
    _, owner_b_token, org_b = register_org_owner(unique_email("t8_iso_b"), "Isolated B")

    job_a = create_job(owner_a_token, org_a, "Org A Nested Target")
    job_a_id = job_a["id"]

    # Seed nested resume, batch, and scoring run inside Org A's job
    batch_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        resume = Resume(
            job_id=job_a_id,
            filename=f"iso_{uuid.uuid4().hex}.pdf",
            raw_text="Python SQL developer with 3 years experience.",
            parsed_data='{"name": "Nested Candidate", "skills": ["python", "sql"]}',
            status="done",
            updated_at=now - timedelta(seconds=5),
        )
        db.add(resume)
        db.flush()
        batch = ResumeBatch(id=batch_id, job_id=job_a_id)
        db.add(batch)
        db.flush()
        db.add(
            ResumeBatchItem(
                batch_id=batch_id,
                resume_id=resume.id,
                filename=resume.filename,
                status="done",
            )
        )
        run = ScoringRun(
            job_id=job_a_id,
            method="hybrid_v2",
            weights={"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3},
            resume_count=1,
            created_at=now + timedelta(seconds=5),
        )
        db.add(run)
        db.flush()
        db.add(
            ScoringResult(
                scoring_run_id=run.id,
                resume_id=resume.id,
                skills_score=100.0,
                experience_score=100.0,
                education_score=100.0,
                semantic_score=80.0,
                overall_score=94.0,
                matched_skills=["python", "sql"],
                missing_skills=[],
            )
        )
        db.commit()
        resume_id = resume.id
    finally:
        db.close()

    # Org A owner can read all nested resources with X-Organization-ID: org_a
    hdr_a = headers_for(owner_a_token, org_a)
    assert client.get(f"/jobs/{job_a_id}", headers=hdr_a).status_code == 200
    assert client.get(f"/jobs/{job_a_id}/resumes/", headers=hdr_a).status_code == 200
    assert client.get(f"/jobs/{job_a_id}/resumes/{resume_id}/text", headers=hdr_a).status_code == 200
    assert client.get(f"/jobs/{job_a_id}/resumes/batches", headers=hdr_a).status_code == 200
    assert client.get(f"/jobs/{job_a_id}/resumes/batches/{batch_id}", headers=hdr_a).status_code == 200
    assert client.get(f"/jobs/{job_a_id}/scoring-runs/latest", headers=hdr_a).status_code == 200

    # Org B owner selecting Org B gets 404 on every nested resource of Org A
    hdr_b = headers_for(owner_b_token, org_b)
    assert client.get(f"/jobs/{job_a_id}", headers=hdr_b).status_code == 404
    assert client.get(f"/jobs/{job_a_id}/resumes/", headers=hdr_b).status_code == 404
    assert client.get(f"/jobs/{job_a_id}/resumes/{resume_id}/text", headers=hdr_b).status_code == 404
    assert client.delete(f"/jobs/{job_a_id}/resumes/{resume_id}", headers=hdr_b).status_code == 404
    assert client.get(f"/jobs/{job_a_id}/resumes/batches", headers=hdr_b).status_code == 404
    assert client.get(f"/jobs/{job_a_id}/resumes/batches/{batch_id}", headers=hdr_b).status_code == 404
    assert client.get(f"/jobs/{job_a_id}/scoring-runs/latest", headers=hdr_b).status_code == 404
    assert client.post(f"/jobs/{job_a_id}/scoring-runs/", headers=hdr_b).status_code == 404

    # Org B owner attempting to forge X-Organization-ID: org_a gets 403 on all of them
    hdr_b_forged = headers_for(owner_b_token, org_a)
    assert client.get(f"/jobs/{job_a_id}", headers=hdr_b_forged).status_code == 403
    assert client.get(f"/jobs/{job_a_id}/resumes/", headers=hdr_b_forged).status_code == 403
    assert client.get(f"/jobs/{job_a_id}/resumes/{resume_id}/text", headers=hdr_b_forged).status_code == 403
    assert client.get(f"/jobs/{job_a_id}/resumes/batches/{batch_id}", headers=hdr_b_forged).status_code == 403
    assert client.get(f"/jobs/{job_a_id}/scoring-runs/latest", headers=hdr_b_forged).status_code == 403
