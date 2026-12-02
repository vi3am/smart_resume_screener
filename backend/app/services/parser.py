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
import re
import threading

import pdfplumber
import docx
import spacy
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from app.config import settings
from app.services.scan_check import (
    OCR_DISABLED_MESSAGE,
    UNREADABLE_RESUME_MESSAGE,
    ScannedPdfError,
    UnreadableResumeError,
    is_scanned,
)
from app.services.fields import education_levels, years_of_experience
from app.services.ocr import extract_scanned_pdf
from app.services.skill_dictionary import SKILL_TERMS, extract_skills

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
    return text.replace("\x00", "")


def _detect_two_column_split(page) -> tuple[float, float] | None:
    """Detect a clear vertical gutter dividing a two-column PDF page body.

    Returns ``(split_x, body_top)`` when the page contains two side-by-side
    columns separated by a clear gutter in ``[0.25 * width, 0.65 * width]``
    (with an optional full-width header banner above ``body_top``), or ``None``
    for standard single-column pages.
    """
    width = getattr(page, "width", 0) or 0
    height = getattr(page, "height", 0) or 0
    if width <= 0 or height <= 0 or not hasattr(page, "extract_words"):
        return None
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if len(words) < 20:
        return None

    sorted_words = sorted(words, key=lambda w: (float(w["top"]), float(w["x0"])))
    visual_lines: list[list[dict]] = []
    for word in sorted_words:
        if not visual_lines or abs(float(word["top"]) - float(visual_lines[-1][0]["top"])) > 4.0:
            visual_lines.append([word])
        else:
            visual_lines[-1].append(word)
    for line in visual_lines:
        line.sort(key=lambda w: float(w["x0"]))

    px0, py0, px1, py1 = getattr(page, "bbox", (0.0, 0.0, float(width), float(height)))
    min_split = px0 + 0.25 * width
    max_split = px0 + 0.65 * width
    max_banner_y = py0 + 0.35 * height
    best: tuple[float, int, float, float] | None = None

    step = 4.0
    split_x = min_split
    while split_x <= max_split:
        body_start_idx = 0
        while body_start_idx < len(visual_lines):
            line = visual_lines[body_start_idx]
            line_top = float(line[0]["top"])
            if line_top > max_banner_y:
                break
            straddles = any(float(w["x0"]) < split_x < float(w["x1"]) for w in line)
            crosses_narrowly = False
            if not straddles and len(line) >= 2:
                left_side = [w for w in line if float(w["x1"]) <= split_x]
                right_side = [w for w in line if float(w["x0"]) >= split_x]
                if left_side and right_side and (float(right_side[0]["x0"]) - float(left_side[-1]["x1"])) < 14.0:
                    crosses_narrowly = True
            if straddles or crosses_narrowly:
                body_start_idx += 1
            else:
                break

        top_words = [w for line in visual_lines[:body_start_idx] for w in line]
        body_lines = visual_lines[body_start_idx:]
        if not body_lines or len(top_words) > 0.35 * len(words):
            split_x += step
            continue

        body_top = (
            max(py0, float(body_lines[0][0]["top"]) - 2.0) if body_start_idx > 0 else float(py0)
        )
        valid_gutter = True
        min_gap = float(width)
        left_lines_count = 0
        right_lines_count = 0
        left_words_count = 0
        right_words_count = 0
        left_tops: list[float] = []
        left_bottoms: list[float] = []
        right_tops: list[float] = []
        right_bottoms: list[float] = []

        for line in body_lines:
            if any(float(w["x0"]) < split_x < float(w["x1"]) for w in line):
                valid_gutter = False
                break
            left_side = [w for w in line if float(w["x1"]) <= split_x]
            right_side = [w for w in line if float(w["x0"]) >= split_x]
            if left_side and right_side:
                gap = float(right_side[0]["x0"]) - float(left_side[-1]["x1"])
                if gap < 14.0:
                    valid_gutter = False
                    break
                min_gap = min(min_gap, gap)
            if left_side:
                left_lines_count += 1
                left_words_count += len(left_side)
                left_tops.append(min(float(w["top"]) for w in left_side))
                left_bottoms.append(max(float(w["bottom"]) for w in left_side))
            if right_side:
                right_lines_count += 1
                right_words_count += len(right_side)
                right_tops.append(min(float(w["top"]) for w in right_side))
                right_bottoms.append(max(float(w["bottom"]) for w in right_side))

        if (
            valid_gutter
            and left_lines_count >= 5
            and right_lines_count >= 5
            and left_words_count >= 10
            and right_words_count >= 10
        ):
            left_span = max(left_bottoms) - min(left_tops)
            right_span = max(right_bottoms) - min(right_tops)
            min_span = min(left_span, right_span)
            overlap = max(0.0, min(max(left_bottoms), max(right_bottoms)) - max(min(left_tops), min(right_tops)))
            if min_span > 0 and (overlap / min_span) >= 0.35:
                balance = -abs(left_lines_count - right_lines_count)
                score = (round(min_gap, 1), balance, split_x, body_top)
                if best is None or score > best:
                    best = score

        split_x += step

    if best is None:
        return None
    return best[2], best[3]


def _extract_pdf_page_text(page) -> str:
    """Extract text from a PDF page, reading left column then right column on two-column layouts."""
    layout = _detect_two_column_split(page)
    if layout is not None and hasattr(page, "crop"):
        split_x, body_top = layout
        px0, py0, px1, py1 = getattr(
            page, "bbox", (0.0, 0.0, float(page.width), float(page.height))
        )
        segments: list[str] = []
        if body_top > py0 + 1.0:
            header_text = page.crop((px0, py0, px1, body_top)).extract_text() or ""
            if header_text.strip():
                segments.append(header_text.strip())
        left_text = page.crop((px0, body_top, split_x, py1)).extract_text() or ""
        right_text = page.crop((split_x, body_top, px1, py1)).extract_text() or ""
        if left_text.strip():
            segments.append(left_text.strip())
        if right_text.strip():
            segments.append(right_text.strip())
        if segments:
            return "\n".join(segments)
    return page.extract_text() or ""


def extract_text(file_path: str) -> str:
    lower_path = file_path.lower()
    if lower_path.endswith(".pdf"):
        with pdfplumber.open(file_path) as pdf:
            pages = [_strip_nul(_extract_pdf_page_text(page)) for page in pdf.pages]
        if not pages:
            raise UnreadableResumeError(UNREADABLE_RESUME_MESSAGE)
        if is_scanned(pages):
            if not settings.RESUME_OCR_ENABLED:
                raise ScannedPdfError(OCR_DISABLED_MESSAGE)
            return _strip_nul(extract_scanned_pdf(file_path))
        return "\n".join(pages)
    elif lower_path.endswith(".docx"):
        d = docx.Document(file_path)
        lines = []
        for block in d.element.body.iterchildren():
            if block.tag == qn("w:p"):
                lines.append(Paragraph(block, d).text)
            elif block.tag == qn("w:tbl"):
                table = Table(block, d)
                lines.extend("\t".join(cell.text for cell in row.cells) for row in table.rows)
        text = _strip_nul("\n".join(lines)).strip()
        if not text:
            raise UnreadableResumeError(UNREADABLE_RESUME_MESSAGE)
        return text
    raise ValueError(f"Unsupported file type: {file_path}")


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


def is_title_or_upper_case(candidate: str) -> bool:
    """Real names are Title Case ('John Smith', 'J. R. Smith', 'José García')
    or ALL CAPS ('JOHN SMITH') — never lowercase or punctuation/layout markers."""
    if not candidate or not any(ch.isalpha() for ch in candidate):
        return False

    if any(not (ch.isalpha() or ch.isspace() or ch in "'’-.") for ch in candidate):
        return False

    tokens = candidate.split()
    if not tokens:
        return False

    for token in tokens:
        if "." in token:
            if not token.endswith("."):
                return False
            parts = token[:-1].split(".")
            if not parts or any(len(p) != 1 or not p.isalpha() or not p.isupper() for p in parts):
                return False
            continue
        parts = re.split(r"['’-]", token)
        if any(not p or not p.isalpha() for p in parts):
            return False
        if not (parts[0][0].isupper() or token.isupper()):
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

    return True


def strip_known_noise(candidate: str) -> str:
    """If a section-label word got merged into an entity span (e.g. NER
    returning 'LILA Career Summary'), strip the noise words out and see if
    what remains still looks like a plausible (partial) name."""
    words = candidate.split()
    cleaned_words = [w for w in words if w.lower() not in RESUME_SECTION_LABELS]
    return " ".join(cleaned_words).strip()




# ---------------------------------------------------------------------------
# Main parsing entry point
# ---------------------------------------------------------------------------

def _header_window(text: str, max_lines: int = 8) -> str:
    """First few lines of the document — respects word/line boundaries,
    unlike a raw character slice which can truncate mid-word."""
    lines = text.splitlines()
    return "\n".join(lines[:max_lines])


def parse_resume(text: str, *, as_of: date | None = None) -> dict:
    emails = re.findall(EMAIL_PATTERN, text)
    phones = _extract_phones(text)

    found_skills = extract_skills(text)

    # Priority 1: resume convention — the name is often in the first few
    # header lines, not necessarily the very first non-empty line. This
    # sidesteps spaCy's known weakness on all-caps names while still handling
    # templates with metadata, labels, and contact blocks before the actual name.
    name = None
    for line in text.splitlines()[:12]:
        candidate = line.strip()
        if not candidate:
            continue
        if looks_like_real_name(candidate):
            name = candidate
            break
        repaired = strip_known_noise(candidate)
        if len(repaired.split()) >= 2 and looks_like_real_name(repaired):
            name = repaired
            break

    
    # header due to column-ordering quirks).
    if not name:
        name = _find_name_in_window(_header_window(text))

    # Priority 3: NER on the full document, as a last resort.
    if not name:
        name = _find_name_in_window(text)

    completed, in_progress = education_levels(text)
    return {
        "name": name,
        "email": emails[0] if emails else None,
        "phone": phones[0].strip() if phones else None,
        "skills": found_skills,
        "skills_reviewed": False,
        "years_experience": years_of_experience(text, as_of=as_of),
        "education_level": completed,
        "education_in_progress": in_progress,
    }

def _find_name_in_window(window_text: str) -> str | None:
    doc = get_nlp()(window_text)
    candidates: list[tuple[int, str]] = []

    for ent in doc.ents:
        if ent.label_ != "PERSON":
            continue
        raw_candidate = ent.text.strip()

        if looks_like_real_name(raw_candidate):
            candidates.append((ent.start_char, raw_candidate))
            continue

        repaired = strip_known_noise(raw_candidate)
        if repaired and repaired != raw_candidate and looks_like_real_name(repaired):
            candidates.append((ent.start_char, repaired))

    candidates.sort(key=lambda c: c[0])
    return candidates[0][1] if candidates else None