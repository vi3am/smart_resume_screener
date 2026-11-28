from io import BytesIO

import pytest
from PIL import Image
import pytesseract

from app.config import settings
from app.services import ocr, parser
from app.services.scan_check import OCR_DISABLED_MESSAGE, ScannedPdfError


OCR_TEXT = (
    "Alex Example\nExperience\nPython developer for five years.\n"
    "Education\nBachelor of Science in Computer Science.\n"
    "Skills\nPython, FastAPI, PostgreSQL, communication.\n"
)


def image_pdf(page_count: int = 1) -> bytes:
    images = [Image.new("RGB", (800, 1000), "white") for _ in range(page_count)]
    output = BytesIO()
    try:
        images[0].save(
            output,
            format="PDF",
            save_all=True,
            append_images=images[1:],
        )
    finally:
        for image in images:
            image.close()
    return output.getvalue()


def test_scanned_pdf_uses_english_ocr_and_returns_text(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    calls = []

    def recognize(image, *, lang, config, timeout):
        calls.append((image.size, lang, config, timeout))
        return OCR_TEXT

    monkeypatch.setattr(pytesseract, "image_to_string", recognize)

    assert ocr.extract_scanned_pdf(path) == OCR_TEXT
    assert len(calls) == 1
    width, height = calls[0][0]
    assert width * height <= ocr.MAX_RENDER_PIXELS
    assert calls[0][1:] == (
        "eng",
        "--psm 3",
        settings.RESUME_OCR_PAGE_TIMEOUT_SECONDS,
    )


def test_pdf_page_limit_is_checked_before_ocr(tmp_path, monkeypatch):
    path = tmp_path / "too-many-pages.pdf"
    path.write_bytes(image_pdf(settings.RESUME_OCR_MAX_PAGES + 1))
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda *_args, **_kwargs: pytest.fail("OCR must not start over the page limit"),
    )

    with pytest.raises(ScannedPdfError, match="limited to 5 pages"):
        ocr.extract_scanned_pdf(path)

    monkeypatch.setattr(settings, "RESUME_OCR_MAX_PAGES", 2)
    with pytest.raises(ScannedPdfError, match="limited to 2 pages"):
        ocr.extract_scanned_pdf(path)


def test_missing_tesseract_has_a_clear_failure_reason(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())

    def unavailable(*_args, **_kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_string", unavailable)
    with pytest.raises(ScannedPdfError, match="Tesseract is not installed"):
        ocr.extract_scanned_pdf(path)


def test_ocr_timeout_has_a_clear_failure_reason(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("timeout")),
    )

    with pytest.raises(ScannedPdfError, match="OCR took too long"):
        ocr.extract_scanned_pdf(path)


def test_ocr_engine_error_has_a_clear_failure_reason(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            pytesseract.TesseractError(1, "eng data unavailable")
        ),
    )

    with pytest.raises(ScannedPdfError, match="English language data"):
        ocr.extract_scanned_pdf(path)


def test_unreadable_scan_has_a_clear_failure_reason(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    monkeypatch.setattr(pytesseract, "image_to_string", lambda *_args, **_kwargs: "")

    with pytest.raises(ScannedPdfError, match="did not yield enough readable English text"):
        ocr.extract_scanned_pdf(path)


def test_text_based_pdf_does_not_run_ocr(monkeypatch):
    class TextPage:
        def extract_text(self):
            return "A text-based resume with selectable content. " * 10

    class TextPdf:
        pages = [TextPage()]

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(parser.pdfplumber, "open", lambda _path: TextPdf())
    monkeypatch.setattr(
        parser,
        "extract_scanned_pdf",
        lambda _path: pytest.fail("OCR must not run for a text-based PDF"),
    )

    assert parser.extract_text("resume.pdf").startswith("A text-based resume")


def test_scanned_pdf_is_rejected_when_optional_ocr_is_disabled(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    monkeypatch.setattr(parser.settings, "RESUME_OCR_ENABLED", False)
    monkeypatch.setattr(
        parser,
        "extract_scanned_pdf",
        lambda *_: pytest.fail("OCR must remain disabled unless explicitly enabled"),
    )

    with pytest.raises(ScannedPdfError) as error:
        parser.extract_text(str(path))
    assert str(error.value) == OCR_DISABLED_MESSAGE


def test_scanned_pdf_uses_ocr_when_explicitly_enabled(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(image_pdf())
    monkeypatch.setattr(parser.settings, "RESUME_OCR_ENABLED", True)
    monkeypatch.setattr(parser, "extract_scanned_pdf", lambda _: OCR_TEXT)

    assert parser.extract_text(str(path)) == OCR_TEXT
