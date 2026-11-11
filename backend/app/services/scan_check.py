"""Detect PDFs with too little selectable text for ordinary parsing."""
import re

MIN_TOTAL_CHARS = 100      # fewer visible characters than this in the whole file: scanned
MIN_CHARS_PER_PAGE = 30    # fewer than this on average per page: scanned
SCANNED_MESSAGE = (
    "This scanned PDF did not yield enough readable English text after OCR. "
    "Upload a clearer, text-based PDF or a DOCX."
)
OCR_DISABLED_MESSAGE = (
    "Scanned or image-only PDFs are not supported unless optional OCR is enabled. "
    "Upload a text-based PDF or a DOCX."
)


class ScannedPdfError(ValueError):
    """Raised when a PDF has pages but (almost) no extractable text."""


class UnreadableResumeError(ValueError):
    """Raised when a supported document contains no extractable resume text."""


UNREADABLE_RESUME_MESSAGE = (
    "No readable text was found. Upload a readable PDF or DOCX file."
)


def is_scanned(page_texts: list[str]) -> bool:
    if not page_texts:
        return True
    visible = len(re.sub(r"\s+", "", "".join(page_texts)))
    return visible < MIN_TOTAL_CHARS or visible / len(page_texts) < MIN_CHARS_PER_PAGE