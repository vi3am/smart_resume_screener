"""Unit tests covering P2 parsing, PDF/DOCX extraction, warnings, and upload validation."""
from datetime import date
import io
import json
from pathlib import Path
from types import SimpleNamespace
import zipfile

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from fastapi import UploadFile
import pytest
from starlette.datastructures import Headers

from app.services import ocr, parser, resume_processing, resume_uploads
from app.services.fields import years_of_experience
from app.services.parser import (
    WARNING_EXPERIENCE_DATES_IN_FUTURE,
    WARNING_EXPERIENCE_DATES_UNPARSED,
    WARNING_LOW_EXTRACTED_TEXT,
    WARNING_NO_SKILLS,
    WARNING_NO_STRUCTURED_FIELDS,
    extract_text,
    extract_text_with_warnings,
    looks_like_real_name,
    parse_resume,
    reconcile_parse_warnings_after_skill_review,
)
from app.services.scan_check import OCR_DISABLED_MESSAGE, UNREADABLE_RESUME_MESSAGE, ScannedPdfError, UnreadableResumeError


def _make_upload(filename: str, content: bytes, content_type: str | None) -> UploadFile:
    headers = Headers({"content-type": content_type} if content_type is not None else {})
    return UploadFile(filename=filename, file=io.BytesIO(content), headers=headers)


def _valid_docx_bytes(paragraphs: list[str] | None = None) -> bytes:
    buf = io.BytesIO()
    doc = Document()
    for p in paragraphs or ["Alice Candidate", "Skills", "Python, FastAPI"]:
        doc.add_paragraph(p)
    doc.save(buf)
    return buf.getvalue()


def _build_two_page_mixed_pdf_bytes(page1_lines: list[str]) -> bytes:
    """Build a valid 2-page PDF: page 1 has selectable text, page 2 is blank/image-only."""
    ops = ["BT", "/F1 11 Tf"]
    y = 750
    for line in page1_lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"1 0 0 1 72 {y} Tm ({escaped}) Tj")
        y -= 16
    ops.append("ET")
    stream1 = "\n".join(ops).encode("latin-1")
    stream2 = b""
    objects = [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 1 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R >>",
        b"<< /Length " + str(len(stream1)).encode("ascii") + b" >>\nstream\n" + stream1 + b"\nendstream",
        b"<< /Length 0 >>\nstream\n\nendstream",
        b"<< /Type /Catalog /Pages 2 0 R >>",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")
    xref_offset = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {len(objects)} 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def test_p2_2_docx_low_text_boundaries_and_warning_persistence(monkeypatch, tmp_path):
    # 1. Zero meaningful text (whitespace-only) raises UnreadableResumeError
    ws_doc = Document()
    ws_doc.add_paragraph("   \n\t  ")
    ws_path = tmp_path / "whitespace.docx"
    ws_doc.save(ws_path)
    with pytest.raises(UnreadableResumeError, match="No readable text"):
        extract_text_with_warnings(str(ws_path))

    # 2. Image-only DOCX with no text (<drawing> element only) raises UnreadableResumeError
    img_doc = Document()
    p = img_doc.add_paragraph()
    p._p.append(parse_xml(f"<w:r {nsdecls('w')}><w:drawing/></w:r>"))
    img_path = tmp_path / "image_only.docx"
    img_doc.save(img_path)
    with pytest.raises(UnreadableResumeError, match="No readable text"):
        extract_text_with_warnings(str(img_path))

    # 3. 99 meaningful chars emits WARNING_LOW_EXTRACTED_TEXT; 100 meaningful chars does not
    p99 = Document()
    p99.add_paragraph("A" * 99)
    path99 = tmp_path / "chars99.docx"
    p99.save(path99)
    text99, warn99 = extract_text_with_warnings(str(path99))
    assert len(text99) == 99
    assert warn99 == [WARNING_LOW_EXTRACTED_TEXT]
    parsed99 = parse_resume(text99, extra_warnings=warn99)
    assert WARNING_LOW_EXTRACTED_TEXT in parsed99["parse_warnings"]

    p100 = Document()
    p100.add_paragraph("A" * 100)
    path100 = tmp_path / "chars100.docx"
    p100.save(path100)
    text100, warn100 = extract_text_with_warnings(str(path100))
    assert len(text100) == 100
    assert warn100 == []

    # 4. Warning persists when process_resume processes the short DOCX end-to-end (with fake DB)
    short_doc = Document()
    short_doc.add_paragraph("Alex Doe - Python")  # 15 meaningful chars
    storage_key = "1_00001111222233334444555566667777.docx"
    short_path = tmp_path / storage_key
    short_doc.save(short_path)

    class FakeQuery:
        def __init__(self, row):
            self._row = row

        def filter(self, *_a, **_kw):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return self._row

    item = SimpleNamespace(
        id=5,
        resume_id=50,
        status="processing",
        storage_key=storage_key,
        failure_reason=None,
    )
    resume = SimpleNamespace(
        id=50,
        status="queued",
        failure_reason=None,
        raw_text=None,
        parsed_data=None,
    )

    class FakeSession:
        def execute(self, *_a, **_kw):
            return SimpleNamespace(one_or_none=lambda: SimpleNamespace(storage_key=storage_key))

        def query(self, model):
            return FakeQuery(resume if model is resume_processing.Resume else item)

        def commit(self):
            return None

        def rollback(self):
            return None

        def expire_all(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(resume_processing, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(resume_processing, "UPLOAD_DIR", tmp_path)
    resume_processing.process_resume(5, expected_storage_key=storage_key)
    assert resume.status == "done"
    persisted = json.loads(resume.parsed_data)
    assert WARNING_LOW_EXTRACTED_TEXT in persisted["parse_warnings"]


def test_p2_3_docx_sdt_first_page_header_nested_tables_merged_cells_and_two_column_layout(tmp_path):
    doc = Document()
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    section.first_page_header.paragraphs[0].text = "SOK DARA - FIRST PAGE HEADER"
    section.header.paragraphs[0].text = "Page 2 Standard Header"

    # Structured Document Tag (w:sdt) directly under body
    sdt = parse_xml(
        f"<w:sdt {nsdecls('w')}>"
        "<w:sdtContent><w:p><w:r><w:t>SKILLS</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Python, FastAPI, PostgreSQL</w:t></w:r></w:p></w:sdtContent></w:sdt>"
    )
    doc.element.body.append(sdt)

    # Two-column layout table where left column has languages and right column has WORK EXPERIENCE
    layout_tbl = doc.add_table(rows=2, cols=2)
    left_cell = layout_tbl.cell(0, 0)
    left_cell.text = "Khmer, English"
    right_cell = layout_tbl.cell(0, 1)
    right_cell.text = "WORK EXPERIENCE"
    right_cell.add_paragraph("Software Engineer | Angkor Tech | 2020 - 2024")
    # Nested table inside right cell with merged horizontal cells
    nested_tbl = right_cell.add_table(rows=1, cols=2)
    merged_horiz = nested_tbl.cell(0, 0).merge(nested_tbl.cell(0, 1))
    merged_horiz.text = "Built payment microservices"

    # Vertically merged cells in row 1
    merged_vert = layout_tbl.cell(0, 0).merge(layout_tbl.cell(1, 0))
    assert "Khmer, English" in merged_vert.text
    layout_tbl.cell(1, 1).text = "EDUCATION\nBachelor of Science in Computer Science, 2019"

    # Duplicate/simple 1-row merged table
    simple_tbl = doc.add_table(rows=1, cols=2)
    simple_tbl.cell(0, 0).merge(simple_tbl.cell(0, 1)).text = "Unique Merged Notice"

    path = tmp_path / "complex_layout.docx"
    doc.save(path)

    extracted = extract_text(str(path))
    assert "SOK DARA - FIRST PAGE HEADER" in extracted
    assert "Page 2 Standard Header" in extracted
    assert "Python, FastAPI, PostgreSQL" in extracted
    assert "Khmer, English\tWORK EXPERIENCE" not in extracted
    assert extracted.count("Unique Merged Notice") == 1
    assert extracted.count("Khmer, English") == 1
    assert extracted.count("Built payment microservices") == 1

    parsed = parse_resume(extracted, as_of=date(2026, 10, 18))
    assert parsed["years_experience"] == 4.0
    assert parsed["education_level"] == "bachelor"
    assert set(parsed["skills"]) >= {"Python", "FastAPI", "PostgreSQL"}


def test_p2_4_mixed_and_unreadable_page_pdf_extraction(monkeypatch, tmp_path):
    pdf_bytes = _build_two_page_mixed_pdf_bytes([
        "Jane Candidate",
        "EXPERIENCE",
        "Senior Backend Engineer | Cedar Co | Jan 2021 - Jan 2025",
        "- Built Python, FastAPI, Docker and PostgreSQL APIs in production.",
        "EDUCATION",
        "Bachelor of Science in Computer Science",
    ])
    mixed_path = tmp_path / "mixed.pdf"
    mixed_path.write_bytes(pdf_bytes)

    # OCR disabled: preserves page 1 text and emits warning naming page 2
    monkeypatch.setattr(parser.settings, "RESUME_OCR_ENABLED", False)
    text_no_ocr, warns_no_ocr = extract_text_with_warnings(str(mixed_path))
    assert "Jane Candidate" in text_no_ocr
    assert years_of_experience(text_no_ocr, as_of=date(2026, 10, 18)) == 4.0
    assert any("page 2" in w.lower() and "ocr is disabled" in w.lower() for w in warns_no_ocr)

    # OCR enabled: merges page 2 OCR output without losing page 1 text
    monkeypatch.setattr(parser.settings, "RESUME_OCR_ENABLED", True)
    monkeypatch.setattr(
        parser,
        "extract_pdf_pages_ocr",
        lambda _p, indices: {idx: "SKILLS\nKubernetes, Terraform, Redis, AWS Cloud Engineering" for idx in indices},
    )
    text_with_ocr, warns_with_ocr = extract_text_with_warnings(str(mixed_path))
    assert "Jane Candidate" in text_with_ocr
    assert "Kubernetes" in text_with_ocr
    assert warns_with_ocr == []

    # Unreadable page exception preserves readable page and adds page warning
    class _BrokenPage:
        def extract_words(self, **_kw):
            raise RuntimeError("corrupt page stream")

    class _GoodPage:
        def extract_text(self):
            return (
                "Alex Candidate\n"
                "EXPERIENCE\nBackend Developer | 2020 - 2024\n"
                "Built Python FastAPI microservices and PostgreSQL databases.\n"
            )

    class _FakePdf:
        pages = [_GoodPage(), _BrokenPage()]

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return None

    monkeypatch.setattr(parser.pdfplumber, "open", lambda _p: _FakePdf())
    text_err, warns_err = extract_text_with_warnings(str(mixed_path))
    assert "Alex Candidate" in text_err
    assert any("page 2" in w.lower() for w in warns_err)

    # Fully scanned PDF raises ScannedPdfError when OCR disabled
    monkeypatch.setattr(parser.settings, "RESUME_OCR_ENABLED", False)
    monkeypatch.setattr(
        parser.pdfplumber,
        "open",
        lambda _p: type("_S", (), {
            "pages": [type("_P", (), {"extract_text": lambda self: ""})()],
            "__enter__": lambda self: self,
            "__exit__": lambda self, *_a: None,
        })(),
    )
    with pytest.raises(ScannedPdfError, match=OCR_DISABLED_MESSAGE):
        extract_text_with_warnings(str(mixed_path))


def test_p2_5_unicode_nfd_nfc_and_khmer_names():
    assert looks_like_real_name("សុខ ដារ៉ា") is True
    assert looks_like_real_name("ចាន់ ស្រីពេជ្រ") is True
    nfd_name = "Jose\u0301 Garci\u0301a"
    assert looks_like_real_name(nfd_name) is True
    parsed_nfd = parse_resume(f"{nfd_name}\nExperience\nDeveloper 2022 - 2024\nSkills\nPython")
    assert parsed_nfd["name"] == "José García"

    parsed_khmer = parse_resume("សុខ\nដារ៉ា\nSkills\nPython, SQL\nExperience\n2021 - 2024")
    assert parsed_khmer["name"] == "សុខ ដារ៉ា"

    assert looks_like_real_name("") is False
    assert looks_like_real_name("Python, FastAPI, PostgreSQL") is False
    assert looks_like_real_name("Built resilient backend services for multiple enterprise teams across cloud regions") is False


def test_p2_8_reconcile_parse_warnings_when_clearing_restoring_and_repeating():
    # Clearing all skills when no exp & no edu restores WARNING_NO_STRUCTURED_FIELDS + keeps unrelated
    cleared_all = reconcile_parse_warnings_after_skill_review(
        {
            "skills": [],
            "years_experience": 0.0,
            "education_level": None,
            "education_in_progress": None,
            "parse_warnings": [WARNING_LOW_EXTRACTED_TEXT],
        }
    )
    assert WARNING_LOW_EXTRACTED_TEXT in cleared_all
    assert WARNING_NO_STRUCTURED_FIELDS in cleared_all
    assert WARNING_NO_SKILLS not in cleared_all

    # Clearing all skills when exp or edu exists restores WARNING_NO_SKILLS + preserves unrelated
    cleared_with_exp = reconcile_parse_warnings_after_skill_review(
        {
            "skills": [],
            "years_experience": 3.0,
            "education_level": "bachelor",
            "education_in_progress": None,
            "parse_warnings": ["Some PDF pages (page 2) contained little or no selectable text."],
        }
    )
    assert cleared_with_exp == [
        "Some PDF pages (page 2) contained little or no selectable text.",
        WARNING_NO_SKILLS,
    ]

    # Repeated calls never duplicate warnings
    repeated = reconcile_parse_warnings_after_skill_review(
        {
            "skills": [],
            "years_experience": 3.0,
            "education_level": "bachelor",
            "education_in_progress": None,
            "parse_warnings": cleared_with_exp,
        }
    )
    assert repeated == cleared_with_exp

    # Restoring skills removes skill-derived warnings while keeping unrelated + unparsed exp warnings
    restored = reconcile_parse_warnings_after_skill_review(
        {
            "skills": ["Python"],
            "years_experience": 0.0,
            "education_level": None,
            "education_in_progress": None,
            "parse_warnings": [WARNING_LOW_EXTRACTED_TEXT, WARNING_NO_STRUCTURED_FIELDS],
        },
        raw_text="Career Highlights\nEngineer | Jan 2021 - Jan 2024\n",
    )
    assert restored == [WARNING_LOW_EXTRACTED_TEXT, WARNING_EXPERIENCE_DATES_UNPARSED]


def test_p2_9_and_p2_10_mime_magic_bytes_and_nul_filename_validation():
    valid_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
    valid_docx = _valid_docx_bytes()

    # Empty and application/octet-stream MIME accepted when magic bytes/structure are valid
    assert resume_uploads._validate_document(_make_upload("cv.pdf", valid_pdf, ""), ".pdf") is None
    assert resume_uploads._validate_document(_make_upload("cv.pdf", valid_pdf, "application/octet-stream"), ".pdf") is None
    assert resume_uploads._validate_document(_make_upload("cv.pdf", valid_pdf, "application/pdf"), ".pdf") is None

    assert resume_uploads._validate_document(_make_upload("cv.docx", valid_docx, ""), ".docx") is None
    assert resume_uploads._validate_document(_make_upload("cv.docx", valid_docx, "application/octet-stream"), ".docx") is None
    assert resume_uploads._validate_document(
        _make_upload("cv.docx", valid_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ".docx",
    ) is None

    # Wrong explicit MIME or invalid/mismatched content still rejected
    assert resume_uploads._validate_document(_make_upload("cv.pdf", valid_pdf, "text/plain"), ".pdf") is not None
    assert resume_uploads._validate_document(_make_upload("fake.pdf", b"not a pdf", "application/octet-stream"), ".pdf") is not None
    assert resume_uploads._validate_document(_make_upload("wrong.docx", valid_pdf, "application/octet-stream"), ".docx") is not None

    # Arbitrary ZIP without word/document.xml rejected even with generic MIME
    plain_zip = io.BytesIO()
    with zipfile.ZipFile(plain_zip, "w") as zf:
        zf.writestr("hello.txt", "world")
    assert resume_uploads._validate_document(
        _make_upload("plain.docx", plain_zip.getvalue(), "application/octet-stream"),
        ".docx",
    ) is not None

    # ZIP bomb protection (> 25 MiB uncompressed) preserved
    bomb_zip = io.BytesIO()
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("word/media/huge.bin", b"A" * (26 * 1024 * 1024))
    assert resume_uploads._validate_document(
        _make_upload("bomb.docx", bomb_zip.getvalue(), "application/octet-stream"),
        ".docx",
    ) is not None

    # NUL character rejection, path traversal handling, empty and Unicode filenames
    assert resume_uploads._safe_filename(_make_upload("bad\x00name.pdf", valid_pdf, "application/pdf")) == (None, "Invalid filename")
    assert resume_uploads._safe_filename(_make_upload("", valid_pdf, "application/pdf")) == (None, "Invalid filename")
    assert resume_uploads._safe_filename(_make_upload("../../etc/resume.pdf", valid_pdf, "application/pdf")) == ("resume.pdf", None)
    assert resume_uploads._safe_filename(_make_upload("ប្រវត្តិរូប_Sok.pdf", valid_pdf, "application/pdf")) == ("ប្រវត្តិរូប_Sok.pdf", None)
