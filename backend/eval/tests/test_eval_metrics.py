import itertools
import math

import pytest

from eval.metrics import (
    average_precision,
    expected_random_full_metrics,
    expected_random_metrics,
    mean_average_precision,
    mean_reciprocal_rank,
    ndcg_at_k,
    precision_at_k,
    rank_by_score,
    recall_at_k,
    reciprocal_rank,
    roc_auc,
    tie_aware_metrics,
    tie_stats,
)


def test_precision_at_k_counts_hits_in_top_k():
    assert precision_at_k(["a", "b", "c", "d", "e", "f"], {"a", "c", "f"}, k=5) == 2 / 5
    assert precision_at_k(["a", "b", "c", "d", "e", "f"], {"a", "c", "f"}, k=3) == 2 / 3


def test_precision_at_k_divides_by_k_even_for_short_lists():
    assert precision_at_k(["a", "b"], {"a", "b"}, k=5) == 2 / 5


def test_recall_at_k_measures_fraction_of_all_relevant_items():
    assert recall_at_k(["a", "b", "c", "d", "e"], {"a", "c", "f", "g"}, k=3) == 2 / 4
    assert recall_at_k(["a", "b"], set(), k=3) == 0.0
    with pytest.raises(ValueError, match="k must be positive"):
        recall_at_k(["a"], {"a"}, k=0)


def test_ndcg_at_k_supports_binary_and_graded_relevance():
    # Binary relevance: hits at rank 1 and 3, 3 total relevant -> idcg@3 uses ranks 1,2,3
    dcg = 1.0 / math.log2(2) + 1.0 / math.log2(4)
    idcg = 1.0 / math.log2(2) + 1.0 / math.log2(3) + 1.0 / math.log2(4)
    assert ndcg_at_k(["a", "x", "b", "c"], {"a", "b", "c"}, k=3) == pytest.approx(dcg / idcg)

    # Graded relevance: gains 2 and 1, ideal order is [2, 1]
    graded_dcg = (2**1 - 1) / math.log2(2) + (2**2 - 1) / math.log2(3)
    graded_idcg = (2**2 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    assert ndcg_at_k(["b", "a"], {"a": 2.0, "b": 1.0}, k=2) == pytest.approx(graded_dcg / graded_idcg)
    assert ndcg_at_k(["a"], {}, k=3) == 0.0
    with pytest.raises(ValueError, match="non-negative"):
        ndcg_at_k(["a"], {"a": -1.0}, k=3)


def test_average_precision_and_map():
    assert average_precision(["a", "x", "b", "y"], {"a", "b"}) == pytest.approx((1 / 1 + 2 / 3) / 2)
    assert average_precision(["a", "b"], set()) == 0.0
    assert mean_average_precision(
        {"p1": ["a", "x", "b"], "p2": ["x", "a"]},
        {"p1": {"a", "b"}, "p2": {"a"}},
    ) == pytest.approx((((1 / 1 + 2 / 3) / 2) + 0.5) / 2)


def test_roc_auc_handles_perfect_inverted_tied_and_single_class():
    assert roc_auc({"a": 90, "b": 80, "c": 10}, {"a", "b"}) == 1.0
    assert roc_auc({"a": 10, "b": 20, "c": 90}, {"a", "b"}) == 0.0
    assert roc_auc({"a": 50, "b": 50, "c": 50, "d": 10}, {"a", "c"}) == pytest.approx(0.75)
    assert roc_auc({"a": 50, "b": 40}, {"a", "b"}) == 0.0


def test_tie_stats_and_exact_tie_aware_metrics_match_permutation_expectation():
    scores = {
        "c1": 80.0,
        "c2": 80.0,
        "c3": 60.0,
        "c4": 60.0,
        "c5": 60.0,
        "c6": 40.0,
    }
    relevant = {"c1", "c4", "c6"}

    stats = tie_stats(scores, ks=(3, 5))
    assert stats["tie_count"] == 3
    assert stats["tied_groups"] == 2
    assert stats["max_tied_group_size"] == 3
    assert stats["top_3_boundary_tie"] is True
    assert stats["top_5_boundary_tie"] is False

    computed = tie_aware_metrics(scores, relevant, ks=(3, 5))

    # Brute-force average over all 2! * 3! * 1! = 12 valid within-tier tie-breaks
    perms = [
        list(g1) + list(g2) + ["c6"]
        for g1 in itertools.permutations(["c1", "c2"])
        for g2 in itertools.permutations(["c3", "c4", "c5"])
    ]
    assert computed["p@3"] == pytest.approx(sum(precision_at_k(r, relevant, 3) for r in perms) / len(perms))
    assert computed["p@5"] == pytest.approx(sum(precision_at_k(r, relevant, 5) for r in perms) / len(perms))
    assert computed["r@3"] == pytest.approx(sum(recall_at_k(r, relevant, 3) for r in perms) / len(perms))
    assert computed["r@5"] == pytest.approx(sum(recall_at_k(r, relevant, 5) for r in perms) / len(perms))
    assert computed["ndcg@3"] == pytest.approx(sum(ndcg_at_k(r, relevant, 3) for r in perms) / len(perms))
    assert computed["ndcg@5"] == pytest.approx(sum(ndcg_at_k(r, relevant, 5) for r in perms) / len(perms))
    assert computed["rr"] == pytest.approx(sum(reciprocal_rank(r, relevant) for r in perms) / len(perms))
    assert computed["ap"] == pytest.approx(sum(average_precision(r, relevant) for r in perms) / len(perms))
    assert computed["roc_auc"] == pytest.approx(roc_auc(scores, relevant))


def test_reciprocal_rank():
    assert reciprocal_rank(["x", "y", "a"], {"a"}) == 1 / 3
    assert reciprocal_rank(["x", "y"], {"a"}) == 0.0


def test_mrr_averages_over_postings():
    rankings = {"p1": ["a", "b"], "p2": ["x", "a"]}
    relevant = {"p1": {"a"}, "p2": {"a"}}
    assert mean_reciprocal_rank(rankings, relevant) == 0.75


def test_rank_by_score_breaks_ties_by_id():
    assert rank_by_score({"b": 1.0, "a": 1.0, "c": 2.0}) == ["c", "a", "b"]


def test_random_baseline_is_exact_for_one_relevant_candidate():
    p_at_1, expected_rr = expected_random_metrics(["a", "b"], {"a"}, k=1)

    assert p_at_1 == 0.5
    assert expected_rr == 0.75


def test_random_baseline_uses_only_candidates_in_the_ranking():
    p_at_5, expected_rr = expected_random_metrics(["a", "b", "c"], {"a", "outside"}, k=5)

    assert p_at_5 == pytest.approx(0.2)
    assert expected_rr == pytest.approx(11 / 18)


def test_expected_random_full_metrics_agrees_with_expected_random_metrics():
    cids = ["a", "b", "c", "d", "e", "f"]
    rel = {"b", "e"}
    p3, _ = expected_random_metrics(cids, rel, k=3)
    p5, rr = expected_random_metrics(cids, rel, k=5)
    full = expected_random_full_metrics(cids, rel, ks=(3, 5))

    assert full["p@3"] == pytest.approx(p3)
    assert full["p@5"] == pytest.approx(p5)
    assert full["rr"] == pytest.approx(rr)
    assert full["roc_auc"] == pytest.approx(0.5)


def test_random_baseline_rejects_non_positive_k():
    with pytest.raises(ValueError, match="k must be positive"):
        expected_random_metrics(["a"], {"a"}, k=0)


def test_empty_and_incomplete_rankings_have_defined_metrics():
    assert precision_at_k([], {"a"}, k=3) == 0.0
    assert reciprocal_rank([], {"a"}) == 0.0
    assert mean_reciprocal_rank({}, {}) == 0.0
    assert expected_random_metrics([], {"a"}, k=3) == (0.0, 0.0)


def test_relevance_is_binary_membership_and_unknown_ids_are_ignored():
    assert precision_at_k(["a", "unknown", "b"], {"a", "b", "outside"}, k=3) == 2 / 3
    assert reciprocal_rank(["unknown", "b"], {"b", "outside"}) == 0.5
