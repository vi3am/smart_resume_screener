"""Compute the four component scores once per (posting, CV). Weights are applied later."""
from app.services.scoring import ScoreResult, build_batch_embedder, build_job_query, score_cv
from eval.dataset import Dataset


def compute(ds: Dataset, posting_ids: list[str]) -> dict[str, dict[str, ScoreResult]]:
    cv_items = sorted(ds.cvs.items())
    ordered_texts = [text for _, text in cv_items]
    results: dict[str, dict[str, ScoreResult]] = {}
    for pid in posting_ids:
        posting = ds.postings[pid]
        batch_embed, tokenizer, max_tokens = build_batch_embedder(
            build_job_query(posting),
            ordered_texts,
        )
        results[pid] = {
            cv_id: score_cv(
                posting,
                text,
                embed=batch_embed,
                as_of=ds.as_of,
                tokenizer=tokenizer,
                max_tokens=max_tokens,
            )
            for cv_id, text in cv_items
        }
    return results