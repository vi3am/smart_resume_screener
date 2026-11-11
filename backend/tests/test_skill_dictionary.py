import pytest

from app.schemas.resume import ResumeSkillsUpdate
from app.services.skill_dictionary import extract_skills, normalize_skill_list


def test_aliases_are_canonicalized_case_insensitively_and_deduplicated():
    assert normalize_skill_list([" js ", "JavaScript", "POSTGRES", "PostgreSQL"]) == [
        "JavaScript",
        "PostgreSQL",
    ]


def test_dictionary_uses_whole_terms_and_ignores_generic_soft_skills_in_prose():
    skills = extract_skills(
        "Experience\nBuilt JavaScript tools and used GitHub daily. "
        "Communication with stakeholders was important."
    )
    assert skills == ["JavaScript"]


def test_skill_section_accepts_custom_terms_and_normalizes_known_aliases():
    skills = extract_skills(
        "Technical Skills\njs, JavaScript, PostgreSQL, Cloud Security\nEducation\nBSc"
    )
    assert skills == ["JavaScript", "PostgreSQL", "Cloud Security"]


def test_skill_section_stops_at_resume_section_headings():
    assert extract_skills(
        "Skills\nPython\nProfessional Summary\nCloud Security"
    ) == ["Python"]


def test_skill_update_accepts_empty_list_and_rejects_invalid_entries():
    assert ResumeSkillsUpdate(skills=[]).skills == []
    assert ResumeSkillsUpdate(skills=["JS", " JavaScript "]).skills == ["JavaScript"]
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=[" "])
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=["x" * 81])
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=["Python"] * 51)
