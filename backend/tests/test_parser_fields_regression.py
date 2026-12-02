import pytest
from docx import Document

from app.services import parser
from app.services.fields import education_levels, years_of_experience
from app.services.parser import extract_text, is_title_or_upper_case, parse_resume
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

