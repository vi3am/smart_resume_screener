from datetime import date
import re
import zlib

import numpy as np
import pytest

from app.services.scoring import (
    DEFAULT_WEIGHTS,
    EXPERIENCE_RELEVANCE_FULL,
    EXPERIENCE_RELEVANCE_PARTIAL,
    education_score,
    experience_score,
    match_skills,
    score_cv,
    semantic_score,
    skills_score,
    split_sections,
)
from app.services import matcher


def fake_embed(texts):
    vecs = []
    for t in texts:
        v = np.zeros(64)
        for w in re.findall(r"[a-z]+", t.lower()):
            v[zlib.crc32(w.encode()) % 64] += 1.0
        vecs.append(v)
    return vecs


def test_skill_match_with_plural_and_missing():
    matched, missing = match_skills(["Kotlin", "REST API", "Git"],
                                    "Built apps in Kotlin using REST APIs.")
    assert matched == ["Kotlin", "REST API"] and missing == ["Git"]
    assert skills_score(matched, missing) == 66.67


def test_skill_aliases():
    matched, _ = match_skills(["PostgreSQL", "JavaScript"], "I use postgres and JS daily")
    assert matched == ["PostgreSQL", "JavaScript"]


def test_scoring_uses_reviewed_skills_instead_of_raw_text_for_skill_component():
    result = score_cv(
        {**POSTING, "required_skills": ["Python", "JavaScript"]},
        "Experience\nUsed Python professionally.",
        fields=FIELDS,
        embed=fake_embed,
        extracted_skills=["JS"],
    )
    assert result.skills == 50.0
    assert result.matched_skills == ["JavaScript"]
    assert result.missing_skills == ["Python"]


def test_skill_matching_is_case_insensitive_and_does_not_match_substrings():
    matched, missing = match_skills(
        ["Python", "Git", "Java"],
        "PYTHON is required; I use GitHub and JavaScript.",
    )
    assert matched == ["Python"]
    assert missing == ["Git", "Java"]


def test_skill_match_needs_whole_words():
    _, missing = match_skills(["Git"], "digital marketing")
    assert missing == ["Git"]


def test_unlisted_word_variants_do_not_count_as_dictionary_matches():
    matched, _ = match_skills(
        ["Graphic Design", "Marketing", "Scheduling"],
        "Senior Graphics Designer and marketer; schedules meetings",
    )
    assert matched == []


def test_variants_do_not_overmatch():
    _, missing = match_skills(["Excel", "Illustrator"], "excellent communication and illustration")
    assert missing == ["Excel", "Illustrator"]


def test_no_required_skills_scores_100():
    assert skills_score(*match_skills([], "anything")) == 100.0


def test_experience_score():
    assert experience_score(1, 2) == 50.0
    assert experience_score(3, 2) == 100.0
    assert experience_score(0, 0) == 100.0
    assert experience_score(-1, 2) == 0.0
    with pytest.raises(ValueError):
        experience_score(float("nan"), 2)


def test_education_score():
    assert education_score("bachelor", None, "associate") == 100.0
    assert education_score(None, "bachelor", "bachelor") == 70.0
    assert education_score("high_school", None, "associate") == 50.0
    assert education_score(None, None, "bachelor") == 0.0
    assert education_score("high_school", None, "high_school") == 100.0


def test_split_sections():
    text = "Summary\nAbout me line one is long enough\nSkills\nPython and SQL and git"
    assert len(split_sections(text)) == 2


def test_semantic_prefers_relevant_cv():
    job = "android kotlin mobile developer"
    relevant = "Experience\nBuilt android mobile apps with kotlin for clients"
    other = "Experience\nServed customers and managed the restaurant cashier desk daily"
    assert (semantic_score(job, relevant, fake_embed, k=1, lo=0.0, hi=1.0)
            > semantic_score(job, other, fake_embed, k=1, lo=0.0, hi=1.0))


def test_one_relevant_section_is_enough_for_top_k():
    job = "android kotlin mobile developer"
    mixed = ("Summary\nloves cooking and travel often\n"
             "Experience\nBuilt android mobile apps with kotlin")
    other = "Summary\nloves cooking and travel often\nExperience\nserved customers at the restaurant"
    assert (semantic_score(job, mixed, fake_embed, k=1, lo=0.0, hi=1.0)
            > semantic_score(job, other, fake_embed, k=1, lo=0.0, hi=1.0))


class WhitespaceTokenizer:
    def encode(self, text, add_special_tokens=False):
        assert add_special_tokens is False
        return text.split()

    def decode(self, tokens, **_kwargs):
        return " ".join(tokens)


def test_long_job_and_resume_text_are_split_without_token_truncation():
    tokenizer = WhitespaceTokenizer()
    embedded_texts = []

    def capture_embed(texts):
        embedded_texts.extend(texts)
        return fake_embed(texts)

    long_job = "role " + "requirement " * 12
    long_resume = "Experience\n" + "background " * 12 + "rareendingskill"
    semantic_score(
        long_job,
        long_resume,
        capture_embed,
        k=1,
        lo=0.0,
        hi=1.0,
        tokenizer=tokenizer,
        max_tokens=5,
    )

    assert embedded_texts
    assert all(len(tokenizer.encode(text)) <= 5 for text in embedded_texts)
    assert "rareendingskill" in " ".join(embedded_texts)
    assert "requirement" in " ".join(embedded_texts)


POSTING = {"title": "Dev", "description": "x", "required_skills": ["Kotlin", "Git"],
           "min_years_experience": 2, "min_education_level": "associate"}
FIELDS = {"years_experience": 3.0, "education_level": "bachelor", "education_in_progress": None}


def test_overall_is_weighted_average():
    r = score_cv(POSTING, "I know Kotlin", fields=FIELDS, embed=fake_embed,
                weights={"skills": 0.5, "experience": 0.5, "education": 0.0, "semantic": 0.0})
    assert (r.skills, r.experience, r.education) == (50.0, 100.0, 100.0)
    assert r.overall == 75.0
    assert r.matched_skills == ["Kotlin"] and r.missing_skills == ["Git"]


def test_default_scoring_formula_is_normalized_and_components_are_percentages():
    assert DEFAULT_WEIGHTS == {
        "skills": 0.4,
        "experience": 0.2,
        "education": 0.1,
        "semantic": 0.3,
    }
    assert sum(DEFAULT_WEIGHTS.values()) == 1.0
    result = score_cv(POSTING, "I know Kotlin", fields=FIELDS, embed=fake_embed)
    assert all(0 <= score <= 100 for score in (
        result.skills,
        result.experience,
        result.education,
        result.semantic,
        result.overall,
    ))
    expected = (
        0.40 * result.skills
        + 0.20 * result.experience
        + 0.10 * result.education
        + 0.30 * result.semantic
    )
    assert result.overall == round(expected, 2)


def test_missing_experience_and_education_are_scored_as_zero_when_required():
    result = score_cv(
        POSTING,
        "A resume with no dated work history or education section.",
        fields={
            "years_experience": None,
            "education_level": None,
            "education_in_progress": None,
        },
        embed=fake_embed,
    )
    assert result.experience == 0.0
    assert result.education == 0.0
    assert all(0 <= value <= 100 for value in (
        result.skills, result.experience, result.education, result.semantic, result.overall
    ))


def test_identical_inputs_produce_identical_scores():
    first = score_cv(POSTING, "I know Kotlin", fields=FIELDS, embed=fake_embed)
    second = score_cv(POSTING, "I know Kotlin", fields=FIELDS, embed=fake_embed)
    assert first.as_dict() == second.as_dict()


def test_legacy_semantic_score_stays_within_percentage_bounds(monkeypatch):
    class OppositeEmbedder:
        def encode(self, texts):
            second = [-1.0, 0.0] if texts[1] == "opposite" else [1.0, 0.0]
            return np.asarray([[1.0, 0.0], second])

    monkeypatch.setattr(matcher, "get_model", lambda: OppositeEmbedder())
    assert matcher.score_resume("job", "opposite") == 0.0
    assert matcher.score_resume("job", "same") == 100.0


def test_preferred_skills_are_not_mistaken_for_required_skills():
    posting = {
        **POSTING,
        "required_skills": ["Kotlin", "Git"],
        "preferred_skills": ["Rust"],
    }

    result = score_cv(posting, "I know Kotlin", fields=FIELDS, embed=fake_embed)

    assert result.skills == 50.0
    assert result.matched_skills == ["Kotlin"]
    assert result.missing_skills == ["Git"]


def test_bad_weights_are_rejected():
    with pytest.raises(ValueError):
        score_cv(POSTING, "x", fields=FIELDS, embed=fake_embed, weights={"skills": 1.0})


@pytest.mark.parametrize(
    "weights",
    [
        {"skills": 0.5, "experience": 0.5, "education": 0.0, "semantic": 0.1},
        {"skills": float("nan"), "experience": 0.2, "education": 0.1, "semantic": 0.3},
    ],
)
def test_weights_must_be_finite_and_sum_to_100_percent(weights):
    with pytest.raises(ValueError):
        score_cv(POSTING, "x", fields=FIELDS, embed=fake_embed, weights=weights)


def test_empty_weight_configuration_is_rejected():
    with pytest.raises(ValueError):
        score_cv(POSTING, "x", fields=FIELDS, embed=fake_embed, weights={})


def _unit_vec(cos_to_axis0: float) -> np.ndarray:
    cos_val = max(-1.0, min(1.0, cos_to_axis0))
    return np.asarray([cos_val, np.sqrt(max(0.0, 1.0 - cos_val * cos_val)), 0.0], dtype=float)


def _role_similarity_embedder(role_cosines: list[tuple[str, float]]):
    def embed(texts):
        vecs = []
        for text in texts:
            matched_cos = None
            for needle, cos_val in role_cosines:
                if needle in text:
                    matched_cos = cos_val
                    break
            if matched_cos is None:
                vecs.append(np.asarray([1.0, 0.0, 0.0], dtype=float))
            else:
                vecs.append(_unit_vec(matched_cos))
        return vecs

    return embed


def test_experience_excludes_unrelated_career_changer_tenure():
    posting = {
        "title": "Junior Backend Developer",
        "description": "Build Python REST APIs and PostgreSQL services.",
        "required_skills": ["Python", "PostgreSQL"],
        "min_years_experience": 2,
        "min_education_level": "bachelor",
    }
    cv = (
        "EXPERIENCE\n"
        "Junior Backend Developer — Meadowlark\n"
        "Jan 2025 – Jan 2026\n"
        "- Built Python FastAPI endpoints and PostgreSQL queries.\n"
        "High School History Teacher — Eastgate\n"
        "Jan 2018 – Jan 2024\n"
        "- Taught world history and graded student essays.\n"
    )
    embed = _role_similarity_embedder([
        ("Meadowlark", 0.72),
        ("History Teacher", 0.05),
    ])
    result = score_cv(posting, cv, embed=embed, as_of=date(2026, 10, 18))
    assert result.relevant_experience_years == 1.0
    assert result.experience == 50.0


def test_unrelated_senior_experience_scores_zero_relevant_years():
    posting = {
        "title": "Frontend Developer",
        "description": "Build accessible React and TypeScript interfaces.",
        "required_skills": ["React", "TypeScript"],
        "min_years_experience": 2,
        "min_education_level": "associate",
    }
    cv = (
        "WORK HISTORY\n"
        "Senior Systems Administrator — Juniper Telecom\n"
        "Jan 2015 – Jan 2025\n"
        "- Administered Windows servers, printers, and Active Directory.\n"
    )
    embed = _role_similarity_embedder([("Systems Administrator", 0.12)])
    result = score_cv(posting, cv, embed=embed, as_of=date(2026, 10, 18))
    assert result.relevant_experience_years == 0.0
    assert result.experience == 0.0


def test_partial_relevant_experience_gets_half_credit_and_merges_overlaps():
    posting = {
        "title": "Data Analyst",
        "description": "Analyze SQL datasets and dashboards.",
        "required_skills": ["SQL", "Python"],
        "min_years_experience": 3,
        "min_education_level": "bachelor",
    }
    # Full match: Jan 2024 - Jan 2025 (12m)
    # Partial match: Jul 2024 - Jul 2026 (24m total, 6m overlaps full -> 18m extra * 0.5 = 9m)
    # Total relevant = (12 + 9) / 12 = 1.75 -> 1.8 yrs
    cv = (
        "EXPERIENCE\n"
        "Data Analyst — Brightleaf\n"
        "Jan 2024 – Jan 2025\n"
        "- Built SQL reports and dashboards.\n"
        "QA Automation Analyst — Juniper\n"
        "Jul 2024 – Jul 2026\n"
        "- Queried SQL test fixtures and automated checks.\n"
    )
    partial_cos = (EXPERIENCE_RELEVANCE_PARTIAL + EXPERIENCE_RELEVANCE_FULL) / 2
    embed = _role_similarity_embedder([
        ("Brightleaf", 0.65),
        ("Juniper", partial_cos),
    ])
    result = score_cv(posting, cv, embed=embed, as_of=date(2026, 10, 18))
    assert result.relevant_experience_years == 1.8
    assert result.experience == 60.0


def test_bare_date_cv_falls_back_to_fields_years_experience():
    cv = "Experience\n2022 - 2024\nSkills\nKotlin"
    result = score_cv(
        POSTING,
        cv,
        fields={"years_experience": 2.0, "education_level": "bachelor", "education_in_progress": None},
        embed=fake_embed,
        as_of=date(2026, 10, 18),
    )
    assert result.relevant_experience_years == 2.0
    assert result.experience == 100.0


def test_education_score_handles_unknown_candidate_levels_safely():
    assert education_score("unknown_level", "bad_progress", "bachelor") == 0.0


def test_utc_as_of_date_handles_offsets_naive_and_none():
    from datetime import datetime, timedelta, timezone
    from app.services.scoring_runs import _normalize_utc_timestamp, _parse_warnings_from_parsed, _utc_as_of_date

    # 2026-12-10 01:30 UTC+7 == 2026-12-09 18:30 UTC (date shifts across midnight!)
    phnom_penh_tz = timezone(timedelta(hours=7))
    aware_plus7 = datetime(2026, 12, 10, 1, 30, tzinfo=phnom_penh_tz)
    assert _normalize_utc_timestamp(aware_plus7) == datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)
    assert _utc_as_of_date(aware_plus7) == date(2026, 12, 9)

    # 2026-12-09 22:00 UTC-5 == 2026-12-10 03:00 UTC
    us_east_tz = timezone(timedelta(hours=-5))
    aware_minus5 = datetime(2026, 12, 9, 22, 0, tzinfo=us_east_tz)
    assert _utc_as_of_date(aware_minus5) == date(2026, 12, 10)

    # Naive datetime treated consistently as UTC
    naive = datetime(2026, 12, 9, 23, 59)
    assert _normalize_utc_timestamp(naive) == datetime(2026, 12, 9, 23, 59, tzinfo=timezone.utc)
    assert _utc_as_of_date(naive) == date(2026, 12, 9)
    assert isinstance(_utc_as_of_date(None), date)

    # parse_warnings extractor ignores non-strings and blanks safely
    assert _parse_warnings_from_parsed({"parse_warnings": ["  Sparse text  ", "", None, 123]}) == [
        "Sparse text"
    ]
    assert _parse_warnings_from_parsed({"parse_warnings": "invalid"}) == []
    assert _parse_warnings_from_parsed({}) == []
