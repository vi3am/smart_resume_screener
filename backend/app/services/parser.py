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


def extract_text(file_path: str) -> str:
    lower_path = file_path.lower()
    if lower_path.endswith(".pdf"):
        with pdfplumber.open(file_path) as pdf:
            pages = [_strip_nul(page.extract_text() or "") for page in pdf.pages]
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