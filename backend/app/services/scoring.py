"""Explainable four-component CV scoring. Pure functions: no database, no network.

Used by the API and by the evaluation harness, so both measure the same code.
"""
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from math import isclose

import numpy as np

from app.core.education import EDUCATION_RANK
from app.services.fields import (
    _EDU_HEADINGS, _EXP_HEADINGS, _OTHER_HEADINGS, _norm_heading,
    education_levels, years_of_experience,
)
from app.services.skill_dictionary import canonical_skill, extract_skills, normalize_skill_list

Embedder = Callable[[list[str]], Sequence[Sequence[float]]]

DEFAULT_WEIGHTS = {"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3}
IN_PROGRESS_CREDIT = 70.0
SEMANTIC_LO, SEMANTIC_HI, SEMANTIC_TOP_K = 0.05, 0.60, 3
_HEADINGS = _EXP_HEADINGS | _EDU_HEADINGS | _OTHER_HEADINGS

@dataclass
class ScoreResult:
    skills: float
    experience: float
    education: float
    semantic: float
    overall: float
    matched_skills: list[str]
    missing_skills: list[str]

    def as_dict(self) -> dict:
        return asdict(self)


def default_embed(texts: list[str]):
    from app.services.matcher import encode_texts
    return encode_texts(texts, normalize_embeddings=True)


# ------------------------------------------------------------------- skills
def _norm(text: str) -> str:
    s = re.sub(r"[^a-z0-9+#.]+", " ", text.lower())
    s = re.sub(r"(?<![a-z0-9])\.|\.(?![a-z0-9])", " ", s)
    return " " + re.sub(r"\s+", " ", s).strip() + " "


def match_skills(required: Sequence[str], cv_text: str) -> tuple[list[str], list[str]]:
    return match_skill_names(required, extract_skills(cv_text))


def skills_score(matched: Sequence[str], missing: Sequence[str]) -> float:
    total = len(matched) + len(missing)
    return 100.0 if total == 0 else round(100 * len(matched) / total, 2)


def match_skill_names(required: Sequence[str], extracted: Sequence[str]) -> tuple[list[str], list[str]]:
    extracted_keys = {canonical_skill(skill).casefold() for skill in extracted}
    matched: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()
    for skill in required:
        normalized = canonical_skill(skill.strip())
        key = normalized.casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        (matched if key in extracted_keys else missing).append(skill.strip())
    return matched, missing


# --------------------------------------------------------- experience, education
def experience_score(years: float, min_years: int) -> float:
    if not np.isfinite(years):
        raise ValueError("years of experience must be finite")
    if min_years < 0:
        raise ValueError("minimum years of experience cannot be negative")
    if min_years <= 0:
        return 100.0
    return round(100 * min(1.0, max(0.0, years / min_years)), 2)


def education_score(completed: str | None, in_progress: str | None, min_level: str) -> float:
    if min_level not in EDUCATION_RANK:
        raise ValueError(f"unknown education level: {min_level!r}")
    need = EDUCATION_RANK[min_level]
    have = EDUCATION_RANK[completed] if completed else -1
    if have >= need:
        return 100.0
    linear = 100 * (have + 1) / (need + 1)
    if in_progress and EDUCATION_RANK[in_progress] >= need:
        return round(max(IN_PROGRESS_CREDIT, linear), 2)
    return round(linear, 2)


# ----------------------------------------------------------------- semantic
def split_sections(text: str, max_lines: int = 8, min_chars: int = 20) -> list[str]:
    """Cut a CV into section-sized chunks: at headings, and every max_lines lines."""
    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        for i in range(0, len(current), max_lines):
            block = " ".join(line.strip() for line in current[i:i + max_lines]).strip()
            if len(block) >= min_chars:
                chunks.append(block)
        current.clear()

    for line in text.splitlines():
        if not line.strip():
            continue
        if _norm_heading(line) in _HEADINGS:
            flush()
            continue
        current.append(line)
    flush()
    return chunks


def _token_chunks(texts: Sequence[str], tokenizer, max_tokens: int) -> list[str]:
    """Split text into tokenizer-sized pieces without letting the model truncate it."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    chunks: list[str] = []
    for text in texts:
        try:
            token_ids = tokenizer.encode(text, add_special_tokens=False, verbose=False)
        except TypeError:
            token_ids = tokenizer.encode(text, add_special_tokens=False)
        for start in range(0, len(token_ids), max_tokens):
            chunk = tokenizer.decode(
                token_ids[start : start + max_tokens],
                skip_special_tokens=True,
                clean_up_tokenization_spaces=True,
            ).strip()
            if chunk:
                chunks.append(chunk)
    return chunks


def build_job_query(posting: dict) -> str:
    required = list(posting.get("required_skills") or [])
    return (
        f"{posting['title']}. {posting['description']} "
        f"Required skills: {', '.join(required)}"
    )


def build_batch_embedder(
    job_query: str,
    cv_texts: Sequence[str],
) -> tuple[Embedder, object, int]:
    """Encode a job query and all resume chunks once in a single batched pass."""
    from app.services.matcher import encode_texts, get_model

    model = get_model()
    tokenizer = model.tokenizer
    max_tokens = model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)

    query_chunks = _token_chunks([job_query], tokenizer, max_tokens)
    resume_chunks = [
        chunk
        for cv_text in cv_texts
        for chunk in _token_chunks(split_sections(cv_text), tokenizer, max_tokens)
    ]
    unique_chunks = list(dict.fromkeys([*query_chunks, *resume_chunks]))
    if not unique_chunks:
        return (lambda _texts: np.empty((0, 0), dtype=float)), tokenizer, max_tokens

    vecs = np.asarray(encode_texts(unique_chunks, normalize_embeddings=True), dtype=float)
    if vecs.ndim != 2 or vecs.shape[0] != len(unique_chunks):
        raise ValueError("embedding model returned an invalid vector shape")
    if not np.isfinite(vecs).all():
        raise ValueError("embedding model returned non-finite values")
    lookup = {chunk: vecs[idx] for idx, chunk in enumerate(unique_chunks)}

    def batch_embed(texts: list[str]):
        return [lookup[text] for text in texts]

    return batch_embed, tokenizer, max_tokens


def semantic_score(job_query: str, cv_text: str, embed: Embedder | None,
                k: int = SEMANTIC_TOP_K, lo: float = SEMANTIC_LO,
                hi: float = SEMANTIC_HI, *, tokenizer=None,
                max_tokens: int | None = None) -> float:
    if embed is None or embed is default_embed:
        from app.services.matcher import encode_texts, get_model

        model = get_model()
        embed = lambda texts: encode_texts(texts, normalize_embeddings=True)
        tokenizer = model.tokenizer
        max_tokens = model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)

    resume_chunks = split_sections(cv_text)
    if tokenizer is not None and max_tokens is not None:
        query_chunks = _token_chunks([job_query], tokenizer, max_tokens)
        resume_chunks = _token_chunks(resume_chunks, tokenizer, max_tokens)
    else:
        query_chunks = [job_query] if job_query.strip() else []

    if not query_chunks or not resume_chunks:
        return 0.0
    vecs = np.asarray(embed(query_chunks + resume_chunks), dtype=float)
    if vecs.ndim != 2 or vecs.shape[0] != len(query_chunks) + len(resume_chunks):
        raise ValueError("embedding model returned an invalid vector shape")
    if not np.isfinite(vecs).all():
        raise ValueError("embedding model returned non-finite values")
    vecs = vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-12)
    query_vector = vecs[:len(query_chunks)].mean(axis=0)
    query_vector /= max(float(np.linalg.norm(query_vector)), 1e-12)
    sims = np.sort(vecs[len(query_chunks):] @ query_vector)[::-1][:max(1, k)]
    cos = float(sims.mean())
    return round(100 * min(1.0, max(0.0, (cos - lo) / (hi - lo))), 2)


# ------------------------------------------------------------------ overall
def _check_weights(weights: dict[str, float]) -> None:
    if set(weights) != set(DEFAULT_WEIGHTS):
        raise ValueError(f"weights must have exactly these keys: {sorted(DEFAULT_WEIGHTS)}")
    if any(not np.isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError("weights must be finite and non-negative")
    if not isclose(sum(weights.values()), 1.0, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("weights must sum to 1.0 (100%)")


def score_cv(posting: dict, cv_text: str, *, fields: dict | None = None,
            weights: dict[str, float] | None = None, embed: Embedder | None = None,
            as_of: date | None = None,
            extracted_skills: Sequence[str] | None = None,
            tokenizer=None, max_tokens: int | None = None) -> ScoreResult:
    weights = DEFAULT_WEIGHTS if weights is None else weights
    _check_weights(weights)
    if fields is None:
        completed, in_progress = education_levels(cv_text)
        fields = {
            "years_experience": years_of_experience(cv_text, as_of),
            "education_level": completed,
            "education_in_progress": in_progress,
        }

    required = list(posting.get("required_skills") or [])
    candidate_skills = (
        extract_skills(cv_text)
        if extracted_skills is None
        else normalize_skill_list(extracted_skills)
    )
    matched, missing = match_skill_names(required, candidate_skills)
    parts = {
        "skills": skills_score(matched, missing),
        "experience": experience_score(fields.get("years_experience") or 0.0,
                                    posting.get("min_years_experience") or 0),
        "education": education_score(fields.get("education_level"),
                                    fields.get("education_in_progress"),
                                    posting.get("min_education_level") or "high_school"),
    }
    job_query = build_job_query(posting)
    parts["semantic"] = semantic_score(
        job_query, cv_text, embed, tokenizer=tokenizer, max_tokens=max_tokens
    )

    overall = sum(weights[k] * parts[k] for k in parts) / sum(weights.values())
    return ScoreResult(**parts, overall=round(overall, 2),
                    matched_skills=matched, missing_skills=missing)
