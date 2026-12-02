"""Years-of-experience and education-level extraction from CV text. Pure functions."""
from dataclasses import dataclass
import re
from datetime import date

from app.core.education import EDUCATION_RANK

# ---------------------------------------------------------------- experience
_MON = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_NUM_MON = r"(?:1[0-2]|0?[1-9])"
_YEAR = r"(?:19|20)\d{2}"
_START_TOKEN = (
    rf"(?:"
    rf"(?<!/)\b(?P<m1_num>{_NUM_MON})/(?P<y1_num>{_YEAR})\b"
    rf"|\b(?P<y1_iso>{_YEAR})[-/](?P<m1_iso>{_NUM_MON})\b(?!-)"
    rf"|(?:\b(?P<m1>{_MON})\s+)?(?P<y1>{_YEAR})\b"
    rf")"
)
_END_TOKEN = (
    rf"(?:"
    rf"(?<!/)\b(?P<m2_num>{_NUM_MON})/(?P<y2_num>{_YEAR})\b"
    rf"|\b(?P<y2_iso>{_YEAR})[-/](?P<m2_iso>{_NUM_MON})\b(?!-)"
    rf"|(?:\b(?P<m2>{_MON})\s+)?(?P<y2>{_YEAR}|present|current|now|ongoing)\b"
    rf")"
)
_RANGE_RE = re.compile(
    rf"{_START_TOKEN}\s*(?:-|–|—|\bto\b)\s*{_END_TOKEN}",
    re.IGNORECASE,
)
_CAREER_BREAK_RE = re.compile(
    r"\b(?:sabbatical|career\s+break|employment\s+gap|gap\s+year"
    r"|parental\s+leave|maternity\s+leave|paternity\s+leave"
    r"|medical\s+leave|family\s+leave|personal\s+leave|unemployed)\b",
    re.IGNORECASE,
)
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

_EXP_HEADINGS = {
    "experience", "work experience", "professional experience", "relevant experience",
    "technical experience", "professional work experience", "industry experience",
    "employment", "employment history", "work history", "career history", "career summary",
    "internship", "internships",
}
_EDU_HEADINGS = {"education", "educational background", "academic history", "academic background"}
_OTHER_HEADINGS = {
    "skills", "key skills", "core skills", "technical skills", "projects", "academic projects",
    "certifications", "training", "training & certifications", "training and certifications",
    "languages", "references", "reference", "summary", "professional summary", "profile",
    "about me", "interests", "achievements", "awards", "awards and certification", "contact",
    "volunteer experience", "volunteer experiences",
}
_NON_EDUCATION_HEADINGS = _OTHER_HEADINGS | _EXP_HEADINGS
_EDU_WORDS = re.compile(
    r"university|college|school|institute|academy|bachelor|master|diploma|degree|baccalaureate",
    re.IGNORECASE,
)
_BULLET_PREFIXES = ("-", "*", "•", "–", "—", "▪", "·")
_STRIP_PUNCT = " |-–—•·,()[]\t"


@dataclass(frozen=True)
class ExperienceEntry:
    start_month: int
    end_month: int
    text: str


def _norm_heading(line: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z&' ]", "", line.lower())).strip()


def _is_bullet_line(line: str) -> bool:
    return line.lstrip().startswith(_BULLET_PREFIXES)


def _merge_month_spans(spans: list[list[int]]) -> list[list[int]]:
    ordered = sorted(spans)
    merged: list[list[int]] = []
    for s, e in ordered:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def _experience_lines(lines: list[str]) -> list[str]:
    section, has_heading, has_exp = None, False, False
    tagged: list[tuple[str | None, str]] = []
    for line in lines:
        h = _norm_heading(line)
        if h in _EXP_HEADINGS:
            section, has_heading, has_exp = "exp", True, True
        elif h in _EDU_HEADINGS:
            section, has_heading = "edu", True
        elif h in _OTHER_HEADINGS:
            section, has_heading = "other", True
        else:
            tagged.append((section, line))
    if has_exp:
        return [line for sec, line in tagged if sec == "exp"]
    if not has_heading:  # a CV with no headings at all: use every non-education line
        return [line for _, line in tagged if not _EDU_WORDS.search(line)]
    return []


def _months(year: int, month: str | None) -> int:
    return year * 12 + (_MONTHS[month[:3].lower()] if month else 1)


def _parse_range_endpoint(match: re.Match[str], which: str, now: int) -> int:
    if match[f"y{which}_num"]:
        return int(match[f"y{which}_num"]) * 12 + int(match[f"m{which}_num"])
    if match[f"y{which}_iso"]:
        return int(match[f"y{which}_iso"]) * 12 + int(match[f"m{which}_iso"])
    raw_year = match[f"y{which}"].lower()
    if not raw_year.isdigit():
        return now
    return _months(int(raw_year), match[f"m{which}"])


def extract_experience_entries(
    text: str,
    as_of: date | None = None,
    *,
    ignore_future: bool = True,
) -> list[ExperienceEntry]:
    """Segment experience lines into dated role blocks with merged-ready month spans."""
    as_of = as_of or date.today()
    now = as_of.year * 12 + as_of.month
    lines = [line.strip() for line in _experience_lines(text.splitlines()) if line.strip()]
    date_idxs = [i for i, line in enumerate(lines) if _RANGE_RE.search(line)]
    non_bullet_dates = [i for i in date_idxs if not _is_bullet_line(lines[i])]
    if non_bullet_dates:
        date_idxs = non_bullet_dates

    entries: list[ExperienceEntry] = []
    for pos, idx in enumerate(date_idxs):
        prev_idx = date_idxs[pos - 1] if pos > 0 else -1
        stripped_date = _RANGE_RE.sub("", lines[idx]).strip(_STRIP_PUNCT)
        if len(stripped_date) >= 2:
            start_i = idx
        elif idx - 1 > prev_idx and not _is_bullet_line(lines[idx - 1]):
            start_i = idx - 1
        else:
            start_i = idx

        header_context = " ".join(lines[start_i : idx + 1])
        if _CAREER_BREAK_RE.search(header_context):
            continue

        next_idx = date_idxs[pos + 1] if pos + 1 < len(date_idxs) else len(lines)
        end_i = next_idx
        if next_idx < len(lines):
            next_stripped = _RANGE_RE.sub("", lines[next_idx]).strip(_STRIP_PUNCT)
            if (
                len(next_stripped) < 2
                and next_idx - 1 > idx
                and not _is_bullet_line(lines[next_idx - 1])
            ):
                end_i = next_idx - 1

        raw_block = " ".join(lines[start_i:end_i])
        entry_text = re.sub(r"\s+", " ", _RANGE_RE.sub(" ", raw_block)).strip(_STRIP_PUNCT)

        for m in _RANGE_RE.finditer(lines[idx]):
            start = _parse_range_endpoint(m, "1", now)
            end = _parse_range_endpoint(m, "2", now)
            if ignore_future:
                if start >= now:  # starts in the future (template placeholder dates)
                    continue
                end = min(end, now)
                if end <= start:
                    continue
            entries.append(ExperienceEntry(start_month=start, end_month=end, text=entry_text))
    return entries


def years_of_experience(text: str, as_of: date | None = None) -> float:
    """Total years covered by date ranges in the experience section."""
    spans = [[e.start_month, e.end_month] for e in extract_experience_entries(text, as_of)]
    merged = _merge_month_spans(spans)
    return round(sum(e - s for s, e in merged) / 12, 1)


# ----------------------------------------------------------------- education
_PATTERNS = [
    ("phd", re.compile(r"(?i:\bph\.?\s?d\b|\bdoctorate\b|\bdoctoral\b)")),
    ("master", re.compile(
        r"(?i:\bmaster(?:'s|’s|s)?\s+(?:degree|of|in)\b)"
        r"|\bM\.?\s?(?:Sc|SC|BA|Ed|ED|Eng|ENG|Tech|TECH|Phil|PHIL)\b"
        r"|(?<![A-Za-z0-9.])M\.B\.A\.?(?![A-Za-z0-9.])|\bMBA\b"
        r"|(?<![A-Za-z0-9.])M\.\s?(?:S|A)\.?(?![A-Za-z0-9.])"
        r"|\bM[SA]\s+(?i:degree|of|in)\b")),
    ("bachelor", re.compile(
        r"(?i:\bbachelor(?:'s|’s|s)?\b)"
        r"|\bB\.?\s?(?:Sc|SC|Ed|ED|Eng|ENG|Tech|TECH|BA|Com|COM|CA)\b"
        r"|(?<![A-Za-z0-9.])(?:B\.B\.A|B\.C\.A|LL\.B)\.?(?![A-Za-z0-9.])|\bLLB\b"
        r"|(?<![A-Za-z0-9.])B\.\s?(?:A|S)\.?(?![A-Za-z0-9.])"
        r"|\bB[AS]\s+(?i:degree|of|in)\b")),
    ("associate", re.compile(
        r"(?i:\bassociate(?:'s|’s|s)?\s+(?:degree|diploma|of|in)\b"
        r"|\bhigher national diploma\b|\bvocational\s+diploma\b)"
        r"|\bHND\b"
        r"|(?<![A-Za-z0-9.])A\.\s?A\.\s?S\.?(?![A-Za-z0-9.])"
        r"|(?<![A-Za-z0-9.])A\.\s?(?:A|S)\.?(?![A-Za-z0-9.])"
        r"|\b(?:AAS|AA|AS)\s+(?i:degree|of|in)\b")),
    ("high_school", re.compile(
        r"(?i:\bhigh\s*school\b|\bbaccalaureate\b|\bsecondary school\b)|\bGED\b")),
]
_STANDALONE = {"master": "master", "masters": "master",
            "bachelor": "bachelor", "bachelors": "bachelor", "phd": "phd"}
_PROGRESS_RE = re.compile(r"\b(?:present|in progress|expected|currently|ongoing)\b", re.IGNORECASE)


def _levels_in_line(line: str) -> list[str]:
    found = [level for level, rx in _PATTERNS if rx.search(line)]
    standalone = _STANDALONE.get(re.sub(r"[^a-z']", "", line.lower()))
    if standalone:
        found.append(standalone)
    return found


def _higher(current: str | None, new: str) -> str:
    return new if current is None or EDUCATION_RANK[new] > EDUCATION_RANK[current] else current


def _education_lines(lines: list[str]) -> list[str]:
    section = None
    has_education_heading = False
    tagged: list[tuple[str | None, str]] = []
    for line in lines:
        heading = _norm_heading(line)
        if heading in _EDU_HEADINGS:
            section = "education"
            has_education_heading = True
        elif heading in _NON_EDUCATION_HEADINGS:
            section = "other"
        else:
            tagged.append((section, line))

    if has_education_heading:
        return [line for section, line in tagged if section == "education"]
    return lines


def education_levels(text: str) -> tuple[str | None, str | None]:
    """Return (highest completed level, highest in-progress level)."""
    lines = _education_lines(text.splitlines())
    completed = in_progress = None
    claimed_progress_lines: set[int] = set()
    for i, line in enumerate(lines):
        levels = _levels_in_line(line)
        if not levels:
            continue
        in_prog = False
        for j in range(i, min(i + 3, len(lines))):
            if j > i and _levels_in_line(lines[j]):
                break  # the next degree starts here; its dates belong to it
            if _PROGRESS_RE.search(lines[j]):
                in_prog = True
                claimed_progress_lines.add(j)
                break
        if (
            not in_prog
            and i > 0
            and (i - 1) not in claimed_progress_lines
            and not _levels_in_line(lines[i - 1])
            and _PROGRESS_RE.search(lines[i - 1])
        ):
            in_prog = True
            claimed_progress_lines.add(i - 1)
        for level in levels:
            if in_prog:
                in_progress = _higher(in_progress, level)
            else:
                completed = _higher(completed, level)
    return completed, in_progress