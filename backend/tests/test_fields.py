import pytest
from datetime import date

from app.services.fields import (
    education_levels,
    extract_experience_entries,
    has_future_only_experience_dates,
    years_of_experience,
)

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


@pytest.mark.parametrize(
    "text",
    [
        "Education\nBA (Hons) Architecture",
        "Education\nB.A. (Hons) History",
        "Education\nBA Hons Design",
        "Education\nBS (Honors) Physics",
        "Education\nBArch, Architecture",
        "Education\nB.Arch. Architecture",
        "Education\nBFA Graphic Design",
        "Education\nB.F.A. Fine Arts",
    ],
)
def test_education_recognizes_honours_and_architecture_bachelor_degrees(text):
    assert education_levels(text) == ("bachelor", None)


@pytest.mark.parametrize(
    "text",
    [
        "Education\nMA (Hons) Economics",
        "Education\nMS (Hons) Mathematics",
        "Education\nMArch Architecture",
        "Education\nM.Arch. Urban Design",
        "Education\nM.F.A. Design",
        "Education\nLL.M. Corporate Law",
    ],
)
def test_education_recognizes_honours_and_specialized_master_degrees(text):
    assert education_levels(text) == ("master", None)


@pytest.mark.parametrize(
    "text",
    [
        "Education\nDPhil Computer Science",
        "Education\nD.Phil. Physics",
        "Education\nEdD Educational Leadership",
        "Education\nEd.D. Higher Education",
    ],
)
def test_education_recognizes_dphil_and_edd_doctorates(text):
    assert education_levels(text) == ("phd", None)


def test_march_mfa_llm_and_projects_heading_do_not_trigger_false_education():
    assert education_levels(
        "Experience\nMARCH 2023 - Present\nBuilt MFA authentication and LLM agents."
    ) == (None, None)
    assert education_levels(
        "Education\n"
        "BA (Hons) Architecture\n"
        "University of Manchester | 2014 – 2018\n"
        "PROJECTS AND ACHIEVEMENTS\n"
        "Ongoing community hub (Present)"
    ) == ("bachelor", None)


def test_same_year_hyphenated_spaced_and_stacked_experience_dates():
    assert yrs("Work Experience\nIntern\nJul – Nov 2025\nBuilt APIs") == 0.3
    assert yrs("Work Experience\nIntern\nJan – Jun 2022\nWorked on UI") == 0.4
    assert yrs("Work Experience\nCoordinator\nApr - Dec 2021\nRan operations") == 0.7

    stacked_text = (
        "E X P E R I E N C E :\n"
        "J u l y - 2 0 2 5 English Trainer\n"
        "- Australian Center For Education\n"
        "Pr e s e n t - Facilitated English workshops.\n"
        "J a n 2 0 2 4\n"
        "-\n"
        "J u l y 2 0 2 4 Teacher Assistant\n"
        "E D U C A T I O N :\n"
        "Bachelor Degree of English (B.Ed)\n"
        "Institute of Foreign Languages\n"
        "Royal University of Phnom Penh\n"
        "2 0 2 3 - Pr e s e n t\n"
        "L A N G U A G E :\n"
        "English, Khmer\n"
    )
    entries = extract_experience_entries(stacked_text, as_of=NOW)
    assert len(entries) == 2
    assert "English Trainer" in entries[0].text
    assert years_of_experience(stacked_text, as_of=NOW) == 1.8
    assert education_levels(stacked_text) == (None, "bachelor")
    assert has_future_only_experience_dates("Experience\n2040 - 2043", as_of=NOW) is True
    assert has_future_only_experience_dates(stacked_text, as_of=NOW) is False


def test_bare_ba_and_bs_with_field_work_inside_explicit_education_only():
    assert education_levels("Education\nBachelor of Marketing\nBA Sales and Commerce") == (
        "bachelor",
        None,
    )
    assert education_levels("Education\nBA Sales and Commerce") == ("bachelor", None)
    assert education_levels("Education\nBS Computer Science") == ("bachelor", None)
    assert education_levels("Experience\nLed BA Sales and BS Strategy initiatives.") == (
        None,
        None,
    )


def test_greta_style_dual_tab_skill_heading_and_explicit_master_bachelor():
    text = (
        "Education\n"
        "Master | BORCELLE UNIVERSITY\n"
        "2013 - 2016\n"
        "Bachelor | BORCELLE UNIVERSITY\n"
        "2010 - 2013\n"
        "Soft skills\tHard skills\n"
        "Bachelor of Laws (In Progress)\n"
        "Work experience\n"
        "Marketing Manager | 2020 - 2021\n"
    )
    assert education_levels(text) == ("master", None)
    assert yrs(text) == 1.0
    assert education_levels("Experience\nMaster | 2018 - 2020") == (None, None)


def test_domain_prefixed_experience_headings_wrapped_present_and_combined_edu_headings():
    assert yrs(
        "Clinical Experience\n"
        "Registered Nurse | St Colman | Sep 2025 - Present\n"
        "Education\n"
        "BSc (Hons) Nursing\n"
    ) == 1.1
    assert yrs(
        "Teaching Experience\n"
        "Teaching Intern | Riverside | Sep 2025 - Jun 2026\n"
        "Volunteer Tutor | Mekong | Jan 2025 - Jun 2025\n"
    ) == 1.2
    assert yrs(
        "OPERATIONAL EXPERIENCE\n"
        "Supply Chain Officer\n"
        "Gulfstone Building Materials LLC | Dubai | Jan 2025 –\n"
        "Present\n"
        "- Process 200+ purchase orders.\n"
        "Procurement Assistant | Mar 2024 - Dec 2024\n"
    ) == 2.5
    # Non-work or prose 'experience' headings must stay excluded
    assert yrs("Volunteer Experience\nMentor | Jan 2020 - Jan 2022") == 0.0
    assert yrs("Summary\n5 years of experience\n2020 - 2024") == 0.0
    assert education_levels(
        "EXPERIENCE\tSenior Architect | Mar 2024 - Present\n"
        "EDUCATION AND CERTIFICATIONS\n"
        "BEng Civil Engineering\n"
        "AutoCAD Certified User, 2025\n"
        "Projects and Placements\n"
        "Ongoing ward audit (Present)\n"
    ) == ("bachelor", None)
    assert yrs("EXPERIENCE\tSenior Architect | Jan 2024 - Present") == 2.8


def test_wrapped_end_year_ranges_ma_ms_mcom_and_guest_experience_heading_guard():
    assert yrs(
        "Work Experience\n"
        "Backend Development Intern | Bluehaven Digital | May 2025–Aug\n"
        "2025\n"
        "- Built FastAPI endpoints.\n"
    ) == 0.2
    assert yrs(
        "Work Experience\n"
        "PHP Developer | Harborline | October 2019 – March\n"
        "2022\n"
        "Junior Frontend Developer | Cedarline | July 2023–February\n"
        "2024\n"
    ) == 3.0

    assert education_levels("EDUCATION\nMA Human Resource Management\nAshford University, 2013") == (
        "master",
        None,
    )
    assert education_levels("EDUCATION\nMS Computer Science\nState University, 2020") == (
        "master",
        None,
    )
    assert education_levels("EDUCATION\nMCom Finance\nCity University, 2019") == ("master", None)
    assert education_levels("EDUCATION\nMS Word certificate, 2023") == (None, None)

    assert education_levels("PROJECTS AND EDUCATION\nBSc Finance, 2022") == ("bachelor", None)
    assert yrs(
        "EXPERIENCE\n"
        "Operations Manager | 2020 - 2022\n"
        "SKILLS\n"
        "Guest experience\n"
        "Customer experience\n"
        "2010 - 2015\n"
    ) == 2.0


def test_unicode_nbsp_ligatures_and_khmer_normalization():
    from app.services.fields import normalize_resume_text

    raw = (
        "WORK\u00a0EXPERIENCE\n"
        "Senior\u00a0Engineer | \ufb01nance & work\ufb02ow systems | 2020 - 2024\n"
        "SKILLS\n"
        "ភាសាខ្មែរ, Python, FastAPI\n"
        "EDUCATION\n"
        "BSc Computer Science\n"
    )
    normalized = normalize_resume_text(raw)
    assert "WORK EXPERIENCE" in normalized
    assert "finance & workflow" in normalized
    assert "ភាសាខ្មែរ" in normalized
    assert "word" not in normalize_resume_text("hello\u00a0world").replace(" ", "") or "hello world" in normalize_resume_text("hello\u00a0world")
    assert yrs(raw) == 4.0
    assert education_levels(raw, as_of=NOW) == ("bachelor", None)


def test_experience_date_boundaries_current_month_same_year_and_invalid_ranges():
    # Current month start (Oct 2026 == NOW): not treated as future placeholder
    assert yrs("Experience\nIntern | Oct 2026 - Present") == 0.1
    assert has_future_only_experience_dates("Experience\nIntern | Oct 2026 - Present", as_of=NOW) is False

    # Future month start (Nov 2026 > NOW): still excluded as future
    assert yrs("Experience\nFuture Lead | Nov 2026 - Present") == 0.0
    assert has_future_only_experience_dates("Experience\nFuture Lead | Nov 2026 - Present", as_of=NOW) is True

    # Same-year range (2022 - 2022) and same-month range (Mar 2022 - Mar 2022)
    assert yrs("Experience\nContractor | 2022 - 2022") == 0.5
    assert yrs("Experience\nSprint Consultant | Mar 2022 - Mar 2022") == 0.1
    # Overlapping same-year + multi-year range merges cleanly without double counting
    assert yrs("Experience\nContractor | 2022 - 2022\nFull Time | 2021 - 2023") == 2.0

    # Invalid reversed date range safely ignored
    assert yrs("Experience\nAnalyst | 2024 - 2022") == 0.0


def test_education_precision_false_positives_future_graduation_and_no_present_bleed():
    # Software/location names inside Education & Certifications must not become Master degrees
    false_pos = (
        "EDUCATION AND CERTIFICATIONS\n"
        "MS Copilot Fundamentals Certification, 2025\n"
        "Data Analyst Seminar — Boston, MA, 2024\n"
        "MA Boston Bootcamp Certificate, 2023\n"
    )
    assert education_levels(false_pos, as_of=NOW) == (None, None)

    # Legitimate MA / MS degrees still recognized
    assert education_levels("EDUCATION\nMS Computer Science\nMIT, 2021", as_of=NOW) == ("master", None)
    assert education_levels("EDUCATION\nMA Economics\nUniversity of Toronto, 2020", as_of=NOW) == ("master", None)

    # Future graduation year (without the word "Expected") must be treated as in_progress
    assert education_levels(
        "EDUCATION\nBachelor of Science in Computer Science\nSep 2024 - Jun 2028",
        as_of=NOW,
    ) == (None, "bachelor")
    assert education_levels(
        "EDUCATION\nHigh School Diploma, 2022\nBachelor of Science in Data Science — Expected 2028",
        as_of=NOW,
    ) == ("high_school", "bachelor")

    # Headingless CV: "Present" on an adjacent work experience line must NOT bleed into completed degree
    headingless = (
        "Alex Rivera\n"
        "Bachelor of Science in Information Technology, 2020\n"
        "Senior Backend Engineer | Acme Corp | Jan 2022 - Present\n"
    )
    assert education_levels(headingless, as_of=NOW) == ("bachelor", None)




