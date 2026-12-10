"""Create and read stored scoring runs. Uses the same score_cv() that the evaluation harness uses."""
import json
from datetime import date, datetime, timezone

from sqlalchemy import func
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
    _check_weights,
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
        completed, in_progress = education_levels(raw_text, as_of=as_of)

    return {
        "years_experience": years,
        "education_level": completed,
        "education_in_progress": in_progress,
    }


def _normalize_utc_timestamp(ts: datetime | None) -> datetime:
    """Normalize a timestamp to timezone-aware UTC, defaulting to current UTC time."""
    if ts is None:
        return datetime.now(timezone.utc)
    if ts.tzinfo is not None:
        return ts.astimezone(timezone.utc)
    return ts.replace(tzinfo=timezone.utc)


def _utc_as_of_date(ts: datetime | None) -> date:
    """Resolve one authoritative UTC calendar date for scoring and serialization."""
    return _normalize_utc_timestamp(ts).date()


def _parse_warnings_from_parsed(parsed: dict) -> list[str]:
    raw_warnings = parsed.get("parse_warnings") or []
    if not isinstance(raw_warnings, list):
        return []
    return [w.strip() for w in raw_warnings if isinstance(w, str) and w.strip()]


def create_run(
    db: Session,
    job: JobPosting,
    resumes: list[Resume],
    *,
    weights: dict[str, float] | None = None,
) -> ScoringRun:
    effective_weights = dict(DEFAULT_WEIGHTS if weights is None else weights)
    _check_weights(effective_weights)

    job_id = job.id
    posting = posting_dict(job)
    snapshot_ts = _normalize_utc_timestamp(db.query(func.now()).scalar())
    as_of = _utc_as_of_date(snapshot_ts)

    resume_inputs: list[tuple[int, str, list[str] | None, dict]] = []
    for resume in resumes:
        parsed = _parsed(resume)
        raw_skills = parsed.get("skills")
        resume_inputs.append(
            (
                resume.id,
                resume.raw_text or "",
                raw_skills if isinstance(raw_skills, list) else None,
                _resume_scoring_fields(resume, as_of),
            )
        )

    # Release the read transaction and return the pooled DB connection before ML inference.
    if hasattr(db, "in_transaction") and db.in_transaction():
        db.rollback()

    # Pre-encode the job query and all resume chunks once when using the real
    # scorer (skipped when unit tests monkeypatch score_cv), completely outside
    # any open database transaction.
    score_kwargs: dict = {}
    if score_cv is _DEFAULT_SCORE_CV and resume_inputs:
        embed, tokenizer, max_tokens = build_batch_embedder(
            build_job_query(posting),
            [raw_text for _, raw_text, _, _ in resume_inputs],
        )
        score_kwargs = {
            "embed": embed,
            "tokenizer": tokenizer,
            "max_tokens": max_tokens,
        }

    computed: list[tuple[int, ScoreResult]] = []
    for resume_id, raw_text, extracted_skills, fields in resume_inputs:
        r = score_cv(
            posting,
            raw_text,
            fields=fields,
            weights=effective_weights,
            as_of=as_of,
            extracted_skills=extracted_skills,
            **score_kwargs,
        )
        computed.append((resume_id, r))

    try:
        run = ScoringRun(
            job_id=job_id,
            method=METHOD,
            weights=effective_weights,
            resume_count=len(resume_inputs),
            created_at=snapshot_ts,
        )
        db.add(run)
        db.flush()  # gives the run its id
        for resume_id, r in computed:
            db.add(ScoringResult(
                scoring_run_id=run.id, resume_id=resume_id,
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


def compute_run_staleness(db: Session, job: JobPosting, run: ScoringRun) -> str | None:
    if run.method != METHOD:
        return "Scoring method changed. Run scoring again."
    if job.updated_at and run.created_at < job.updated_at:
        return "Job requirements changed. Run scoring again."
    latest_resume_update = db.query(func.max(Resume.updated_at)).filter(
        Resume.job_id == job.id,
        Resume.status == "done",
    ).scalar()
    if latest_resume_update and run.created_at < latest_resume_update:
        return "Resume skills or content changed. Run scoring again."
    current_resume_count = db.query(Resume).filter(
        Resume.job_id == job.id,
        Resume.status == "done",
    ).count()
    if current_resume_count != run.resume_count:
        return "Resume list changed. Run scoring again."
    scored_resume_count = db.query(ScoringResult).filter(
        ScoringResult.scoring_run_id == run.id,
    ).count()
    if current_resume_count != scored_resume_count:
        return "Resume list changed. Run scoring again."
    return None


def compute_runs_staleness(
    db: Session,
    job: JobPosting,
    runs: list[ScoringRun],
) -> dict[int, str | None]:
    """Compute staleness reasons for multiple runs using constant query count."""
    if not runs:
        return {}
    latest_resume_update = db.query(func.max(Resume.updated_at)).filter(
        Resume.job_id == job.id,
        Resume.status == "done",
    ).scalar()
    current_resume_count = db.query(Resume).filter(
        Resume.job_id == job.id,
        Resume.status == "done",
    ).count()
    run_ids = [run.id for run in runs]
    scored_counts = dict(
        db.query(ScoringResult.scoring_run_id, func.count(ScoringResult.id))
        .filter(ScoringResult.scoring_run_id.in_(run_ids))
        .group_by(ScoringResult.scoring_run_id)
        .all()
    )

    reasons: dict[int, str | None] = {}
    for run in runs:
        if run.method != METHOD:
            reasons[run.id] = "Scoring method changed. Run scoring again."
        elif job.updated_at and run.created_at < job.updated_at:
            reasons[run.id] = "Job requirements changed. Run scoring again."
        elif latest_resume_update and run.created_at < latest_resume_update:
            reasons[run.id] = "Resume skills or content changed. Run scoring again."
        elif current_resume_count != run.resume_count:
            reasons[run.id] = "Resume list changed. Run scoring again."
        elif current_resume_count != scored_counts.get(run.id, 0):
            reasons[run.id] = "Resume list changed. Run scoring again."
        else:
            reasons[run.id] = None
    return reasons


def run_out(
    db: Session,
    run: ScoringRun,
    *,
    is_stale: bool = False,
    stale_reason: str | None = None,
) -> ScoringRunOut:
    job = db.query(JobPosting).filter(JobPosting.id == run.job_id).one()
    rows = (
        db.query(ScoringResult, Resume)
        .join(Resume, Resume.id == ScoringResult.resume_id)
        .filter(ScoringResult.scoring_run_id == run.id)
        .order_by(ScoringResult.overall_score.desc(), Resume.id.asc())
        .all()
    )
    run_as_of = _utc_as_of_date(run.created_at)
    results = []
    for i, (sr, res) in enumerate(rows, start=1):
        parsed = _parsed(res)
        raw_name = parsed.get("name")
        candidate_name = raw_name if isinstance(raw_name, str) or raw_name is None else str(raw_name)
        results.append(
            ScoredResumeOut(
                rank=i,
                resume_id=res.id,
                filename=res.filename,
                candidate_name=candidate_name,
                overall_score=sr.overall_score,
                skills_score=sr.skills_score,
                experience_score=sr.experience_score,
                education_score=sr.education_score,
                semantic_score=sr.semantic_score,
                matched_skills=list(sr.matched_skills or []),
                missing_skills=list(sr.missing_skills or []),
                **_score_evidence(sr, res, job, run_as_of),
                parse_warnings=_parse_warnings_from_parsed(parsed),
            )
        )
    return ScoringRunOut(
        id=run.id,
        job_id=run.job_id,
        method=run.method,
        weights=run.weights,
        created_at=run.created_at,
        is_stale=is_stale,
        stale_reason=stale_reason,
        results=results,
    )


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


def process_scoring_run(
    job_id: int,
    weights: dict[str, float] | None = None,
) -> dict:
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
        run = create_run(db, job, resumes, weights=weights)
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
