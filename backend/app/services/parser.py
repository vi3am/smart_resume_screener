"""
Resume text extraction and field parsing.

Name extraction is inherently heuristic: general-purpose spaCy NER was never
trained on resume-specific text, so it regularly misidentifies technical terms,
institution names, and stylized headers as PERSON entities. The functions below
layer multiple targeted filters to catch the failure patterns discovered during
testing against ~15 real and template resumes. This is a documented, accepted
limitation — see the project's test report for the full list of known failure
categories (multi-column layout reordering, domain-vocabulary collisions,
letter-spaced/stylized header text breaking tokenization).
"""

from datetime import date
import logging
import re
import statistics
import threading
import unicodedata

import pdfplumber
import docx
import spacy
from docx.oxml.ns import qn
from docx.table import _Cell, Table
from docx.text.paragraph import Paragraph
from app.config import settings
from app.services.scan_check import (
    MIN_CHARS_PER_PAGE,
    MIN_TOTAL_CHARS,
    OCR_DISABLED_MESSAGE,
    UNREADABLE_RESUME_MESSAGE,
    ScannedPdfError,
    UnreadableResumeError,
    is_scanned,
)
from app.services.fields import (
    _ALL_HEADINGS,
    _norm_heading,
    education_levels,
    has_future_only_experience_dates,
    has_non_education_date_ranges,
    is_known_heading,
    normalize_resume_text,
    years_of_experience,
)
from app.services.ocr import extract_pdf_pages_ocr, extract_scanned_pdf
from app.services.skill_dictionary import SKILL_TERMS, extract_skills

logger = logging.getLogger(__name__)

_nlp_lock = threading.Lock()
_nlp = None


def get_nlp():
    """Lazily load and cache the spaCy English pipeline in a thread-safe manner."""
    global _nlp
    if _nlp is None:
        with _nlp_lock:
            if _nlp is None:
                _nlp = spacy.load("en_core_web_sm")
    return _nlp

# ---------------------------------------------------------------------------
# Contact-field patterns
# ---------------------------------------------------------------------------

EMAIL_PATTERN = r"[\w.+-]+@[\w-]+\.[\w.-]+"
PHONE_PATTERN = r"\+?\d[\d \t().-]{7,}\d"

# Tech/tool/framework terms that keep getting mistaken for person names.
# Living list — expect to keep extending this as new resumes surface new terms.
TECH_TERMS = {
    "jetpack compose", "kotlin", "flutter", "firebase", "langchain",
    "pinecone", "scikit-learn", "matplotlib", "fastapi", "django",
    "laravel", ".net", "c#", "tensorflow", "pytorch",
}

# ---------------------------------------------------------------------------
# Name-filtering vocabularies
# ---------------------------------------------------------------------------

PLACEHOLDER_NAME_PATTERN = re.compile(
    r"\b(lorem|ipsum|dolore|magna|aliqua|consectetur|adipiscing|elit|tempor|"
    r"incididunt|labore|eiusmod|company name|your degree|university name|"
    r"phone|email|contact)\b",
    re.IGNORECASE,
)

URL_DOMAIN_PATTERN = re.compile(
    r"(?:https?://|www\.)?[a-z0-9][a-z0-9.-]+\.[a-z]{2,}"
    r"(?:/[a-z0-9._~:/?#[\]@!$&'()*+,;=%-]*)?",
    re.IGNORECASE,
)

SOCIAL_HANDLE_PATTERN = re.compile(r"^@\w+")

NAME_STOP_WORDS = {
    "about", "me", "contact", "phone", "email", "address", "education",
    "experience", "reference", "language", "company", "company name",
    "university", "university name", "your degree", "job position",
}

RESUME_SECTION_LABELS = {
    "summary", "experience", "education", "skills", "profile", "objective",
    "contact", "projects", "certifications", "references", "work", "history",
    "languages", "interests", "detail", "details", "career", "technical skills",
    "professional skills", "key skills", "core skills", "soft skills",
    "core competencies", "competencies", "expertise", "professional experience",
    "work experience", "employment history", "work history", "academic history",
    "academic background", "educational background", "professional summary",
    "professional profile", "about me", "volunteer experience",
    "volunteer experiences", "language skills", "language skill",
    "computer skills", "computer skill",
}

INSTITUTION_TOKENS = {
    "university", "college", "institute", "academy", "school",
    "polytechnic", "faculty",
}

JOB_TITLE_TOKENS = {
    "accounting", "accountant", "assistant", "associate", "analyst",
    "administrator", "advisor", "consultant", "coordinator", "developer",
    "director", "engineer", "executive", "intern", "manager",
    "officer", "specialist", "supervisor", "lead", "representative",
    "designer", "architect", "scientist", "researcher", "teacher",
    "trainer", "sales", "marketing", "human", "resources",
}

JOB_TITLE_PHRASES = ("executive", "manager", "specialist", "analyst", "consultant")


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------


def _extract_phones(text: str) -> list[str]:
    return [
        phone.strip()
        for phone in re.findall(PHONE_PATTERN, text)
        if sum(character.isdigit() for character in phone) >= 9
    ]

def _strip_nul(text: str) -> str:
    return normalize_resume_text(text)


def _meaningful_char_count(text: str) -> int:
    return len(re.sub(r"[\s\x00-\x1f\x7f]+", "", text or ""))


def _format_page_list(page_numbers: list[int]) -> str:
    if len(page_numbers) == 1:
        return f"page {page_numbers[0]}"
    return "pages " + ", ".join(str(p) for p in page_numbers)


def _format_unextracted_pdf_pages_warning(page_numbers: list[int], *, reason: str) -> str:
    pages_label = _format_page_list(page_numbers)
    verb = "was" if len(page_numbers) == 1 else "were"
    if reason == "ocr_disabled":
        return (
            f"Some PDF pages ({pages_label}) contained little or no selectable text and "
            "could not be extracted while OCR is disabled."
        )
    if reason == "ocr_page_limit":
        return (
            f"Some PDF pages ({pages_label}) contained little or no selectable text and "
            "exceeded the OCR page limit, so they were skipped."
        )
    if reason == "ocr_failed":
        return (
            f"Some PDF pages ({pages_label}) contained little or no selectable text and "
            f"{verb} skipped because OCR could not extract readable text."
        )
    return (
        f"Some PDF pages ({pages_label}) could not be extracted cleanly; "
        "review the original resume file."
    )


def _group_visual_lines(words: list[dict]) -> list[list[dict]]:
    sorted_words = sorted(words, key=lambda w: (float(w["top"]), float(w["x0"])))
    visual_lines: list[list[dict]] = []
    for word in sorted_words:
        if not visual_lines or abs(float(word["top"]) - float(visual_lines[-1][0]["top"])) > 4.0:
            visual_lines.append([word])
        else:
            visual_lines[-1].append(word)
    for line in visual_lines:
        line.sort(key=lambda w: float(w["x0"]))
    return visual_lines


def _render_words_text(words: list[dict]) -> str:
    """Render positioned PDF words in visual reading order, preserving wide gaps as tabs."""
    if not words:
        return ""
    lines = _group_visual_lines(words)
    positive_gaps = [
        float(line[idx + 1]["x0"]) - float(line[idx]["x1"])
        for line in lines
        for idx in range(len(line) - 1)
        if float(line[idx + 1]["x0"]) > float(line[idx]["x1"])
    ]
    median_gap = statistics.median(positive_gaps) if positive_gaps else 4.0
    tab_threshold = max(18.0, 2.5 * median_gap)
    rendered_lines: list[str] = []
    for line in lines:
        parts = [line[0]["text"]]
        for idx in range(1, len(line)):
            gap = float(line[idx]["x0"]) - float(line[idx - 1]["x1"])
            parts.append(("\t" if gap >= tab_threshold else " ") + line[idx]["text"])
        rendered_lines.append("".join(parts))
    return "\n".join(rendered_lines)


def _extract_region_text(region) -> str:
    """Extract text from a PDF page or crop, preserving large horizontal column gaps as tabs."""
    if not hasattr(region, "extract_words"):
        return region.extract_text() or ""
    words = region.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return region.extract_text() or ""
    return _render_words_text(words)


def _line_crosses_split(line: list[dict], split_x: float, min_gutter: float) -> bool:
    if any(float(w["x0"]) < split_x < float(w["x1"]) for w in line):
        return True
    if len(line) < 2:
        return False
    left_side = [w for w in line if float(w["x1"]) <= split_x]
    right_side = [w for w in line if float(w["x0"]) >= split_x]
    return bool(
        left_side
        and right_side
        and (float(right_side[0]["x0"]) - float(left_side[-1]["x1"])) < min_gutter
    )


def _candidate_splits(
    visual_lines: list[list[dict]],
    min_split: float,
    max_split: float,
    min_gutter: float,
) -> list[float]:
    raw_candidates: list[float] = []
    for line in visual_lines:
        for idx in range(len(line) - 1):
            left_x1 = float(line[idx]["x1"])
            right_x0 = float(line[idx + 1]["x0"])
            if right_x0 - left_x1 >= min_gutter:
                mid = (left_x1 + right_x0) / 2.0
                if min_split <= mid <= max_split:
                    raw_candidates.append(mid)
    split_x = min_split
    while split_x <= max_split:
        raw_candidates.append(split_x)
        split_x += 4.0

    deduped: list[float] = []
    seen: set[float] = set()
    for cand in sorted(raw_candidates):
        bucket = round(cand * 2.0) / 2.0
        if bucket not in seen:
            seen.add(bucket)
            deduped.append(cand)
    return deduped


def _measure_split_body(
    body_lines: list[list[dict]],
    split_x: float,
    min_gutter: float,
) -> dict | None:
    crossing_lines = 0
    two_sided_gaps: list[float] = []
    left_internal_gaps = 0
    left_heading_lines = 0
    left_lines_count = 0
    right_lines_count = 0
    left_words_count = 0
    right_words_count = 0
    left_tops: list[float] = []
    left_bottoms: list[float] = []
    right_tops: list[float] = []
    right_bottoms: list[float] = []
    max_left_x1 = float("-inf")
    min_right_x0 = float("inf")

    for line in body_lines:
        if _line_crosses_split(line, split_x, min_gutter):
            crossing_lines += 1
            continue
        left_side = [w for w in line if float(w["x1"]) <= split_x]
        right_side = [w for w in line if float(w["x0"]) >= split_x]
        if left_side and right_side:
            two_sided_gaps.append(float(right_side[0]["x0"]) - float(left_side[-1]["x1"]))
        if left_side:
            left_lines_count += 1
            left_words_count += len(left_side)
            if is_known_heading(" ".join(w["text"] for w in left_side)):
                left_heading_lines += 1
            left_tops.append(min(float(w["top"]) for w in left_side))
            left_bottoms.append(max(float(w["bottom"]) for w in left_side))
            max_left_x1 = max(max_left_x1, max(float(w["x1"]) for w in left_side))
            if any(
                float(left_side[idx + 1]["x0"]) - float(left_side[idx]["x1"]) >= min_gutter
                for idx in range(len(left_side) - 1)
            ):
                left_internal_gaps += 1
        if right_side:
            right_lines_count += 1
            right_words_count += len(right_side)
            right_tops.append(min(float(w["top"]) for w in right_side))
            right_bottoms.append(max(float(w["bottom"]) for w in right_side))
            min_right_x0 = min(min_right_x0, min(float(w["x0"]) for w in right_side))

    max_crossing = min(3, max(1, len(body_lines) // 10)) if len(body_lines) >= 12 else 0
    if (
        crossing_lines > max_crossing
        or (body_lines and (crossing_lines / len(body_lines)) > 0.12)
        or left_lines_count < 5
        or right_lines_count < 5
        or left_words_count < 10
        or right_words_count < 10
    ):
        return None
    if (
        left_lines_count > 0
        and (left_heading_lines / left_lines_count) >= 0.55
        and left_words_count < 0.15 * (left_words_count + right_words_count)
    ):
        return None

    effective_gap = min(two_sided_gaps) if two_sided_gaps else (min_right_x0 - max_left_x1)
    if effective_gap < min_gutter:
        return None

    left_span = max(left_bottoms) - min(left_tops)
    right_span = max(right_bottoms) - min(right_tops)
    min_span = min(left_span, right_span)
    overlap = max(
        0.0,
        min(max(left_bottoms), max(right_bottoms)) - max(min(left_tops), min(right_tops)),
    )
    strong_disjoint_columns = (
        left_lines_count >= 8
        and right_lines_count >= 8
        and left_words_count >= 15
        and right_words_count >= 15
        and effective_gap >= max(16.0, 1.5 * min_gutter)
        and max_left_x1 <= split_x <= min_right_x0
    )
    if min_span > 0 and (overlap / min_span) < 0.35 and not strong_disjoint_columns:
        return None

    return {
        "crossing_lines": crossing_lines,
        "left_internal_gaps": left_internal_gaps,
        "effective_gap": effective_gap,
        "balance": -abs(left_lines_count - right_lines_count),
        "min_left_top": min(left_tops),
        "min_right_top": min(right_tops),
    }


def _detect_two_column_split(
    page,
    *,
    words: list[dict] | None = None,
) -> tuple[float, float, float] | None:
    """Detect a clear vertical gutter dividing a two-column PDF page body.

    Returns ``(split_x, body_top, body_bottom)`` when the page contains two
    side-by-side columns separated by a clear gutter in ``[0.25 * width, 0.65 * width]``
    (with an optional full-width or top-asymmetric header banner above ``body_top``
    and optional full-width footer below ``body_bottom``), or ``None`` for standard
    single-column pages.
    """
    width = getattr(page, "width", 0) or 0
    height = getattr(page, "height", 0) or 0
    if width <= 0 or height <= 0:
        return None
    if words is None:
        if not hasattr(page, "extract_words"):
            return None
        words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if len(words) < 20:
        return None

    visual_lines = _group_visual_lines(words)
    line_gaps = [
        float(visual_lines[i + 1][0]["top"]) - float(visual_lines[i][0]["top"])
        for i in range(len(visual_lines) - 1)
        if float(visual_lines[i + 1][0]["top"]) > float(visual_lines[i][0]["top"])
    ]
    median_line_gap = statistics.median(line_gaps) if line_gaps else 12.0

    px0, py0, px1, py1 = getattr(page, "bbox", (0.0, 0.0, float(width), float(height)))
    min_gutter = max(10.0, 0.017 * float(width))
    min_split = px0 + 0.22 * width
    max_split = px0 + 0.72 * width
    max_banner_y = py0 + 0.35 * height
    best: tuple[int, int, float, int, float, float, float] | None = None

    for split_x in _candidate_splits(visual_lines, min_split, max_split, min_gutter):
        last_banner_crossing = -1
        for idx, line in enumerate(visual_lines):
            if float(line[0]["top"]) > max_banner_y:
                break
            if _line_crosses_split(line, split_x, min_gutter):
                last_banner_crossing = idx

        body_start_idx = last_banner_crossing + 1
        if last_banner_crossing >= 0:
            absorbed = 0
            while body_start_idx < len(visual_lines) and absorbed < 2:
                line = visual_lines[body_start_idx]
                curr_top = float(line[0]["top"])
                if curr_top > max_banner_y:
                    break
                left_side = [w for w in line if float(w["x1"]) <= split_x]
                right_side = [w for w in line if float(w["x0"]) >= split_x]
                if bool(left_side) == bool(right_side):
                    break
                if body_start_idx + 1 >= len(visual_lines):
                    break
                next_top = float(visual_lines[body_start_idx + 1][0]["top"])
                if next_top - curr_top > max(16.0, 1.5 * median_line_gap):
                    body_start_idx += 1
                    absorbed += 1
                else:
                    break

        top_words = [w for line in visual_lines[:body_start_idx] for w in line]
        body_lines = list(visual_lines[body_start_idx:])
        if not body_lines or len(top_words) > 0.35 * len(words):
            continue

        footer_peeled = 0
        footer_words = 0
        while footer_peeled < 2 and len(body_lines) > 6:
            tail = body_lines[-1]
            if not _line_crosses_split(tail, split_x, min_gutter):
                break
            if footer_words + len(tail) > 0.12 * len(words):
                break
            footer_words += len(tail)
            body_lines.pop()
            footer_peeled += 1

        metrics = _measure_split_body(body_lines, split_x, min_gutter)
        if metrics is None:
            continue

        effective_body_start = body_start_idx
        col_top_delta = abs(metrics["min_left_top"] - metrics["min_right_top"])
        lower_col_top = max(metrics["min_left_top"], metrics["min_right_top"])
        if col_top_delta >= max(36.0, 2.5 * median_line_gap) and lower_col_top <= float(py0) + 0.52 * float(height):
            asym_limit = lower_col_top - 2.0
            peeled = 0
            for line in body_lines:
                if float(line[0]["top"]) >= asym_limit:
                    break
                line_text = " ".join(w["text"] for w in line)
                if is_known_heading(line_text):
                    break
                peeled += 1
            if 1 <= peeled <= 8:
                peeled_words = sum(len(line) for line in body_lines[:peeled])
                if len(top_words) + peeled_words <= 0.35 * len(words):
                    peeled_metrics = _measure_split_body(body_lines[peeled:], split_x, min_gutter)
                    if peeled_metrics is not None:
                        body_lines = body_lines[peeled:]
                        effective_body_start += peeled
                        metrics = peeled_metrics

        raw_body_top = (
            max(float(py0), min(float(w["top"]) for w in body_lines[0]) - 2.0)
            if effective_body_start > 0
            else float(py0)
        )
        raw_body_bottom = (
            min(float(py1), max(float(w["bottom"]) for line in body_lines for w in line) + 2.0)
            if footer_peeled > 0
            else float(py1)
        )
        body_top = min(max(float(py0), raw_body_top), float(py1))
        body_bottom = min(max(body_top, raw_body_bottom), float(py1))

        banner_two_col_lines = sum(
            1
            for line in visual_lines[:body_start_idx]
            if not _line_crosses_split(line, split_x, min_gutter)
            and any(float(w["x1"]) <= split_x for w in line)
            and any(float(w["x0"]) >= split_x for w in line)
        )
        score = (
            -metrics["crossing_lines"],
            -banner_two_col_lines,
            -metrics["left_internal_gaps"],
            round(metrics["effective_gap"], 1),
            metrics["balance"],
            split_x,
            body_top,
            body_bottom,
        )
        if best is None or score > best:
            best = score

    if best is None:
        return None
    return best[-3], best[-2], best[-1]


def _detect_embedded_two_column_band(
    page,
    *,
    words: list[dict] | None = None,
) -> tuple[float, float, float] | None:
    """Detect a clean middle or trailing two-column headed band on a single-column page."""
    width = getattr(page, "width", 0) or 0
    height = getattr(page, "height", 0) or 0
    if width <= 0 or height <= 0:
        return None
    if words is None:
        if not hasattr(page, "extract_words"):
            return None
        words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if len(words) < 20:
        return None

    visual_lines = _group_visual_lines(words)
    px0, py0, px1, py1 = getattr(page, "bbox", (0.0, 0.0, float(width), float(height)))
    min_gutter = max(10.0, 0.017 * float(width))
    min_split = px0 + 0.22 * width
    max_split = px0 + 0.72 * width
    min_band_top = float(py0) + 0.20 * float(height)
    best: tuple[int, float, float, float, float] | None = None

    splits = _candidate_splits(visual_lines, min_split, max_split, min_gutter)
    for start_idx in range(1, len(visual_lines) - 3):
        band_top_y = min(float(w["top"]) for w in visual_lines[start_idx])
        if band_top_y < min_band_top:
            continue
        for split_x in splits:
            if _line_crosses_split(visual_lines[start_idx], split_x, min_gutter):
                continue
            end_idx = start_idx
            while end_idx < len(visual_lines) and not _line_crosses_split(
                visual_lines[end_idx], split_x, min_gutter
            ):
                end_idx += 1
            if end_idx - start_idx < 4:
                continue

            band_lines = visual_lines[start_idx:end_idx]
            last_left_rel = -1
            last_right_rel = -1
            for rel_idx, line in enumerate(band_lines):
                if any(float(w["x1"]) <= split_x for w in line):
                    last_left_rel = rel_idx
                if any(float(w["x0"]) >= split_x for w in line):
                    last_right_rel = rel_idx

            if last_left_rel >= 0 and last_right_rel >= 0 and last_left_rel != last_right_rel:
                shorter_end = min(last_left_rel, last_right_rel)
                for rel_idx in range(shorter_end + 1, len(band_lines)):
                    line_text = " ".join(w["text"] for w in band_lines[rel_idx])
                    if is_known_heading(line_text):
                        end_idx = start_idx + rel_idx
                        band_lines = visual_lines[start_idx:end_idx]
                        break

            left_lines: list[list[dict]] = []
            right_lines: list[list[dict]] = []
            gaps: list[float] = []
            for line in band_lines:
                left_side = [w for w in line if float(w["x1"]) <= split_x]
                right_side = [w for w in line if float(w["x0"]) >= split_x]
                if left_side and right_side:
                    gaps.append(float(right_side[0]["x0"]) - float(left_side[-1]["x1"]))
                if left_side:
                    left_lines.append(left_side)
                if right_side:
                    right_lines.append(right_side)
            if len(left_lines) < 3 or len(right_lines) < 3:
                continue
            left_wc = sum(len(l) for l in left_lines)
            right_wc = sum(len(r) for r in right_lines)
            if left_wc < 6 or right_wc < 6:
                continue
            effective_gap = min(gaps) if gaps else min_gutter
            if effective_gap < min_gutter:
                continue
            left_first = " ".join(w["text"] for w in left_lines[0])
            right_first = " ".join(w["text"] for w in right_lines[0])
            if not (is_known_heading(left_first) and is_known_heading(right_first)):
                continue
            left_tops = [min(float(w["top"]) for w in l) for l in left_lines]
            left_bottoms = [max(float(w["bottom"]) for w in l) for l in left_lines]
            right_tops = [min(float(w["top"]) for w in r) for r in right_lines]
            right_bottoms = [max(float(w["bottom"]) for w in r) for r in right_lines]
            min_span = min(max(left_bottoms) - min(left_tops), max(right_bottoms) - min(right_tops))
            overlap = max(
                0.0,
                min(max(left_bottoms), max(right_bottoms)) - max(min(left_tops), min(right_tops)),
            )
            if min_span > 0 and (overlap / min_span) < 0.40:
                continue
            left_min_x0 = min(float(w["x0"]) for l in left_lines[1:] for w in l)
            right_min_x0 = min(float(w["x0"]) for r in right_lines[1:] for w in r)
            headings_aligned = int(
                abs(float(left_lines[0][0]["x0"]) - left_min_x0) <= min_gutter
                and abs(float(right_lines[0][0]["x0"]) - right_min_x0) <= min_gutter
            )
            band_top = min(max(float(py0), band_top_y - 2.0), float(py1))
            band_bottom = (
                float(py1)
                if end_idx == len(visual_lines)
                else min(
                    max(band_top, max(float(w["bottom"]) for line in band_lines for w in line) + 2.0),
                    float(py1),
                )
            )
            score = (
                headings_aligned,
                left_wc + right_wc,
                -abs(left_wc - right_wc),
                round(effective_gap, 1),
                split_x,
                band_top,
                band_bottom,
            )
            if best is None or score > best:
                best = score
    if best is None:
        return None
    return best[-3], best[-2], best[-1]


def _extract_pdf_page_text(page) -> str:
    """Extract text from a PDF page, partitioning words by midpoint to avoid crop drops."""
    if not hasattr(page, "extract_words"):
        return page.extract_text() or ""
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return page.extract_text() or ""

    layout = _detect_two_column_split(page, words=words)
    if layout is not None:
        split_x, body_top, body_bottom = layout
        header_words: list[dict] = []
        left_words: list[dict] = []
        right_words: list[dict] = []
        footer_words: list[dict] = []
        for w in words:
            mid_y = (float(w["top"]) + float(w["bottom"])) / 2.0
            mid_x = (float(w["x0"]) + float(w["x1"])) / 2.0
            if mid_y < body_top:
                header_words.append(w)
            elif mid_y > body_bottom:
                footer_words.append(w)
            elif mid_x < split_x:
                left_words.append(w)
            else:
                right_words.append(w)
        segments = [
            seg
            for seg in (
                _render_words_text(header_words).strip(),
                _render_words_text(left_words).strip(),
                _render_words_text(right_words).strip(),
                _render_words_text(footer_words).strip(),
            )
            if seg
        ]
        if segments:
            return "\n".join(segments)

    embedded_band = _detect_embedded_two_column_band(page, words=words)
    if embedded_band is not None:
        split_x, band_top, band_bottom = embedded_band
        top_words: list[dict] = []
        left_words = []
        right_words = []
        bottom_words: list[dict] = []
        for w in words:
            mid_y = (float(w["top"]) + float(w["bottom"])) / 2.0
            mid_x = (float(w["x0"]) + float(w["x1"])) / 2.0
            if mid_y < band_top:
                top_words.append(w)
            elif mid_y > band_bottom:
                bottom_words.append(w)
            elif mid_x < split_x:
                left_words.append(w)
            else:
                right_words.append(w)
        segments = [
            seg
            for seg in (
                _render_words_text(top_words).strip(),
                _render_words_text(left_words).strip(),
                _render_words_text(right_words).strip(),
                _render_words_text(bottom_words).strip(),
            )
            if seg
        ]
        if segments:
            return "\n".join(segments)

    return _render_words_text(words)


def _extract_docx_cell_lines(
    cell_elem,
    doc,
    visited_ps: set,
    visited_tcs: set,
    depth: int,
    max_depth: int,
) -> list[str]:
    if depth > max_depth:
        return []
    if cell_elem in visited_tcs:
        return []
    visited_tcs.add(cell_elem)
    return _extract_docx_container_lines(cell_elem, doc, visited_ps, visited_tcs, depth + 1, max_depth)


def _extract_docx_table_lines(
    tbl_elem,
    doc,
    visited_ps: set,
    visited_tcs: set,
    depth: int,
    max_depth: int,
) -> list[str]:
    if depth > max_depth:
        return []
    table = Table(tbl_elem, doc)
    row_cell_blocks: list[list[tuple[int, list[str]]]] = []
    max_cols = 0
    has_rich_or_headed_layout = False

    for row in table.rows:
        row_cells: list[tuple[int, list[str]]] = []
        row_seen_in_row: set = set()
        for col_idx, cell in enumerate(row.cells):
            tc_elem = cell._tc
            if tc_elem in row_seen_in_row or tc_elem in visited_tcs:
                continue
            row_seen_in_row.add(tc_elem)
            cell_lines = _extract_docx_cell_lines(tc_elem, doc, visited_ps, visited_tcs, depth + 1, max_depth)
            if not cell_lines:
                continue
            has_nested_tbl = any(True for _ in tc_elem.iterchildren(qn("w:tbl")))
            if len(cell_lines) > 1 or has_nested_tbl or any(is_known_heading(l) for l in cell_lines):
                has_rich_or_headed_layout = True
            row_cells.append((col_idx, cell_lines))
            max_cols = max(max_cols, col_idx + 1)
        if row_cells:
            row_cell_blocks.append(row_cells)

    if not row_cell_blocks:
        return []

    is_multicolumn_layout = max_cols >= 2 and has_rich_or_headed_layout
    if is_multicolumn_layout:
        columns: dict[int, list[str]] = {}
        for row_cells in row_cell_blocks:
            for col_idx, cell_lines in row_cells:
                columns.setdefault(col_idx, []).extend(cell_lines)
        ordered_lines: list[str] = []
        for col_idx in sorted(columns):
            ordered_lines.extend(columns[col_idx])
        return ordered_lines

    simple_lines: list[str] = []
    for row_cells in row_cell_blocks:
        joined = "\t".join(" ".join(cell_lines) for _, cell_lines in row_cells)
        if joined.strip():
            simple_lines.append(joined)
    return simple_lines


def _extract_docx_container_lines(
    container_elem,
    doc,
    visited_ps: set,
    visited_tcs: set,
    depth: int = 0,
    max_depth: int = 16,
) -> list[str]:
    if container_elem is None or depth > max_depth:
        return []
    collected: list[str] = []
    for child in container_elem.iterchildren():
        tag = child.tag
        if tag == qn("w:p"):
            if child in visited_ps:
                continue
            visited_ps.add(child)
            p_text = Paragraph(child, doc).text
            if p_text.strip():
                collected.append(p_text)
        elif tag == qn("w:tbl"):
            collected.extend(
                _extract_docx_table_lines(child, doc, visited_ps, visited_tcs, depth + 1, max_depth)
            )
        elif tag == qn("w:sdt"):
            sdt_content = child.find(qn("w:sdtContent"))
            target = sdt_content if sdt_content is not None else child
            collected.extend(
                _extract_docx_container_lines(target, doc, visited_ps, visited_tcs, depth + 1, max_depth)
            )
    return collected


def _collect_docx_textbox_lines(
    root_elems: list,
    doc,
    visited_ps: set,
    seen_lines: set[str],
) -> list[str]:
    extra: list[str] = []
    for root in root_elems:
        if root is None:
            continue
        for txbx in root.iter(qn("w:txbxContent")):
            for p_elem in txbx.iter(qn("w:p")):
                if p_elem in visited_ps:
                    continue
                visited_ps.add(p_elem)
                tb_text = Paragraph(p_elem, doc).text
                stripped = tb_text.strip()
                if stripped and stripped not in seen_lines:
                    seen_lines.add(stripped)
                    extra.append(tb_text)
    return extra


def extract_text_with_warnings(file_path: str) -> tuple[str, list[str]]:
    lower_path = file_path.lower()
    if lower_path.endswith(".pdf"):
        pages: list[str] = []
        failed_pages: list[int] = []
        with pdfplumber.open(file_path) as pdf:
            for idx, page in enumerate(pdf.pages):
                try:
                    pages.append(_strip_nul(_extract_pdf_page_text(page)))
                except Exception:
                    logger.warning("Failed extracting PDF page=%s file=%s", idx + 1, file_path, exc_info=True)
                    failed_pages.append(idx + 1)
                    pages.append("")
        if not pages or len(failed_pages) == len(pages):
            raise UnreadableResumeError(UNREADABLE_RESUME_MESSAGE)

        warnings: list[str] = []
        if is_scanned(pages):
            if not settings.RESUME_OCR_ENABLED:
                raise ScannedPdfError(OCR_DISABLED_MESSAGE)
            ocr_text = _strip_nul(extract_scanned_pdf(file_path))
            if _meaningful_char_count(ocr_text) < MIN_TOTAL_CHARS:
                warnings.append(WARNING_LOW_EXTRACTED_TEXT)
            return ocr_text, warnings

        failed_set = set(failed_pages)
        sparse_indices = [
            idx
            for idx, page_text in enumerate(pages)
            if (idx + 1) not in failed_set and _meaningful_char_count(page_text) < MIN_CHARS_PER_PAGE
        ]
        if failed_pages:
            warnings.append(_format_unextracted_pdf_pages_warning(failed_pages, reason="extract_error"))

        if sparse_indices:
            if not settings.RESUME_OCR_ENABLED:
                warnings.append(
                    _format_unextracted_pdf_pages_warning([i + 1 for i in sparse_indices], reason="ocr_disabled")
                )
            elif len(sparse_indices) > settings.RESUME_OCR_MAX_PAGES:
                warnings.append(
                    _format_unextracted_pdf_pages_warning([i + 1 for i in sparse_indices], reason="ocr_page_limit")
                )
            else:
                try:
                    ocr_pages = extract_pdf_pages_ocr(file_path, sparse_indices)
                    unextracted_sparse: list[int] = []
                    for idx in sparse_indices:
                        ocr_page_text = _strip_nul(ocr_pages.get(idx, ""))
                        if _meaningful_char_count(ocr_page_text) >= MIN_CHARS_PER_PAGE:
                            pages[idx] = ocr_page_text
                        else:
                            unextracted_sparse.append(idx + 1)
                    if unextracted_sparse:
                        warnings.append(
                            _format_unextracted_pdf_pages_warning(unextracted_sparse, reason="ocr_failed")
                        )
                except ScannedPdfError:
                    warnings.append(
                        _format_unextracted_pdf_pages_warning([i + 1 for i in sparse_indices], reason="ocr_failed")
                    )

        full_text = normalize_resume_text("\n".join(p for p in pages if p.strip()))
        meaningful_len = _meaningful_char_count(full_text)
        if meaningful_len == 0:
            raise UnreadableResumeError(UNREADABLE_RESUME_MESSAGE)
        if meaningful_len < MIN_TOTAL_CHARS:
            warnings.append(WARNING_LOW_EXTRACTED_TEXT)
        return full_text, list(dict.fromkeys(warnings))

    elif lower_path.endswith(".docx"):
        d = docx.Document(file_path)
        lines: list[str] = []
        seen_hf_parts: set = set()
        seen_hf_lines: set[str] = set()
        visited_ps: set = set()
        visited_tcs: set = set()
        extra_roots: list = [d.element.body]

        def _collect_part(part) -> list[str]:
            if part is None or getattr(part, "is_linked_to_previous", False):
                return []
            elem = getattr(part, "_element", None)
            if elem is None or elem in seen_hf_parts:
                return []
            seen_hf_parts.add(elem)
            extra_roots.append(elem)
            collected: list[str] = []
            for line in _extract_docx_container_lines(elem, d, visited_ps, visited_tcs):
                norm_line = normalize_resume_text(line).strip()
                if norm_line and norm_line not in seen_hf_lines:
                    seen_hf_lines.add(norm_line)
                    collected.append(line)
            return collected

        for section in d.sections:
            for hdr_attr in ("first_page_header", "header", "even_page_header"):
                lines.extend(_collect_part(getattr(section, hdr_attr, None)))

        lines.extend(_extract_docx_container_lines(d.element.body, d, visited_ps, visited_tcs))

        seen_lines = {normalize_resume_text(line).strip() for line in lines if line.strip()}
        lines.extend(_collect_docx_textbox_lines(extra_roots, d, visited_ps, seen_lines))

        for section in d.sections:
            for ftr_attr in ("first_page_footer", "footer", "even_page_footer"):
                for ftr_line in _collect_part(getattr(section, ftr_attr, None)):
                    if normalize_resume_text(ftr_line).strip() not in seen_lines:
                        lines.append(ftr_line)

        text = normalize_resume_text("\n".join(lines)).strip()
        meaningful_len = _meaningful_char_count(text)
        if meaningful_len == 0:
            raise UnreadableResumeError(UNREADABLE_RESUME_MESSAGE)
        warnings = [WARNING_LOW_EXTRACTED_TEXT] if meaningful_len < MIN_TOTAL_CHARS else []
        return text, warnings

    raise ValueError(f"Unsupported file type: {file_path}")


def extract_text(file_path: str) -> str:
    text, _warnings = extract_text_with_warnings(file_path)
    return text


_DEFAULT_EXTRACT_TEXT = extract_text


# ---------------------------------------------------------------------------
# Name-candidate filters
# ---------------------------------------------------------------------------

def _tokens(candidate: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", candidate.lower())
    return set(re.findall(r"[a-z0-9]+", cleaned))


def looks_like_placeholder_name(candidate: str) -> bool:
    """Lorem-ipsum text, generic stop-words, or a candidate made up entirely
    of resume-section vocabulary (e.g. 'Summary Experience')."""
    if not candidate:
        return True

    cleaned_text = re.sub(r"[^a-z0-9\s]+", " ", candidate.lower())
    if PLACEHOLDER_NAME_PATTERN.search(cleaned_text):
        return True

    simple = re.sub(r"\s+", " ", cleaned_text).strip()
    if simple in NAME_STOP_WORDS:
        return True

    tokens = _tokens(candidate)
    if tokens and tokens.issubset(RESUME_SECTION_LABELS):
        return True

    return False


def looks_like_job_title(candidate: str) -> bool:
    """Rejects job-title/department fragments like 'Accounting Executive'."""
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", candidate.lower())
    tokens = _tokens(candidate)

    if tokens.intersection(JOB_TITLE_TOKENS):
        return True

    if any(word in cleaned for word in JOB_TITLE_PHRASES):
        return True

    return False


def looks_like_institution(candidate: str) -> bool:
    """Rejects education-institution names like 'Wardiere University'."""
    return bool(_tokens(candidate).intersection(INSTITUTION_TOKENS))


def _is_letter(ch: str) -> bool:
    return unicodedata.category(ch).startswith("L")


def _is_name_char(ch: str) -> bool:
    return unicodedata.category(ch).startswith(("L", "M"))


def _is_cased_letter(ch: str) -> bool:
    return unicodedata.category(ch) in {"Lu", "Ll", "Lt"}


def is_title_or_upper_case(candidate: str) -> bool:
    """Real names are Title Case ('John Smith', 'J. R. Smith', 'José García'),
    ALL CAPS ('JOHN SMITH'), or caseless Unicode scripts (e.g. Khmer); never
    lowercase Latin words or punctuation/layout markers."""
    if not candidate:
        return False
    candidate = unicodedata.normalize("NFC", candidate.strip())
    if not candidate or len(candidate) > 80 or not any(_is_letter(ch) for ch in candidate):
        return False

    if any(not (_is_name_char(ch) or ch.isspace() or ch in "'’-.") for ch in candidate):
        return False

    tokens = candidate.split()
    if not tokens:
        return False

    for token in tokens:
        if "." in token:
            if not token.endswith("."):
                return False
            parts = token[:-1].split(".")
            if not parts or any(len(p) != 1 or not _is_letter(p) or (_is_cased_letter(p) and not p.isupper()) for p in parts):
                return False
            continue
        parts = re.split(r"['’-]", token)
        if any(not p or not any(_is_letter(ch) for ch in p) or any(not _is_name_char(ch) for ch in p) for p in parts):
            return False
        token_letters = [ch for ch in token if _is_letter(ch)]
        token_has_cased = any(_is_cased_letter(ch) for ch in token_letters)
        token_all_upper = token_has_cased and all(
            ch.isupper() for ch in token_letters if _is_cased_letter(ch)
        )
        first_letter = next((ch for ch in parts[0] if _is_letter(ch)), "")
        if _is_cased_letter(first_letter) and not (first_letter.isupper() or token_all_upper):
            return False
    return True


def contains_section_label(candidate: str) -> bool:
    """True if ANY word in the candidate overlaps a resume section label —
    catches entities where NER merged a real name with adjacent header text,
    e.g. 'LILA Career Summary'. Any overlap is enough to reject; a genuine
    name should never share a token with a section header."""
    return bool(_tokens(candidate) & RESUME_SECTION_LABELS)


def looks_like_real_name(candidate: str) -> bool:
    if not candidate:
        return False
    candidate = unicodedata.normalize("NFC", candidate.strip())
    if not candidate:
        return False

    if looks_like_placeholder_name(candidate):
        return False

    if looks_like_job_title(candidate):
        return False

    if looks_like_institution(candidate):
        return False

    if URL_DOMAIN_PATTERN.search(candidate):
        return False

    if SOCIAL_HANDLE_PATTERN.match(candidate.strip()):
        return False

    if not is_title_or_upper_case(candidate):
        return False

    if len(candidate.split()) > 5:
        return False

    if candidate.casefold() in SKILL_TERMS:
        return False

    if candidate.lower() in TECH_TERMS:
        return False

    if re.search(EMAIL_PATTERN, candidate):
        return False

    if re.search(PHONE_PATTERN, candidate):
        return False

    if any(token.isdigit() for token in candidate.split()):
        return False

    if "\n" in candidate:
        return False

    if re.search(r"[\+\-\d]{7,}", candidate):
        return False

    if contains_section_label(candidate):
        return False

    words = candidate.split()
    if len(words) >= 3 and all(len(w) == 1 and w.isalpha() for w in words):
        return False

    return True


def strip_known_noise(candidate: str) -> str:
    """If a section-label word got merged into an entity span (e.g. NER
    returning 'LILA Career Summary'), strip the noise words out and see if
    what remains still looks like a plausible (partial) name."""
    words = candidate.split()
    cleaned_words = [w for w in words if w.lower() not in RESUME_SECTION_LABELS]
    return " ".join(cleaned_words).strip()




# ---------------------------------------------------------------------------
# Parse-quality warnings
# ---------------------------------------------------------------------------

WARNING_LOW_EXTRACTED_TEXT = (
    "Very little readable text was extracted (under 100 characters). "
    "Review the resume file manually; it may be incomplete or contain embedded images."
)
WARNING_NO_STRUCTURED_FIELDS = (
    "No skills, work experience, or education were extracted. "
    "Check the extracted text for layout issues or add skills manually."
)
WARNING_NO_SKILLS = (
    "No skills were extracted from this resume. "
    "Review the extracted text or add skills manually."
)
WARNING_EXPERIENCE_DATES_UNPARSED = (
    "Date ranges were found in the resume text, but 0 years of work experience "
    "were extracted. Check section headings or column layout."
)
WARNING_EXPERIENCE_DATES_IN_FUTURE = (
    "Experience date ranges appear to be in the future (likely template placeholder dates), "
    "so 0 years of work experience were extracted."
)
_SKILL_DERIVED_WARNINGS = {WARNING_NO_SKILLS, WARNING_NO_STRUCTURED_FIELDS}


_INTRO_AND_EXP_HEADINGS = {
    "profile", "professional profile", "summary", "professional summary",
    "about me", "experience", "work experience", "career summary",
}


def _strip_reference_sections(text: str) -> str:
    """Exclude Reference/References sections so referee names and contacts do not leak."""
    lines = text.splitlines()
    kept: list[str] = []
    in_references = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        heading = _norm_heading(stripped) if stripped else ""
        if heading in {"reference", "references"}:
            in_references = True
            continue
        if in_references:
            if heading and heading in _ALL_HEADINGS:
                in_references = False
                kept.append(line)
                continue
            if stripped and looks_like_real_name(stripped):
                upcoming = [l.strip() for l in lines[idx + 1 :] if l.strip()][:2]
                if any(_norm_heading(u) in _INTRO_AND_EXP_HEADINGS for u in upcoming):
                    in_references = False
                    kept.append(line)
                    continue
            continue
        kept.append(line)
    return "\n".join(kept)


def _collect_parse_warnings(
    text: str,
    skills: list[str],
    years_exp: float,
    completed_edu: str | None,
    in_progress_edu: str | None,
    *,
    as_of: date | None = None,
) -> list[str]:
    warnings: list[str] = []
    if _meaningful_char_count(text) < MIN_TOTAL_CHARS:
        warnings.append(WARNING_LOW_EXTRACTED_TEXT)
    no_skills = not skills
    no_exp = not years_exp
    no_edu = completed_edu is None and in_progress_edu is None
    if no_skills and no_exp and no_edu:
        warnings.append(WARNING_NO_STRUCTURED_FIELDS)
        return warnings
    if no_skills:
        warnings.append(WARNING_NO_SKILLS)
    if no_exp:
        if has_future_only_experience_dates(text, as_of=as_of):
            warnings.append(WARNING_EXPERIENCE_DATES_IN_FUTURE)
        elif has_non_education_date_ranges(text):
            warnings.append(WARNING_EXPERIENCE_DATES_UNPARSED)
    return warnings


def reconcile_parse_warnings_after_skill_review(
    parsed: dict,
    raw_text: str | None = None,
) -> list[str]:
    """Update parse warnings after manual skill edits on a completed resume."""
    existing = [
        w.strip()
        for w in (parsed.get("parse_warnings") or [])
        if isinstance(w, str) and w.strip()
    ]
    unrelated = [w for w in existing if w not in _SKILL_DERIVED_WARNINGS]

    if not parsed.get("skills"):
        no_exp = not parsed.get("years_experience")
        no_edu = parsed.get("education_level") is None and parsed.get("education_in_progress") is None
        restored = list(unrelated)
        if no_exp and no_edu:
            restored = [
                w
                for w in restored
                if w not in {WARNING_EXPERIENCE_DATES_UNPARSED, WARNING_EXPERIENCE_DATES_IN_FUTURE}
            ]
            restored.append(WARNING_NO_STRUCTURED_FIELDS)
        else:
            restored.append(WARNING_NO_SKILLS)
        return list(dict.fromkeys(restored))

    had_no_fields_warning = WARNING_NO_STRUCTURED_FIELDS in existing
    updated = list(unrelated)
    if had_no_fields_warning and not parsed.get("years_experience") and raw_text:
        if (
            has_future_only_experience_dates(raw_text)
            and WARNING_EXPERIENCE_DATES_IN_FUTURE not in updated
        ):
            updated.append(WARNING_EXPERIENCE_DATES_IN_FUTURE)
        elif (
            has_non_education_date_ranges(raw_text)
            and WARNING_EXPERIENCE_DATES_UNPARSED not in updated
        ):
            updated.append(WARNING_EXPERIENCE_DATES_UNPARSED)
    return list(dict.fromkeys(updated))


# ---------------------------------------------------------------------------
# Main parsing entry point
# ---------------------------------------------------------------------------

def _header_window(text: str, max_lines: int = 8) -> str:
    """First few lines of the document — respects word/line boundaries,
    unlike a raw character slice which can truncate mid-word."""
    lines = text.splitlines()
    return "\n".join(lines[:max_lines])


def _is_valid_candidate_name(candidate: str, found_skills_cf: set[str]) -> bool:
    return looks_like_real_name(candidate) and candidate.casefold() not in found_skills_cf


def _match_name_at(
    lines: list[str],
    idx: int,
    found_skills_cf: set[str],
) -> str | None:
    candidate = lines[idx]
    for seg in candidate.split("\t") if "\t" in candidate else (candidate,):
        seg = seg.strip()
        if not seg:
            continue
        if _is_valid_candidate_name(seg, found_skills_cf):
            if len(seg.split()) == 1 and "\t" not in candidate and idx + 1 < len(lines):
                nxt = lines[idx + 1]
                seg_has_cased = any(_is_cased_letter(ch) for ch in seg)
                nxt_has_cased = any(_is_cased_letter(ch) for ch in nxt)
                compatible_case = (not seg_has_cased and not nxt_has_cased) or (seg.isupper() == nxt.isupper())
                if (
                    len(nxt.split()) == 1
                    and compatible_case
                    and _is_valid_candidate_name(f"{seg} {nxt}", found_skills_cf)
                ):
                    return f"{seg} {nxt}"
            return seg
        repaired = strip_known_noise(seg)
        if len(repaired.split()) >= 2 and _is_valid_candidate_name(repaired, found_skills_cf):
            return repaired
    return None


def parse_resume(
    text: str,
    *,
    as_of: date | None = None,
    extra_warnings: list[str] | None = None,
) -> dict:
    text = normalize_resume_text(text)
    found_skills = extract_skills(text)
    found_skills_cf = {skill.casefold() for skill in found_skills}

    non_ref_text = _strip_reference_sections(text)
    emails = re.findall(EMAIL_PATTERN, non_ref_text)
    phones = _extract_phones(non_ref_text)

    # Priority 1: header lines appearing BEFORE the first known section heading.
    # Avoids mistaking left-sidebar skills (e.g. "Public Relations") for names.
    name = None
    non_ref_lines = [line.strip() for line in non_ref_text.splitlines() if line.strip()]
    header_lines: list[str] = []
    for candidate in non_ref_lines[:14]:
        if is_known_heading(candidate) or (
            "\t" in candidate and is_known_heading(candidate.split("\t", 1)[0].strip())
        ):
            break
        header_lines.append(candidate)
    for idx in range(len(header_lines)):
        name = _match_name_at(header_lines, idx, found_skills_cf)
        if name:
            break

    # Fallback when a sidebar precedes a second-column banner (e.g. Name / Title / PROFILE).
    if not name:
        for idx, line in enumerate(non_ref_lines):
            if _norm_heading(line) in _INTRO_AND_EXP_HEADINGS:
                for back in range(1, min(4, idx + 1)):
                    pos = idx - back
                    if is_known_heading(non_ref_lines[pos]):
                        break
                    name = _match_name_at(non_ref_lines, pos, found_skills_cf)
                    if name:
                        break
                if name:
                    break

    # Fallback when document opens with metadata/intro headings (e.g. SUMMARY / PROFILE / Name).
    if not name and not header_lines:
        leading_meta_headings = _INTRO_AND_EXP_HEADINGS | {"contact", "detail", "details"}
        for idx, line in enumerate(non_ref_lines[:10]):
            if is_known_heading(line):
                if _norm_heading(line) in leading_meta_headings:
                    continue
                break
            name = _match_name_at(non_ref_lines, idx, found_skills_cf)
            if name:
                break

    # Priority 2: NER on header window (excluding references and extracted skills).
    if not name:
        name = _find_name_in_window(_header_window(non_ref_text), excluded_terms=found_skills_cf)

    # Priority 3: NER on the non-reference document, as a last resort.
    if not name:
        name = _find_name_in_window(non_ref_text, excluded_terms=found_skills_cf)

    years_exp = years_of_experience(text, as_of=as_of)
    completed, in_progress = education_levels(text, as_of=as_of)
    parse_warnings = _collect_parse_warnings(
        text,
        found_skills,
        years_exp,
        completed,
        in_progress,
        as_of=as_of,
    )
    if extra_warnings:
        combined = [w.strip() for w in extra_warnings if isinstance(w, str) and w.strip()]
        combined.extend(parse_warnings)
        parse_warnings = list(dict.fromkeys(combined))
    return {
        "name": name,
        "email": emails[0] if emails else None,
        "phone": phones[0].strip() if phones else None,
        "skills": found_skills,
        "skills_reviewed": False,
        "years_experience": years_exp,
        "education_level": completed,
        "education_in_progress": in_progress,
        "parse_warnings": parse_warnings,
    }


def _find_name_in_window(
    window_text: str,
    *,
    excluded_terms: set[str] | None = None,
) -> str | None:
    doc = get_nlp()(window_text)
    excluded = excluded_terms or set()
    candidates: list[tuple[int, str]] = []

    for ent in doc.ents:
        if ent.label_ != "PERSON":
            continue
        raw_candidate = ent.text.strip()

        if _is_valid_candidate_name(raw_candidate, excluded):
            candidates.append((ent.start_char, raw_candidate))
            continue

        repaired = strip_known_noise(raw_candidate)
        if repaired and repaired != raw_candidate and _is_valid_candidate_name(repaired, excluded):
            candidates.append((ent.start_char, repaired))

    candidates.sort(key=lambda c: c[0])
    return candidates[0][1] if candidates else None


_DEFAULT_PARSE_RESUME = parse_resume