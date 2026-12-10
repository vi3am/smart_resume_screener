"""
Reset and seed the database with a realistic multi-organization screening workflow.
Run manually — never imported by the app itself.

Usage: python -m app.seed
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import uuid
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.config import settings
from app.models.models import (
    AuthOtpChallenge,
    CandidateDecision,
    User,
    UserOAuthAccount,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationOwnershipRecovery,
    OrganizationRequest,
    JobPosting,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    MatchScore,
    RefreshToken,
    ScoringRun,
    ScoringResult,
)
from app.core.security import hash_password
from app.services.parser import parse_resume
from app.services.scan_check import SCANNED_MESSAGE
from app.services.scoring_runs import create_run


def reset_data(db: Session) -> None:
    database_name = make_url(settings.DATABASE_URL).database or ""
    if (
        not database_name.endswith("_test")
        and os.environ.get("ALLOW_DESTRUCTIVE_SEED") != "1"
    ):
        raise RuntimeError(
            "Refusing to clear a non-test database. Set ALLOW_DESTRUCTIVE_SEED=1 "
            "to explicitly permit resetting this database."
        )

    # Children first, to respect foreign keys (including ON DELETE RESTRICT on
    # organization_requests and organization_ownership_recoveries) before parents.
    db.query(ScoringResult).delete()
    db.query(ScoringRun).delete()
    db.query(CandidateDecision).delete()
    db.query(MatchScore).delete()
    db.query(ResumeBatchItem).delete()
    db.query(ResumeBatch).delete()
    db.query(RefreshToken).delete()
    db.query(AuthOtpChallenge).delete()
    db.query(UserOAuthAccount).delete()
    db.query(Resume).delete()
    db.query(JobPosting).delete()
    db.query(OrganizationRequest).delete()
    db.query(OrganizationOwnershipRecovery).delete()
    db.query(OrganizationMembership).delete()
    db.query(OrganizationInvitation).delete()
    db.query(Organization).delete()
    db.query(User).delete()
    db.commit()


def validate_seed_password(recruiter_password: str) -> None:
    if len(recruiter_password.encode("utf-8")) < 16:
        raise ValueError("SEED_RECRUITER_PASSWORD must be at least 16 UTF-8 bytes")
    if len(recruiter_password.encode("utf-8")) > 72:
        raise ValueError("SEED_RECRUITER_PASSWORD must be at most 72 UTF-8 bytes")


_USER_SPECS = (
    ("recruiter", "recruiter@example.com", "Demo Recruiter"),
    ("admin", "admin@example.com", "Alex Chen"),
    ("hiring_recruiter", "hiring.recruiter@example.com", "Maya Lin"),
    ("viewer", "viewer@example.com", "Sam Patel"),
)

_JOB_SPECS = (
    {
        "key": "senior_backend",
        "org": "smart_hiring",
        "owner": "recruiter",
        "title": "Senior Backend Engineer",
        "description": (
            "We are hiring a Senior Backend Engineer to design and scale multi-tenant APIs "
            "and async screening pipelines using Python, FastAPI, SQLAlchemy, PostgreSQL, "
            "Redis, and Docker. You will mentor engineers, optimize SQL queries, and own "
            "service reliability in production."
        ),
        "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis", "SQLAlchemy"],
        "min_years_experience": 4,
        "min_education_level": "bachelor",
        "is_archived": False,
        "score_on_seed": True,
        "resumes": (
            {
                "filename": "elena_rostova_senior_backend.pdf",
                "status": "done",
                "raw_text": (
                    "Elena Rostova\n"
                    "elena.rostova@example.org | +1-415-555-0142 | San Francisco, CA\n"
                    "Summary\n"
                    "Senior Backend Engineer with 6+ years building distributed Python APIs, "
                    "relational data layers, and background worker pipelines.\n"
                    "Experience\n"
                    "Lead Backend Engineer, FinStack Cloud (2022 - Present)\n"
                    "- Architected high-throughput FastAPI microservices backed by PostgreSQL, "
                    "SQLAlchemy ORM, and Redis queues handling 4M daily events.\n"
                    "- Containerized services with Docker and automated CI/CD releases.\n"
                    "Backend Engineer, DataPulse Labs (2019 - 2022)\n"
                    "- Built REST API services in Python and tuned PostgreSQL indexing.\n"
                    "Education\n"
                    "M.S. in Computer Science, University of Washington (2019)\n"
                    "Skills\n"
                    "Python, FastAPI, PostgreSQL, SQLAlchemy, Redis, Docker, Git, Linux, REST API\n"
                ),
            },
            {
                "filename": "marcus_vance_backend.docx",
                "status": "done",
                "raw_text": (
                    "Marcus Vance\n"
                    "marcus.vance@example.org | +1-206-555-0188 | Seattle, WA\n"
                    "Summary\n"
                    "Backend Developer focused on Python web services, API integrations, and "
                    "cloud-native PostgreSQL databases.\n"
                    "Experience\n"
                    "Backend Engineer, HarborPay Systems (2022 - Present)\n"
                    "- Developed FastAPI endpoints, Alembic migrations, and SQLAlchemy models "
                    "for billing workflows.\n"
                    "- Packaged services in Docker containers and integrated Redis caching.\n"
                    "Software Developer, MetricFlow (2020 - 2022)\n"
                    "- Built Django and Python data ingestion services.\n"
                    "Education\n"
                    "B.S. in Software Engineering, Oregon State University (2020)\n"
                    "Skills\n"
                    "Python, FastAPI, PostgreSQL, SQLAlchemy, Docker, Git, Pytest\n"
                ),
            },
            {
                "filename": "priya_nair_fullstack.pdf",
                "status": "done",
                "raw_text": (
                    "Priya Nair\n"
                    "priya.nair@example.org | +1-512-555-0193 | Austin, TX\n"
                    "Summary\n"
                    "Full-Stack Engineer with backend experience in Python, Node.js, PostgreSQL, "
                    "and React web applications.\n"
                    "Experience\n"
                    "Software Engineer, CloudCart (2023 - Present)\n"
                    "- Maintained backend APIs with Python, Flask, and PostgreSQL.\n"
                    "- Collaborated on React and TypeScript frontend dashboards.\n"
                    "Junior Developer, BrightPath Web (2021 - 2023)\n"
                    "- Built REST API endpoints and Docker Compose development environments.\n"
                    "Education\n"
                    "B.S. in Computer Science, University of Texas at Austin (2021)\n"
                    "Skills\n"
                    "Python, Flask, PostgreSQL, Docker, React, TypeScript, REST API, Git\n"
                ),
            },
            {
                "filename": "daniel_kim_junior_dev.pdf",
                "status": "done",
                "raw_text": (
                    "Daniel Kim\n"
                    "daniel.kim@example.org | +1-312-555-0117 | Chicago, IL\n"
                    "Summary\n"
                    "Early-career developer passionate about Python scripting, data analytics, "
                    "and learning backend web frameworks.\n"
                    "Experience\n"
                    "Software Engineering Intern, Midwest Analytics (2025 - Present)\n"
                    "- Wrote Python ETL scripts and unit tests with Pytest.\n"
                    "Education\n"
                    "Associate Degree in Applied Computer Science, City Colleges of Chicago (2025)\n"
                    "Skills\n"
                    "Python, SQL, Git, Pytest, Linux\n"
                ),
            },
            {
                "filename": "scanned_image_resume.pdf",
                "status": "failed",
                "raw_text": None,
                "failure_reason": SCANNED_MESSAGE,
            },
        ),
    },
    {
        "key": "mobile_app",
        "org": "smart_hiring",
        "owner": "recruiter",
        "title": "Mobile App Developer",
        "description": (
            "We are seeking a Mobile App Developer to build and maintain modern "
            "Android applications using Kotlin and Jetpack Compose. The ideal candidate has "
            "experience integrating REST APIs and collaborating with Git workflows."
        ),
        "required_skills": ["Kotlin", "Android", "Jetpack Compose", "REST API", "Git"],
        "min_years_experience": 1,
        "min_education_level": "associate",
        "is_archived": False,
        "score_on_seed": True,
        "resumes": (
            {
                "filename": "sofia_martinez_android.pdf",
                "status": "done",
                "raw_text": (
                    "Sofia Martinez\n"
                    "sofia.martinez@example.org | +1-650-555-0164 | Mountain View, CA\n"
                    "Summary\n"
                    "Android Engineer with 4 years crafting responsive mobile UIs in Kotlin "
                    "and Jetpack Compose.\n"
                    "Experience\n"
                    "Mobile Software Engineer, PocketTransit (2022 - Present)\n"
                    "- Shipped offline-first Android features in Kotlin, Jetpack Compose, and REST API clients.\n"
                    "Android Developer, Waypoint Labs (2021 - 2022)\n"
                    "- Refactored legacy Java screens to Kotlin coroutines and managed Git release branches.\n"
                    "Education\n"
                    "B.S. in Computer Engineering, San Jose State University (2021)\n"
                    "Skills\n"
                    "Kotlin, Android, Jetpack Compose, REST API, Git, Java, SQLite\n"
                ),
            },
            {
                "filename": "liam_oconnor_crossplatform.docx",
                "status": "done",
                    "raw_text": (
                    "Liam O'Connor\n"
                    "liam.oconnor@example.org | +1-617-555-0131 | Boston, MA\n"
                    "Summary\n"
                    "Mobile developer focused on cross-platform interfaces and API integration.\n"
                    "Experience\n"
                    "Junior Mobile Developer, BeanTown Apps (2024 - Present)\n"
                    "- Built Android companion views in Kotlin and integrated JSON REST API feeds.\n"
                    "Education\n"
                    "A.S. in Information Technology, Bunker Hill Community College (2024)\n"
                    "Skills\n"
                    "Kotlin, Android, REST API, Git, React Native, JavaScript\n"
                ),
            },
        ),
    },
    {
        "key": "frontend_react",
        "org": "smart_hiring",
        "owner": "hiring_recruiter",
        "title": "Frontend Developer (React / TypeScript)",
        "description": (
            "Join our product engineering team to build accessible, high-contrast SaaS workflows "
            "with React, TypeScript, Tailwind CSS, Vite, and REST APIs. Ideal for engineers who "
            "care about component architecture and UI polish."
        ),
        "required_skills": ["React", "TypeScript", "Tailwind CSS", "Vite", "REST API"],
        "min_years_experience": 2,
        "min_education_level": "bachelor",
        "is_archived": False,
        "score_on_seed": False,
        "resumes": (
            {
                "filename": "hannah_abbott_frontend.pdf",
                "status": "done",
                "raw_text": (
                    "Hannah Abbott\n"
                    "hannah.abbott@example.org | +1-303-555-0175 | Denver, CO\n"
                    "Summary\n"
                    "Frontend Engineer specializing in React, TypeScript, Tailwind CSS, and Vite.\n"
                    "Experience\n"
                    "Frontend Engineer, NorthStar Analytics (2022 - Present)\n"
                    "- Built interactive recruiting dashboards with React, TypeScript, Tailwind CSS, and Vite.\n"
                    "- Connected frontend views to FastAPI REST API endpoints.\n"
                    "Education\n"
                    "B.S. in Human-Computer Interaction, University of Colorado Boulder (2022)\n"
                    "Skills\n"
                    "React, TypeScript, Tailwind CSS, Vite, REST API, JavaScript, HTML, CSS, Git\n"
                ),
            },
            {
                "filename": "noah_patterson_ui.docx",
                "status": "done",
                "raw_text": (
                    "Noah Patterson\n"
                    "noah.patterson@example.org | +1-404-555-0159 | Atlanta, GA\n"
                    "Summary\n"
                    "UI Developer experienced with modern JavaScript, React components, and CSS systems.\n"
                    "Experience\n"
                    "Web Developer, PeachState Digital (2023 - Present)\n"
                    "- Implemented marketing portals and React forms consuming REST API backends.\n"
                    "Education\n"
                    "B.A. in Digital Media, Georgia State University (2023)\n"
                    "Skills\n"
                    "React, JavaScript, HTML, CSS, Tailwind CSS, REST API, Git\n"
                ),
            },
        ),
    },
    {
        "key": "legacy_qa",
        "org": "smart_hiring",
        "owner": "recruiter",
        "title": "Legacy QA Specialist (2025 Cohort)",
        "description": (
            "Archived historical QA cohort role focused on Selenium WebDriver automation, "
            "Pytest suites, Postman API regression checks, and CI/CD test reporting."
        ),
        "required_skills": ["Selenium", "Pytest", "CI/CD", "Postman"],
        "min_years_experience": 2,
        "min_education_level": "bachelor",
        "is_archived": True,
        "score_on_seed": False,
        "resumes": (
            {
                "filename": "chloe_bennett_qa.pdf",
                "status": "done",
                "raw_text": (
                    "Chloe Bennett\n"
                    "chloe.bennett@example.org | +1-614-555-0124 | Columbus, OH\n"
                    "Summary\n"
                    "QA Automation Engineer skilled in Pytest, Selenium, Postman, and CI/CD pipelines.\n"
                    "Experience\n"
                    "QA Engineer, Buckeye SaaS (2022 - 2025)\n"
                    "- Maintained Selenium browser suites, Pytest API checks, and Postman collections.\n"
                    "Education\n"
                    "B.S. in Information Systems, Ohio State University (2021)\n"
                    "Skills\n"
                    "Selenium, Pytest, Postman, CI/CD, Python, Git\n"
                ),
            },
        ),
    },
    {
        "key": "platform_devops",
        "org": "cloudscale",
        "owner": "admin",
        "title": "Platform DevOps Engineer",
        "description": (
            "Own multi-region Kubernetes clusters, Terraform modules, Docker build pipelines, "
            "AWS infrastructure, Linux observability, and CI/CD deployment automation."
        ),
        "required_skills": ["Docker", "Kubernetes", "Terraform", "AWS", "Linux", "CI/CD"],
        "min_years_experience": 3,
        "min_education_level": "bachelor",
        "is_archived": False,
        "score_on_seed": True,
        "resumes": (
            {
                "filename": "victor_santos_sre.pdf",
                "status": "done",
                "raw_text": (
                    "Victor Santos\n"
                    "victor.santos@example.org | +1-212-555-0148 | New York, NY\n"
                    "Summary\n"
                    "Platform & SRE Engineer with 5 years automating Kubernetes, Terraform, and AWS infrastructure.\n"
                    "Experience\n"
                    "Senior Site Reliability Engineer, CloudScale Engineering (2022 - Present)\n"
                    "- Managed production Kubernetes clusters on AWS with Terraform and GitHub Actions CI/CD.\n"
                    "- Hardened Linux hosts and multi-stage Docker images.\n"
                    "Cloud Engineer, MetroGrid Tech (2020 - 2022)\n"
                    "- Operated Docker swarms and automated PostgreSQL backups.\n"
                    "Education\n"
                    "B.S. in Computer Science, NYU Tandon School of Engineering (2020)\n"
                    "Skills\n"
                    "Docker, Kubernetes, Terraform, AWS, Linux, CI/CD, Python, PostgreSQL, Git\n"
                ),
            },
            {
                "filename": "tara_malhotra_cloud.docx",
                "status": "done",
                "raw_text": (
                    "Tara Malhotra\n"
                    "tara.malhotra@example.org | +1-408-555-0190 | San Jose, CA\n"
                    "Summary\n"
                    "Cloud Systems Engineer experienced in AWS deployments, Docker, and Linux administration.\n"
                    "Experience\n"
                    "DevOps Associate, BayArea Hosting (2023 - Present)\n"
                    "- Automated Docker builds and Linux patching with CI/CD runners on AWS.\n"
                    "Education\n"
                    "B.S. in Network Engineering, Santa Clara University (2022)\n"
                    "Skills\n"
                    "Docker, AWS, Linux, CI/CD, Git, Bash\n"
                ),
            },
        ),
    },
)


def _create_users(db: Session, now: datetime, password_hash: str) -> dict[str, User]:
    """Create the four active, verified users used across the demo organizations."""
    users: dict[str, User] = {}
    for key, email, full_name in _USER_SPECS:
        user = User(
            email=email,
            hashed_password=password_hash,
            full_name=full_name,
            is_active=True,
            email_verified_at=now,
            two_factor_enabled=False,
        )
        db.add(user)
        users[key] = user
    db.flush()
    return users


def _create_organizations(
    db: Session, now: datetime, users: dict[str, User]
) -> dict[str, Organization]:
    """Create two organizations with realistic team memberships and one pending invitation."""
    smart_hiring = Organization(
        name="Smart Hiring Labs",
        created_by=users["recruiter"].id,
        status="active",
    )
    cloudscale = Organization(
        name="CloudScale Engineering",
        created_by=users["admin"].id,
        status="active",
    )
    db.add_all([smart_hiring, cloudscale])
    db.flush()

    memberships = [
        ("smart_hiring", "recruiter", "owner"),
        ("smart_hiring", "admin", "admin"),
        ("smart_hiring", "hiring_recruiter", "recruiter"),
        ("smart_hiring", "viewer", "viewer"),
        ("cloudscale", "admin", "owner"),
        ("cloudscale", "recruiter", "admin"),
    ]
    orgs = {"smart_hiring": smart_hiring, "cloudscale": cloudscale}
    for org_key, user_key, role in memberships:
        db.add(
            OrganizationMembership(
                organization_id=orgs[org_key].id,
                user_id=users[user_key].id,
                role=role,
            )
        )

    invite_token = f"seed-invite-{uuid.uuid4().hex}"
    db.add(
        OrganizationInvitation(
            id=str(uuid.uuid4()),
            organization_id=smart_hiring.id,
            email="new.hire@example.com",
            role="recruiter",
            status="pending",
            token_hash=hashlib.sha256(invite_token.encode("utf-8")).hexdigest(),
            invited_by=users["recruiter"].id,
            expires_at=now + timedelta(days=getattr(settings, "INVITE_DAYS", 7)),
        )
    )
    db.flush()
    return orgs


def _build_parsed_data(raw_text: str) -> str:
    """Parse resume text with the production parser and return JSON string payload."""
    parsed = parse_resume(raw_text)
    return json.dumps({**parsed, "skills_reviewed": False})


def _seed_job_resumes_and_batch(
    db: Session, job: JobPosting, resume_specs: tuple[dict, ...]
) -> tuple[list[Resume], int]:
    """Create Resume rows and a completed ResumeBatch for one job posting."""
    batch = ResumeBatch(id=str(uuid.uuid4()), job_id=job.id)
    db.add(batch)
    db.flush()

    done_resumes: list[Resume] = []
    total_count = 0
    for item in resume_specs:
        status = item["status"]
        raw_text = item.get("raw_text")
        failure_reason = item.get("failure_reason")
        parsed_data = _build_parsed_data(raw_text) if status == "done" and raw_text else None
        resume = Resume(
            job_id=job.id,
            filename=item["filename"],
            raw_text=raw_text,
            parsed_data=parsed_data,
            status=status,
            failure_reason=failure_reason,
        )
        db.add(resume)
        db.flush()
        db.add(
            ResumeBatchItem(
                batch_id=batch.id,
                resume_id=resume.id,
                filename=item["filename"],
                status=status,
                failure_reason=failure_reason,
            )
        )
        total_count += 1
        if status == "done":
            done_resumes.append(resume)
    return done_resumes, total_count


def seed(db: Session, recruiter_password: str, *, run_scoring: bool = True) -> dict:
    """Populate a realistic multi-org recruiting workflow and optional hybrid_v2 scoring runs."""
    validate_seed_password(recruiter_password)
    now = datetime.now(timezone.utc)
    password_hash = hash_password(recruiter_password)

    users = _create_users(db, now, password_hash)
    orgs = _create_organizations(db, now, users)

    jobs_by_key: dict[str, JobPosting] = {}
    done_resumes_by_job: dict[str, list[Resume]] = {}
    total_resumes = 0

    for spec in _JOB_SPECS:
        job = JobPosting(
            organization_id=orgs[spec["org"]].id,
            recruiter_id=users[spec["owner"]].id,
            title=spec["title"],
            description=spec["description"],
            required_skills=list(spec["required_skills"]),
            min_years_experience=spec["min_years_experience"],
            min_education_level=spec["min_education_level"],
            is_archived=spec["is_archived"],
        )
        db.add(job)
        db.flush()
        done_resumes, count = _seed_job_resumes_and_batch(db, job, spec["resumes"])
        jobs_by_key[spec["key"]] = job
        done_resumes_by_job[spec["key"]] = done_resumes
        total_resumes += count

    # Commit jobs and resumes first so subsequent ScoringRun timestamps stay >= Resume.updated_at.
    db.commit()

    scoring_runs_created = 0
    if run_scoring:
        for spec in _JOB_SPECS:
            if not spec["score_on_seed"]:
                continue
            job = jobs_by_key[spec["key"]]
            done_resumes = done_resumes_by_job[spec["key"]]
            if done_resumes:
                create_run(db, job, done_resumes)
                scoring_runs_created += 1

    print(
        f"Seeded {len(users)} users (primary: recruiter@example.com), "
        f"{len(orgs)} organizations, {len(jobs_by_key)} jobs, "
        f"{total_resumes} resumes, {scoring_runs_created} scoring runs."
    )
    for spec in _JOB_SPECS:
        job = jobs_by_key[spec["key"]]
        print(
            f"  Job id={job.id} [{orgs[spec['org']].name}] "
            f"{job.title} (archived={job.is_archived}, scored={run_scoring and spec['score_on_seed']})"
        )

    return {
        "users": len(users),
        "organizations": len(orgs),
        "jobs": len(jobs_by_key),
        "resumes": total_resumes,
        "scoring_runs": scoring_runs_created,
    }


if __name__ == "__main__":
    recruiter_password = os.environ.get("SEED_RECRUITER_PASSWORD")
    if not recruiter_password:
        raise SystemExit(
            "Set SEED_RECRUITER_PASSWORD to a unique password of at least 16 "
            "UTF-8 bytes before seeding."
        )
    try:
        validate_seed_password(recruiter_password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    db = SessionLocal()
    try:
        reset_data(db)
        seed(db, recruiter_password, run_scoring=True)
    finally:
        db.close()

