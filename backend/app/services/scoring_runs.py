"""Create and read stored scoring runs. Uses the same score_cv() that the evaluation harness uses."""
import json
from datetime import date, datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import JobPosting, Resume, ScoringResult, ScoringRun
from app.schemas.scoring import ScoredResumeOut, ScoringRunOut
from app.services.fields import (
    education_levels,
    extract_experience_entries,
    years_of_experience,
)
from app.services.scoring import (
    DEFAULT_WEIGHTS,
    ScoreResult,
    build_batch_embedder,
    build_job_query,
    score_cv,
)

METHOD = "hybrid_v2"
FIELD_KEYS = ("years_experience", "education_level", "education_in_progress")
_DEFAULT_SCORE_CV = score_cv


class ScoringConcurrencyError(Exception):
    """Raised when resumes or job state change while scoring is persisted."""


def posting_dict(job: JobPosting) -> dict:
    return {
        "title": job.title,
        "description": job.description,
        "required_skills": list(job.required_skills or []),
        "min_years_experience": job.min_years_experience,
        "min_education_level": job.min_education_level,
    }


def _parsed(resume: Resume) -> dict:
    try:
        return json.loads(resume.parsed_data) if resume.parsed_data else {}
    except (TypeError, ValueError):
        return {}


def _resume_scoring_fields(resume: Resume, as_of: date) -> dict:
    parsed = _parsed(resume)
    raw_text = resume.raw_text or ""
    has_cached_years = "years_experience" in parsed
    if raw_text and (not has_cached_years or extract_experience_entries(raw_text, as_of)):
        years = years_of_experience(raw_text, as_of)
    elif has_cached_years:
        years = parsed.get("years_experience")
    else:
        years = years_of_experience(raw_text, as_of)

    if "education_level" in parsed or "education_in_progress" in parsed:
        completed = parsed.get("education_level")
        in_progress = parsed.get("education_in_progress")
    else:
        completed, in_progress = education_levels(raw_text)

    return {
        "years_experience": years,
        "education_level": completed,
        "education_in_progress": in_progress,
    }


def create_run(db: Session, job: JobPosting, resumes: list[Resume]) -> ScoringRun:
    posting = posting_dict(job)
    as_of = datetime.now(timezone.utc).date()

    # Pre-encode the job query and all resume chunks once when using the real
    # scorer (skipped when unit tests monkeypatch score_cv), and finish ML
    # inference before opening the database write transaction.
    score_kwargs: dict = {}
    if score_cv is _DEFAULT_SCORE_CV and resumes:
        embed, tokenizer, max_tokens = build_batch_embedder(
            build_job_query(posting),
            [resume.raw_text or "" for resume in resumes],
        )
        score_kwargs = {
            "embed": embed,
            "tokenizer": tokenizer,
            "max_tokens": max_tokens,
        }

    computed: list[tuple[Resume, ScoreResult]] = []
    for resume in resumes:
        parsed = _parsed(resume)
        fields = _resume_scoring_fields(resume, as_of)
        r = score_cv(
            posting,
            resume.raw_text or "",
            fields=fields,
            weights=DEFAULT_WEIGHTS,
            as_of=as_of,
            extracted_skills=(
                parsed.get("skills")
                if isinstance(parsed.get("skills"), list)
                else None
            ),
            **score_kwargs,
        )
        computed.append((resume, r))

    try:
        run = ScoringRun(
            job_id=job.id,
            method=METHOD,
            weights=dict(DEFAULT_WEIGHTS),
            resume_count=len(resumes),
        )
        db.add(run)
        db.flush()  # gives the run its id
        for resume, r in computed:
            db.add(ScoringResult(
                scoring_run_id=run.id, resume_id=resume.id,
                skills_score=r.skills, experience_score=r.experience,
                education_score=r.education, semantic_score=r.semantic,
                overall_score=r.overall,
                matched_skills=r.matched_skills, missing_skills=r.missing_skills,
                relevant_experience_years=getattr(r, "relevant_experience_years", None),
            ))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ScoringConcurrencyError("Resumes changed while scoring was in progress.") from exc
    db.refresh(run)
    return run


def run_out(db: Session, run: ScoringRun) -> ScoringRunOut:
    job = db.query(JobPosting).filter(JobPosting.id == run.job_id).one()
    rows = (
        db.query(ScoringResult, Resume)
        .join(Resume, Resume.id == ScoringResult.resume_id)
        .filter(ScoringResult.scoring_run_id == run.id)
        .order_by(ScoringResult.overall_score.desc(), Resume.id.asc())
        .all()
    )
    run_as_of = (
        run.created_at.astimezone(timezone.utc).date()
        if run.created_at.tzinfo is not None
        else run.created_at.date()
    )
    results = [
        ScoredResumeOut(
            rank=i, resume_id=res.id, filename=res.filename,
            candidate_name=_parsed(res).get("name"),
            overall_score=sr.overall_score, skills_score=sr.skills_score,
            experience_score=sr.experience_score, education_score=sr.education_score,
            semantic_score=sr.semantic_score,
            matched_skills=list(sr.matched_skills or []), missing_skills=list(sr.missing_skills or []),
            **_score_evidence(sr, res, job, run_as_of),
        )
        for i, (sr, res) in enumerate(rows, start=1)
    ]
    return ScoringRunOut(id=run.id, job_id=run.job_id, method=run.method,
                        weights=run.weights, created_at=run.created_at, results=results)


def _score_evidence(sr: ScoringResult, resume: Resume, job: JobPosting, as_of: date) -> dict:
    fields = _resume_scoring_fields(resume, as_of)
    total_years = fields.get("years_experience")
    relevant_years = (
        sr.relevant_experience_years
        if sr.relevant_experience_years is not None
        else total_years
    )
    return {
        "experience_years": relevant_years,
        "total_experience_years": total_years,
        "required_experience_years": job.min_years_experience,
        "education_level": fields.get("education_level"),
        "education_in_progress": fields.get("education_in_progress"),
        "required_education_level": job.min_education_level,
    }


def process_scoring_run(job_id: int) -> dict:
    """Execute a scoring run inside an RQ worker and return structured outcome metadata."""
    from app.database import SessionLocal
    from app.services.matcher import ModelInferenceError

    db = SessionLocal()
    try:
        job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
        if job is None:
            return {"ok": False, "status_code": 404, "detail": "Job posting not found"}
        resumes = (
            db.query(Resume)
            .filter(Resume.job_id == job_id, Resume.status == "done")
            .order_by(Resume.id)
            .all()
        )
        if not resumes:
            return {
                "ok": False,
                "status_code": 400,
                "detail": "No processed résumés to score for this job",
            }
        run = create_run(db, job, resumes)
        return {"ok": True, "scoring_run_id": run.id, "job_id": job_id}
    except ScoringConcurrencyError:
        db.rollback()
        return {
            "ok": False,
            "status_code": 409,
            "detail": "Resumes changed while scoring was in progress. Please run scoring again.",
        }
    except ModelInferenceError:
        db.rollback()
        return {
            "ok": False,
            "status_code": 503,
            "detail": "Scoring service is temporarily unavailable. Try again later.",
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
