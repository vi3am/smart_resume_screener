from datetime import date

import pytest
from docx import Document

from app.schemas.resume import ParsedResumeData
from app.services import parser
from app.services.fields import education_levels, years_of_experience
from app.services.parser import (
    WARNING_EXPERIENCE_DATES_IN_FUTURE,
    WARNING_EXPERIENCE_DATES_UNPARSED,
    WARNING_NO_SKILLS,
    WARNING_NO_STRUCTURED_FIELDS,
    extract_text,
    is_title_or_upper_case,
    parse_resume,
    reconcile_parse_warnings_after_skill_review,
)
from app.services.scan_check import UNREADABLE_RESUME_MESSAGE, UnreadableResumeError


def test_docx_upload_extracts_skills_from_tables(tmp_path):
    document = Document()
    document.add_paragraph("Skills")
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "Kubernetes"
    table.cell(1, 0).text = "Stakeholder Management"
    document.add_paragraph("Experience")
    path = tmp_path / "resume.docx"
    document.save(path)

    parsed = parse_resume(extract_text(str(path)))

    assert parsed["skills"] == ["Kubernetes", "Stakeholder Management"]


def test_empty_docx_fails_as_unreadable(tmp_path):
    path = tmp_path / "empty.docx"
    Document().save(path)

    with pytest.raises(UnreadableResumeError) as error:
        extract_text(str(path))
    assert str(error.value) == UNREADABLE_RESUME_MESSAGE


def test_parser_extracts_column_skills_and_education_from_cv():
    parsed = parse_resume(
        "Harper Russo\n"
        "Skills & Expertise\n"
        "Web Design\tDesign Thinking\tWireframe Creation\tFront End Coding\t"
        "Backend Tech\tProblem-Solving\tComputer Literacy\t"
        "Project Management Tools\tStrong Communication\n"
        "Education\n"
        "Bachelor of Arts"
    )

    assert parsed["skills"] == [
        "Web Design",
        "Design Thinking",
        "Wireframe Creation",
        "Front End Coding",
        "Backend Tech",
        "Problem Solving",
        "Computer Literacy",
        "Project Management Tools",
        "Strong Communication",
    ]
    assert parsed["education_level"] == "bachelor"


def test_parser_keeps_unlisted_skills_when_known_skills_are_present():
    parsed = parse_resume(
        "Skills\nPython\nCybersecurity\nStakeholder Management\nExcel\n"
        "Education\nBSc in Information Technology"
    )

    assert parsed["skills"] == [
        "Python",
        "Cybersecurity",
        "Stakeholder Management",
        "Excel",
    ]
    assert parsed["education_level"] == "bachelor"


def test_parser_extracts_inline_technical_skills_heading():
    parsed = parse_resume(
        "Technical Skills: Python, Kubernetes, Go\n"
        "Experience\nBackend Engineer\n"
    )

    assert parsed["skills"] == ["Python", "Kubernetes", "Go"]


def test_parser_stops_skills_at_professional_experience_heading():
    parsed = parse_resume(
        "Skills\nPython\nCybersecurity\n"
        "Professional Experience\n"
        "Security Analyst — investigated incidents\n"
    )

    assert parsed["skills"] == ["Python", "Cybersecurity"]


def test_parser_filters_prose_and_placeholder_text_from_skill_sections():
    parsed = parse_resume(
        "Skills\n"
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit.\n"
        "Project Management\n"
        "Developed integrated strategy across digital and offline channels.\n"
        "About me\n"
        "Created a game-based learning activity."
    )

    assert parsed["skills"] == ["Project Management"]


def test_parser_splits_bullet_separated_skill_items():
    parsed = parse_resume(
        "Skills\n"
        "Customer Service • Sales & Product Recommendations • Beauty Advising • "
        "Content Creation"
    )

    assert parsed["skills"] == [
        "Customer Service",
        "Sales & Product Recommendations",
        "Beauty Advising",
        "Content Creation",
    ]


def test_parser_does_not_read_year_range_as_phone_number():
    parsed = parse_resume(
        "Alex Morgan\n"
        "Experience\n"
        "2022 - 2035\n"
        "Phone: +1 (202) 555-0142"
    )

    assert parsed["phone"] == "+1 (202) 555-0142"


def test_missing_contact_and_skills_remain_empty_without_failing_parse():
    parsed = parse_resume("Experience\nWorked on general office projects.")

    assert parsed["name"] is None
    assert parsed["email"] is None
    assert parsed["phone"] is None
    assert parsed["skills"] == []


def test_education_recognizes_common_abbreviated_degrees_and_progress():
    text = (
        "Education\n"
        "B.Tech in Information Technology\n"
        "M.Tech in Computer Science — Expected 2027"
    )

    assert education_levels(text) == ("bachelor", "master")


def test_parser_accepts_initials_diacritics_uppercase_extension_and_lazy_nlp(monkeypatch, tmp_path):
    assert is_title_or_upper_case("J. R. Smith") is True
    assert is_title_or_upper_case("John A. Doe") is True
    assert is_title_or_upper_case("José García") is True
    assert is_title_or_upper_case("Example.Com") is False
    assert is_title_or_upper_case("john smith") is False

    assert parse_resume("José García\nExperience\nDeveloper 2022 - 2024")["name"] == "José García"
    assert parse_resume("J. R. Smith\nExperience\nDeveloper 2022 - 2024")["name"] == "J. R. Smith"

    document = Document()
    document.add_paragraph("Python Developer")
    upper_path = tmp_path / "RESUME.DOCX"
    document.save(upper_path)
    assert "Python Developer" in extract_text(str(upper_path))

    loads = 0
    sentinel_nlp = object()

    def fake_load(_model_name: str):
        nonlocal loads
        loads += 1
        return sentinel_nlp

    monkeypatch.setattr(parser, "_nlp", None)
    monkeypatch.setattr(parser.spacy, "load", fake_load)
    assert parser.get_nlp() is sentinel_nlp
    assert parser.get_nlp() is sentinel_nlp
    assert loads == 1


def test_extract_text_strips_nul_bytes_and_rejects_zero_page_pdf(monkeypatch, tmp_path):
    docx_path = tmp_path / "nul_content.docx"
    document = Document()
    document.add_paragraph("Placeholder")
    document.save(docx_path)

    class _FakeParagraph:
        def __init__(self, _block, _doc):
            self.text = "Jane\x00 Doe\nExperience\x00"

    monkeypatch.setattr(parser, "Paragraph", _FakeParagraph)
    extracted_docx = extract_text(str(docx_path))
    assert "\x00" not in extracted_docx
    assert "Jane Doe" in extracted_docx

    class _FakePdf:
        def __init__(self, pages):
            self.pages = pages

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _NulPage:
        def __init__(self, content):
            self._content = content

        def extract_text(self):
            return self._content

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(
        parser.pdfplumber,
        "open",
        lambda _path: _FakePdf([_NulPage("Alex\x00 Developer\n" + "Python backend experience " * 8)]),
    )
    extracted_pdf = extract_text(str(pdf_path))
    assert "\x00" not in extracted_pdf
    assert "Alex Developer" in extracted_pdf

    monkeypatch.setattr(parser.pdfplumber, "open", lambda _path: _FakePdf([]))
    with pytest.raises(parser.UnreadableResumeError, match="No readable text"):
        extract_text(str(pdf_path))


def _build_pdf_bytes_from_ops(content_ops: list[str]) -> bytes:
    stream = "\n".join(content_ops).encode("ascii")
    objects = [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 1 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream",
        b"<< /Type /Catalog /Pages 2 0 R >>",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref_offset = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        buf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 5 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def test_extract_text_separates_two_column_pdf_with_header_banner_and_preserves_single_column(tmp_path):
    two_col_ops = [
        "BT",
        "/F1 12 Tf",
        "1 0 0 1 120 752 Tm (Taylor Jordan) Tj",
        "1 0 0 1 120 736 Tm (taylor.jordan@example.com | +1 202 555 0199) Tj",
        "/F1 9 Tf",
    ]
    left_lines = [
        "SKILLS",
        "Python, FastAPI",
        "PostgreSQL, Docker",
        "Git, Automated Testing",
        "EDUCATION",
        "Bachelor of Science",
        "Computer Science",
        "2018 - 2022",
    ]
    right_lines = [
        "SUMMARY",
        "Backend engineer building scalable APIs.",
        "EXPERIENCE",
        "Backend Engineer - Cedar Tech",
        "January 2022 - Present",
        "- Built REST API services in Python.",
        "- Managed PostgreSQL schema migrations.",
        "- Automated CI tests using Docker.",
    ]
    for idx, line in enumerate(left_lines):
        two_col_ops.append(f"1 0 0 1 36 {690 - idx * 14} Tm ({line}) Tj")
    for idx, line in enumerate(right_lines):
        two_col_ops.append(f"1 0 0 1 268 {690 - idx * 14} Tm ({line}) Tj")
    two_col_ops.append("ET")

    two_col_pdf = tmp_path / "two_col.pdf"
    two_col_pdf.write_bytes(_build_pdf_bytes_from_ops(two_col_ops))

    extracted = extract_text(str(two_col_pdf))
    parsed = parse_resume(extracted)

    assert parsed["name"] == "Taylor Jordan"
    assert parsed["email"] == "taylor.jordan@example.com"
    assert parsed["education_level"] == "bachelor"
    for skill in ("Python", "FastAPI", "PostgreSQL", "Docker", "Git", "Automated Testing"):
        assert skill in parsed["skills"]
    assert years_of_experience(extracted) >= 2.0
    # Left column must finish before right column begins (no interleaved rows)
    assert extracted.index("Bachelor of Science") < extracted.index("SUMMARY")

    # Ensure single-column PDF with right-aligned dates is NOT split into columns
    single_col_ops = ["BT", "/F1 10 Tf"]
    single_lines = [
        ("Morgan Lee - Software Developer", 48, 750),
        ("EXPERIENCE", 48, 728),
        ("Backend Developer - Pine Systems", 48, 712),
        ("2021 - 2024", 490, 712),
        ("- Built scalable Python FastAPI microservices and PostgreSQL databases.", 48, 696),
        ("- Maintained Docker deployment pipelines and automated test coverage.", 48, 680),
        ("EDUCATION", 48, 658),
        ("Bachelor of Science in Computer Science", 48, 642),
    ]
    for text_val, x, y in single_lines:
        single_col_ops.append(f"1 0 0 1 {x} {y} Tm ({text_val}) Tj")
    single_col_ops.append("ET")

    single_col_pdf = tmp_path / "single_col.pdf"
    single_col_pdf.write_bytes(_build_pdf_bytes_from_ops(single_col_ops))
    single_extracted = extract_text(str(single_col_pdf))
    assert "Backend Developer - Pine Systems" in single_extracted
    assert parse_resume(single_extracted)["education_level"] == "bachelor"


def test_extract_text_handles_lena_layout_short_header_and_footer_two_column_pdfs(tmp_path):
    # 1. Dark-banner + left sidebar + right main column (Lena Hoffmann layout)
    lena_ops = [
        "BT",
        "/F1 26 Tf",
        "1 0 0 1 110 742 Tm (Lena Hoffmann) Tj",
        "/F1 10 Tf",
        "1 0 0 1 36 716 Tm (SENIOR ARCHITECT) Tj",
        "/F1 9 Tf",
    ]
    lena_left = [
        "CONTACT",
        "lena.hoffmann@example.com",
        "+1 \\(555\\) 010-1639",
        "Manchester, United Kingdom",
        "SKILLS",
        "AutoCAD",
        "Revit",
        "SketchUp",
        "Architectural Design",
        "3D Modeling",
        "Building Codes",
        "Construction Documentation",
        "Project Management",
        "Technical Drawing",
        "Space Planning",
        "CERTIFICATIONS",
        "ARB Registered Architect, 2022",
        "LANGUAGES",
        "English \\(native\\)",
        "German \\(fluent\\)",
    ]
    lena_right = [
        "PROFESSIONAL PROFILE",
        "Senior architect with five years in practice leading residential schemes.",
        "WORK EXPERIENCE",
        "Senior Architect",
        "Ashdown & Lyle Architects, Manchester | Feb 2023 - Present",
        "- Lead design and delivery of a 180-unit residential scheme.",
        "- Produce construction drawings and specifications in Revit.",
        "Architect",
        "Mortimer Studio, Leeds | Sep 2021 - Jan 2023",
        "- Developed architectural designs and SketchUp massing studies.",
        "- Prepared technical drawings for a 40-bed care home.",
        "EDUCATION",
        "BA \\(Hons\\) Architecture",
        "University of Manchester | 2014 - 2018",
        "PROJECTS AND ACHIEVEMENTS",
        "Hartley Court \\(2025\\): 180-unit mixed-tenure scheme.",
    ]
    for idx, line in enumerate(lena_left):
        lena_ops.append(f"1 0 0 1 36 {676 - idx * 14} Tm ({line}) Tj")
    for idx, line in enumerate(lena_right):
        lena_ops.append(f"1 0 0 1 240 {676 - idx * 16} Tm ({line}) Tj")
    lena_ops.append("ET")

    lena_pdf = tmp_path / "lena_two_col.pdf"
    lena_pdf.write_bytes(_build_pdf_bytes_from_ops(lena_ops))
    lena_extracted = extract_text(str(lena_pdf))
    lena_parsed = parse_resume(lena_extracted, as_of=date(2026, 12, 8))

    assert lena_extracted.index("Space Planning") < lena_extracted.index("PROFESSIONAL PROFILE")
    assert "SKILLS WORK EXPERIENCE" not in lena_extracted
    assert "German (fluent) BA" not in lena_extracted
    for expected_skill in (
        "AutoCAD",
        "Revit",
        "SketchUp",
        "Architectural Design",
        "3D Modeling",
        "Building Codes",
        "Construction Documentation",
        "Project Management",
        "Technical Drawing",
        "Space Planning",
    ):
        assert expected_skill in lena_parsed["skills"]
    assert lena_parsed["years_experience"] >= 4.0
    assert lena_parsed["education_level"] == "bachelor"
    assert lena_parsed["parse_warnings"] == []

    # 2. Short line-0 name above wide line-1 contact bar + full-width footer
    banner_footer_ops = [
        "BT",
        "/F1 14 Tf",
        "1 0 0 1 36 756 Tm (Jane Doe) Tj",
        "/F1 9 Tf",
        "1 0 0 1 36 738 Tm (jane.doe@example.com | +1 202 555 0199 | London, United Kingdom | linkedin.com/in/janedoe) Tj",
    ]
    col_left = [
        "SKILLS",
        "Python, FastAPI",
        "PostgreSQL, Docker",
        "Git, Automated Testing",
        "EDUCATION",
        "Bachelor of Science",
        "University of Leeds",
        "2018 - 2022",
    ]
    col_right = [
        "SUMMARY",
        "Backend engineer building resilient web services.",
        "WORK EXPERIENCE",
        "Backend Engineer - Cedar Systems",
        "Jan 2022 - Jan 2025",
        "- Built REST API services in Python and FastAPI.",
        "- Managed PostgreSQL migrations and Docker builds.",
        "- Automated CI checks for every release.",
    ]
    for idx, line in enumerate(col_left):
        banner_footer_ops.append(f"1 0 0 1 36 {690 - idx * 14} Tm ({line}) Tj")
    for idx, line in enumerate(col_right):
        banner_footer_ops.append(f"1 0 0 1 268 {690 - idx * 14} Tm ({line}) Tj")
    banner_footer_ops.append("1 0 0 1 36 40 Tm (Page 1 of 1 - Confidential Candidate Resume Document) Tj")
    banner_footer_ops.append("ET")

    bf_pdf = tmp_path / "banner_footer_two_col.pdf"
    bf_pdf.write_bytes(_build_pdf_bytes_from_ops(banner_footer_ops))
    bf_extracted = extract_text(str(bf_pdf))
    bf_parsed = parse_resume(bf_extracted, as_of=date(2026, 12, 8))

    assert bf_parsed["name"] == "Jane Doe"
    assert bf_parsed["email"] == "jane.doe@example.com"
    assert bf_parsed["education_level"] == "bachelor"
    assert bf_parsed["years_experience"] == 3.0
    assert bf_extracted.index("2018 - 2022") < bf_extracted.index("SUMMARY")
    assert bf_extracted.index("Automated CI checks") < bf_extracted.index("Page 1 of 1")


def test_parse_warnings_flag_empty_or_unparsed_sections_and_clear_on_skill_review():
    interleaved_text = (
        "SKILLS WORK EXPERIENCE\n"
        "Senior Designer Ashdown & Lyle\n"
        "German (fluent) University of Manchester\n"
        "Led residential schemes and construction drawings across multiple phases.\n"
        "Prepared detailed submissions and coordinated structural teams for delivery.\n"
    )
    interleaved_parsed = parse_resume(interleaved_text)
    assert interleaved_parsed["skills"] == []
    assert interleaved_parsed["years_experience"] == 0.0
    assert interleaved_parsed["education_level"] is None
    assert interleaved_parsed["parse_warnings"] == [WARNING_NO_STRUCTURED_FIELDS]

    missed_exp_text = (
        "Skills\n"
        "Python, FastAPI, PostgreSQL\n"
        "Career Highlights\n"
        "Backend Engineer - Cedar Tech | Jan 2021 - Jan 2024\n"
        "Built resilient backend microservices and APIs.\n"
        "Education\n"
        "Bachelor of Science in Computer Science\n"
    )
    missed_exp_parsed = parse_resume(missed_exp_text, as_of=date(2026, 12, 8))
    assert missed_exp_parsed["parse_warnings"] == [WARNING_EXPERIENCE_DATES_UNPARSED]

    fresh_grad_text = (
        "Skills\n"
        "Python, SQL, Docker\n"
        "Education\n"
        "Bachelor of Science in Computer Science\n"
        "University of Leeds | Sep 2021 - Jun 2025\n"
        "Summary\n"
        "Computer science graduate eager to build reliable backend applications.\n"
    )
    fresh_grad_parsed = parse_resume(fresh_grad_text, as_of=date(2026, 12, 8))
    assert fresh_grad_parsed["years_experience"] == 0.0
    assert fresh_grad_parsed["parse_warnings"] == []

    # Skill review clears skill-related warnings while preserving unparsed-experience warnings
    reviewed_warnings = reconcile_parse_warnings_after_skill_review(
        {
            "skills": ["AutoCAD"],
            "years_experience": 0.0,
            "parse_warnings": [WARNING_NO_STRUCTURED_FIELDS],
        },
        "Career Highlights\nArchitect | Jan 2021 - Jan 2024\n",
    )
    assert reviewed_warnings == [WARNING_EXPERIENCE_DATES_UNPARSED]

    cleared_warnings = reconcile_parse_warnings_after_skill_review(
        {
            "skills": ["Python"],
            "years_experience": 3.0,
            "parse_warnings": [WARNING_NO_SKILLS],
        },
    )
    assert cleared_warnings == []

    legacy_model = ParsedResumeData.model_validate(
        {
            "name": "Legacy Candidate",
            "skills": ["Python"],
            "years_experience": 2.0,
        }
    )
    assert legacy_model.parse_warnings == []

    future_only_text = (
        "OLIVIA WILSON\n"
        "SKILLS\n"
        "Brand Strategy, Copywriting\n"
        "EXPERIENCE\n"
        "Content Marketing Lead\n"
        "Jan 2037 - Jan 2044\n"
        "EDUCATION\n"
        "MBA, Strategic Marketing\n"
    )
    future_parsed = parse_resume(future_only_text, as_of=date(2026, 12, 8))
    assert future_parsed["years_experience"] == 0.0
    assert future_parsed["parse_warnings"] == [WARNING_EXPERIENCE_DATES_IN_FUTURE]


def test_asymmetric_header_reference_isolation_stacked_name_grids_and_trailing_bands(tmp_path):
    # 1. Photo top-left pushes sidebar down while Name/Title sit top-right; left sidebar has REFERENCE
    asym_ops = [
        "BT",
        "/F1 18 Tf",
        "1 0 0 1 250 742 Tm (RICHARD SANCHEZ) Tj",
        "/F1 10 Tf",
        "1 0 0 1 250 720 Tm (MARKETING MANAGER) Tj",
        "/F1 9 Tf",
    ]
    asym_left = [
        "CONTACT",
        "+1 202 555 0144",
        "richard.sanchez@example.com",
        "SKILLS",
        "Project Management",
        "Public Relations",
        "Teamwork",
        "REFERENCE",
        "Estelle Darcy",
        "+1 202 555 0199",
        "estelle.ref@example.com",
    ]
    asym_right = [
        "PROFILE",
        "Experienced marketing leader driving digital brand campaigns.",
        "WORK EXPERIENCE",
        "Marketing Manager - Borcelle Studio",
        "2019 - 2024",
        "- Led marketing strategy and public relations launches.",
        "EDUCATION",
        "Master of Business Management",
    ]
    for idx, line in enumerate(asym_left):
        asym_ops.append(f"1 0 0 1 36 {620 - idx * 14} Tm ({line}) Tj")
    for idx, line in enumerate(asym_right):
        asym_ops.append(f"1 0 0 1 250 {660 - idx * 16} Tm ({line}) Tj")
    asym_ops.append("ET")

    asym_pdf = tmp_path / "asym_ref.pdf"
    asym_pdf.write_bytes(_build_pdf_bytes_from_ops(asym_ops))
    asym_extracted = extract_text(str(asym_pdf))
    asym_parsed = parse_resume(asym_extracted, as_of=date(2026, 12, 8))

    assert asym_parsed["name"] == "RICHARD SANCHEZ"
    assert asym_parsed["email"] == "richard.sanchez@example.com"
    assert asym_parsed["phone"] == "+1 202 555 0144"
    assert asym_parsed["years_experience"] == 5.0
    assert asym_parsed["education_level"] == "master"
    assert "Project Management" in asym_parsed["skills"]

    # 2. Stacked 2-line ALL CAPS name in header
    stacked_name_parsed = parse_resume(
        "LILA\nAKIYAMA\nhello@example.com\nSKILLS\nCreative Strategy\nEXPERIENCE\nDesigner 2020 - 2024",
        as_of=date(2026, 12, 8),
    )
    assert stacked_name_parsed["name"] == "LILA AKIYAMA"

    # 3. Single-column page with 3-column KEY SKILLS horizontal grid
    grid_ops = [
        "BT",
        "/F1 12 Tf",
        "1 0 0 1 48 750 Tm (OLIVIA SANCHEZ) Tj",
        "/F1 10 Tf",
        "1 0 0 1 48 725 Tm (WORK EXPERIENCE) Tj",
        "1 0 0 1 48 708 Tm (Admin Manager - Willow Corp | Apr - Dec 2021) Tj",
        "1 0 0 1 48 692 Tm (Coordinated executive calendars and vendor contracts across teams.) Tj",
        "1 0 0 1 48 668 Tm (EDUCATION) Tj",
        "1 0 0 1 48 652 Tm (Bachelor of Business Administration) Tj",
        "1 0 0 1 48 625 Tm (KEY SKILLS) Tj",
        "1 0 0 1 48 608 Tm (Client Acquisition) Tj",
        "1 0 0 1 220 608 Tm (Negotiation Skills) Tj",
        "1 0 0 1 400 608 Tm (Budget Management) Tj",
        "1 0 0 1 48 592 Tm (Office Operations) Tj",
        "1 0 0 1 220 592 Tm (Vendor Sourcing) Tj",
        "1 0 0 1 400 592 Tm (Conflict Resolution) Tj",
        "ET",
    ]
    grid_pdf = tmp_path / "skill_grid.pdf"
    grid_pdf.write_bytes(_build_pdf_bytes_from_ops(grid_ops))
    grid_parsed = parse_resume(extract_text(str(grid_pdf)), as_of=date(2026, 12, 8))

    assert grid_parsed["years_experience"] == 0.7
    assert grid_parsed["education_level"] == "bachelor"
    for skill in (
        "Client Acquisition",
        "Negotiation Skills",
        "Budget Management",
        "Office Operations",
        "Vendor Sourcing",
        "Conflict Resolution",
    ):
        assert skill in grid_parsed["skills"]

    # 4. Mixed layout: single-column top + trailing 2-column bottom band (Academic History | Awards)
    mixed_ops = [
        "BT",
        "/F1 12 Tf",
        "1 0 0 1 48 752 Tm (Zola Bekker) Tj",
        "/F1 10 Tf",
        "1 0 0 1 48 728 Tm (WORK EXPERIENCE) Tj",
        "1 0 0 1 48 710 Tm (Marketing Manager - Harbor Media | Jan 2022 - Jan 2024) Tj",
        "1 0 0 1 48 692 Tm (Managed multi-channel digital marketing budgets and campaigns.) Tj",
        "1 0 0 1 48 674 Tm (Collaborated with analytics partners on quarterly attribution models.) Tj",
        # Trailing 2-column band below y=300 (top > 0.35 * 792)
        "1 0 0 1 48 290 Tm (Academic History) Tj",
        "1 0 0 1 48 272 Tm (Master of Marketing) Tj",
        "1 0 0 1 48 256 Tm (City University) Tj",
        "1 0 0 1 48 240 Tm (2018 - 2020) Tj",
        "1 0 0 1 320 290 Tm (Awards and Certification) Tj",
        "1 0 0 1 320 272 Tm (Best Marketing Lead) Tj",
        "1 0 0 1 320 256 Tm (Annual Industry Gala) Tj",
        "1 0 0 1 320 240 Tm (2023) Tj",
        "ET",
    ]
    mixed_pdf = tmp_path / "trailing_two_col.pdf"
    mixed_pdf.write_bytes(_build_pdf_bytes_from_ops(mixed_ops))
    mixed_extracted = extract_text(str(mixed_pdf))
    mixed_parsed = parse_resume(mixed_extracted, as_of=date(2026, 12, 8))

    assert mixed_parsed["education_level"] == "master"
    assert mixed_parsed["years_experience"] == 2.0
    assert mixed_extracted.index("Academic History") < mixed_extracted.index("Awards and Certification")

    # 5. Sidebar + inner date sub-column: choose true sidebar gutter, not inner date gutter
    inner_date_ops = ["BT", "/F1 9 Tf"]
    sidebar = [
        "EDUCATION",
        "Bachelor of Science",
        "SKILLS",
        "Python",
        "SQL",
        "Docker",
        "FastAPI",
        "PostgreSQL",
    ]
    dates_and_roles = [
        ("EXPERIENCE", "Work History"),
        ("Jan 2022", "Senior Software Engineer at Birch"),
        ("Dec 2024", "Built scalable Python FastAPI microservices."),
        ("Feb 2020", "Software Engineer at Aspen Systems"),
        ("Dec 2021", "Maintained SQL schemas and Docker jobs."),
        ("SUMMARY", "Backend Developer"),
        ("Focus", "Automated CI pipelines and REST APIs."),
    ]
    for idx, line in enumerate(sidebar):
        inner_date_ops.append(f"1 0 0 1 36 {690 - idx * 16} Tm ({line}) Tj")
    for idx, (col_mid, col_right) in enumerate(dates_and_roles):
        y = 690 - idx * 18
        inner_date_ops.append(f"1 0 0 1 195 {y} Tm ({col_mid}) Tj")
        inner_date_ops.append(f"1 0 0 1 285 {y} Tm ({col_right}) Tj")
    inner_date_ops.append("ET")

    inner_date_pdf = tmp_path / "sidebar_plus_dates.pdf"
    inner_date_pdf.write_bytes(_build_pdf_bytes_from_ops(inner_date_ops))
    inner_extracted = extract_text(str(inner_date_pdf))
    assert inner_extracted.index("PostgreSQL") < inner_extracted.index("Senior Software Engineer")
    assert "PostgreSQL\tJan 2022" not in inner_extracted


def test_richard_sanchez_sidebar_name_isolation_narrow_gutter_and_tall_photo_banner(tmp_path):
    # 1. Exact live extracted order from Richard sanchez_cv.pdf must pick RICHARD SANCHEZ,
    # never "Public Relations" or reference "Estelle Darcy".
    live_richard_text = (
        "CONTACT\n"
        "+123-456-7890\n"
        "hello@reallygreatsite.com\n"
        "123 Anywhere St., Any City\n"
        "www.reallygreatsite.com\n"
        "SKILLS\n"
        "Project Management\n"
        "Public Relations\n"
        "Teamwork\n"
        "REFERENCE\n"
        "Estelle Darcy\n"
        "Wardiere Inc. / CTO\n"
        "Phone: 123-456-7890\n"
        "Email : hello@reallygreatsite.com\n"
        "RICHARD SANCHEZ\n"
        "MARKETING MANAGER\n"
        "PROFILE\n"
        "Experienced marketing leader driving brand growth.\n"
        "WORK EXPERIENCE\n"
        "Fauget Studio 2020 - 2025\n"
        "Marketing Manager & Specialist\n"
        "EDUCATION\n"
        "Master of Business Management 2016 - 2018\n"
    )
    richard_parsed = parse_resume(live_richard_text, as_of=date(2026, 12, 8))
    assert richard_parsed["name"] == "RICHARD SANCHEZ"
    assert richard_parsed["education_level"] == "master"
    assert richard_parsed["years_experience"] == 5.0
    assert "Public Relations" in richard_parsed["skills"]

    # 2. Narrow Canva sidebar with 2 wide email/address lines + giant full-width name banner
    # over tall top-left photo (Olivia Wilson Content Marketing Lead pattern)
    banner_photo_ops = [
        "BT",
        "/F1 26 Tf",
        "1 0 0 1 110 740 Tm (OLIVIA WILSON) Tj",
        "/F1 9 Tf",
    ]
    narrow_left = [
        "CONTENT MARKETING LEAD",
        "CONTACT",
        "+1-555-010-9988",
        "OLIVIA.WILSON@REALLYGREATSITE-LONGDOMAIN.COM",
        "123 ANYWHERE ST., SUITE 400, ANY BIG CITY",
        "SKILLS",
        "Content Strategy",
        "SEO Optimization",
        "Brand Storytelling",
        "Analytics",
        "EDUCATION",
        "MBA, Strategic Marketing",
        "BA in Marketing & Communications",
    ]
    main_right = [
        "PROFILE",
        "Strategic content marketing leader with multi-channel digital campaign experience.",
        "EXPERIENCE",
        "Content Marketing Lead - Harbor Brands",
        "Jan 2021 - Jan 2025",
        "- Scaled organic content traffic and executive thought leadership.",
        "- Managed editorial calendars across global B2B demand teams.",
        "Marketing Coordinator - Cedar Media",
        "Jan 2019 - Dec 2020",
        "- Produced campaign briefs and analytics dashboards.",
    ]
    for idx, line in enumerate(narrow_left):
        banner_photo_ops.append(f"1 0 0 1 36 {460 - idx * 16} Tm ({line}) Tj")
    for idx, line in enumerate(main_right):
        banner_photo_ops.append(f"1 0 0 1 255 {670 - idx * 18} Tm ({line}) Tj")
    banner_photo_ops.append("ET")

    bp_pdf = tmp_path / "banner_tall_photo_narrow_sidebar.pdf"
    bp_pdf.write_bytes(_build_pdf_bytes_from_ops(banner_photo_ops))
    bp_extracted = extract_text(str(bp_pdf))
    bp_parsed = parse_resume(bp_extracted, as_of=date(2026, 12, 8))

    assert bp_parsed["name"] == "OLIVIA WILSON"
    assert bp_parsed["education_level"] == "master"
    assert bp_parsed["years_experience"] == 5.9
    assert bp_extracted.index("BA in Marketing & Communications") < bp_extracted.index("PROFILE")
    for expected_skill in ("Content Strategy", "SEO Optimization", "Brand Storytelling", "Analytics"):
        assert expected_skill in bp_parsed["skills"]


def test_real_cv_layouts_ruth_sreymom_omar_jonas_and_daniel(tmp_path):
    # 1. Ruth Anderson: middle 2-col card band (Core Skills | Certifications & Languages)
    # above full-width Education + Projects and Placements
    ruth_ops = [
        "BT",
        "/F1 14 Tf",
        "1 0 0 1 36 752 Tm (Ruth Anderson) Tj",
        "/F1 10 Tf",
        "1 0 0 1 36 734 Tm (Registered Nurse | ruth.anderson@example.com) Tj",
        "1 0 0 1 36 706 Tm (Clinical Experience) Tj",
        "1 0 0 1 36 690 Tm (Registered Nurse - St Colman Hospital | Jan 2025 - Present) Tj",
        "1 0 0 1 36 674 Tm (Assessed and monitored patients across medical and surgical wards daily.) Tj",
        # Middle 2-col cards
        "1 0 0 1 36 600 Tm (Core Skills) Tj",
        "1 0 0 1 36 584 Tm (Patient Assessment) Tj",
        "1 0 0 1 36 568 Tm (Wound Care) Tj",
        "1 0 0 1 36 552 Tm (Infection Prevention) Tj",
        "1 0 0 1 320 600 Tm (Certifications) Tj",
        "1 0 0 1 320 584 Tm (Basic Life Support Provider, 2026) Tj",
        "1 0 0 1 320 568 Tm (Languages) Tj",
        "1 0 0 1 320 552 Tm (English native) Tj",
        # Full-width Education & Projects below
        "1 0 0 1 36 460 Tm (Education) Tj",
        "1 0 0 1 36 444 Tm (BSc Nursing | Carrowmore School | 2025) Tj",
        "1 0 0 1 36 410 Tm (Projects and Placements) Tj",
        "1 0 0 1 36 394 Tm (Completed 400 clinical hours across acute wards safely.) Tj",
        "ET",
    ]
    ruth_pdf = tmp_path / "ruth.pdf"
    ruth_pdf.write_bytes(_build_pdf_bytes_from_ops(ruth_ops))
    ruth_parsed = parse_resume(extract_text(str(ruth_pdf)), as_of=date(2026, 12, 8))
    assert ruth_parsed["name"] == "Ruth Anderson"
    assert ruth_parsed["education_level"] == "bachelor"
    assert ruth_parsed["years_experience"] >= 1.5
    assert "Wound Care" in ruth_parsed["skills"]
    assert "English native" not in ruth_parsed["skills"]

    # 2. Omar Haddad: 60/35 asymmetric 2-col split + wrapped "Jan 2025 -\nPresent"
    omar_ops = [
        "BT",
        "/F1 14 Tf",
        "1 0 0 1 36 752 Tm (Omar Haddad) Tj",
        "/F1 9 Tf",
        "1 0 0 1 36 734 Tm (Supply Chain Officer | omar.haddad@example.com) Tj",
    ]
    omar_left = [
        "SUMMARY",
        "Supply Chain Officer with two years in procurement and operations.",
        "OPERATIONAL EXPERIENCE",
        "Supply Chain Officer",
        "Gulfstone Building Materials LLC | Dubai | Jan 2025 -",
        "Present",
        "- Process 200+ purchase orders a month in SAP ERP systems.",
        "Procurement Assistant | Sharjah | Mar 2024 - Dec 2024",
        "- Supported supplier evaluation across 25 active vendors.",
    ]
    omar_right = [
        "CORE SKILLS",
        "Procurement Planning",
        "Inventory Control",
        "Import and Export Documentation",
        "PROJECTS",
        "Warehouse slotting project.",
        "EDUCATION",
        "BSc Supply Chain Management",
        "Gulf Coast Institute | 2023",
    ]
    for idx, line in enumerate(omar_left):
        omar_ops.append(f"1 0 0 1 36 {650 - idx * 18} Tm ({line}) Tj")
    for idx, line in enumerate(omar_right):
        omar_ops.append(f"1 0 0 1 380 {650 - idx * 18} Tm ({line}) Tj")
    omar_ops.append("ET")
    omar_pdf = tmp_path / "omar.pdf"
    omar_pdf.write_bytes(_build_pdf_bytes_from_ops(omar_ops))
    omar_parsed = parse_resume(extract_text(str(omar_pdf)), as_of=date(2026, 12, 8))
    assert omar_parsed["name"] == "Omar Haddad"
    assert omar_parsed["education_level"] == "bachelor"
    assert omar_parsed["years_experience"] >= 2.5
    for skill in ("Procurement Planning", "Inventory Control", "Import and Export Documentation"):
        assert skill in omar_parsed["skills"]

    # 3. Jonas Keller: left-label / right-content inline rows must NOT split into 2 columns
    jonas_ops = [
        "BT",
        "/F1 16 Tf",
        "1 0 0 1 36 752 Tm (Jonas Keller) Tj",
        "/F1 9 Tf",
        "1 0 0 1 340 752 Tm (+41 79 555 01 37) Tj",
        "1 0 0 1 340 738 Tm (jonas.keller@example.com) Tj",
    ]
    jonas_rows = [
        ("PROFILE", 220, "Senior Architect with five years leading residential schemes.", 680),
        ("EXPERIENCE", 220, "Senior Architect", 650),
        ("", 220, "Stahlhaus Architects AG | Zurich | Mar 2024 - Present", 634),
        ("", 220, "Architect - Northmark Studio | Jun 2021 - Feb 2024", 614),
        ("EDUCATION", 220, "BSc Architecture", 580),
        ("", 220, "Alpenstadt University of Applied Sciences | 2021", 564),
        ("SKILLS", 220, "Architectural Design", 530),
        ("", 400, "BIM Coordination", 530),
        ("", 220, "Revit", 514),
        ("", 400, "Space Planning", 514),
        ("CERTIFICATIONS", 220, "Revit Certified Professional, 2023", 480),
        ("LANGUAGES", 220, "German / English / French", 448),
    ]
    for label, rx, rtext, y in jonas_rows:
        if label:
            jonas_ops.append(f"1 0 0 1 36 {y} Tm ({label}) Tj")
        jonas_ops.append(f"1 0 0 1 {rx} {y} Tm ({rtext}) Tj")
    jonas_ops.append("ET")
    jonas_pdf = tmp_path / "jonas.pdf"
    jonas_pdf.write_bytes(_build_pdf_bytes_from_ops(jonas_ops))
    jonas_parsed = parse_resume(extract_text(str(jonas_pdf)), as_of=date(2026, 12, 8))
    assert jonas_parsed["name"] == "Jonas Keller"
    assert jonas_parsed["education_level"] == "bachelor"
    assert jonas_parsed["years_experience"] >= 5.0
    for skill in ("Architectural Design", "BIM Coordination", "Revit", "Space Planning"):
        assert skill in jonas_parsed["skills"]

    # 4. Daniel Kiplagat: trailing 2-col band (TECHNICAL SKILLS | EDUCATION AND CERTIFICATIONS)
    daniel_ops = [
        "BT",
        "/F1 14 Tf",
        "1 0 0 1 36 752 Tm (Daniel Kiplagat) Tj",
        "/F1 9 Tf",
        "1 0 0 1 36 734 Tm (daniel.kiplagat@example.com | +254 700 555 019) Tj",
        "1 0 0 1 36 704 Tm (EXPERIENCE) Tj",
        "1 0 0 1 36 688 Tm (Junior Civil Engineer - Kestrel Ridge | Dec 2025 - Present) Tj",
        "1 0 0 1 36 672 Tm (Prepared AutoCAD drawings and concrete take-offs for residential blocks.) Tj",
        "1 0 0 1 36 280 Tm (TECHNICAL SKILLS) Tj",
        "1 0 0 1 36 264 Tm (AutoCAD) Tj",
        "1 0 0 1 170 264 Tm (Site Inspection) Tj",
        "1 0 0 1 36 248 Tm (Civil 3D) Tj",
        "1 0 0 1 170 248 Tm (Material Testing) Tj",
        "1 0 0 1 36 232 Tm (Revit) Tj",
        "1 0 0 1 170 232 Tm (Surveying) Tj",
        "1 0 0 1 315 280 Tm (EDUCATION AND CERTIFICATIONS) Tj",
        "1 0 0 1 315 264 Tm (BEng Civil Engineering) Tj",
        "1 0 0 1 315 248 Tm (Rift Valley Institute | 2025) Tj",
        "1 0 0 1 315 232 Tm (AutoCAD Certified User, 2025) Tj",
        "ET",
    ]
    daniel_pdf = tmp_path / "daniel.pdf"
    daniel_pdf.write_bytes(_build_pdf_bytes_from_ops(daniel_ops))
    daniel_parsed = parse_resume(extract_text(str(daniel_pdf)), as_of=date(2026, 12, 8))
    assert daniel_parsed["name"] == "Daniel Kiplagat"
    assert daniel_parsed["education_level"] == "bachelor"
    assert daniel_parsed["years_experience"] >= 1.0
    for skill in ("AutoCAD", "Civil 3D", "Revit", "Site Inspection", "Material Testing", "Surveying"):
        assert skill in daniel_parsed["skills"]


def test_delete_job_batches_locks_and_deletes_batch_items_and_batches():
    from app.models.models import ResumeBatch, ResumeBatchItem
    from app.services.resume_retention import delete_job_batches

    calls: list[tuple[object, str]] = []

    class _FakeQuery:
        def __init__(self, target):
            self.target = target
            self.locked = False

        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def with_for_update(self):
            self.locked = True
            return self

        def all(self):
            calls.append((self.target, "all_locked" if self.locked else "all"))
            return [("b-1",), ("b-2",)]

        def delete(self, synchronize_session=False):
            assert synchronize_session is False
            calls.append((self.target, "delete"))
            return 2

    class _FakeDb:
        def query(self, target):
            return _FakeQuery(target)

    deleted_batches = delete_job_batches(_FakeDb(), 24)
    assert deleted_batches == 2
    assert calls == [
        (ResumeBatch.id, "all_locked"),
        (ResumeBatchItem, "delete"),
        (ResumeBatch, "delete"),
    ]


def test_docx_extracts_header_footer_and_textbox_content(tmp_path):
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    document = Document()
    header = document.sections[0].header
    header.paragraphs[0].text = "Clara Morgan"
    header.add_paragraph("clara.morgan@example.com | +1 555 010 4455")

    document.add_paragraph("EXPERIENCE")
    document.add_paragraph("Backend Engineer | Acme | Jan 2022 - Jan 2025")

    textbox_xml = parse_xml(
        f'<w:p {nsdecls("w")}>'
        '  <w:r><w:pict><w:textbox><w:txbxContent>'
        '    <w:p><w:r><w:t>SKILLS</w:t></w:r></w:p>'
        '    <w:p><w:r><w:t>Python, FastAPI, PostgreSQL</w:t></w:r></w:p>'
        '  </w:txbxContent></w:textbox></w:pict></w:r>'
        '</w:p>'
    )
    document.element.body.append(textbox_xml)

    footer = document.sections[0].footer
    footer.paragraphs[0].text = "EDUCATION"
    footer.add_paragraph("BSc Computer Science | 2021")

    path = tmp_path / "header_textbox.docx"
    document.save(path)

    text = extract_text(str(path))
    parsed = parse_resume(text, as_of=date(2026, 12, 8))
    assert parsed["name"] == "Clara Morgan"
    assert parsed["email"] == "clara.morgan@example.com"
    assert "Python" in parsed["skills"]
    assert "FastAPI" in parsed["skills"]
    assert "PostgreSQL" in parsed["skills"]
    assert parsed["education_level"] == "bachelor"
    assert parsed["years_experience"] == 3.0




