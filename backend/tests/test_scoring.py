import re
import zlib

import numpy as np
import pytest

from app.services.scoring import (
    DEFAULT_WEIGHTS, education_score, experience_score, match_skills, score_cv,
    semantic_score, skills_score, split_sections,
)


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