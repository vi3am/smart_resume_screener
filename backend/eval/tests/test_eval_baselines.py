from app.services.scoring import DEFAULT_WEIGHTS
from eval.baselines import EQUAL_WEIGHTS, bm25_scores, posting_query_text, tfidf_scores


def test_equal_weights_are_balanced_and_leave_production_weights_untouched():
    assert set(EQUAL_WEIGHTS) == set(DEFAULT_WEIGHTS)
    assert all(weight == 0.25 for weight in EQUAL_WEIGHTS.values())
    assert DEFAULT_WEIGHTS == {"skills": 0.4, "experience": 0.2, "education": 0.1, "semantic": 0.3}


def test_bm25_and_tfidf_rank_matching_cv_above_unrelated_cv():
    posting = {
        "title": "Junior Backend Developer",
        "description": "Build Python REST APIs backed by PostgreSQL.",
        "required_skills": ["Python", "PostgreSQL", "REST API"],
    }
    cvs = {
        "backend": "Python developer building REST API endpoints and PostgreSQL queries.",
        "graphic": "Graphic designer creating print brochures in Adobe Photoshop.",
        "empty": "",
    }
    bm25 = bm25_scores(posting, cvs)
    tfidf = tfidf_scores(posting, cvs)

    assert bm25["backend"] > bm25["graphic"] >= bm25["empty"] == 0.0
    assert tfidf["backend"] > tfidf["graphic"] >= tfidf["empty"] == 0.0


def test_bm25_and_tfidf_handle_empty_inputs_and_minimal_postings():
    assert bm25_scores({"title": "Python"}, {}) == {}
    assert tfidf_scores({"title": "Python"}, {}) == {}
    assert bm25_scores({}, {"c1": "Python SQL"}) == {"c1": 0.0}
    assert tfidf_scores({}, {"c1": "Python SQL"}) == {"c1": 0.0}
    assert posting_query_text({"title": "Synthetic role"}) == "Synthetic role"
