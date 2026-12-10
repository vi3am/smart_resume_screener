"""Years-of-experience and education-level extraction from CV text. Pure functions."""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata

from app.core.education import EDUCATION_RANK

_UNICODE_HSPACE_RE = re.compile(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")


def normalize_resume_text(text: str) -> str:
    """Normalize Unicode ligatures, accents, and non-breaking spaces without losing tabs or Khmer text."""
    if not text:
        return ""
    cleaned = text.replace("\x00", "").replace("\ufeff", "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    normalized_lines = [
        _UNICODE_HSPACE_RE.sub(" ", unicodedata.normalize("NFKC", line))
        for line in cleaned.split("\n")
    ]
    return "\n".join(normalized_lines)

# ---------------------------------------------------------------- experience
_MON = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_NUM_MON = r"(?:1[0-2]|0?[1-9])"
_YEAR = r"(?:19|20)\d{2}"
_MONTH_WORD = (
    r"(?:j\s*a\s*n(?:\s*u\s*a\s*r\s*y)?|f\s*e\s*b(?:\s*r\s*u\s*a\s*r\s*y)?|"
    r"m\s*a\s*r(?:\s*c\s*h)?|a\s*p\s*r(?:\s*i\s*l)?|m\s*a\s*y|"
    r"j\s*u\s*n(?:\s*e)?|j\s*u\s*l(?:\s*y)?|a\s*u\s*g(?:\s*u\s*s\s*t)?|"
    r"s\s*e\s*p(?:\s*t(?:\s*e\s*m\s*b\s*e\s*r)?)?|o\s*c\s*t(?:\s*o\s*b\s*e\s*r)?|"
    r"n\s*o\s*v(?:\s*e\s*m\s*b\s*e\s*r)?|d\s*e\s*c(?:\s*e\s*m\s*b\s*e\s*r)?)"
)
_SPACED_YEAR_RE = re.compile(r"(?<![+\d(])((?:1\s*9|2\s*0)\s*\d\s*\d)(?!\s*\d)")
_SPACED_PRESENT_RE = re.compile(
    r"\b(P\s*r\s*e\s*s\s*e\s*n\s*t|C\s*u\s*r\s*r\s*e\s*n\s*t|O\s*n\s*g\s*o\s*i\s*n\s*g)\b",
    re.IGNORECASE,
)
_SPACED_MONTH_RE = re.compile(
    rf"\b({_MONTH_WORD})(?=\s*(?:[-–—]|\s)\s*(?:(?:19|20)\d{{2}}|present|current|ongoing)\b|\s*[-–—]?\s*$)",
    re.IGNORECASE,
)
_START_TOKEN = (
    rf"(?:"
    rf"(?<!/)\b(?P<m1_num>{_NUM_MON})/(?P<y1_num>{_YEAR})\b"
    rf"|\b(?P<y1_iso>{_YEAR})[-/](?P<m1_iso>{_NUM_MON})\b(?!-)"
    rf"|(?:\b(?P<m1>{_MON})(?:\s+|-))?(?P<y1>{_YEAR})\b"
    rf")"
)
_END_TOKEN = (
    rf"(?:"
    rf"(?<!/)\b(?P<m2_num>{_NUM_MON})/(?P<y2_num>{_YEAR})\b"
    rf"|\b(?P<y2_iso>{_YEAR})[-/](?P<m2_iso>{_NUM_MON})\b(?!-)"
    rf"|(?:\b(?P<m2>{_MON})(?:\s+|-))?(?P<y2>{_YEAR}|present|current|now|ongoing)\b"
    rf")"
)
_SAME_YEAR_RANGE = (
    rf"\b(?P<m1_same>{_MON})\s*(?:-|–|—|\bto\b)\s*"
    rf"(?P<m2_same>{_MON})(?:\s+|-\s*)(?P<y_same>{_YEAR})\b"
)
_RANGE_RE = re.compile(
    rf"(?:{_START_TOKEN}\s*(?:-|–|—|\bto\b)\s*{_END_TOKEN}|{_SAME_YEAR_RANGE})",
    re.IGNORECASE,
)
_SOLO_START_LINE_RE = re.compile(
    rf"^\s*(?P<start>{_START_TOKEN})(?P<sep>\s*[-–—])?(?P<rest>.*)$",
    re.IGNORECASE,
)
_SOLO_END_LINE_RE = re.compile(
    rf"^\s*(?P<end>{_END_TOKEN})(?=$|[\s,;:\-|–—])(?P<rest>.*)$",
    re.IGNORECASE,
)
_DASH_CONTINUATION_RE = re.compile(
    rf"^\s*[-–—]\s*(?P<end>{_END_TOKEN})(?=$|[\s,;:\-|–—])(?P<rest>.*)$",
    re.IGNORECASE,
)
_TRAILING_START_DASH_RE = re.compile(
    rf"^(?P<prefix>.*\S\s+)(?P<start>{_START_TOKEN})\s*(?:-|–|—)\s*$",
    re.IGNORECASE,
)
_TRAILING_RANGE_MONTH_RE = re.compile(
    rf"^(?P<prefix>.*\S\s+|)(?P<start>{_START_TOKEN})\s*(?:-|–|—|\bto\b)\s*(?P<end_mon>{_MON})\s*$",
    re.IGNORECASE,
)
_LEADING_YEAR_LINE_RE = re.compile(
    rf"^\s*(?P<year>{_YEAR})(?=$|[\s,;:\-|–—])(?P<rest>.*)$"
)
_TRAILING_START_NO_DASH_RE = re.compile(
    rf"^(?P<prefix>.*(?:[|,]|\s[-–—])\s*)(?P<start>{_START_TOKEN})\s*$",
    re.IGNORECASE,
)
_BARE_OR_TEXT_DASH_RE = re.compile(r"^\s*[-–—]\s*(?P<rest>.*)$")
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
_EDU_HEADINGS = {
    "education", "educational background", "academic history", "academic background",
    "academic data", "academic qualifications",
    "education and certifications", "education & certifications",
    "education and training", "education & training",
    "projects and education", "projects & education",
    "education and projects", "education & projects",
}
_OTHER_HEADINGS = {
    "skills", "key skills", "core skills", "technical skills", "soft skills", "hard skills",
    "professional skills", "core competencies", "competencies", "expertise",
    "projects", "academic projects", "projects and achievements", "projects & achievements",
    "projects and placements", "projects & placements", "project portfolio", "portfolio",
    "selected works", "certifications and projects", "certifications & projects",
    "projects and certifications", "projects & certifications",
    "certifications", "certifications and licenses", "certifications & licenses",
    "licenses and certifications", "licenses & certifications",
    "certifications and training", "certifications & training",
    "qualifications", "professional qualifications",
    "training", "training & certifications", "training and certifications",
    "training and seminars", "training & seminars",
    "language", "languages", "references", "reference", "summary", "professional summary",
    "profile", "professional profile", "about me", "interests", "achievements", "awards",
    "awards and certification", "awards and certifications", "awards & certifications",
    "honors and awards", "honours and awards",
    "memberships", "professional memberships", "publications",
    "more information", "additional information", "personal details", "personal information",
    "hobbies", "hobbies and interests", "extracurricular activities", "activities",
    "contact", "volunteer experience", "volunteer experiences",
}
_NON_WORK_EXPERIENCE_HEADINGS = {
    "volunteer experience",
    "volunteer experiences",
    "extracurricular experience",
}
_EXPERIENCE_HEADING_STOP_WORDS = {
    "no", "years", "year", "with", "of", "in", "for", "without",
    "my", "our", "your", "the", "a", "an",
}
_NON_HEADING_EXPERIENCE_PREFIXES = {
    "guest", "user", "customer", "client", "employee", "candidate",
    "patient", "member", "brand", "digital", "human", "shopping",
    "dining", "visitor", "student", "donor", "buyer", "viewer",
    "listener", "reader", "player", "hands-on", "handson",
    "firsthand", "omnichannel", "multichannel",
}
_ALL_HEADINGS = _EXP_HEADINGS | _EDU_HEADINGS | _OTHER_HEADINGS
_COMPACT_HEADINGS = {h.replace(" ", ""): h for h in _ALL_HEADINGS}
_NON_EDUCATION_HEADINGS = _OTHER_HEADINGS | _EXP_HEADINGS
_EDU_WORDS = re.compile(
    r"university|college|school|institute|academy|bachelor|master|diploma|degree|baccalaureate",
    re.IGNORECASE,
)
_BULLET_PREFIXES = ("-", "*", "•", "–", "—", "▪", "·", "●", "◦", "■", "▸", "\uf0b7")
_STRIP_PUNCT = " |-–—•·,()[]\t"


@dataclass(frozen=True)
class ExperienceEntry:
    start_month: int
    end_month: int
    text: str


def _norm_heading(line: str) -> str:
    cleaned = normalize_resume_text(line)
    raw = re.sub(r"[^a-z&' ]", "", cleaned.lower()).strip()
    normal = re.sub(r"\s+", " ", raw)
    if normal in _ALL_HEADINGS:
        return normal
    groups = [group.split() for group in re.split(r"\s{2,}", raw) if group.strip()]
    if len(groups) >= 2 and all(len(g) >= 2 and all(len(tok) == 1 for tok in g) for g in groups):
        spaced_words = " ".join("".join(g) for g in groups)
        if spaced_words in _ALL_HEADINGS:
            return spaced_words
    tokens = normal.split()
    if len(tokens) >= 3 and all(len(tok) == 1 for tok in tokens):
        compact = "".join(tokens)
        return _COMPACT_HEADINGS.get(compact, compact)
    return normal


def _is_experience_heading(normalized: str) -> bool:
    if normalized in _EXP_HEADINGS:
        return True
    if not normalized.endswith(" experience") or normalized in _NON_WORK_EXPERIENCE_HEADINGS:
        return False
    tokens = normalized.split()
    return (
        2 <= len(tokens) <= 4
        and not any(tok in _EXPERIENCE_HEADING_STOP_WORDS for tok in tokens[:-1])
        and not any(tok in _NON_HEADING_EXPERIENCE_PREFIXES for tok in tokens[:-1])
    )


def _line_heading_category(line: str) -> str | None:
    heading = _norm_heading(line)
    if _is_experience_heading(heading):
        return "exp"
    if heading in _EDU_HEADINGS:
        return "edu"
    if heading in _OTHER_HEADINGS:
        return "other"
    if "\t" in line:
        segs = [seg.strip() for seg in line.split("\t") if seg.strip()]
        if len(segs) >= 2:
            cats = [_norm_heading(seg) for seg in segs]
            if all(cat in _ALL_HEADINGS or _is_experience_heading(cat) for cat in cats):
                if any(_is_experience_heading(cat) for cat in cats):
                    return "exp"
                if any(cat in _EDU_HEADINGS for cat in cats):
                    return "edu"
                return "other"
    return None


def _split_inline_heading(line: str) -> tuple[str | None, str | None]:
    cat = _line_heading_category(line)
    if cat is not None:
        return cat, None
    if "\t" in line:
        first, rest = line.split("\t", 1)
        inline_cat = _line_heading_category(first.strip())
        if inline_cat is not None and rest.strip():
            return inline_cat, rest.strip()
    return None, None


def is_known_heading(line: str) -> bool:
    """Return True when a line matches a known resume section heading (normal or letter-spaced)."""
    return _line_heading_category(line) is not None


def _normalize_spaced_date_tokens(line: str) -> str:
    normalized = _SPACED_YEAR_RE.sub(
        lambda m: re.sub(r"\s+", "", m.group(1)) if re.search(r"\s", m.group(1)) else m.group(1),
        line,
    )
    normalized = _SPACED_PRESENT_RE.sub(
        lambda m: re.sub(r"\s+", "", m.group(1)) if re.search(r"\s", m.group(1)) else m.group(1),
        normalized,
    )
    normalized = _SPACED_MONTH_RE.sub(
        lambda m: re.sub(r"\s+", "", m.group(1)) if re.search(r"\s", m.group(1)) else m.group(1),
        normalized,
    )
    return re.sub(
        rf"\b({_MONTH_WORD})\s*[-–—]\s*((?:19|20)\d{{2}})\b",
        r"\1 \2",
        normalized,
        flags=re.IGNORECASE,
    )


def _valid_end_continuation(end_tok: str, rest: str) -> bool:
    if not rest:
        return True
    if any(ch.isdigit() for ch in end_tok):
        return bool(re.match(r"^(?:[-–—|,:;]|\s|$)", rest))
    return bool(re.match(r"^\s*[-–—|,:;]", rest))


def _reassemble_multiline_date_ranges(lines: list[str]) -> list[str]:
    norm_lines = [_normalize_spaced_date_tokens(line.strip()) for line in lines if line.strip()]
    out: list[str] = []
    i = 0
    while i < len(norm_lines):
        curr = norm_lines[i]
        if _RANGE_RE.search(curr):
            out.append(curr)
            i += 1
            continue
        if i + 1 < len(norm_lines):
            range_mon_match = _TRAILING_RANGE_MONTH_RE.match(curr)
            if range_mon_match:
                year_match = _LEADING_YEAR_LINE_RE.match(norm_lines[i + 1])
                if year_match:
                    out.append(
                        f"{range_mon_match.group('prefix')}"
                        f"{range_mon_match.group('start').strip()} - "
                        f"{range_mon_match.group('end_mon').strip()} {year_match.group('year')}"
                    )
                    rest1_clean = re.sub(
                        r"^[-–—|,:;\s]+", "", year_match.group("rest").strip()
                    ).strip()
                    if rest1_clean:
                        out.append(rest1_clean)
                    i += 2
                    continue
            trail_match = _TRAILING_START_DASH_RE.match(curr)
            if trail_match:
                end_match = _SOLO_END_LINE_RE.match(norm_lines[i + 1])
                if end_match:
                    end_tok = end_match.group("end").strip()
                    rest1_raw = end_match.group("rest")
                    rest1 = rest1_raw.strip()
                    if _valid_end_continuation(end_tok, rest1_raw):
                        out.append(
                            f"{trail_match.group('prefix')}{trail_match.group('start').strip()} - {end_tok}"
                        )
                        if rest1:
                            rest1_clean = re.sub(r"^[-–—|,:;\s]+", "", rest1).strip()
                            if rest1_clean:
                                out.append(rest1_clean)
                        i += 2
                        continue
            no_dash_match = _TRAILING_START_NO_DASH_RE.match(curr)
            if no_dash_match:
                cont_match = _DASH_CONTINUATION_RE.match(norm_lines[i + 1])
                if cont_match:
                    end_tok = cont_match.group("end").strip()
                    rest1_raw = cont_match.group("rest")
                    rest1 = rest1_raw.strip()
                    if _valid_end_continuation(end_tok, rest1_raw):
                        out.append(
                            f"{no_dash_match.group('prefix')}{no_dash_match.group('start').strip()} - {end_tok}"
                        )
                        if rest1:
                            rest1_clean = re.sub(r"^[-–—|,:;\s]+", "", rest1).strip()
                            if rest1_clean:
                                out.append(rest1_clean)
                        i += 2
                        continue
        start_match = _SOLO_START_LINE_RE.match(curr)
        if not start_match:
            out.append(curr)
            i += 1
            continue

        start_tok = start_match.group("start").strip()
        has_trailing_dash = bool(start_match.group("sep"))
        rest0 = start_match.group("rest").strip()
        start_has_month = bool(re.search(r"[a-z/]", start_tok, re.IGNORECASE)) or bool(
            re.match(rf"^{_YEAR}[-/]{_NUM_MON}$", start_tok)
        )

        # Case 1: 3-line stacked range (start [role] / - [company] / end [bullets])
        if not has_trailing_dash and i + 2 < len(norm_lines):
            mid_match = _BARE_OR_TEXT_DASH_RE.match(norm_lines[i + 1])
            end_match = _SOLO_END_LINE_RE.match(norm_lines[i + 2])
            if mid_match and end_match:
                end_tok = end_match.group("end").strip()
                rest1 = mid_match.group("rest").strip()
                rest2_raw = end_match.group("rest")
                rest2 = rest2_raw.strip()
                mid_is_bare_dash = rest1 == ""
                if (start_has_month or (rest0 == "" and mid_is_bare_dash)) and _valid_end_continuation(
                    end_tok, rest2_raw
                ):
                    combined = f"{start_tok} - {end_tok}"
                    if rest0:
                        combined = f"{combined} {rest0}"
                    out.append(combined)
                    if rest1:
                        out.append(rest1)
                    if rest2:
                        rest2_clean = re.sub(r"^[-–—|,:;\s]+", "", rest2).strip()
                        if rest2_clean:
                            out.append(rest2_clean)
                    i += 3
                    continue

        # Case 2a: "Jan 2024 -" / "July 2024 [rest]"
        if has_trailing_dash and not rest0 and i + 1 < len(norm_lines):
            end_match = _SOLO_END_LINE_RE.match(norm_lines[i + 1])
            if end_match:
                end_tok = end_match.group("end").strip()
                rest1_raw = end_match.group("rest")
                rest1 = rest1_raw.strip()
                if _valid_end_continuation(end_tok, rest1_raw):
                    out.append(f"{start_tok} - {end_tok}")
                    if rest1:
                        rest1_clean = re.sub(r"^[-–—|,:;\s]+", "", rest1).strip()
                        if rest1_clean:
                            out.append(rest1_clean)
                    i += 2
                    continue

        # Case 2b: "Jan 2024 [rest0]" / "- July 2024 [rest1]"
        if not has_trailing_dash and i + 1 < len(norm_lines):
            cont_match = _DASH_CONTINUATION_RE.match(norm_lines[i + 1])
            if cont_match:
                end_tok = cont_match.group("end").strip()
                rest1_raw = cont_match.group("rest")
                rest1 = rest1_raw.strip()
                if (start_has_month or rest0 == "") and _valid_end_continuation(end_tok, rest1_raw):
                    combined = f"{start_tok} - {end_tok}"
                    if rest0:
                        combined = f"{combined} {rest0}"
                    out.append(combined)
                    if rest1:
                        rest1_clean = re.sub(r"^[-–—|,:;\s]+", "", rest1).strip()
                        if rest1_clean:
                            out.append(rest1_clean)
                    i += 2
                    continue

        out.append(curr)
        i += 1
    return out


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
        cat, inline_content = _split_inline_heading(line)
        if cat == "exp":
            section, has_heading, has_exp = "exp", True, True
            if inline_content is not None:
                tagged.append((section, inline_content))
        elif cat == "edu":
            section, has_heading = "edu", True
            if inline_content is not None:
                tagged.append((section, inline_content))
        elif cat == "other":
            section, has_heading = "other", True
            if inline_content is not None:
                tagged.append((section, inline_content))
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


def _parse_range_pair(match: re.Match[str], now: int) -> tuple[int, int]:
    if match["y_same"]:
        year = int(match["y_same"])
        return _months(year, match["m1_same"]), _months(year, match["m2_same"])
    return _parse_range_endpoint(match, "1", now), _parse_range_endpoint(match, "2", now)


def extract_experience_entries(
    text: str,
    as_of: date | None = None,
    *,
    ignore_future: bool = True,
) -> list[ExperienceEntry]:
    """Segment experience lines into dated role blocks with merged-ready month spans."""
    text = normalize_resume_text(text)
    as_of = as_of or date.today()
    now = as_of.year * 12 + as_of.month
    lines = _reassemble_multiline_date_ranges(_experience_lines(text.splitlines()))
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
            start, end = _parse_range_pair(m, now)
            if ignore_future:
                if start > now:  # starts strictly in a future month (template placeholder dates)
                    continue
                end = min(end, now)
                if end < start:
                    continue
                if end == start:
                    is_year_only_same_year = (
                        m["y1"] is not None
                        and m["y2"] is not None
                        and m["m1"] is None
                        and m["m2"] is None
                        and m["y1"] == m["y2"]
                    )
                    end = (min(now, start + 6) if now > start else start + 1) if is_year_only_same_year else (start + 1)
            entries.append(ExperienceEntry(start_month=start, end_month=end, text=entry_text))
    return entries


def years_of_experience(text: str, as_of: date | None = None) -> float:
    """Total years covered by date ranges in the experience section."""
    spans = [[e.start_month, e.end_month] for e in extract_experience_entries(text, as_of)]
    merged = _merge_month_spans(spans)
    return round(sum(e - s for s, e in merged) / 12, 1)


def _non_education_lines(text: str) -> list[str]:
    section = None
    lines: list[str] = []
    for line in text.splitlines():
        cat, inline_content = _split_inline_heading(line)
        if cat == "edu":
            section = "edu"
            continue
        if cat in {"exp", "other"}:
            section = "other"
            if inline_content is not None and not _EDU_WORDS.search(inline_content):
                lines.append(inline_content)
            continue
        if section == "edu" or _EDU_WORDS.search(line):
            continue
        lines.append(line)
    return _reassemble_multiline_date_ranges(lines)


def has_non_education_date_ranges(text: str) -> bool:
    """Return True when date ranges appear outside explicit Education lines."""
    return any(_RANGE_RE.search(line) for line in _non_education_lines(normalize_resume_text(text)))


def has_future_only_experience_dates(text: str, as_of: date | None = None) -> bool:
    """Return True when dated experience ranges exist but all start in the future."""
    text = normalize_resume_text(text)
    as_of = as_of or date.today()
    now = as_of.year * 12 + as_of.month
    if extract_experience_entries(text, as_of=as_of, ignore_future=True):
        return False
    all_entries = extract_experience_entries(text, as_of=as_of, ignore_future=False)
    if not all_entries:
        return False
    return any(
        e.start_month > now and (e.end_month > e.start_month or e.end_month == now)
        for e in all_entries
    ) and all(
        e.start_month > now or e.end_month < e.start_month for e in all_entries
    )


# ----------------------------------------------------------------- education
_PATTERNS = [
    ("phd", re.compile(
        r"(?i:\bph\.?\s?d\b|\bdoctorate\b|\bdoctoral\b)"
        r"|\b(?:D\.?\s?Phil|Ed\.?\s?D)\b")),
    ("master", re.compile(
        r"(?i:\bmaster(?:'s|’s|s)?\s+(?:degree|of|in)\b)"
        r"|\bM\.?\s?(?:Sc|SC|BA|Ed|ED|Eng|ENG|Tech|TECH|Phil|PHIL|Com|COM|CA)\b"
        r"|\bM\.?\s?Arch\b|\bM(?:\.\s?|\s)ARCH\b"
        r"|(?<![A-Za-z0-9.])(?:M\.B\.A|M\.F\.A|LL\.M)\.?(?![A-Za-z0-9.])|\bMBA\b"
        r"|\bM\.?\s?[SA]\.?(?:\s*\(\s*(?i:hons\.?|honours|honors)\s*\)|\s+(?i:hons\.?|honours|honors)\b)"
        r"|(?<![A-Za-z0-9.])M\.\s?(?:S|A)\.?(?![A-Za-z0-9.])"
        r"|\bM[SA]\s+(?i:degree|of|in)\b")),
    ("bachelor", re.compile(
        r"(?i:\bbachelor(?:'s|’s|s)?\b)"
        r"|\bB\.?\s?(?:Sc|SC|Ed|ED|Eng|ENG|Tech|TECH|BA|Com|COM|CA|Arch|ARCH|FA)\b"
        r"|(?<![A-Za-z0-9.])(?:B\.B\.A|B\.C\.A|B\.F\.A|LL\.B)\.?(?![A-Za-z0-9.])|\bLLB\b"
        r"|\bB\.?\s?[AS]\.?(?:\s*\(\s*(?i:hons\.?|honours|honors)\s*\)|\s+(?i:hons\.?|honours|honors)\b)"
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
_EXPLICIT_EDU_ONLY_PATTERNS = [
    (
        "master",
        re.compile(
            r"(?<!,\s)(?<!,)\b(?:MA|MS)\s+"
            r"(?!(?:Word|Excel|Office|PowerPoint|Access|Outlook|Project|Visio|"
            r"Windows|SQL|Teams|Azure|Dynamics|SharePoint|Exchange|Publisher|"
            r"OneNote|OneDrive|Edge|Paint|Dos|Copilot|Fabric|Power|Defender|"
            r"Intune|Entra|Sentinel|Server|Planner|Viva|Loop|List|Lists|Forms|"
            r"Sway|Stream|Bookings|Whiteboard|"
            r"Certified|Certification|Certifications|Certificate|License|"
            r"Fundamentals|Associate|Expert|Specialist|Exam|Course|Training|"
            r"Bootcamp|Workshop|Boston|Cambridge|Worcester|Springfield|Lowell|"
            r"Massachusetts|Mississippi|Jackson|Gulfport|USA|United|State)\b)"
            r"[A-Z][a-z]{2,}\b"
        ),
    ),
    ("bachelor", re.compile(r"(?<!,\s)(?<!,)\b(?:BA|BS)\s+(?!(?:Certified|Certification|Certificate|Course|Training)\b)[A-Z][a-z]{2,}\b")),
    ("master", re.compile(r"^\s*master(?:'s|’s|s)?\b(?=\s*(?:$|[|\-,:\t(]|\d{4}))", re.IGNORECASE)),
    ("bachelor", re.compile(r"^\s*bachelor(?:'s|’s|s)?\b(?=\s*(?:$|[|\-,:\t(]|\d{4}))", re.IGNORECASE)),
]
_CERT_ONLY_LINE_RE = re.compile(
    r"\b(?:certified|certification|certifications|certificate|license|micro-?credential)\b",
    re.IGNORECASE,
)
_EDU_DEGREE_ANCHOR_RE = re.compile(
    r"\b(?:degree|master(?:'s|’s|s)?|bachelor(?:'s|’s|s)?|university|college|institute|school|faculty)\b",
    re.IGNORECASE,
)
_STANDALONE = {"master": "master", "masters": "master",
            "bachelor": "bachelor", "bachelors": "bachelor", "phd": "phd"}
_PROGRESS_RE = re.compile(r"\b(?:present|in progress|expected|currently|ongoing)\b", re.IGNORECASE)
_YEAR_OR_MONTH_RE = re.compile(rf"(?:\b(?P<mon>{_MON})\s+)?\b(?P<yr>{_YEAR})\b", re.IGNORECASE)


def _line_has_future_graduation(line: str, as_of: date) -> bool:
    now = as_of.year * 12 + as_of.month
    for m in _RANGE_RE.finditer(line):
        if m["y2"] and not str(m["y2"]).isdigit():
            return True
        end_m = _parse_range_endpoint(m, "2", now)
        if end_m > now and (end_m // 12) <= as_of.year + 10:
            return True
    stripped = _RANGE_RE.sub(" ", line)
    for m in _YEAR_OR_MONTH_RE.finditer(stripped):
        yr = int(m.group("yr"))
        if yr > as_of.year + 10 or yr < 1950:
            continue
        mon = m.group("mon")
        if mon:
            if _months(yr, mon) > now:
                return True
        elif yr > as_of.year:
            return True
    return False


def _line_has_completed_past_year(line: str, as_of: date) -> bool:
    if _PROGRESS_RE.search(line) or _line_has_future_graduation(line, as_of):
        return False
    now = as_of.year * 12 + as_of.month
    for m in _RANGE_RE.finditer(line):
        end_m = _parse_range_endpoint(m, "2", now)
        if end_m <= now:
            return True
    for m in _YEAR_OR_MONTH_RE.finditer(_RANGE_RE.sub(" ", line)):
        yr = int(m.group("yr"))
        if 1950 <= yr <= as_of.year:
            return True
    return False


def _is_edu_context_date_or_progress_line(line: str) -> bool:
    if _EDU_WORDS.search(line):
        return True
    residual = _RANGE_RE.sub(" ", line)
    residual = _PROGRESS_RE.sub(" ", residual)
    residual = re.sub(rf"\b{_YEAR}\b", " ", residual)
    residual = re.sub(r"[^a-zA-Z]+", " ", residual).strip()
    return len(residual.split()) <= 1


def _levels_in_line(
    line: str,
    *,
    explicit_edu_section: bool = False,
    allow_standalone: bool = True,
) -> list[str]:
    found = [level for level, rx in _PATTERNS if rx.search(line)]
    if explicit_edu_section and not (_CERT_ONLY_LINE_RE.search(line) and not _EDU_DEGREE_ANCHOR_RE.search(line)):
        for level, rx in _EXPLICIT_EDU_ONLY_PATTERNS:
            if level not in found and rx.search(line):
                found.append(level)
    standalone = _STANDALONE.get(re.sub(r"[^a-z']", "", line.lower()))
    if standalone and (explicit_edu_section or allow_standalone or standalone == "phd"):
        found.append(standalone)
    return found


def _higher(current: str | None, new: str) -> str:
    return new if current is None or EDUCATION_RANK[new] > EDUCATION_RANK[current] else current


def _education_lines_with_flag(lines: list[str]) -> tuple[list[str], bool, bool]:
    section = None
    has_education_heading = False
    has_non_edu_heading = False
    tagged: list[tuple[str | None, str]] = []
    for line in lines:
        cat, inline_content = _split_inline_heading(line)
        if cat == "edu":
            section = "education"
            has_education_heading = True
            if inline_content is not None:
                tagged.append((section, inline_content))
        elif cat in {"exp", "other"}:
            section = "other"
            has_non_edu_heading = True
            if inline_content is not None:
                tagged.append((section, inline_content))
        else:
            tagged.append((section, line))

    if has_education_heading:
        return [line for section, line in tagged if section == "education"], True, has_non_edu_heading
    return lines, False, has_non_edu_heading


def _education_lines(lines: list[str]) -> list[str]:
    selected, _, _ = _education_lines_with_flag(lines)
    return selected


def education_levels(text: str, as_of: date | None = None) -> tuple[str | None, str | None]:
    """Return (highest completed level, highest in-progress level)."""
    as_of = as_of or date.today()
    text = normalize_resume_text(text)
    lines, has_education_heading, has_non_edu_heading = _education_lines_with_flag(text.splitlines())
    allow_standalone = has_education_heading or not has_non_edu_heading
    norm_lines = [_normalize_spaced_date_tokens(line) for line in lines]
    completed = in_progress = None
    claimed_progress_lines: set[int] = set()
    for i, line in enumerate(norm_lines):
        levels = _levels_in_line(
            line,
            explicit_edu_section=has_education_heading,
            allow_standalone=allow_standalone,
        )
        if not levels:
            continue
        in_prog = False
        line_completed_past = _line_has_completed_past_year(line, as_of)
        if _PROGRESS_RE.search(line) or _line_has_future_graduation(line, as_of):
            in_prog = True
            claimed_progress_lines.add(i)
        elif not line_completed_past:
            for j in range(i + 1, min(i + 4, len(norm_lines))):
                if _levels_in_line(
                    norm_lines[j],
                    explicit_edu_section=has_education_heading,
                    allow_standalone=allow_standalone,
                ):
                    break  # the next degree starts here; its dates belong to it
                if not has_education_heading and not _is_edu_context_date_or_progress_line(norm_lines[j]):
                    break  # non-education prose/work line in a headingless CV
                if _PROGRESS_RE.search(norm_lines[j]) or _line_has_future_graduation(norm_lines[j], as_of):
                    in_prog = True
                    claimed_progress_lines.add(j)
                    break
                if _line_has_completed_past_year(norm_lines[j], as_of):
                    break
        if (
            not in_prog
            and not line_completed_past
            and i > 0
            and (i - 1) not in claimed_progress_lines
            and not _levels_in_line(
                norm_lines[i - 1],
                explicit_edu_section=has_education_heading,
                allow_standalone=allow_standalone,
            )
            and (has_education_heading or _is_edu_context_date_or_progress_line(norm_lines[i - 1]))
            and (_PROGRESS_RE.search(norm_lines[i - 1]) or _line_has_future_graduation(norm_lines[i - 1], as_of))
        ):
            in_prog = True
            claimed_progress_lines.add(i - 1)
        for level in levels:
            if in_prog:
                in_progress = _higher(in_progress, level)
            else:
                completed = _higher(completed, level)
    return completed, in_progress