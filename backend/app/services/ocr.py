"""Bounded English OCR for scanned resume PDFs."""

import math
from pathlib import Path

import pypdfium2 as pdfium
import pytesseract

from app.config import settings
from app.services.scan_check import SCANNED_MESSAGE, ScannedPdfError, is_scanned

MAX_RENDER_EDGE = 2048
MAX_RENDER_PIXELS = 4_000_000
OCR_UNAVAILABLE_MESSAGE = (
    "OCR is unavailable because Tesseract is not installed on the worker. "
    "Install Tesseract OCR with English language data and retry."
)
OCR_PAGE_LIMIT_MESSAGE = (
    f"Scanned PDFs are limited to {settings.RESUME_OCR_MAX_PAGES} pages for OCR. "
    "Upload a shorter PDF."
)
OCR_TIMEOUT_MESSAGE = (
    "OCR took too long on a page. Upload a smaller or clearer PDF and try again."
)
OCR_ENGINE_FAILURE_MESSAGE = (
    "The OCR engine could not read this PDF. Verify Tesseract and its English "
    "language data are installed, or upload a clearer PDF."
)


def extract_scanned_pdf(file_path: str | Path) -> str:
    document = pdfium.PdfDocument(str(file_path))
    try:
        page_count = len(document)
        if page_count == 0:
            raise ScannedPdfError(SCANNED_MESSAGE)
        if page_count > settings.RESUME_OCR_MAX_PAGES:
            raise ScannedPdfError(
                f"Scanned PDFs are limited to {settings.RESUME_OCR_MAX_PAGES} pages for OCR. "
                "Upload a shorter PDF."
            )

        pages: list[str] = []
        for index in range(page_count):
            page = document[index]
            bitmap = None
            image = None
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0:
                    raise ScannedPdfError(SCANNED_MESSAGE)
                scale = min(
                    2.0,
                    MAX_RENDER_EDGE / max(width, height),
                    math.sqrt(MAX_RENDER_PIXELS / (width * height)),
                )
                bitmap = page.render(scale=scale)
                image = bitmap.to_pil()
                try:
                    text = pytesseract.image_to_string(
                        image,
                        lang="eng",
                        config="--psm 3",
                        timeout=settings.RESUME_OCR_PAGE_TIMEOUT_SECONDS,
                    )
                except pytesseract.TesseractNotFoundError as exc:
                    raise ScannedPdfError(OCR_UNAVAILABLE_MESSAGE) from exc
                except pytesseract.TesseractError as exc:
                    raise ScannedPdfError(OCR_ENGINE_FAILURE_MESSAGE) from exc
                except RuntimeError as exc:
                    raise ScannedPdfError(OCR_TIMEOUT_MESSAGE) from exc
                pages.append((text or "").replace("\x00", ""))
            finally:
                if image is not None:
                    image.close()
                if bitmap is not None:
                    bitmap.close()
                page.close()

        if is_scanned(pages):
            raise ScannedPdfError(SCANNED_MESSAGE)
        return "\n".join(pages)
    finally:
        document.close()
