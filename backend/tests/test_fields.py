import pytest
from datetime import date

from app.services.fields import education_levels, extract_experience_entries, years_of_experience

NOW = date(2026, 10, 18)


def yrs(text):
    return years_of_experience(text, as_of=NOW)


def test_months_are_counted():
    assert yrs("Experience\nJan 2024 - July 2024") == 0.5


def test_year_only_range():
    assert yrs("Work Experience\nDeveloper\n2022 - 2024") == 2.0


def test_present_uses_as_of_date():
    assert yrs("Experience\nOct 2025 - Present") == 1.0


def test_overlapping_jobs_are_merged():
    assert yrs("Experience\n2020 - 2023\n2022 - 2024") == 4.0


def test_education_dates_are_not_experience():
    text = "Education\nBachelor of Arts\n2019 - 2023\nWork Experience\nDeveloper\n2023 - 2025"
    assert yrs(text) == 2.0


def test_future_dates_are_ignored():
    assert yrs("Experience\n2040 - 2043") == 0.0


def test_cv_without_headings_uses_all_non_education_lines():
    assert yrs("Designer 2018 - 2020") == 2.0
    assert yrs("University of Arts 2018 - 2022") == 0.0


def test_headings_but_no_experience_section_gives_zero():
    assert yrs("Skills\nPython\n2018 - 2020") == 0.0


def test_in_progress_degree_is_reported_separately():
    text = ("Associate Degree, Software Development — IT STEP Cambodia 2024 – Present\n"
            "Baccalaureate Degree — Cheasimsamaki High School 2017 – 2023")
    assert education_levels(text) == ("high_school", "associate")


def test_in_progress_bachelor():
    assert education_levels("Bachelor's Degree, Economics (In Progress)") == (None, "bachelor")


def test_scrum_master_is_not_a_degree():
    assert education_levels("Scrum Master") == (None, None)


def test_standalone_level_lines():
    text = ("Master\n2013 - 2016 | BORCELLE UNIVERSITY\n"
            "Bachelor\n2010 - 2013 | BORCELLE UNIVERSITY\nHigh School Diploma")
    assert education_levels(text) == ("master", None)


def test_masters_in():
    assert education_levels("Masters in Product Design\nBA in Product Design") == ("master", None)


def test_education_ignores_degree_like_phrases_outside_education_section():
    text = (
        "Professional Summary\n"
        "Master of customer experience with a Bachelor of Arts degree.\n"
        "Education\n"
        "Bachelor of Arts, Communications\n"
        "Work Experience\n"
        "Master of Ceremonies at community events."
    )

    assert education_levels(text) == ("bachelor", None)


def test_education_section_still_reports_completed_and_in_progress_degrees():
    text = (
        "Experience\n"
        "Master of Customer Experience\n"
        "Education\n"
        "High School Diploma\n"
        "Bachelor's Degree — Expected 2027\n"
        "Skills\n"
        "Master of Arts"
    )

    assert education_levels(text) == ("high_school", "bachelor")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Education\nGraduated as Valedictorian, 2022", (None, None)),
        ("Education\nWorked as teaching assistant\nHigh School Diploma", ("high_school", None)),
        ("Experience\nServed as lead developer using MS Office", (None, None)),
        ("Education\nMS Word certificate, 2023", (None, None)),
        ("Skills\nMS Office, MS Word, MS Excel, MS SQL Server", (None, None)),
        ("Education\nCompleted coursework in MS, 2021", (None, None)),
        ("Education\nJackson, MS — High School Diploma", ("high_school", None)),
        ("Education\n50 ms latency benchmark as a student", (None, None)),
        ("Education\nMs. Jane Doe, Advisor", (None, None)),
        ("Education\nSubmitted A.S.A.P. to N.A.S.A. program", (None, None)),
        ("Education\nNo programming work described in web labs", (None, None)),
        ("S U M M A R Y\nSoftware engineer", (None, None)),
    ],
)
def test_education_rejects_common_word_and_acronym_false_positives(text, expected):
    assert education_levels(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Education\nAssociate Degree in Software Development",
        "Education\nAssociate's Degree, Computer Science",
        "Education\nAssociate of Science in Information Technology",
        "Education\nAssociate of Arts in Business",
        "Education\nAssociate of Applied Science in Cybersecurity",
        "Education\nAssociate Diploma in Web Development",
        "Education\nHigher National Diploma in Computing",
        "Education\nHND in Software Engineering",
        "Education\nA.S. in Computer Science",
        "Education\nA.A. in Business Administration",
        "Education\nA.A.S. in Network Technology",
        "Education\nAS in Computer Science",
        "Education\nAA in Liberal Arts",
        "Education\nAAS in Information Technology",
        "Education\nAS Degree, Computer Science",
    ],
)
def test_education_recognizes_legitimate_associate_degrees(text):
    assert education_levels(text) == ("associate", None)


@pytest.mark.parametrize(
    "text",
    [
        "Education\nMaster of Science in Computer Science",
        "Education\nMaster's Degree in Data Science",
        "Education\nMaster of Arts in Economics",
        "Education\nMasters in Software Engineering",
        "Education\nM.S. in Computer Science",
        "Education\nM.S. Computer Science, State University",
        "Education\nM.S., Data Science",
        "Education\nMS in Computer Science",
        "Education\nMS of Data Science",
        "Education\nMS Degree in Information Systems",
        "Education\nM.A. in Economics",
        "Education\nMA in Design",
        "Education\nMSc in Artificial Intelligence",
        "Education\nM.Sc. in Machine Learning",
        "Education\nMBA, Business Administration",
        "Education\nM.B.A., Finance",
        "Education\nMEng in Electrical Engineering",
        "Education\nM.Tech in Information Technology",
        "Education\nM.Ed. in Curriculum Design",
        "Education\nM.Phil. in Statistics",
    ],
)
def test_education_recognizes_legitimate_master_degrees(text):
    assert education_levels(text) == ("master", None)


def test_extract_experience_entries_segments_multi_role_formats_and_ignores_bullet_dates():
    text = (
        "EXPERIENCE\n"
        "Junior Backend Contract Developer — Meadowlark EduTech\n"
        "November 2025 – Present\n"
        "- Built Python FastAPI REST APIs and PostgreSQL migrations.\n"
        "High School History Teacher — Eastgate Public Schools\n"
        "August 2018 – June 2024\n"
        "- Graded essays prior to 2024 – 2025 retraining break.\n"
        "QA Analyst — Northbeam | Jan 2017 - Dec 2017\n"
        "- Tested release builds.\n"
    )
    entries = extract_experience_entries(text, as_of=NOW)
    assert len(entries) == 3

    assert "Junior Backend Contract Developer" in entries[0].text
    assert "FastAPI" in entries[0].text
    assert "History Teacher" not in entries[0].text
    assert entries[0].start_month == 2025 * 12 + 11
    assert entries[0].end_month == 2026 * 12 + 10

    assert "High School History Teacher" in entries[1].text
    assert "Meadowlark" not in entries[1].text
    assert "QA Analyst" not in entries[1].text
    assert entries[1].start_month == 2018 * 12 + 8
    assert entries[1].end_month == 2024 * 12 + 6

    assert "QA Analyst" in entries[2].text
    assert "Tested release builds" in entries[2].text
    assert entries[2].start_month == 2017 * 12 + 1
    assert entries[2].end_month == 2017 * 12 + 12


def test_extract_experience_entries_bare_date_yields_empty_text_and_skips_future():
    entries = extract_experience_entries("Experience\n2022 - 2024\n2040 - 2042", as_of=NOW)
    assert len(entries) == 1
    assert entries[0].text == ""
    assert entries[0].start_month == 2022 * 12 + 1
    assert entries[0].end_month == 2024 * 12 + 1


def test_non_month_words_before_year_are_not_parsed_as_months():
    assert yrs("Experience\nJunior 2021 - 2023") == 2.0
    assert yrs("Experience\nMarketing 2020 - 2023") == 3.0
    assert yrs("Experience\nJun 2021 - Jul 2023") == 2.1


def test_preceding_in_progress_date_does_not_bleed_into_completed_degree():
    assert education_levels("Education\n2023 - Present\nBachelor of Science") == (None, "bachelor")
    assert education_levels(
        "Education\nAssociate Degree\n2024 - Present\nHigh School Diploma\n2017 - 2023"
    ) == ("high_school", "associate")


def test_numeric_iso_dates_experience_headings_short_titles_and_vocational_diploma():
    assert yrs("Relevant Experience\n01/2021 - 06/2024\nDeveloper") == 3.4
    assert yrs("Technical Experience\n2021-01 - 2024-06\nEngineer") == 3.4
    assert yrs("Relevant Experience\n2025-10 - Present\nSRE") == 1.0

    entries = extract_experience_entries(
        "Technical Experience\nCo-Founder\nCTO 2022 - 2024\nBuilt systems",
        as_of=NOW,
    )
    assert len(entries) == 1
    assert entries[0].text.startswith("CTO")
    assert "Co-Founder" not in entries[0].text

    assert education_levels("Education\nVocational Diploma in Graphic Design") == ("associate", None)


def test_career_breaks_and_sabbaticals_are_excluded_without_corrupting_adjacent_roles():
    text = (
        "EXPERIENCE\n"
        "Backend Developer - Birchwood Software\n"
        "February 2024 - Present\n"
        "- Built Python REST APIs and parental leave tracking workflows.\n\n"
        "(Sabbatical: June 2019 - January 2020, professional leadership leave.)\n\n"
        "Career Break\n"
        "June 2018 - December 2018\n\n"
        "Junior Support Clerk - Oakridge Office\n"
        "March 2017 - May 2018\n"
        "- Maintained printed filing cabinets.\n"
    )
    entries = extract_experience_entries(text, as_of=NOW)
    assert len(entries) == 2
    assert "Backend Developer" in entries[0].text
    assert "Sabbatical" not in entries[0].text
    assert "Career Break" not in entries[0].text
    assert "Junior Support Clerk" in entries[1].text
    assert years_of_experience(text, as_of=NOW) == 3.8

