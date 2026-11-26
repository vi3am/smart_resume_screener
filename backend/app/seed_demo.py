"""Idempotent, transactional synthetic demo seed system for Smart Resume Screener.

Run manually via CLI — never imported by FastAPI startup or Alembic:

    python -m app.seed_demo --database resume_screener --dry-run
    python -m app.seed_demo --database resume_screener_test --dry-run
    python -m app.seed_demo --database both --execute
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
from typing import Any
import uuid

from dotenv import dotenv_values
from sqlalchemy import create_engine, func, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.core.security import hash_password, normalize_email, verify_password
from app.models.models import (
    JobPosting,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationRequest,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    ScoringResult,
    ScoringRun,
    User,
)
from app.services.parser import parse_resume
from app.services.scoring import (
    DEFAULT_WEIGHTS,
    build_batch_embedder,
    build_job_query,
    score_cv,
)
from app.services.scoring_runs import METHOD, _parsed, _resume_scoring_fields, posting_dict

APPROVED_DATABASES = ("resume_screener", "resume_screener_test")
ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_CREDENTIALS_PATH = (
    Path.home() / ".local" / "share" / "smart-resume-screener" / "demo_credentials.json"
)
SEED_UUID_NAMESPACE = uuid.UUID("7f4c9a12-4b68-4d91-9e3c-2a8d1f0e6b44")
REFERENCE_UTC = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)


def _det_uuid(key: str) -> str:
    return str(uuid.uuid5(SEED_UUID_NAMESPACE, key))


def _token_hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DemoUserSpec:
    email: str
    full_name: str
    legacy_role: str
    is_platform_admin: bool
    is_active: bool
    demo_notes: str


@dataclass(frozen=True)
class DemoOrgSpec:
    key: str
    name: str
    status: str
    created_by_email: str
    suspended_by_email: str | None = None
    suspended_at: datetime | None = None


@dataclass(frozen=True)
class DemoMembershipSpec:
    org_key: str
    user_email: str
    role: str


@dataclass(frozen=True)
class DemoOrgRequestSpec:
    organization_name: str
    requested_by_email: str
    status: str
    justification: str
    reviewed_by_email: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    cancelled_at: datetime | None = None
    org_key: str | None = None


@dataclass(frozen=True)
class DemoInvitationSpec:
    key: str
    org_key: str
    email: str
    role: str
    invited_by_email: str


@dataclass(frozen=True)
class DemoJobSpec:
    key: str
    org_key: str
    recruiter_email: str
    title: str
    description: str
    required_skills: list[str]
    min_years_experience: int
    min_education_level: str
    is_archived: bool = False


@dataclass(frozen=True)
class DemoResumeSpec:
    key: str
    job_key: str
    filename: str
    status: str
    raw_text: str | None = None
    skills_reviewed: bool = False
    failure_reason: str | None = None


@dataclass(frozen=True)
class DemoBatchItemSpec:
    filename: str
    status: str
    resume_key: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class DemoBatchSpec:
    key: str
    job_key: str
    label: str
    items: tuple[DemoBatchItemSpec, ...]


DEMO_USERS: tuple[DemoUserSpec, ...] = (
    DemoUserSpec(
        email="platform.admin@example.com",
        full_name="Aria Vance",
        legacy_role="admin",
        is_platform_admin=True,
        is_active=True,
        demo_notes="Platform Admin with zero organization memberships",
    ),
    DemoUserSpec(
        email="platform.viewer@example.com",
        full_name="Julian Mercer",
        legacy_role="admin",
        is_platform_admin=True,
        is_active=True,
        demo_notes="Platform Admin who is only a Viewer in Acme Talent Labs",
    ),
    DemoUserSpec(
        email="owner.acme@example.com",
        full_name="Clara Sterling",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Owner of Acme Talent Labs",
    ),
    DemoUserSpec(
        email="admin.acme@example.com",
        full_name="Devon Brooks",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Admin of Acme Talent Labs",
    ),
    DemoUserSpec(
        email="recruiter.acme@example.com",
        full_name="Nadia Flores",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Recruiter of Acme Talent Labs",
    ),
    DemoUserSpec(
        email="viewer.acme@example.com",
        full_name="Owen Carter",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Viewer of Acme Talent Labs",
    ),
    DemoUserSpec(
        email="switcher.multi@example.com",
        full_name="Tessa Morales",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Multi-org user: recruiter (Acme), admin (Northstar), viewer (Legacy Suspended Corp)",
    ),
    DemoUserSpec(
        email="owner.inactive@example.com",
        full_name="Victor Caldwell",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=False,
        demo_notes="Inactive Owner of Beacon Recovery Studio (eligible for ownership recovery; login disabled)",
    ),
    DemoUserSpec(
        email="replacement.owner@example.com",
        full_name="Priya Subramanian",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Active Admin of Beacon Recovery Studio (target replacement Owner for recovery)",
    ),
    DemoUserSpec(
        email="applicant.org@example.com",
        full_name="Samuel Osei",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Organization request applicant (1 pending, 1 cancelled) + pending viewer invite in Northstar",
    ),
    DemoUserSpec(
        email="owner.northstar@example.com",
        full_name="Elena Koval",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Owner of Northstar Cloud Hiring; requester of 1 approved and 1 rejected org request",
    ),
    DemoUserSpec(
        email="owner.suspended@example.com",
        full_name="Hector Ramirez",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Owner of Legacy Suspended Corp (suspended organization)",
    ),
    DemoUserSpec(
        email="invitee.demo@example.com",
        full_name="Maya Lindqvist",
        legacy_role="recruiter",
        is_platform_admin=False,
        is_active=True,
        demo_notes="Registered user with 0 memberships holding a valid pending recruiter invitation to Acme",
    ),
)

DEMO_ORGANIZATIONS: tuple[DemoOrgSpec, ...] = (
    DemoOrgSpec(
        key="acme",
        name="Acme Talent Labs",
        status="active",
        created_by_email="platform.admin@example.com",
    ),
    DemoOrgSpec(
        key="northstar",
        name="Northstar Cloud Hiring",
        status="active",
        created_by_email="platform.admin@example.com",
    ),
    DemoOrgSpec(
        key="legacy_suspended",
        name="Legacy Suspended Corp",
        status="suspended",
        created_by_email="platform.admin@example.com",
        suspended_by_email="platform.admin@example.com",
        suspended_at=REFERENCE_UTC,
    ),
    DemoOrgSpec(
        key="beacon_recovery",
        name="Beacon Recovery Studio",
        status="active",
        created_by_email="platform.admin@example.com",
    ),
)

DEMO_MEMBERSHIPS: tuple[DemoMembershipSpec, ...] = (
    DemoMembershipSpec("acme", "owner.acme@example.com", "owner"),
    DemoMembershipSpec("acme", "admin.acme@example.com", "admin"),
    DemoMembershipSpec("acme", "recruiter.acme@example.com", "recruiter"),
    DemoMembershipSpec("acme", "viewer.acme@example.com", "viewer"),
    DemoMembershipSpec("acme", "platform.viewer@example.com", "viewer"),
    DemoMembershipSpec("acme", "switcher.multi@example.com", "recruiter"),
    DemoMembershipSpec("northstar", "owner.northstar@example.com", "owner"),
    DemoMembershipSpec("northstar", "switcher.multi@example.com", "admin"),
    DemoMembershipSpec("legacy_suspended", "owner.suspended@example.com", "owner"),
    DemoMembershipSpec("legacy_suspended", "switcher.multi@example.com", "viewer"),
    DemoMembershipSpec("beacon_recovery", "owner.inactive@example.com", "owner"),
    DemoMembershipSpec("beacon_recovery", "replacement.owner@example.com", "admin"),
)

DEMO_ORG_REQUESTS: tuple[DemoOrgRequestSpec, ...] = (
    DemoOrgRequestSpec(
        organization_name="Horizon AI Recruiting",
        requested_by_email="applicant.org@example.com",
        status="pending",
        justification="Expanding synthetic engineering hiring pipeline requiring dedicated workspace.",
    ),
    DemoOrgRequestSpec(
        organization_name="Northstar Cloud Hiring",
        requested_by_email="owner.northstar@example.com",
        status="approved",
        justification="Cloud infrastructure hiring unit requiring role-isolated candidate screening.",
        reviewed_by_email="platform.admin@example.com",
        reviewed_at=REFERENCE_UTC - timedelta(days=3),
        review_note="Approved after verifying organization governance details.",
        org_key="northstar",
    ),
    DemoOrgRequestSpec(
        organization_name="Unverified Staffing Co",
        requested_by_email="owner.northstar@example.com",
        status="rejected",
        justification="Duplicate sandbox request lacking designated administrative contact.",
        reviewed_by_email="platform.admin@example.com",
        reviewed_at=REFERENCE_UTC - timedelta(days=5),
        review_note="Rejected: missing independent sponsor and overlaps existing Northstar Cloud Hiring.",
    ),
    DemoOrgRequestSpec(
        organization_name="Draft Ventures HR",
        requested_by_email="applicant.org@example.com",
        status="cancelled",
        justification="Initial draft organization request superseded by Horizon AI Recruiting.",
        cancelled_at=REFERENCE_UTC - timedelta(days=7),
    ),
)

DEMO_INVITATIONS: tuple[DemoInvitationSpec, ...] = (
    DemoInvitationSpec(
        key="inv_acme_invitee_recruiter",
        org_key="acme",
        email="invitee.demo@example.com",
        role="recruiter",
        invited_by_email="owner.acme@example.com",
    ),
    DemoInvitationSpec(
        key="inv_acme_pending_viewer",
        org_key="acme",
        email="pending.viewer@example.com",
        role="viewer",
        invited_by_email="admin.acme@example.com",
    ),
    DemoInvitationSpec(
        key="inv_northstar_applicant_viewer",
        org_key="northstar",
        email="applicant.org@example.com",
        role="viewer",
        invited_by_email="owner.northstar@example.com",
    ),
)

DEMO_JOBS: tuple[DemoJobSpec, ...] = (
    DemoJobSpec(
        key="senior_backend",
        org_key="acme",
        recruiter_email="recruiter.acme@example.com",
        title="Senior Backend Engineer",
        description=(
            "Design, build, and scale backend APIs, relational data models, and distributed async "
            "worker pipelines in Python and FastAPI over PostgreSQL and Docker containers. "
            "Preferred skills: Kubernetes, AWS, TypeScript."
        ),
        required_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "REST API", "SQL", "Git"],
        min_years_experience=5,
        min_education_level="bachelor",
        is_archived=False,
    ),
    DemoJobSpec(
        key="frontend_dev",
        org_key="acme",
        recruiter_email="recruiter.acme@example.com",
        title="Frontend Developer",
        description=(
            "Build accessible, responsive recruitment workflows in React, TypeScript, modern HTML "
            "and CSS integrating REST API endpoints. Preferred skills: Node.js, Docker, Communication."
        ),
        required_skills=["JavaScript", "TypeScript", "React", "HTML", "CSS", "REST API", "Git"],
        min_years_experience=3,
        min_education_level="bachelor",
        is_archived=False,
    ),
    DemoJobSpec(
        key="fullstack_dev",
        org_key="acme",
        recruiter_email="owner.acme@example.com",
        title="Full-Stack Developer",
        description=(
            "Deliver end-to-end web features combining TypeScript React user interfaces with Node.js "
            "services, PostgreSQL schemas, and containerized deployments. Preferred skills: Python, AWS, SQL."
        ),
        required_skills=["TypeScript", "React", "Node.js", "PostgreSQL", "REST API", "Docker", "Git"],
        min_years_experience=3,
        min_education_level="bachelor",
        is_archived=False,
    ),
    DemoJobSpec(
        key="data_analyst",
        org_key="acme",
        recruiter_email="recruiter.acme@example.com",
        title="Data Analyst",
        description=(
            "Analyze hiring funnel throughput, write reproducible SQL queries and Python Pandas "
            "pipelines, and deliver executive KPI dashboards in Power BI and Excel. "
            "Preferred skills: Tableau, NumPy, PostgreSQL, Matplotlib."
        ),
        required_skills=["Python", "SQL", "Data Analysis", "Pandas", "Power BI", "Excel"],
        min_years_experience=2,
        min_education_level="bachelor",
        is_archived=False,
    ),
    DemoJobSpec(
        key="archived_mobile",
        org_key="acme",
        recruiter_email="recruiter.acme@example.com",
        title="Legacy Mobile Platform Engineer (2025 Cohort)",
        description=(
            "Archived historical position for Kotlin Android and cross-platform Flutter applications "
            "backed by Firebase and REST API services. Preferred skills: SQL, Communication."
        ),
        required_skills=["Kotlin", "Flutter", "Firebase", "REST API", "Git"],
        min_years_experience=2,
        min_education_level="associate",
        is_archived=True,
    ),
    DemoJobSpec(
        key="cloud_platform",
        org_key="northstar",
        recruiter_email="owner.northstar@example.com",
        title="Cloud Platform Engineer",
        description=(
            "Operate containerized Python microservices on Kubernetes and AWS with resilient "
            "PostgreSQL infrastructure and GitOps automation. Preferred skills: FastAPI, REST API, SQL."
        ),
        required_skills=["Python", "Docker", "Kubernetes", "AWS", "PostgreSQL", "Git"],
        min_years_experience=4,
        min_education_level="bachelor",
        is_archived=False,
    ),
)

DEMO_RESUMES: tuple[DemoResumeSpec, ...] = (
    # --- Job 1: Senior Backend Engineer (6 done + 1 failed) ---
    DemoResumeSpec(
        key="sb_elena",
        job_key="senior_backend",
        filename="elena_rostova_backend.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Elena Rostova\n"
            "Email: elena.rostova.candidate@example.com | Phone: +1-202-555-0101\n\n"
            "Professional Summary\n"
            "Staff-level backend engineer with deep experience architecting high-throughput Python "
            "and FastAPI microservices, tuning PostgreSQL queries, and operating Docker workloads.\n\n"
            "Technical Skills\n"
            "Python, FastAPI, PostgreSQL, Docker, REST API, SQL, Git, Kubernetes, AWS\n\n"
            "Work Experience\n"
            "Principal Backend Engineer, Harbor Systems (Synthetic) | Jan 2021 - Present\n"
            "Architected Python FastAPI APIs, tuned PostgreSQL indexes, and automated Docker releases.\n"
            "Backend Software Engineer, Cedar Analytics (Synthetic) | Mar 2018 - Dec 2020\n"
            "Designed relational SQL schemas and REST API services with Git code review workflows.\n\n"
            "Education\n"
            "Master of Science in Computer Science, Pacific Technical Institute (Synthetic) | Graduated 2018\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_marcus",
        job_key="senior_backend",
        filename="marcus_vance_backend.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Marcus Vance\n"
            "Email: marcus.vance.candidate@example.com | Phone: +1-202-555-0102\n\n"
            "Professional Summary\n"
            "Senior backend developer specializing in Python, FastAPI, PostgreSQL, and containerized APIs.\n\n"
            "Technical Skills\n"
            "Python, FastAPI, PostgreSQL, Docker, SQL, Git, AWS\n\n"
            "Work Experience\n"
            "Senior Backend Engineer, Summit Cloud (Synthetic) | Jan 2021 - Present\n"
            "Built Python services with FastAPI, PostgreSQL persistence, and Docker CI pipelines.\n"
            "Software Engineer, Meadow Core (Synthetic) | Jul 2020 - Dec 2020\n"
            "Implemented internal SQL reporting pipelines and Git automation.\n\n"
            "Education\n"
            "Bachelor of Science in Software Engineering, Redwood State University (Synthetic) | Graduated 2020\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_priya",
        job_key="senior_backend",
        filename="priya_nair_backend.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Priya Nair\n"
            "Email: priya.nair.candidate@example.com | Phone: +1-202-555-0103\n\n"
            "Professional Summary\n"
            "Early-career backend engineer with full stack tooling skills in Python and FastAPI, "
            "building containerized REST API projects against PostgreSQL.\n\n"
            "Technical Skills\n"
            "Python, FastAPI, PostgreSQL, Docker, REST API, SQL, Git\n\n"
            "Work Experience\n"
            "Junior Backend Developer, Riverbank Tech (Synthetic) | Jan 2025 - Jun 2026\n"
            "Developed Python FastAPI endpoints backed by PostgreSQL, Docker, and REST API tests.\n\n"
            "Education\n"
            "Bachelor of Science in Computer Engineering, Lakeshore University (Synthetic) | Graduated 2024\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_david",
        job_key="senior_backend",
        filename="david_chen_backend.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "David Chen\n"
            "Email: david.chen.candidate@example.com | Phone: +1-202-555-0104\n\n"
            "Professional Summary\n"
            "Self-taught senior systems programmer with extensive production experience building "
            "Python backend services, PostgreSQL databases, and Docker deployments.\n\n"
            "Technical Skills\n"
            "Python, PostgreSQL, Docker, REST API, SQL, Git, Flask\n\n"
            "Work Experience\n"
            "Senior Backend Developer, Beacon Forge (Synthetic) | Jan 2020 - Present\n"
            "Maintained distributed Python REST API services, SQL migrations, and Docker images.\n\n"
            "Education\n"
            "High School Diploma, Oakridge High School (Synthetic) | Graduated 2019\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_hannah",
        job_key="senior_backend",
        filename="hannah_brooks_backend.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Hannah Brooks\n"
            "Email: hannah.brooks.candidate@example.com | Phone: +1-202-555-0105\n\n"
            "Professional Summary\n"
            "Application developer experienced in Django and relational MySQL databases transitioning "
            "to modern Python microservice architectures.\n\n"
            "Technical Skills\n"
            "Python, Django, SQL, REST API, Git, HTML, CSS\n\n"
            "Work Experience\n"
            "Software Developer, Maple Digital (Synthetic) | Jun 2022 - Present\n"
            "Delivered REST API web endpoints with Python Django, SQL queries, and Git.\n\n"
            "Education\n"
            "Bachelor of Arts in Information Systems, Crestview College (Synthetic) | Graduated 2022\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_omar",
        job_key="senior_backend",
        filename="omar_farooq_backend.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Omar Farooq\n"
            "Email: omar.farooq.candidate@example.com | Phone: +1-202-555-0106\n\n"
            "Professional Summary\n"
            "Digital media and front-of-house web coordinator focused on brand photography, "
            "editorial design, and static campaign landing pages.\n\n"
            "Technical Skills\n"
            "Git, HTML, CSS, Graphic Design, Adobe Photoshop, Communication\n\n"
            "Work Experience\n"
            "Creative Web Coordinator, Silver Studio (Synthetic) | Jan 2024 - Dec 2025\n"
            "Produced campaign photography assets and maintained static HTML landing templates.\n\n"
            "Education\n"
            "Associate Degree in Digital Media, Metro Community College (Synthetic) | Graduated 2023\n"
        ),
    ),
    DemoResumeSpec(
        key="sb_failed_scan",
        job_key="senior_backend",
        filename="corrupted_scan_backend.pdf",
        status="failed",
        raw_text=None,
        failure_reason=(
            "Scanned or image-only PDFs are not supported unless optional OCR is enabled. "
            "Upload a text-based PDF or a DOCX."
        ),
    ),
    # --- Job 2: Frontend Developer (4 done) ---
    DemoResumeSpec(
        key="fe_claire",
        job_key="frontend_dev",
        filename="claire_bennett_frontend.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Claire Bennett\n"
            "Email: claire.bennett.candidate@example.com | Phone: +1-202-555-0107\n\n"
            "Professional Summary\n"
            "Senior Frontend Engineer focused on accessible React and TypeScript design systems.\n\n"
            "Technical Skills\n"
            "JavaScript, TypeScript, React, HTML, CSS, REST API, Git, Node.js, Communication\n\n"
            "Work Experience\n"
            "Lead Frontend Developer, Willow UI (Synthetic) | Jan 2021 - Present\n"
            "Architected React and TypeScript component libraries consuming REST API endpoints.\n\n"
            "Education\n"
            "Bachelor of Science in Computer Science, Cascade University (Synthetic) | Graduated 2020\n"
        ),
    ),
    DemoResumeSpec(
        key="fe_lucas",
        job_key="frontend_dev",
        filename="lucas_meyer_frontend.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Lucas Meyer\n"
            "Email: lucas.meyer.candidate@example.com | Phone: +1-202-555-0108\n\n"
            "Professional Summary\n"
            "Frontend developer building interactive single-page web applications in React and JavaScript.\n\n"
            "Technical Skills\n"
            "JavaScript, React, HTML, CSS, Git\n\n"
            "Work Experience\n"
            "Frontend Engineer, Breeze Commerce (Synthetic) | Mar 2023 - Present\n"
            "Implemented responsive React storefronts with semantic HTML and CSS Grid layouts.\n\n"
            "Education\n"
            "Bachelor of Science in Digital Design, Harbor College (Synthetic) | Graduated 2022\n"
        ),
    ),
    DemoResumeSpec(
        key="fe_sophia",
        job_key="frontend_dev",
        filename="sophia_kim_frontend.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Sophia Kim\n"
            "Email: sophia.kim.candidate@example.com | Phone: +1-202-555-0109\n\n"
            "Professional Summary\n"
            "Associate UI developer completing university degree while building TypeScript web widgets.\n\n"
            "Technical Skills\n"
            "JavaScript, TypeScript, React, HTML, CSS, REST API\n\n"
            "Work Experience\n"
            "Frontend Intern, Horizon Web (Synthetic) | Jan 2025 - Dec 2025\n"
            "Built reusable TypeScript React components and consumed REST API payloads.\n\n"
            "Education\n"
            "Bachelor of Science in Software Systems (In Progress) | Expected 2027\n"
            "Associate Degree in Web Development, Metro Institute (Synthetic) | Graduated 2024\n"
        ),
    ),
    DemoResumeSpec(
        key="fe_noah",
        job_key="frontend_dev",
        filename="noah_patel_frontend.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Noah Patel\n"
            "Email: noah.patel.candidate@example.com | Phone: +1-202-555-0110\n\n"
            "Professional Summary\n"
            "Database analyst transitioning toward UI engineering with foundational HTML and CSS.\n\n"
            "Technical Skills\n"
            "HTML, CSS, SQL, Excel, Git\n\n"
            "Work Experience\n"
            "Reporting Specialist, Quarry Group (Synthetic) | Jan 2021 - Dec 2024\n"
            "Maintained internal SQL reporting tools and formatted HTML summary newsletters.\n\n"
            "Education\n"
            "Bachelor of Science in Business Informatics, Valley University (Synthetic) | Graduated 2020\n"
        ),
    ),
    # --- Job 3: Full-Stack Developer (3 done + 1 failed) ---
    DemoResumeSpec(
        key="fs_amara",
        job_key="fullstack_dev",
        filename="amara_okafor_fullstack.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Amara Okafor\n"
            "Email: amara.okafor.candidate@example.com | Phone: +1-202-555-0111\n\n"
            "Professional Summary\n"
            "Full-Stack Engineer building TypeScript React frontends and Node.js PostgreSQL services.\n\n"
            "Technical Skills\n"
            "TypeScript, React, Node.js, PostgreSQL, REST API, Docker, Git, Python, AWS\n\n"
            "Work Experience\n"
            "Senior Full-Stack Developer, Pinewood Cloud (Synthetic) | Jan 2022 - Present\n"
            "Delivered React TypeScript applications and Node.js REST API services using PostgreSQL and Docker.\n\n"
            "Education\n"
            "Master of Science in Information Technology, Bayview University (Synthetic) | Graduated 2021\n"
        ),
    ),
    DemoResumeSpec(
        key="fs_ethan",
        job_key="fullstack_dev",
        filename="ethan_miller_fullstack.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Ethan Miller\n"
            "Email: ethan.miller.candidate@example.com | Phone: +1-202-555-0112\n\n"
            "Professional Summary\n"
            "Full-stack web developer experienced with React, Node.js, and relational SQL databases.\n\n"
            "Technical Skills\n"
            "TypeScript, React, Node.js, SQL, REST API, Git\n\n"
            "Work Experience\n"
            "Full-Stack Engineer, Spruce Software (Synthetic) | Jun 2023 - Present\n"
            "Implemented React features and Node.js REST API endpoints with automated Git workflows.\n\n"
            "Education\n"
            "Bachelor of Science in Computer Science, Northridge University (Synthetic) | Graduated 2023\n"
        ),
    ),
    DemoResumeSpec(
        key="fs_leila",
        job_key="fullstack_dev",
        filename="leila_hassan_fullstack.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Leila Hassan\n"
            "Email: leila.hassan.candidate@example.com | Phone: +1-202-555-0113\n\n"
            "Professional Summary\n"
            "Backend PHP and Laravel developer learning React for modern full-stack product delivery.\n\n"
            "Technical Skills\n"
            "Laravel, MySQL, React, Docker, Git\n\n"
            "Work Experience\n"
            "Web Developer, Crescent Labs (Synthetic) | Jan 2021 - Dec 2023\n"
            "Built Laravel applications and containerized deployments with Docker and Git.\n\n"
            "Education\n"
            "Bachelor of Science in Software Engineering, Harbor University (Synthetic) | Graduated 2020\n"
        ),
    ),
    DemoResumeSpec(
        key="fs_failed_empty",
        job_key="fullstack_dev",
        filename="unreadable_empty_fullstack.docx",
        status="failed",
        raw_text=None,
        failure_reason="No readable text was found. Upload a readable PDF or DOCX file.",
    ),
    # --- Job 4: Data Analyst (4 done) ---
    DemoResumeSpec(
        key="da_chloe",
        job_key="data_analyst",
        filename="chloe_park_analyst.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Chloe Park\n"
            "Email: chloe.park.candidate@example.com | Phone: +1-202-555-0114\n\n"
            "Professional Summary\n"
            "Lead Data Analyst turning recruitment and operational datasets into Power BI and Python insights.\n\n"
            "Technical Skills\n"
            "Python, SQL, Data Analysis, Pandas, Power BI, Excel, NumPy, Tableau, PostgreSQL\n\n"
            "Work Experience\n"
            "Senior Data Analyst, Summit Metrics (Synthetic) | Jan 2022 - Present\n"
            "Built Python Pandas data analysis pipelines, PostgreSQL queries, and Power BI dashboards.\n\n"
            "Education\n"
            "Master of Science in Data Analytics, Ridgeway University (Synthetic) | Graduated 2021\n"
        ),
    ),
    DemoResumeSpec(
        key="da_mateo",
        job_key="data_analyst",
        filename="mateo_silva_analyst.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Mateo Silva\n"
            "Email: mateo.silva.candidate@example.com | Phone: +1-202-555-0115\n\n"
            "Professional Summary\n"
            "Business intelligence analyst specializing in SQL reporting, Excel modeling, and Power BI.\n\n"
            "Technical Skills\n"
            "SQL, Data Analysis, Power BI, Excel, Tableau\n\n"
            "Work Experience\n"
            "Data Analyst, Clearwater Ops (Synthetic) | Jan 2023 - Present\n"
            "Authored SQL executive reports, Excel financial models, and Power BI dashboards.\n\n"
            "Education\n"
            "Bachelor of Science in Statistics, Bayshore College (Synthetic) | Graduated 2022\n"
        ),
    ),
    DemoResumeSpec(
        key="da_zoe",
        job_key="data_analyst",
        filename="zoe_martin_analyst.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Zoe Martin\n"
            "Email: zoe.martin.candidate@example.com | Phone: +1-202-555-0116\n\n"
            "Professional Summary\n"
            "Junior machine learning engineer applying Python, Pandas, and scikit-learn to tabular data.\n\n"
            "Technical Skills\n"
            "Python, Pandas, NumPy, scikit-learn, Matplotlib, SQL\n\n"
            "Work Experience\n"
            "Junior Data Specialist, Alder Insights (Synthetic) | Jan 2025 - Jun 2026\n"
            "Prepared Python Pandas transformations and Matplotlib charts on SQL warehouse tables.\n\n"
            "Education\n"
            "Bachelor of Science in Mathematics, Hillside University (Synthetic) | Graduated 2024\n"
        ),
    ),
    DemoResumeSpec(
        key="da_liam",
        job_key="data_analyst",
        filename="liam_oconnor_analyst.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Liam OConnor\n"
            "Email: liam.oconnor.candidate@example.com | Phone: +1-202-555-0117\n\n"
            "Professional Summary\n"
            "Customer operations coordinator maintaining weekly Excel spreadsheets and team schedules.\n\n"
            "Technical Skills\n"
            "Excel, Customer Service, Communication, Time Management\n\n"
            "Work Experience\n"
            "Operations Associate, Lantern Support (Synthetic) | Jan 2023 - Dec 2025\n"
            "Tracked support queues in Excel and coordinated customer escalation schedules.\n\n"
            "Education\n"
            "Associate Degree in Business Operations, Valley College (Synthetic) | Graduated 2022\n"
        ),
    ),
    # --- Job 5: Archived Mobile Engineer (2 done) ---
    DemoResumeSpec(
        key="mb_tariq",
        job_key="archived_mobile",
        filename="tariq_almansoor_mobile.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Tariq Almansoor\n"
            "Email: tariq.almansoor.candidate@example.com | Phone: +1-202-555-0118\n\n"
            "Professional Summary\n"
            "Mobile engineer building Kotlin and Flutter applications backed by Firebase and REST APIs.\n\n"
            "Technical Skills\n"
            "Kotlin, Flutter, Firebase, REST API, Git, SQL\n\n"
            "Work Experience\n"
            "Mobile Software Engineer, Palm Apps (Synthetic) | Jan 2022 - Dec 2025\n"
            "Shipped Kotlin Android and Flutter features integrated with Firebase and REST API endpoints.\n\n"
            "Education\n"
            "Bachelor of Science in Computer Science, Coastal University (Synthetic) | Graduated 2021\n"
        ),
    ),
    DemoResumeSpec(
        key="mb_olivia",
        job_key="archived_mobile",
        filename="olivia_wright_mobile.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Olivia Wright\n"
            "Email: olivia.wright.candidate@example.com | Phone: +1-202-555-0119\n\n"
            "Professional Summary\n"
            "Android developer focused on Kotlin UI flows and Git release management.\n\n"
            "Technical Skills\n"
            "Kotlin, Git, Communication\n\n"
            "Work Experience\n"
            "Mobile Developer, Fern Mobile (Synthetic) | Jan 2024 - Dec 2025\n"
            "Built Kotlin Android modules and coordinated app store releases using Git.\n\n"
            "Education\n"
            "Associate Degree in Mobile Software, Harbor Technical College (Synthetic) | Graduated 2023\n"
        ),
    ),
    # --- Job 6: Cloud Platform Engineer in Northstar Cloud Hiring (3 done) ---
    DemoResumeSpec(
        key="cp_nadia",
        job_key="cloud_platform",
        filename="nadia_petrova_cloud.pdf",
        status="done",
        skills_reviewed=True,
        raw_text=(
            "Nadia Petrova\n"
            "Email: nadia.petrova.candidate@example.com | Phone: +1-202-555-0120\n\n"
            "Professional Summary\n"
            "Cloud Platform Engineer operating Python workloads on Kubernetes, AWS, and PostgreSQL.\n\n"
            "Technical Skills\n"
            "Python, Docker, Kubernetes, AWS, PostgreSQL, Git, FastAPI, REST API\n\n"
            "Work Experience\n"
            "Senior Platform Engineer, Polar Grid (Synthetic) | Jan 2021 - Present\n"
            "Automated Kubernetes clusters on AWS with Docker, Python operators, and PostgreSQL.\n\n"
            "Education\n"
            "Bachelor of Science in Distributed Systems, Northern Technical University (Synthetic) | Graduated 2020\n"
        ),
    ),
    DemoResumeSpec(
        key="cp_henrik",
        job_key="cloud_platform",
        filename="henrik_solberg_cloud.pdf",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Henrik Solberg\n"
            "Email: henrik.solberg.candidate@example.com | Phone: +1-202-555-0121\n\n"
            "Professional Summary\n"
            "Infrastructure engineer automating Docker and Kubernetes delivery pipelines on AWS.\n\n"
            "Technical Skills\n"
            "Python, Docker, Kubernetes, AWS, Git\n\n"
            "Work Experience\n"
            "Cloud Engineer, Fjord Compute (Synthetic) | Jan 2022 - Present\n"
            "Maintained AWS Kubernetes clusters, Docker images, and Python CLI automation.\n\n"
            "Education\n"
            "Bachelor of Science in Computer Networks, Oslo Synthetic Institute | Graduated 2021\n"
        ),
    ),
    DemoResumeSpec(
        key="cp_maya",
        job_key="cloud_platform",
        filename="maya_desai_cloud.docx",
        status="done",
        skills_reviewed=False,
        raw_text=(
            "Maya Desai\n"
            "Email: maya.desai.candidate@example.com | Phone: +1-202-555-0122\n\n"
            "Professional Summary\n"
            "Backend engineer working with Python, Docker, and SQL analytics tools.\n\n"
            "Technical Skills\n"
            "Python, Docker, PostgreSQL, SQL, Git\n\n"
            "Work Experience\n"
            "Backend Developer, Grove Platform (Synthetic) | Mar 2024 - Present\n"
            "Built Python services with PostgreSQL storage and Docker local environments.\n\n"
            "Education\n"
            "Bachelor of Science in Software Engineering, Metro University (Synthetic) | Graduated 2023\n"
        ),
    ),
)

DEMO_BATCHES: tuple[DemoBatchSpec, ...] = (
    DemoBatchSpec(
        key="batch_sb_completed",
        job_key="senior_backend",
        label="Completed senior backend upload batch",
        items=(
            DemoBatchItemSpec("elena_rostova_backend.pdf", "done", resume_key="sb_elena"),
            DemoBatchItemSpec("marcus_vance_backend.pdf", "done", resume_key="sb_marcus"),
            DemoBatchItemSpec("priya_nair_backend.docx", "done", resume_key="sb_priya"),
            DemoBatchItemSpec("david_chen_backend.pdf", "done", resume_key="sb_david"),
        ),
    ),
    DemoBatchSpec(
        key="batch_sb_partial",
        job_key="senior_backend",
        label="Partial-success senior backend batch (2 done, 1 failed scanned PDF)",
        items=(
            DemoBatchItemSpec("hannah_brooks_backend.pdf", "done", resume_key="sb_hannah"),
            DemoBatchItemSpec("omar_farooq_backend.docx", "done", resume_key="sb_omar"),
            DemoBatchItemSpec(
                "corrupted_scan_backend.pdf",
                "failed",
                resume_key="sb_failed_scan",
                failure_reason=(
                    "Scanned or image-only PDFs are not supported unless optional OCR is enabled. "
                    "Upload a text-based PDF or a DOCX."
                ),
            ),
        ),
    ),
    DemoBatchSpec(
        key="batch_fe_completed",
        job_key="frontend_dev",
        label="Completed frontend batch",
        items=(
            DemoBatchItemSpec("claire_bennett_frontend.pdf", "done", resume_key="fe_claire"),
            DemoBatchItemSpec("lucas_meyer_frontend.docx", "done", resume_key="fe_lucas"),
            DemoBatchItemSpec("sophia_kim_frontend.pdf", "done", resume_key="fe_sophia"),
            DemoBatchItemSpec("noah_patel_frontend.pdf", "done", resume_key="fe_noah"),
        ),
    ),
    DemoBatchSpec(
        key="batch_fs_completed",
        job_key="fullstack_dev",
        label="Completed full-stack batch",
        items=(
            DemoBatchItemSpec("amara_okafor_fullstack.pdf", "done", resume_key="fs_amara"),
            DemoBatchItemSpec("ethan_miller_fullstack.docx", "done", resume_key="fs_ethan"),
            DemoBatchItemSpec("leila_hassan_fullstack.pdf", "done", resume_key="fs_leila"),
        ),
    ),
    DemoBatchSpec(
        key="batch_fs_failed",
        job_key="fullstack_dev",
        label="Failed full-stack batch (0 done, 2 failed)",
        items=(
            DemoBatchItemSpec(
                "unreadable_empty_fullstack.docx",
                "failed",
                resume_key="fs_failed_empty",
                failure_reason="No readable text was found. Upload a readable PDF or DOCX file.",
            ),
            DemoBatchItemSpec(
                "portfolio_notes_fullstack.txt",
                "failed",
                resume_key=None,
                failure_reason="Unsupported file type: .txt",
            ),
        ),
    ),
    DemoBatchSpec(
        key="batch_da_completed",
        job_key="data_analyst",
        label="Completed data analyst batch",
        items=(
            DemoBatchItemSpec("chloe_park_analyst.pdf", "done", resume_key="da_chloe"),
            DemoBatchItemSpec("mateo_silva_analyst.docx", "done", resume_key="da_mateo"),
            DemoBatchItemSpec("zoe_martin_analyst.pdf", "done", resume_key="da_zoe"),
            DemoBatchItemSpec("liam_oconnor_analyst.pdf", "done", resume_key="da_liam"),
        ),
    ),
    DemoBatchSpec(
        key="batch_mb_completed",
        job_key="archived_mobile",
        label="Completed archived mobile job batch",
        items=(
            DemoBatchItemSpec("tariq_almansoor_mobile.pdf", "done", resume_key="mb_tariq"),
            DemoBatchItemSpec("olivia_wright_mobile.docx", "done", resume_key="mb_olivia"),
        ),
    ),
    DemoBatchSpec(
        key="batch_cp_completed",
        job_key="cloud_platform",
        label="Completed Northstar cloud platform batch",
        items=(
            DemoBatchItemSpec("nadia_petrova_cloud.pdf", "done", resume_key="cp_nadia"),
            DemoBatchItemSpec("henrik_solberg_cloud.pdf", "done", resume_key="cp_henrik"),
            DemoBatchItemSpec("maya_desai_cloud.docx", "done", resume_key="cp_maya"),
        ),
    ),
)


@dataclass
class ActionCounts:
    created: int = 0
    reused: int = 0
    updated: int = 0


@dataclass
class SeedSummary:
    database: str
    mode: str
    identity: dict[str, Any]
    alembic_version: str | None
    counts: dict[str, ActionCounts] = field(default_factory=dict)
    scoring_preview: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    final_table_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "database": self.database,
            "mode": self.mode,
            "identity": self.identity,
            "alembic_version": self.alembic_version,
            "counts": {k: asdict(v) for k, v in self.counts.items()},
            "scoring_preview": self.scoring_preview,
            "final_table_counts": self.final_table_counts,
        }


def validate_credentials_path(credentials_path: Path) -> Path:
    resolved = credentials_path.expanduser().resolve()
    repo_resolved = REPO_ROOT.resolve()
    if resolved == repo_resolved or repo_resolved in resolved.parents:
        raise ValueError(
            f"Refusing to write credentials file inside repository root: {resolved}"
        )
    return resolved


def validate_password(password: str) -> str:
    encoded_len = len(password.encode("utf-8"))
    if encoded_len < 16:
        raise ValueError("Demo password must be at least 16 UTF-8 bytes")
    if encoded_len > 72:
        raise ValueError("Demo password must be at most 72 UTF-8 bytes")
    return password


def validate_database_url(raw_url: str, expected_database: str) -> str:
    if expected_database not in APPROVED_DATABASES:
        raise ValueError(
            f"Unauthorized database {expected_database!r}; allowed: {APPROVED_DATABASES}"
        )
    parsed = make_url(raw_url)
    if not parsed.drivername.startswith("postgresql"):
        raise ValueError(
            f"Only PostgreSQL databases are supported, got dialect {parsed.drivername!r}"
        )
    if parsed.host not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            f"Refusing non-local database host {parsed.host!r}; allowed: {sorted(ALLOWED_LOCAL_HOSTS)}"
        )
    if parsed.database != expected_database:
        raise ValueError(
            f"URL database {parsed.database!r} does not match expected target {expected_database!r}"
        )
    return raw_url


def resolve_database_urls() -> dict[str, str]:
    env_values = dotenv_values(BACKEND_ENV_PATH) if BACKEND_ENV_PATH.exists() else {}
    raw_main = os.environ.get("DATABASE_URL") or env_values.get("DATABASE_URL") or settings.DATABASE_URL
    if not raw_main:
        raise RuntimeError("Could not resolve DATABASE_URL for resume_screener")

    main_url_obj = make_url(raw_main)
    if main_url_obj.database != "resume_screener":
        main_url_obj = main_url_obj.set(database="resume_screener")
    main_url = main_url_obj.render_as_string(hide_password=False)

    raw_test = os.environ.get("TEST_DATABASE_URL") or env_values.get("TEST_DATABASE_URL")
    if raw_test:
        test_url = raw_test
    else:
        test_url = main_url_obj.set(database="resume_screener_test").render_as_string(
            hide_password=False
        )

    validate_database_url(main_url, "resume_screener")
    validate_database_url(test_url, "resume_screener_test")
    return {
        "resume_screener": main_url,
        "resume_screener_test": test_url,
    }


def verify_session_identity(db: Session, expected_database: str) -> dict[str, Any]:
    if expected_database not in APPROVED_DATABASES:
        raise ValueError(f"Unauthorized database target: {expected_database!r}")
    row = db.execute(
        text(
            "SELECT current_database(), current_user, "
            "inet_server_addr()::text, inet_server_port(), "
            "(SELECT version_num FROM public.alembic_version LIMIT 1)"
        )
    ).fetchone()
    if row is None or row[0] != expected_database:
        actual = row[0] if row else None
        raise RuntimeError(
            f"Connected database {actual!r} does not match expected {expected_database!r}"
        )
    return {
        "current_database": row[0],
        "current_user": row[1],
        "inet_server_addr": row[2],
        "inet_server_port": row[3],
        "alembic_version": row[4],
    }


def resolve_demo_secrets(
    credentials_path: Path,
    *,
    persist: bool,
) -> dict[str, Any]:
    safe_path = validate_credentials_path(credentials_path)
    existing: dict[str, Any] = {}
    if safe_path.exists():
        existing = json.loads(safe_path.read_text(encoding="utf-8"))

    env_shared_pw = os.environ.get("DEMO_SEED_PASSWORD")
    if env_shared_pw is not None:
        validate_password(env_shared_pw)

    existing_users = existing.get("users", {})
    existing_invites = existing.get("invitations", {})

    users_secrets: dict[str, str] = {}
    for spec in DEMO_USERS:
        email = normalize_email(spec.email)
        if env_shared_pw is not None:
            pw = env_shared_pw
        elif isinstance(existing_users.get(email), dict) and existing_users[email].get("password"):
            pw = str(existing_users[email]["password"])
            validate_password(pw)
        else:
            pw = secrets.token_urlsafe(18)
            validate_password(pw)
        users_secrets[email] = pw

    invite_tokens: dict[str, str] = {}
    for inv in DEMO_INVITATIONS:
        if isinstance(existing_invites.get(inv.key), dict) and existing_invites[inv.key].get("raw_token"):
            raw_token = str(existing_invites[inv.key]["raw_token"])
        else:
            raw_token = secrets.token_urlsafe(36)
        invite_tokens[inv.key] = raw_token

    bundle = {"passwords": users_secrets, "invite_tokens": invite_tokens}
    if persist:
        _write_credentials_files(safe_path, bundle)
    return bundle


def _write_secure_file(path: Path, content: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
    finally:
        os.chmod(path, 0o600)


def _write_credentials_files(
    json_path: Path,
    bundle: dict[str, Any],
    seeded_ids: dict[str, Any] | None = None,
) -> None:
    json_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(json_path.parent, 0o700)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "databases": list(APPROVED_DATABASES),
        "users": {
            normalize_email(u.email): {
                "email": normalize_email(u.email),
                "full_name": u.full_name,
                "is_platform_admin": u.is_platform_admin,
                "is_active": u.is_active,
                "password": bundle["passwords"][normalize_email(u.email)],
                "notes": u.demo_notes,
            }
            for u in DEMO_USERS
        },
        "invitations": {
            inv.key: {
                "id": _det_uuid(f"invitation:{inv.key}"),
                "organization_key": inv.org_key,
                "email": normalize_email(inv.email),
                "role": inv.role,
                "raw_token": bundle["invite_tokens"][inv.key],
            }
            for inv in DEMO_INVITATIONS
        },
        "organizations": seeded_ids or {},
    }
    _write_secure_file(json_path, json.dumps(payload, indent=2) + "\n")

    md_path = json_path.with_suffix(".md")
    lines = [
        "# Smart Resume Screener — Synthetic Demo Credentials Guide",
        "",
        "> **Security Notice:** Stored outside the Git repository with `0600` permissions. Never commit this file.",
        "",
        "## Demo Accounts (`@example.com`)",
        "",
        "| Email | Full Name | Platform Admin | Active | Password | Role / Purpose |",
        "| :--- | :--- | :---: | :---: | :--- | :--- |",
    ]
    for u in DEMO_USERS:
        em = normalize_email(u.email)
        pw = bundle["passwords"][em]
        lines.append(
            f"| `{em}` | {u.full_name} | `{u.is_platform_admin}` | `{u.is_active}` | `{pw}` | {u.demo_notes} |"
        )
    lines.extend([
        "",
        "## Pending Organization Invitations (Raw Tokens for Acceptance Demo)",
        "",
        "| Key | Org Key | Invited Email | Role | Raw Token |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ])
    for inv in DEMO_INVITATIONS:
        lines.append(
            f"| `{inv.key}` | `{inv.org_key}` | `{normalize_email(inv.email)}` | `{inv.role}` | `{bundle['invite_tokens'][inv.key]}` |"
        )
    if seeded_ids:
        lines.extend([
            "",
            "## Organization IDs by Database (for Platform Admin Governance Lookup)",
            "",
            "```json",
            json.dumps(seeded_ids, indent=2),
            "```",
        ])
    _write_secure_file(md_path, "\n".join(lines) + "\n")


def ensure_local_embedding_model_loaded() -> None:
    """Verify and cache all-MiniLM-L6-v2 offline without downloading anything."""
    import app.services.matcher as matcher_service
    from sentence_transformers import SentenceTransformer

    with matcher_service._model_lock:
        if matcher_service._model is None:
            try:
                matcher_service._model = SentenceTransformer(
                    matcher_service.MODEL_NAME,
                    local_files_only=True,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Local embedding model {matcher_service.MODEL_NAME!r} is unavailable "
                    "offline (local_files_only=True failed). Refusing to download from network "
                    "or fabricate scoring results."
                ) from exc


def _build_parsed_json(spec: DemoResumeSpec) -> str | None:
    if spec.status != "done" or not spec.raw_text:
        return None
    parsed = parse_resume(spec.raw_text)
    parsed["skills_reviewed"] = spec.skills_reviewed
    return json.dumps(parsed, sort_keys=True)


def _score_job_resumes_in_tx(
    db: Session,
    job: JobPosting,
    resumes: list[Resume],
) -> tuple[ScoringRun, list[ScoringResult]]:
    """Compute hybrid_v2 scores inside caller's transaction (no intermediate commit)."""
    ensure_local_embedding_model_loaded()
    posting = posting_dict(job)
    as_of = datetime.now(timezone.utc).date()

    embed, tokenizer, max_tokens = build_batch_embedder(
        build_job_query(posting),
        [r.raw_text or "" for r in resumes],
    )
    computed = []
    for resume in resumes:
        parsed = _parsed(resume)
        fields = _resume_scoring_fields(resume, as_of)
        res = score_cv(
            posting,
            resume.raw_text or "",
            fields=fields,
            weights=DEFAULT_WEIGHTS,
            as_of=as_of,
            extracted_skills=(
                parsed.get("skills") if isinstance(parsed.get("skills"), list) else None
            ),
            embed=embed,
            tokenizer=tokenizer,
            max_tokens=max_tokens,
        )
        computed.append((resume, res))

    latest_resume_ts = max(
        (r.updated_at for r in resumes if r.updated_at is not None),
        default=REFERENCE_UTC,
    )
    job_ts = job.updated_at or REFERENCE_UTC
    run_ts = max(datetime.now(timezone.utc), max(job_ts, latest_resume_ts) + timedelta(seconds=1))

    run = ScoringRun(
        job_id=job.id,
        method=METHOD,
        weights=dict(DEFAULT_WEIGHTS),
        resume_count=len(resumes),
        created_at=run_ts,
    )
    db.add(run)
    db.flush()

    results: list[ScoringResult] = []
    for resume, r in computed:
        row = ScoringResult(
            scoring_run_id=run.id,
            resume_id=resume.id,
            skills_score=r.skills,
            experience_score=r.experience,
            education_score=r.education,
            semantic_score=r.semantic,
            overall_score=r.overall,
            matched_skills=r.matched_skills,
            missing_skills=r.missing_skills,
            relevant_experience_years=getattr(r, "relevant_experience_years", None),
        )
        db.add(row)
        results.append(row)
    db.flush()
    return run, results


def _run_has_fresh_scores(db: Session, job: JobPosting, done_resumes: list[Resume]) -> ScoringRun | None:
    latest = (
        db.query(ScoringRun)
        .filter(ScoringRun.job_id == job.id)
        .order_by(ScoringRun.id.desc())
        .first()
    )
    if latest is None or latest.method != METHOD:
        return None
    if job.updated_at and latest.created_at < job.updated_at:
        return None
    latest_resume_ts = max(
        (r.updated_at for r in done_resumes if r.updated_at is not None),
        default=None,
    )
    if latest_resume_ts and latest.created_at < latest_resume_ts:
        return None
    if latest.resume_count != len(done_resumes):
        return None
    scored_ids = {
        row[0]
        for row in db.query(ScoringResult.resume_id)
        .filter(ScoringResult.scoring_run_id == latest.id)
        .all()
    }
    if scored_ids != {r.id for r in done_resumes}:
        return None
    return latest


def _bump(counts: dict[str, ActionCounts], bucket: str, action: str, n: int = 1) -> None:
    c = counts.setdefault(bucket, ActionCounts())
    setattr(c, action, getattr(c, action) + n)


def _dry_run_plan(
    db: Session,
    database_name: str,
    identity: dict[str, Any],
    secrets_bundle: dict[str, Any],
) -> SeedSummary:
    counts: dict[str, ActionCounts] = {
        k: ActionCounts()
        for k in (
            "users",
            "organizations",
            "organization_memberships",
            "organization_requests",
            "organization_invitations",
            "job_postings",
            "resumes",
            "resume_batches",
            "resume_batch_items",
            "scoring_runs",
            "scoring_results",
        )
    }

    ensure_local_embedding_model_loaded()

    users_by_email: dict[str, User] = {}
    for u in DEMO_USERS:
        em = normalize_email(u.email)
        existing = db.query(User).filter(func.lower(User.email) == em).first()
        if existing is None:
            _bump(counts, "users", "created")
        else:
            users_by_email[em] = existing
            if (
                existing.full_name != u.full_name
                or existing.is_platform_admin != u.is_platform_admin
                or existing.is_active != u.is_active
                or not verify_password(secrets_bundle["passwords"][em], existing.hashed_password)
            ):
                _bump(counts, "users", "updated")
            else:
                _bump(counts, "users", "reused")

    orgs_by_key: dict[str, Organization] = {}
    for o in DEMO_ORGANIZATIONS:
        existing = db.query(Organization).filter(Organization.name == o.name).first()
        if existing is None:
            _bump(counts, "organizations", "created")
        else:
            orgs_by_key[o.key] = existing
            _bump(counts, "organizations", "reused")

    for m in DEMO_MEMBERSHIPS:
        org = orgs_by_key.get(m.org_key)
        usr = users_by_email.get(normalize_email(m.user_email))
        if org is None or usr is None:
            _bump(counts, "organization_memberships", "created")
        else:
            mem = (
                db.query(OrganizationMembership)
                .filter(
                    OrganizationMembership.organization_id == org.id,
                    OrganizationMembership.user_id == usr.id,
                )
                .first()
            )
            if mem is None:
                _bump(counts, "organization_memberships", "created")
            elif mem.role != m.role:
                _bump(counts, "organization_memberships", "updated")
            else:
                _bump(counts, "organization_memberships", "reused")

    for req in DEMO_ORG_REQUESTS:
        requester = users_by_email.get(normalize_email(req.requested_by_email))
        if requester is None:
            _bump(counts, "organization_requests", "created")
        else:
            existing = (
                db.query(OrganizationRequest)
                .filter(
                    OrganizationRequest.requested_by == requester.id,
                    OrganizationRequest.organization_name == req.organization_name,
                )
                .first()
            )
            _bump(counts, "organization_requests", "created" if existing is None else "reused")

    for inv in DEMO_INVITATIONS:
        inv_id = _det_uuid(f"invitation:{inv.key}")
        existing = db.query(OrganizationInvitation).filter(OrganizationInvitation.id == inv_id).first()
        if existing is None:
            org = orgs_by_key.get(inv.org_key)
            if org is not None:
                existing = (
                    db.query(OrganizationInvitation)
                    .filter(
                        OrganizationInvitation.organization_id == org.id,
                        func.lower(OrganizationInvitation.email) == normalize_email(inv.email),
                        OrganizationInvitation.status == "pending",
                    )
                    .first()
                )
        _bump(counts, "organization_invitations", "created" if existing is None else "reused")

    jobs_by_key: dict[str, JobPosting] = {}
    for j in DEMO_JOBS:
        org = orgs_by_key.get(j.org_key)
        existing = (
            db.query(JobPosting)
            .filter(JobPosting.organization_id == org.id, JobPosting.title == j.title)
            .first()
            if org is not None
            else None
        )
        if existing is None:
            _bump(counts, "job_postings", "created")
        else:
            jobs_by_key[j.key] = existing
            if (
                existing.description != j.description
                or list(existing.required_skills or []) != j.required_skills
                or existing.min_years_experience != j.min_years_experience
                or existing.min_education_level != j.min_education_level
                or existing.is_archived != j.is_archived
            ):
                _bump(counts, "job_postings", "updated")
            else:
                _bump(counts, "job_postings", "reused")

    resumes_by_key: dict[str, Resume] = {}
    for r in DEMO_RESUMES:
        job = jobs_by_key.get(r.job_key)
        existing = (
            db.query(Resume)
            .filter(Resume.job_id == job.id, Resume.filename == r.filename)
            .first()
            if job is not None
            else None
        )
        if existing is None:
            _bump(counts, "resumes", "created")
        else:
            resumes_by_key[r.key] = existing
            parsed_json = _build_parsed_json(r)
            if (
                existing.status != r.status
                or existing.raw_text != r.raw_text
                or existing.parsed_data != parsed_json
                or existing.failure_reason != r.failure_reason
            ):
                _bump(counts, "resumes", "updated")
            else:
                _bump(counts, "resumes", "reused")

    for b in DEMO_BATCHES:
        bid = _det_uuid(f"batch:{b.key}")
        existing_batch = db.query(ResumeBatch).filter(ResumeBatch.id == bid).first()
        if existing_batch is None:
            _bump(counts, "resume_batches", "created")
            _bump(counts, "resume_batch_items", "created", len(b.items))
        else:
            _bump(counts, "resume_batches", "reused")
            existing_items = {
                it.filename: it
                for it in db.query(ResumeBatchItem)
                .filter(ResumeBatchItem.batch_id == existing_batch.id)
                .all()
            }
            for item_spec in b.items:
                _bump(
                    counts,
                    "resume_batch_items",
                    "reused" if item_spec.filename in existing_items else "created",
                )

    for j in DEMO_JOBS:
        job = jobs_by_key.get(j.key)
        job_resume_specs = [r for r in DEMO_RESUMES if r.job_key == j.key and r.status == "done"]
        if job is None:
            _bump(counts, "scoring_runs", "created")
            _bump(counts, "scoring_results", "created", len(job_resume_specs))
        else:
            done_resumes = [
                resumes_by_key[r.key]
                for r in job_resume_specs
                if r.key in resumes_by_key and resumes_by_key[r.key].status == "done"
            ]
            fresh = (
                _run_has_fresh_scores(db, job, done_resumes)
                if len(done_resumes) == len(job_resume_specs)
                else None
            )
            if fresh is not None:
                _bump(counts, "scoring_runs", "reused")
                _bump(counts, "scoring_results", "reused", len(done_resumes))
            else:
                _bump(counts, "scoring_runs", "created")
                _bump(counts, "scoring_results", "created", len(job_resume_specs))

    return SeedSummary(
        database=database_name,
        mode="dry-run",
        identity=identity,
        alembic_version=identity.get("alembic_version"),
        counts=counts,
        final_table_counts=_collect_table_counts(db),
    )


def _execute_seed(
    db: Session,
    database_name: str,
    identity: dict[str, Any],
    secrets_bundle: dict[str, Any],
) -> tuple[SeedSummary, dict[str, int]]:
    counts: dict[str, ActionCounts] = {
        k: ActionCounts()
        for k in (
            "users",
            "organizations",
            "organization_memberships",
            "organization_requests",
            "organization_invitations",
            "job_postings",
            "resumes",
            "resume_batches",
            "resume_batch_items",
            "scoring_runs",
            "scoring_results",
        )
    }
    now = datetime.now(timezone.utc)

    # 1. Users
    users_by_email: dict[str, User] = {}
    for spec in DEMO_USERS:
        em = normalize_email(spec.email)
        plain_pw = secrets_bundle["passwords"][em]
        user = db.query(User).filter(func.lower(User.email) == em).first()
        if user is None:
            user = User(
                email=em,
                hashed_password=hash_password(plain_pw),
                full_name=spec.full_name,
                role=spec.legacy_role,
                is_platform_admin=spec.is_platform_admin,
                is_active=spec.is_active,
            )
            db.add(user)
            db.flush()
            _bump(counts, "users", "created")
        else:
            changed = False
            if user.full_name != spec.full_name:
                user.full_name = spec.full_name
                changed = True
            if user.is_platform_admin != spec.is_platform_admin:
                user.is_platform_admin = spec.is_platform_admin
                changed = True
            if user.is_active != spec.is_active:
                user.is_active = spec.is_active
                changed = True
            if not verify_password(plain_pw, user.hashed_password):
                user.hashed_password = hash_password(plain_pw)
                changed = True
            if changed:
                db.flush()
                _bump(counts, "users", "updated")
            else:
                _bump(counts, "users", "reused")
        users_by_email[em] = user

    # 2. Organizations
    orgs_by_key: dict[str, Organization] = {}
    for spec in DEMO_ORGANIZATIONS:
        creator = users_by_email[normalize_email(spec.created_by_email)]
        suspender_id = (
            users_by_email[normalize_email(spec.suspended_by_email)].id
            if spec.suspended_by_email
            else None
        )
        org = db.query(Organization).filter(Organization.name == spec.name).first()
        if org is None:
            org = Organization(
                name=spec.name,
                status=spec.status,
                created_by=creator.id,
                suspended_by=suspender_id,
                suspended_at=spec.suspended_at,
            )
            db.add(org)
            db.flush()
            _bump(counts, "organizations", "created")
        else:
            _bump(counts, "organizations", "reused")
        orgs_by_key[spec.key] = org

    # 3. Organization Memberships
    for spec in DEMO_MEMBERSHIPS:
        org = orgs_by_key[spec.org_key]
        user = users_by_email[normalize_email(spec.user_email)]
        mem = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org.id,
                OrganizationMembership.user_id == user.id,
            )
            .first()
        )
        if mem is None:
            mem = OrganizationMembership(
                organization_id=org.id,
                user_id=user.id,
                role=spec.role,
            )
            db.add(mem)
            db.flush()
            _bump(counts, "organization_memberships", "created")
        elif mem.role != spec.role:
            mem.role = spec.role
            db.flush()
            _bump(counts, "organization_memberships", "updated")
        else:
            _bump(counts, "organization_memberships", "reused")

    # 4. Organization Requests
    for spec in DEMO_ORG_REQUESTS:
        requester = users_by_email[normalize_email(spec.requested_by_email)]
        reviewer_id = (
            users_by_email[normalize_email(spec.reviewed_by_email)].id
            if spec.reviewed_by_email
            else None
        )
        linked_org_id = orgs_by_key[spec.org_key].id if spec.org_key else None
        req = (
            db.query(OrganizationRequest)
            .filter(
                OrganizationRequest.requested_by == requester.id,
                OrganizationRequest.organization_name == spec.organization_name,
            )
            .first()
        )
        if req is None:
            req = OrganizationRequest(
                requested_by=requester.id,
                organization_name=spec.organization_name,
                justification=spec.justification,
                status=spec.status,
                reviewed_by=reviewer_id,
                reviewed_at=spec.reviewed_at,
                review_note=spec.review_note,
                cancelled_at=spec.cancelled_at,
                organization_id=linked_org_id,
            )
            db.add(req)
            db.flush()
            _bump(counts, "organization_requests", "created")
        else:
            _bump(counts, "organization_requests", "reused")

    # 5. Invitations (SHA-256 token hash only; expires_at in future)
    expires_at = now + timedelta(days=settings.INVITE_DAYS)
    for spec in DEMO_INVITATIONS:
        org = orgs_by_key[spec.org_key]
        inviter = users_by_email[normalize_email(spec.invited_by_email)]
        inv_email = normalize_email(spec.email)
        inv_id = _det_uuid(f"invitation:{spec.key}")
        inv = db.query(OrganizationInvitation).filter(OrganizationInvitation.id == inv_id).first()
        if inv is None:
            inv = (
                db.query(OrganizationInvitation)
                .filter(
                    OrganizationInvitation.organization_id == org.id,
                    func.lower(OrganizationInvitation.email) == inv_email,
                    OrganizationInvitation.status == "pending",
                )
                .first()
            )
        if inv is None:
            raw_token = secrets_bundle["invite_tokens"][spec.key]
            inv = OrganizationInvitation(
                id=inv_id,
                organization_id=org.id,
                email=inv_email,
                role=spec.role,
                status="pending",
                token_hash=_token_hash(raw_token),
                invited_by=inviter.id,
                expires_at=expires_at,
            )
            db.add(inv)
            db.flush()
            _bump(counts, "organization_invitations", "created")
        else:
            _bump(counts, "organization_invitations", "reused")

    # 6. Job Postings
    jobs_by_key: dict[str, JobPosting] = {}
    for spec in DEMO_JOBS:
        org = orgs_by_key[spec.org_key]
        recruiter = users_by_email[normalize_email(spec.recruiter_email)]
        job = (
            db.query(JobPosting)
            .filter(
                JobPosting.organization_id == org.id,
                JobPosting.title == spec.title,
            )
            .first()
        )
        if job is None:
            job = JobPosting(
                organization_id=org.id,
                recruiter_id=recruiter.id,
                title=spec.title,
                description=spec.description,
                required_skills=list(spec.required_skills),
                min_years_experience=spec.min_years_experience,
                min_education_level=spec.min_education_level,
                is_archived=spec.is_archived,
                created_at=REFERENCE_UTC,
                updated_at=REFERENCE_UTC,
            )
            db.add(job)
            db.flush()
            _bump(counts, "job_postings", "created")
        else:
            changed = False
            for attr, val in (
                ("description", spec.description),
                ("min_years_experience", spec.min_years_experience),
                ("min_education_level", spec.min_education_level),
                ("is_archived", spec.is_archived),
            ):
                if getattr(job, attr) != val:
                    setattr(job, attr, val)
                    changed = True
            if list(job.required_skills or []) != spec.required_skills:
                job.required_skills = list(spec.required_skills)
                changed = True
            if changed:
                db.flush()
                _bump(counts, "job_postings", "updated")
            else:
                _bump(counts, "job_postings", "reused")
        jobs_by_key[spec.key] = job

    # 7. Resumes (parse via real production parser)
    resumes_by_key: dict[str, Resume] = {}
    for spec in DEMO_RESUMES:
        job = jobs_by_key[spec.job_key]
        parsed_json = _build_parsed_json(spec)
        resume = (
            db.query(Resume)
            .filter(Resume.job_id == job.id, Resume.filename == spec.filename)
            .first()
        )
        if resume is None:
            resume = Resume(
                job_id=job.id,
                filename=spec.filename,
                stored_filename=None,
                raw_text=spec.raw_text,
                parsed_data=parsed_json,
                status=spec.status,
                failure_reason=spec.failure_reason,
                uploaded_at=REFERENCE_UTC,
                updated_at=REFERENCE_UTC,
            )
            db.add(resume)
            db.flush()
            _bump(counts, "resumes", "created")
        else:
            changed = False
            for attr, val in (
                ("raw_text", spec.raw_text),
                ("parsed_data", parsed_json),
                ("status", spec.status),
                ("failure_reason", spec.failure_reason),
            ):
                if getattr(resume, attr) != val:
                    setattr(resume, attr, val)
                    changed = True
            if changed:
                db.flush()
                _bump(counts, "resumes", "updated")
            else:
                _bump(counts, "resumes", "reused")
        resumes_by_key[spec.key] = resume

    # 8. Terminal Batches & Items
    for idx, b_spec in enumerate(DEMO_BATCHES):
        job = jobs_by_key[b_spec.job_key]
        bid = _det_uuid(f"batch:{b_spec.key}")
        batch = db.query(ResumeBatch).filter(ResumeBatch.id == bid).first()
        if batch is None:
            batch = ResumeBatch(
                id=bid,
                job_id=job.id,
                created_at=REFERENCE_UTC + timedelta(minutes=idx),
            )
            db.add(batch)
            db.flush()
            _bump(counts, "resume_batches", "created")
        else:
            _bump(counts, "resume_batches", "reused")

        existing_items = {
            it.filename: it
            for it in db.query(ResumeBatchItem)
            .filter(ResumeBatchItem.batch_id == batch.id)
            .all()
        }
        for item_spec in b_spec.items:
            resume_id = (
                resumes_by_key[item_spec.resume_key].id if item_spec.resume_key else None
            )
            item = existing_items.get(item_spec.filename)
            if item is None:
                db.add(
                    ResumeBatchItem(
                        batch_id=batch.id,
                        resume_id=resume_id,
                        filename=item_spec.filename,
                        storage_key=None,
                        status=item_spec.status,
                        failure_reason=item_spec.failure_reason,
                        created_at=REFERENCE_UTC + timedelta(minutes=idx),
                    )
                )
                db.flush()
                _bump(counts, "resume_batch_items", "created")
            else:
                _bump(counts, "resume_batch_items", "reused")

    # 9. Genuine hybrid_v2 Scoring Runs & Results
    scoring_preview: dict[str, list[dict[str, Any]]] = {}
    for j_spec in DEMO_JOBS:
        job = jobs_by_key[j_spec.key]
        done_resumes = sorted(
            [
                resumes_by_key[r.key]
                for r in DEMO_RESUMES
                if r.job_key == j_spec.key and resumes_by_key[r.key].status == "done"
            ],
            key=lambda res: res.id,
        )
        if not done_resumes:
            continue
        fresh_run = _run_has_fresh_scores(db, job, done_resumes)
        if fresh_run is not None:
            run = fresh_run
            rows = (
                db.query(ScoringResult, Resume)
                .join(Resume, Resume.id == ScoringResult.resume_id)
                .filter(ScoringResult.scoring_run_id == run.id)
                .order_by(ScoringResult.overall_score.desc(), Resume.id.asc())
                .all()
            )
            _bump(counts, "scoring_runs", "reused")
            _bump(counts, "scoring_results", "reused", len(rows))
        else:
            run, created_results = _score_job_resumes_in_tx(db, job, done_resumes)
            _bump(counts, "scoring_runs", "created")
            _bump(counts, "scoring_results", "created", len(created_results))
            rows = (
                db.query(ScoringResult, Resume)
                .join(Resume, Resume.id == ScoringResult.resume_id)
                .filter(ScoringResult.scoring_run_id == run.id)
                .order_by(ScoringResult.overall_score.desc(), Resume.id.asc())
                .all()
            )

        scoring_preview[job.title] = [
            {
                "rank": rank,
                "filename": res.filename,
                "candidate_name": _parsed(res).get("name"),
                "overall": sr.overall_score,
                "skills": sr.skills_score,
                "experience": sr.experience_score,
                "education": sr.education_score,
                "semantic": sr.semantic_score,
                "matched_skills": list(sr.matched_skills or []),
                "missing_skills": list(sr.missing_skills or []),
            }
            for rank, (sr, res) in enumerate(rows, start=1)
        ]

    org_id_map = {org.name: org.id for org in orgs_by_key.values()}
    return (
        SeedSummary(
            database=database_name,
            mode="execute",
            identity=identity,
            alembic_version=identity.get("alembic_version"),
            counts=counts,
            scoring_preview=scoring_preview,
            final_table_counts={},
        ),
        org_id_map,
    )


def _collect_table_counts(db: Session) -> dict[str, int]:
    app_tables = [
        "users",
        "organizations",
        "organization_memberships",
        "organization_requests",
        "organization_invitations",
        "job_postings",
        "resumes",
        "resume_batches",
        "resume_batch_items",
        "scoring_runs",
        "scoring_results",
        "match_scores",
        "refresh_tokens",
        "organization_ownership_recoveries",
    ]
    counts = {
        tbl: int(db.execute(text(f'SELECT count(*) FROM "{tbl}"')).scalar() or 0)
        for tbl in app_tables
    }
    counts["alembic_version"] = int(
        db.execute(text('SELECT count(*) FROM "public"."alembic_version"')).scalar() or 0
    )
    return counts


def seed_session(
    db: Session,
    *,
    expected_database: str,
    dry_run: bool,
    secrets_bundle: dict[str, Any],
) -> tuple[SeedSummary, dict[str, int]]:
    identity = verify_session_identity(db, expected_database)
    if dry_run:
        summary = _dry_run_plan(db, expected_database, identity, secrets_bundle)
        db.rollback()
        return summary, {}
    summary, org_id_map = _execute_seed(db, expected_database, identity, secrets_bundle)
    db.commit()
    summary.final_table_counts = _collect_table_counts(db)
    summary.alembic_version = (
        db.execute(text("SELECT version_num FROM public.alembic_version LIMIT 1")).scalar()
    )
    return summary, org_id_map


def run_seed_for_targets(
    targets: list[str],
    *,
    dry_run: bool,
    credentials_path: Path = DEFAULT_CREDENTIALS_PATH,
) -> list[dict[str, Any]]:
    safe_creds_path = validate_credentials_path(credentials_path)
    urls = resolve_database_urls()
    secrets_bundle = resolve_demo_secrets(safe_creds_path, persist=False)

    reports: list[dict[str, Any]] = []
    all_org_ids: dict[str, dict[str, int]] = {}
    for db_name in targets:
        engine = create_engine(urls[db_name], future=True)
        LocalSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = LocalSession()
        try:
            summary, org_map = seed_session(
                db,
                expected_database=db_name,
                dry_run=dry_run,
                secrets_bundle=secrets_bundle,
            )
            reports.append(summary.to_dict())
            if org_map:
                all_org_ids[db_name] = org_map
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
            engine.dispose()

    if not dry_run:
        _write_credentials_files(safe_creds_path, secrets_bundle, seeded_ids=all_org_ids)
    return reports


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Idempotent synthetic demo seed tool for Smart Resume Screener."
    )
    parser.add_argument(
        "--database",
        required=True,
        choices=["resume_screener", "resume_screener_test", "both"],
        help="Target authorized PostgreSQL database(s).",
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect target database(s) and report planned operations without writing.",
    )
    mode_group.add_argument(
        "--execute",
        action="store_true",
        help="Execute idempotent demo seed inside a per-database transaction.",
    )
    parser.add_argument(
        "--credentials-file",
        default=str(DEFAULT_CREDENTIALS_PATH),
        help="External path (outside Git repo) where demo credentials guide is stored.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    targets = list(APPROVED_DATABASES) if args.database == "both" else [args.database]
    reports = run_seed_for_targets(
        targets,
        dry_run=bool(args.dry_run),
        credentials_path=Path(args.credentials_file),
    )
    print(json.dumps({"reports": reports}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
