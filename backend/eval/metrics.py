"""Ranking metrics. Pure functions, no I/O."""
from collections.abc import Iterable, Mapping, Sequence
from math import comb, log2


def _validate_ks(ks: Sequence[int]) -> tuple[int, ...]:
    validated = tuple(int(k) for k in ks)
    if any(k <= 0 for k in validated):
        raise ValueError("k must be positive")
    return validated


def rank_by_score(scores: dict[str, float]) -> list[str]:
    """Highest score first; ties broken by id so runs are reproducible."""
    return [cv for cv, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


def group_by_score(scores: Mapping[str, float]) -> list[tuple[float, list[str]]]:
    """Group candidate IDs by exact score in descending order."""
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    groups: list[tuple[float, list[str]]] = []
    for cv_id, score in ordered:
        if groups and groups[-1][0] == score:
            groups[-1][1].append(cv_id)
        else:
            groups.append((score, [cv_id]))
    return groups


def precision_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int = 5) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    return sum(1 for cv in ranked[:k] if cv in rel) / k


def recall_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int = 5) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    if not rel:
        return 0.0
    return sum(1 for cv in ranked[:k] if cv in rel) / len(rel)


def ndcg_at_k(
    ranked: Sequence[str],
    relevance: Iterable[str] | Mapping[str, float],
    k: int = 5,
) -> float:
    """Compute Normalized Discounted Cumulative Gain at k for binary or graded relevance."""
    if k <= 0:
        raise ValueError("k must be positive")
    if isinstance(relevance, Mapping):
        gains: dict[str, float] = {}
        for cv_id, raw_gain in relevance.items():
            gain = float(raw_gain)
            if gain < 0.0:
                raise ValueError("relevance gains must be non-negative")
            if gain > 0.0:
                gains[cv_id] = gain
    else:
        gains = {cv_id: 1.0 for cv_id in relevance}

    if not gains:
        return 0.0

    dcg = 0.0
    for pos, cv_id in enumerate(ranked[:k], start=1):
        gain = gains.get(cv_id, 0.0)
        if gain > 0.0:
            dcg += ((2.0**gain) - 1.0) / log2(pos + 1)

    ideal_gains = sorted(gains.values(), reverse=True)[:k]
    idcg = sum(
        ((2.0**gain) - 1.0) / log2(pos + 1)
        for pos, gain in enumerate(ideal_gains, start=1)
    )
    return 0.0 if idcg <= 0.0 else dcg / idcg


def reciprocal_rank(ranked: Sequence[str], relevant: Iterable[str]) -> float:
    rel = set(relevant)
    for position, cv in enumerate(ranked, start=1):
        if cv in rel:
            return 1.0 / position
    return 0.0


def mean_reciprocal_rank(
    rankings: dict[str, Sequence[str]], relevant: dict[str, set[str]]
) -> float:
    values = [reciprocal_rank(rankings[pid], relevant[pid]) for pid in rankings]
    return sum(values) / len(values) if values else 0.0


def average_precision(ranked: Sequence[str], relevant: Iterable[str]) -> float:
    rel = set(relevant)
    if not rel:
        return 0.0
    hits = 0
    total = 0.0
    for pos, cv_id in enumerate(ranked, start=1):
        if cv_id in rel:
            hits += 1
            total += hits / pos
    return total / len(rel)


def mean_average_precision(
    rankings: Mapping[str, Sequence[str]], relevant: Mapping[str, Iterable[str]]
) -> float:
    values = [average_precision(rankings[pid], relevant[pid]) for pid in rankings]
    return sum(values) / len(values) if values else 0.0


def roc_auc(scores: Mapping[str, float], relevant: Iterable[str]) -> float:
    """Compute exact Mann-Whitney U ROC-AUC across candidates in scores."""
    rel = set(relevant)
    pos = [score for cv_id, score in scores.items() if cv_id in rel]
    neg = [score for cv_id, score in scores.items() if cv_id not in rel]
    if not pos or not neg:
        return 0.0
    wins = 0.0
    for p_score in pos:
        for n_score in neg:
            if p_score > n_score:
                wins += 1.0
            elif p_score == n_score:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def tie_stats(scores: Mapping[str, float], ks: Sequence[int] = (3, 5)) -> dict:
    """Report tie counts, tied group sizes, and whether ties cross top-K cutoffs."""
    validated_ks = _validate_ks(ks)
    groups = group_by_score(scores)
    ordered_scores = [score for score, group in groups for _ in group]
    stats: dict[str, int | bool] = {
        "tie_count": len(scores) - len(groups),
        "tied_groups": sum(1 for _, group in groups if len(group) >= 2),
        "max_tied_group_size": max((len(group) for _, group in groups), default=0),
    }
    for k in validated_ks:
        stats[f"top_{k}_boundary_tie"] = (
            len(ordered_scores) > k and ordered_scores[k - 1] == ordered_scores[k]
        )
    return stats


def tie_aware_metrics(
    scores: Mapping[str, float],
    relevant: Iterable[str],
    ks: Sequence[int] = (3, 5),
) -> dict[str, float | int | bool]:
    """Compute exact expected ranking metrics under uniform random tie-breaking."""
    validated_ks = _validate_ks(ks)
    rel = set(relevant)
    groups = group_by_score(scores)
    n_total = len(scores)

    pos_probs: list[float] = []
    for _, group in groups:
        n_g = len(group)
        r_g = sum(1 for cv_id in group if cv_id in rel)
        prob = r_g / n_g
        pos_probs.extend([prob] * n_g)

    out: dict[str, float | int | bool] = dict(tie_stats(scores, validated_ks))
    rel_count = len(rel)

    for k in validated_ks:
        cutoff = min(k, n_total)
        expected_hits = sum(pos_probs[:cutoff])
        out[f"p@{k}"] = expected_hits / k
        out[f"r@{k}"] = expected_hits / rel_count if rel_count else 0.0
        if rel_count:
            dcg = sum(pos_probs[idx] / log2(idx + 2) for idx in range(cutoff))
            ideal_hits = min(rel_count, k)
            idcg = sum(1.0 / log2(idx + 2) for idx in range(ideal_hits))
            out[f"ndcg@{k}"] = dcg / idcg if idcg > 0.0 else 0.0
        else:
            out[f"ndcg@{k}"] = 0.0

    expected_rr = 0.0
    expected_ap = 0.0
    if rel_count:
        start_rank = 1
        rel_before = 0
        found_first_rel_group = False
        for _, group in groups:
            n_g = len(group)
            r_g = sum(1 for cv_id in group if cv_id in rel)
            if r_g > 0:
                if not found_first_rel_group:
                    total_group_ways = comb(n_g, r_g)
                    expected_rr = sum(
                        (comb(n_g - offset, r_g - 1) / total_group_ways)
                        / (start_rank + offset - 1)
                        for offset in range(1, n_g - r_g + 2)
                    )
                    found_first_rel_group = True

                prob_hit = r_g / n_g
                same_group_prior_prob = (r_g - 1) / (n_g - 1) if n_g > 1 else 0.0
                for offset in range(1, n_g + 1):
                    rank = start_rank + offset - 1
                    expected_rel_at_rank = (
                        rel_before + 1.0 + (offset - 1) * same_group_prior_prob
                    )
                    expected_ap += (prob_hit * expected_rel_at_rank) / rank
                rel_before += r_g
            start_rank += n_g
        expected_ap /= rel_count

    out["rr"] = expected_rr
    out["ap"] = expected_ap
    out["roc_auc"] = roc_auc(scores, rel)
    return out


def expected_random_metrics(
    candidate_ids: Sequence[str], relevant: Iterable[str], k: int = 5
) -> tuple[float, float]:
    """Return exact expected P@k and reciprocal rank for a uniform random ranking."""
    if k <= 0:
        raise ValueError("k must be positive")

    candidate_count = len(candidate_ids)
    if candidate_count == 0:
        return 0.0, 0.0

    relevant_count = len(set(candidate_ids) & set(relevant))
    if relevant_count == 0:
        return 0.0, 0.0

    p_at_k = min(k, candidate_count) * relevant_count / (candidate_count * k)
    total_rankings = comb(candidate_count, relevant_count)
    expected_rr = sum(
        comb(candidate_count - position, relevant_count - 1)
        / (position * total_rankings)
        for position in range(1, candidate_count - relevant_count + 2)
    )
    return p_at_k, expected_rr


def expected_random_full_metrics(
    candidate_ids: Sequence[str],
    relevant: Iterable[str],
    ks: Sequence[int] = (3, 5),
) -> dict[str, float | int | bool]:
    """Return exact uniform random expectations across all supported ranking metrics."""
    return tie_aware_metrics({cv_id: 0.0 for cv_id in candidate_ids}, relevant, ks=ks)