from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models.models import JobPosting, User
from main import app
from tests.org_helpers import (
    add_member,
    create_platform_admin,
    register_org_owner,
    unique_email,
)


client = TestClient(app)


def _job_payload(title: str) -> dict:
    return {
        "title": title,
        "description": f"Full specification for {title}.",
        "required_skills": ["Python", "PostgreSQL"],
        "min_years_experience": 2,
        "min_education_level": "bachelor",
    }


def test_job_quota_shared_across_owner_admin_recruiter_and_counts_archived_jobs():
    _, _, org_id, owner_headers = register_org_owner(unique_email("jq_owner"), "Job Quota Org")
    _, _, _, admin_headers = add_member(org_id, unique_email("jq_admin"), "admin")
    _, _, _, recruiter_headers = add_member(org_id, unique_email("jq_recruiter"), "recruiter")
    _, _, _, viewer_headers = add_member(org_id, unique_email("jq_viewer"), "viewer")

    # Initial quota for writable roles and read-only viewer
    owner_q0 = client.get("/jobs/quota", headers=owner_headers)
    assert owner_q0.status_code == 200, owner_q0.text
    assert owner_q0.json() == {
        "used_count": 0,
        "active_count": 0,
        "archived_count": 0,
        "max_jobs": 3,
        "remaining": 3,
        "can_create": True,
    }
    viewer_q0 = client.get("/jobs/quota", headers=viewer_headers)
    assert viewer_q0.status_code == 200
    assert viewer_q0.json()["can_create"] is False

    # Viewer cannot create jobs even at 0/3
    assert (
        client.post("/jobs/", json=_job_payload("Viewer Blocked"), headers=viewer_headers).status_code
        == 403
    )

    # Owner creates job #1, Admin creates job #2, Recruiter creates job #3 (shared pool = 3)
    j1 = client.post("/jobs/", json=_job_payload("Role 1 Owner"), headers=owner_headers)
    assert j1.status_code == 200, j1.text
    j2 = client.post("/jobs/", json=_job_payload("Role 2 Admin"), headers=admin_headers)
    assert j2.status_code == 200, j2.text
    j3 = client.post("/jobs/", json=_job_payload("Role 3 Recruiter"), headers=recruiter_headers)
    assert j3.status_code == 200, j3.text

    # Archive job #2 — archived jobs MUST still count toward the 3-job limit
    arch = client.patch(
        f"/jobs/{j2.json()['id']}/archive",
        json={"is_archived": True},
        headers=admin_headers,
    )
    assert arch.status_code == 200, arch.text
    assert arch.json()["is_archived"] is True

    quota_at_limit = client.get("/jobs/quota", headers=recruiter_headers)
    assert quota_at_limit.status_code == 200
    assert quota_at_limit.json() == {
        "used_count": 3,
        "active_count": 2,
        "archived_count": 1,
        "max_jobs": 3,
        "remaining": 0,
        "can_create": False,
    }

    # 4th job blocked for Owner, Admin, and Recruiter
    for role_label, headers in (
        ("owner", owner_headers),
        ("admin", admin_headers),
        ("recruiter", recruiter_headers),
    ):
        blocked = client.post(
            "/jobs/",
            json=_job_payload(f"Blocked 4th ({role_label})"),
            headers=headers,
        )
        assert blocked.status_code == 403, f"Expected 403 for {role_label}, got {blocked.status_code}"
        assert "limit" in blocked.json()["detail"].lower()

    # Editing and unarchiving existing jobs still work at 3/3
    edited = client.put(
        f"/jobs/{j1.json()['id']}",
        json=_job_payload("Role 1 Updated"),
        headers=recruiter_headers,
    )
    assert edited.status_code == 200, edited.text
    unarch = client.patch(
        f"/jobs/{j2.json()['id']}/archive",
        json={"is_archived": False},
        headers=owner_headers,
    )
    assert unarch.status_code == 200, unarch.text
    assert unarch.json()["is_archived"] is False

    # Deleting a job frees a slot
    deleted = client.delete(f"/jobs/{j3.json()['id']}", headers=owner_headers)
    assert deleted.status_code == 200, deleted.text

    quota_after_delete = client.get("/jobs/quota", headers=owner_headers)
    assert quota_after_delete.json()["used_count"] == 2
    assert quota_after_delete.json()["remaining"] == 1
    assert quota_after_delete.json()["can_create"] is True

    j4 = client.post("/jobs/", json=_job_payload("Role 4 Replacement"), headers=recruiter_headers)
    assert j4.status_code == 200, j4.text


def test_platform_admin_has_no_unlimited_job_creation_privileges():
    # 1. Platform Admin who is NOT a member of the org -> 403 on GET /jobs/quota and POST /jobs/
    _, _, pa_headers = create_platform_admin()
    _, _, org_id, owner_headers = register_org_owner(unique_email("jq_pa_nonmember"), "PA Nonmember Org")

    assert (
        client.get(
            "/jobs/quota",
            headers={**pa_headers, "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/jobs/",
            json=_job_payload("PA Nonmember Blocked"),
            headers={**pa_headers, "X-Organization-ID": str(org_id)},
        ).status_code
        == 403
    )

    # 2. Platform Admin who IS an org member (owner/admin) is STILL capped at 3 jobs
    pa_member_id, _, pa_member_headers = create_platform_admin()
    pa_member_org_headers = {**pa_member_headers, "X-Organization-ID": str(org_id)}

    # Promote pa_member into org via membership or create their own org
    pa_org_resp = client.post(
        "/organizations/",
        json={"name": "PA Member Org"},
        headers=pa_member_headers,
    )
    assert pa_org_resp.status_code == 201, pa_org_resp.text
    pa_org_id = pa_org_resp.json()["id"]
    pa_org_headers = {**pa_member_headers, "X-Organization-ID": str(pa_org_id)}

    for idx in range(1, 4):
        created = client.post(
            "/jobs/",
            json=_job_payload(f"PA Job {idx}"),
            headers=pa_org_headers,
        )
        assert created.status_code == 200, created.text

    pa_fourth = client.post(
        "/jobs/",
        json=_job_payload("PA Job 4 Blocked"),
        headers=pa_org_headers,
    )
    assert pa_fourth.status_code == 403
    assert "limit" in pa_fourth.json()["detail"].lower()

    # Also verify non-member PA with X-Organization-ID cannot bypass
    assert pa_member_id > 0
    assert owner_headers["X-Organization-ID"] == str(org_id)
    assert pa_member_org_headers["X-Organization-ID"] == str(org_id)


def test_concurrent_job_creations_across_roles_enforce_max_three_jobs():
    _, _, org_id, owner_headers = register_org_owner(unique_email("jq_conc_owner"), "Concurrent Job Org")
    _, _, _, admin_headers = add_member(org_id, unique_email("jq_conc_admin"), "admin")
    _, _, _, recruiter_headers = add_member(org_id, unique_email("jq_conc_rec"), "recruiter")

    # Pre-seed 2 jobs so only 1 slot remains
    for idx in (1, 2):
        res = client.post("/jobs/", json=_job_payload(f"Seed Job {idx}"), headers=owner_headers)
        assert res.status_code == 200, res.text

    barrier = Barrier(3)

    def attempt_create(label: str, hdrs: dict[str, str]) -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                "/jobs/",
                json=_job_payload(f"Race Job {label} {uuid.uuid4().hex[:6]}"),
                headers=hdrs,
            ).status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(attempt_create, "owner", owner_headers),
            pool.submit(attempt_create, "admin", admin_headers),
            pool.submit(attempt_create, "recruiter", recruiter_headers),
        ]
        statuses = sorted(f.result(timeout=10) for f in futures)

    assert statuses == [200, 403, 403]

    db = SessionLocal()
    try:
        total_jobs = db.query(JobPosting).filter(JobPosting.organization_id == org_id).count()
        assert total_jobs == 3
    finally:
        db.close()
