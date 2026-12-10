"""Evaluation-only retrieval baselines (BM25, TF-IDF, equal-weight hybrid)."""
from collections import Counter
from collections.abc import Mapping
import math
import re

from sklearn.feature_extraction.text import TfidfVectorizer

EQUAL_WEIGHTS: dict[str, float] = {
    "skills": 0.25,
    "experience": 0.25,
    "education": 0.25,
    "semantic": 0.25,
}

_TOKEN_RE = re.compile(r"[a-z0-9+#.]+")


def posting_query_text(posting: Mapping[str, object]) -> str:
    """Build a deterministic lexical query string from a job posting dict."""
    parts: list[str] = []
    title = str(posting.get("title") or "").strip()
    description = str(posting.get("description") or "").strip()
    required = [
        str(skill).strip()
        for skill in (posting.get("required_skills") or ())
        if str(skill).strip()
    ]
    if title:
        parts.append(title)
    if description:
        parts.append(description)
    if required:
        parts.append(f"Required skills: {', '.join(required)}")
    return ". ".join(parts)


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def bm25_scores(
    posting: Mapping[str, object],
    cvs: Mapping[str, str],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> dict[str, float]:
    """Compute Okapi BM25 lexical relevance scores for each CV against a posting."""
    if not cvs:
        return {}
    query_tokens = _tokenize(posting_query_text(posting))
    if not query_tokens:
        return {cv_id: 0.0 for cv_id in cvs}

    doc_tokens = {cv_id: _tokenize(text) for cv_id, text in cvs.items()}
    doc_count = len(doc_tokens)
    avg_dl = sum(len(tokens) for tokens in doc_tokens.values()) / doc_count
    if avg_dl <= 0.0:
        return {cv_id: 0.0 for cv_id in cvs}

    term_counts = {cv_id: Counter(tokens) for cv_id, tokens in doc_tokens.items()}
    query_terms = list(dict.fromkeys(query_tokens))
    idf: dict[str, float] = {}
    for term in query_terms:
        df = sum(1 for counts in term_counts.values() if counts[term] > 0)
        idf[term] = math.log(1.0 + (doc_count - df + 0.5) / (df + 0.5))

    scores: dict[str, float] = {}
    for cv_id, tokens in doc_tokens.items():
        dl = len(tokens)
        if dl == 0:
            scores[cv_id] = 0.0
            continue
        counts = term_counts[cv_id]
        denom_norm = k1 * (1.0 - b + b * dl / avg_dl)
        total = 0.0
        for term in query_terms:
            tf = counts[term]
            if tf > 0:
                total += idf[term] * (tf * (k1 + 1.0)) / (tf + denom_norm)
        scores[cv_id] = round(total, 6)
    return scores


def tfidf_scores(
    posting: Mapping[str, object],
    cvs: Mapping[str, str],
) -> dict[str, float]:
    """Compute TF-IDF cosine similarity scores between a job posting and CVs."""
    if not cvs:
        return {}
    query = posting_query_text(posting)
    if not query.strip():
        return {cv_id: 0.0 for cv_id in cvs}

    cv_ids = list(cvs.keys())
    corpus = [query, *(cvs[cv_id] for cv_id in cv_ids)]
    vectorizer = TfidfVectorizer(
        token_pattern=r"(?u)\b[a-zA-Z0-9+#.]+\b",
        lowercase=True,
    )
    try:
        matrix = vectorizer.fit_transform(corpus)
    except ValueError:
        return {cv_id: 0.0 for cv_id in cv_ids}

    sims = (matrix[1:] @ matrix[0].T).toarray().ravel()
    return {cv_id: round(float(sim), 6) for cv_id, sim in zip(cv_ids, sims, strict=True)}
