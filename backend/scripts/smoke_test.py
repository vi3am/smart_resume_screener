"""End-to-end smoke test against a RUNNING backend, using only fake CVs.

Usage (from backend/, server running against a non-production database):
    export SMOKE_PLATFORM_ADMIN_EMAIL="admin@example.com"
    export SMOKE_PLATFORM_ADMIN_PASSWORD="<platform-admin-password>"
    .venv/bin/python scripts/smoke_test.py [--base-url http://localhost:8000]

Prerequisites:
    - An existing active Platform Admin account in the target non-production database.
    - Never run this script against a production database.

Cleanup:
    - Deletes only the temporary resumes and job created by this run via the API
      and logs out the smoke-test sessions.
    - Temporary smoke users and organizations remain because the API does not
      expose user or organization deletion endpoints; pre-existing data and the
      Platform Admin account are never modified or deleted.
"""
import argparse
import io
import os
import sys
import time
import uuid

import httpx
from docx import Document

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PASSWORD = "Smoke-Test-123!"
SCORE_KEYS = ["overall_score", "skills_score", "experience_score", "education_score", "semantic_score"]

MARKETING = [
    "Jordan Sample", "Marketing Coordinator", "Experience",
    "Marketing Coordinator, Sample Company  Jan 2022 - Dec 2024",
    "Planned and ran social media and content creation campaigns, tracked campaign results, "
    "and worked with designers and the sales team.",
    "Wrote weekly content, kept campaign planning calendars and improved communication across teams.",
    "Education", "Bachelor of Arts in Communication, Sample University",
    "Skills", "Social Media, Content Creation, Campaign Planning, Communication, Teamwork",
]
DEVELOPER = [
    "Casey Example", "Backend Developer", "Experience",
    "Backend Developer, Example Tech  2021 - 2024",
    "Built REST APIs with Python and FastAPI, designed PostgreSQL schemas and wrote automated tests.",
    "Education", "Bachelor of Science in Computer Science, Example University",
    "Skills", "Python, FastAPI, PostgreSQL, Docker, Git",
]
OFFICE = [
    "Riley Sample", "Office Assistant", "Experience",
    "Office Assistant, Sample Office  2023 - 2024",
    "Answered phones, filed documents and scheduled meetings for a small team.",
    "Education", "High School Diploma",
    "Skills", "Microsoft Office, Filing, Scheduling",
]


def make_docx(lines):
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def wait_for_scoring_run(http, job_id, headers, response):
    if response.status_code != 202:
        return response, (response.json() if response.status_code in (200, 201) else None)
    task = response.json()
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        response = http.get(
            f"/jobs/{job_id}/scoring-runs/tasks/{task['task_id']}",
            headers=headers,
        )
        if response.status_code != 200:
            return response, None
        body = response.json()
        if body.get("status") == "done":
            return response, body.get("run")
        if body.get("status") == "failed":
            return response, None
        time.sleep(0.5)
    return response, None


def wait_for_batch(http, job_id, headers, response):
    if response.status_code != 202:
        return response
    batch = response.json()
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        response = http.get(
            f"/jobs/{job_id}/resumes/batches/{batch['batch_id']}",
            headers=headers,
        )
        if response.status_code != 200 or response.json()["status"] in {"done", "failed"}:
            return response
        time.sleep(0.5)
    return response


def cleanup_smoke_job(http: httpx.Client, job_id: int | None, headers: dict[str, str] | None) -> None:
    if job_id is None or not headers:
        return
    try:
        resumes_resp = http.get(f"/jobs/{job_id}/resumes/", headers=headers)
        if resumes_resp.status_code == 200:
            for resume in resumes_resp.json():
                http.delete(f"/jobs/{job_id}/resumes/{resume['id']}", headers=headers)
        del_resp = http.delete(f"/jobs/{job_id}", headers=headers)
        if del_resp.status_code == 200:
            print(f"CLEANUP  deleted smoke job id={job_id} and its uploaded resumes")
        else:
            print(f"CLEANUP  could not delete smoke job id={job_id} (status={del_resp.status_code})")
    except httpx.HTTPError:
        print(f"CLEANUP  could not complete cleanup for smoke job id={job_id}")


def logout_silently(http: httpx.Client) -> None:
    try:
        http.post("/auth/logout")
    except httpx.HTTPError:
        pass


def register_or_verify_user(
    http: httpx.Client,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
) -> httpx.Response:
    """Register via /auth/register when unverified registration is enabled, or OTP verify interactively."""
    payload: dict[str, str] = {"email": email, "password": password}
    if full_name:
        payload["full_name"] = full_name

    reg = http.post("/auth/register", json=payload)
    if reg.status_code != 403:
        return reg

    start = http.post("/auth/register/start", json=payload)
    if start.status_code != 200:
        return start
    if not sys.stdin.isatty():
        print(
            "FAIL  /auth/register returned 403 because AUTH_ALLOW_UNVERIFIED_REGISTER=False. "
            "Run smoke_test.py interactively with EMAIL_PROVIDER=console or set "
            "AUTH_ALLOW_UNVERIFIED_REGISTER=True in your local dev backend/.env."
        )
        return reg

    challenge = start.json()
    masked = challenge.get("masked_email", email)
    code = input(f"Enter 6-digit registration OTP sent to {masked}: ").strip()
    return http.post(
        "/auth/register/verify",
        json={"challenge_token": challenge["challenge_token"], "code": code},
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Run end-to-end smoke checks against a running Smart Resume Screener "
            "backend using ORG-T4/ORG-T5 registration and Platform Admin org creation."
        )
    )
    ap.add_argument("--base-url", default="http://localhost:8000")
    args = ap.parse_args()

    admin_email = (os.environ.get("SMOKE_PLATFORM_ADMIN_EMAIL") or "").strip()
    admin_password = os.environ.get("SMOKE_PLATFORM_ADMIN_PASSWORD") or ""
    if not admin_email or not admin_password:
        print(
            "Missing Platform Admin credentials. Set SMOKE_PLATFORM_ADMIN_EMAIL and "
            "SMOKE_PLATFORM_ADMIN_PASSWORD for an existing active Platform Admin account."
        )
        return 1

    uid = uuid.uuid4().hex[:8]
    failures: list[str] = []

    def check(name, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if not ok and detail else ""))
        if not ok:
            failures.append(name)

    job_id: int | None = None
    owner_org_headers: dict[str, str] | None = None
    owner_email = f"smoke_owner_{uid}@example.com"
    other_email = f"smoke_other_{uid}@example.com"
    owner_org_name = f"Smoke Test Org {uid}"
    other_org_name = f"Smoke Other Org {uid}"

    with (
        httpx.Client(base_url=args.base_url, timeout=180) as admin_http,
        httpx.Client(base_url=args.base_url, timeout=180) as owner_http,
        httpx.Client(base_url=args.base_url, timeout=180) as other_http,
    ):
        try:
            try:
                health = owner_http.get("/")
            except httpx.ConnectError:
                print("Cannot reach the backend. Start it: uvicorn main:app --reload --reload-dir app")
                return 1
            check(
                "health endpoint",
                health.status_code == 200 and health.json().get("status") == "ok",
                health.text,
            )

            # Authenticate Platform Admin (never modifies or deletes this account).
            admin_login = admin_http.post(
                "/auth/login",
                json={"email": admin_email, "password": admin_password},
            )
            check(
                "platform admin login succeeds",
                admin_login.status_code == 200 and "access_token" in admin_login.json(),
                f"status={admin_login.status_code}",
            )
            if admin_login.status_code != 200:
                return 1
            admin_auth = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            admin_me = admin_http.get("/auth/me", headers=admin_auth)
            check(
                "configured admin account is an active Platform Admin",
                admin_me.status_code == 200
                and admin_me.json().get("is_active") is True
                and admin_me.json().get("is_platform_admin") is True,
                f"status={admin_me.status_code}",
            )
            if failures:
                return 1

            # Step 1: Public registration creates a normal active user with zero organizations.
            reg = register_or_verify_user(
                owner_http,
                email=owner_email,
                password=PASSWORD,
                full_name=f"Smoke Owner {uid}",
            )
            owner_token = reg.json().get("access_token", "") if reg.status_code == 200 else ""
            owner_auth = {"Authorization": f"Bearer {owner_token}"}
            check(
                "register returns access token and refresh cookie",
                reg.status_code == 200 and bool(owner_token) and bool(reg.cookies.get("refresh_token")),
                reg.text,
            )
            if failures:
                return 1

            me_before = owner_http.get("/auth/me", headers=owner_auth)
            check(
                "newly registered user has zero organizations",
                me_before.status_code == 200
                and me_before.json().get("email") == owner_email
                and me_before.json().get("is_active") is True
                and me_before.json().get("is_platform_admin") is False
                and me_before.json().get("organizations") == [],
                me_before.text,
            )
            check(
                "requesting /jobs/ without X-Organization-ID returns 400",
                owner_http.get("/jobs/", headers=owner_auth).status_code == 400,
            )
            check(
                "regular user cannot create an organization (ORG-T4)",
                owner_http.post(
                    "/organizations/",
                    json={"name": f"Denied Org {uid}"},
                    headers=owner_auth,
                ).status_code == 403,
            )
            if failures:
                return 1

            # Step 2: Platform Admin creates a temporary organization assigned to the smoke user.
            org_res = admin_http.post(
                "/organizations/",
                json={"name": owner_org_name, "owner_email": owner_email},
                headers=admin_auth,
            )
            check(
                "platform admin creates organization for smoke user",
                org_res.status_code == 201 and org_res.json().get("role") == "owner",
                org_res.text,
            )
            if org_res.status_code != 201:
                return 1
            org_id = org_res.json()["id"]
            owner_org_headers = {**owner_auth, "X-Organization-ID": str(org_id)}

            # Step 3: Verify owner assignment and that temporary user is NOT a Platform Admin.
            me_after = owner_http.get("/auth/me", headers=owner_auth)
            expected_org = {"id": org_id, "name": owner_org_name, "role": "owner"}
            check(
                "smoke user is initial owner and remains non-Platform-Admin",
                me_after.status_code == 200
                and me_after.json().get("is_platform_admin") is False
                and me_after.json().get("organizations") == [expected_org],
                me_after.text,
            )
            members_res = owner_http.get(
                f"/organizations/{org_id}/members",
                headers=owner_org_headers,
            )
            members = members_res.json() if members_res.status_code == 200 else []
            check(
                "organization has exactly one initial owner membership",
                members_res.status_code == 200
                and len(members) == 1
                and members[0].get("email") == owner_email
                and members[0].get("role") == "owner"
                and members[0].get("is_self") is True,
                members_res.text,
            )
            if failures:
                return 1

            # Step 4: Organization-scoped workflow checks.
            job = owner_http.post("/jobs/", headers=owner_org_headers, json={
                "title": "Marketing Coordinator",
                "description": (
                    "We are looking for a Marketing Coordinator to plan and run social media and "
                    "content campaigns. You will work with designers and the sales team and track results."
                ),
                "required_skills": [
                    "Social Media", "Content Creation", "Campaign Planning", "Communication", "Teamwork",
                ],
                "min_years_experience": 1, "min_education_level": "bachelor",
            })
            check("create job with structured fields", job.status_code in (200, 201), job.text)
            if job.status_code not in (200, 201):
                return 1
            job_id = job.json()["id"]

            files = [
                ("files", (f"marketing_{uid}.docx", make_docx(MARKETING), DOCX)),
                ("files", (f"developer_{uid}.docx", make_docx(DEVELOPER), DOCX)),
                ("files", (f"office_{uid}.docx", make_docx(OFFICE), DOCX)),
            ]
            up = owner_http.post(f"/jobs/{job_id}/resumes/batch", headers=owner_org_headers, files=files)
            up = wait_for_batch(owner_http, job_id, owner_org_headers, up)
            check("batch upload of 3 DOCX files", up.status_code == 200 and up.json().get("done") == 3, up.text)

            print("\n(the first scoring call loads the embedding model and can take a minute)")
            run_res = owner_http.post(f"/jobs/{job_id}/scoring-runs/", headers=owner_org_headers)
            run_res, run = wait_for_scoring_run(owner_http, job_id, owner_org_headers, run_res)
            check(
                "create scoring run completes",
                run_res.status_code in (200, 201) and isinstance(run, dict) and isinstance(run.get("results"), list),
                run_res.text,
            )
            if run_res.status_code in (200, 201) and isinstance(run, dict) and isinstance(run.get("results"), list):
                rows = run["results"]
                check(
                    "run stores the weights used",
                    set(run["weights"]) == {"skills", "experience", "education", "semantic"},
                )
                check("three ranked results", [x["rank"] for x in rows] == [1, 2, 3])
                overall = [x["overall_score"] for x in rows]
                check("results sorted by overall score", overall == sorted(overall, reverse=True))
                check(
                    "every component is between 0 and 100",
                    all(0 <= x[k] <= 100 for x in rows for k in SCORE_KEYS),
                )
                check(
                    "matched and missing skills are lists",
                    all(
                        isinstance(x["matched_skills"], list) and isinstance(x["missing_skills"], list)
                        for x in rows
                    ),
                )
                check("the marketing CV ranks first", rows[0]["filename"].startswith("marketing_"), rows[0]["filename"])
                print("\nrank  file                    overall skills  exp  edu  sem   missing")
                for x in rows:
                    print(
                        f"{x['rank']:>4}  {x['filename']:<22} {x['overall_score']:7.1f} {x['skills_score']:6.1f} "
                        f"{x['experience_score']:5.1f}{x['education_score']:5.1f}{x['semantic_score']:5.1f}   "
                        f"{', '.join(x['missing_skills'])}"
                    )
                print()
                latest = owner_http.get(f"/jobs/{job_id}/scoring-runs/latest", headers=owner_org_headers)
                check(
                    "latest run is the one just created",
                    latest.status_code == 200 and latest.json()["id"] == run["id"],
                )

            print("\nFailure cases")
            mixed = owner_http.post(
                f"/jobs/{job_id}/resumes/batch",
                headers=owner_org_headers,
                files=[
                    ("files", (f"notes_{uid}.txt", b"hello", "text/plain")),
                    ("files", (f"extra_{uid}.docx", make_docx(OFFICE), DOCX)),
                ],
            )
            mixed = wait_for_batch(owner_http, job_id, owner_org_headers, mixed)
            statuses = [x["status"] for x in mixed.json().get("results", [])] if mixed.status_code == 200 else []
            check("unsupported file fails, the valid one still succeeds", statuses == ["failed", "done"], mixed.text)

            corrupt = owner_http.post(
                f"/jobs/{job_id}/resumes/batch",
                headers=owner_org_headers,
                files=[("files", (f"corrupt_{uid}.pdf", os.urandom(2000), "application/pdf"))],
            )
            corrupt = wait_for_batch(owner_http, job_id, owner_org_headers, corrupt)
            check(
                "corrupt PDF is reported as failed, not a server error",
                corrupt.status_code == 200 and corrupt.json()["results"][0]["status"] == "failed",
                corrupt.text[:200],
            )

            too_many = owner_http.post(
                f"/jobs/{job_id}/resumes/batch",
                headers=owner_org_headers,
                files=[("files", (f"extra{i}_{uid}.docx", make_docx(OFFICE), DOCX)) for i in range(101)],
            )
            check("101 files in one request are rejected with 400", too_many.status_code == 400, too_many.text[:200])

            check("no token gives 401", owner_http.get("/jobs/").status_code == 401)

            # Cross-organization isolation check:
            # 1) Zero-org user gets 403; 2) Member of a separate org gets 404.
            other_reg = register_or_verify_user(
                other_http,
                email=other_email,
                password=PASSWORD,
            )
            other_token = other_reg.json().get("access_token", "") if other_reg.status_code == 200 else ""
            other_auth = {"Authorization": f"Bearer {other_token}"}
            check(
                "other newly registered zero-org user gets 403 for this job's results",
                other_reg.status_code == 200
                and other_http.get(
                    f"/jobs/{job_id}/scoring-runs/latest",
                    headers={**other_auth, "X-Organization-ID": str(org_id)},
                ).status_code == 403,
            )
            other_org_res = admin_http.post(
                "/organizations/",
                json={"name": other_org_name, "owner_email": other_email},
                headers=admin_auth,
            )
            other_org_id = other_org_res.json().get("id") if other_org_res.status_code == 201 else None
            check(
                "another organization's owner gets 404 for this job's results",
                other_org_id is not None
                and other_http.get(
                    f"/jobs/{job_id}/scoring-runs/latest",
                    headers={**other_auth, "X-Organization-ID": str(other_org_id)},
                ).status_code == 404,
            )
        finally:
            cleanup_smoke_job(owner_http, job_id, owner_org_headers)
            logout_silently(owner_http)
            logout_silently(other_http)
            logout_silently(admin_http)
            print(
                f"NOTE     temporary smoke users ({owner_email}, {other_email}) and their "
                "temporary organizations remain because no user/organization deletion API exists."
            )

    print()
    if failures:
        print(f"{len(failures)} check(s) FAILED: {failures}")
        return 1
    print("All smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
