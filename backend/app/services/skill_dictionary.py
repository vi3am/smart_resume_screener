"""Curated resume-skill vocabulary, aliases, and deterministic extraction."""
import re
from collections.abc import Iterable

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": (),
    "Java": (),
    "JavaScript": ("JS",),
    "TypeScript": ("TS",),
    "React": ("React.js", "ReactJS", "React JS"),
    "Node.js": ("NodeJS", "Node js", "Node"),
    "Flutter": (),
    "Firebase": (),
    "LangChain": (),
    "Pinecone": (),
    "Kotlin": (),
    "REST API": ("RESTful API", "REST APIs", "RESTful APIs"),
    "C#": ("C Sharp",),
    "C++": (),
    ".NET": ("DotNet",),
    "Laravel": (),
    "SQL": (),
    "PostgreSQL": ("Postgres",),
    "MySQL": (),
    "Microsoft SQL Server": ("SQL Server", "MS SQL Server", "MSSQL", "MS SQL"),
    "Docker": (),
    "Kubernetes": ("K8s",),
    "AWS": ("Amazon Web Services",),
    "Machine Learning": ("ML",),
    "Data Analysis": (),
    "HTML": ("HTML5",),
    "CSS": ("CSS3",),
    "FastAPI": (),
    "Django": (),
    "Flask": (),
    "Git": (),
    "Excel": ("Microsoft Excel", "MS Excel"),
    "Microsoft Office": ("MS Office", "Microsoft Word", "MS Word"),
    "Power BI": (),
    "Tableau": (),
    "Matplotlib": (),
    "Pandas": (),
    "NumPy": (),
    "scikit-learn": ("sklearn",),
    "TensorFlow": (),
    "PyTorch": (),
    "Photography": (),
    "Videography": (),
    "Voice-over": ("Voice over",),
    "Video Editing": (),
    "Photo Editing": (),
    "Graphic Design": (),
    "Adobe Photoshop": ("Photoshop",),
    "Adobe Premiere": ("Premiere Pro",),
    "Adobe Illustrator": ("Illustrator",),
    "After Effects": ("Adobe After Effects",),
    "Teamwork": (),
    "Time Management": (),
    "Communication": (),
    "Leadership": (),
    "Problem Solving": ("Problem-solving",),
    "Critical Thinking": (),
    "Project Management": (),
    "Customer Service": (),
    "Public Speaking": (),
    "Automated Testing": ("Test Automation", "Unit Testing", "Integration Testing", "Pytest"),
    "Troubleshooting": ("Fault Diagnosis", "Hardware Diagnostics", "Technical Diagnostics"),
    "Windows": ("Windows 10", "Windows 11", "Microsoft Windows", "Windows OS"),
    "Customer Support": (
        "Helpdesk",
        "Help Desk",
        "End-User Helpdesk",
        "End-User Support",
        "IT Helpdesk",
        "Technical Support",
        "User Support",
    ),
    "Networking": (
        "Computer Networking",
        "LAN/WAN",
        "LAN/Wi-Fi",
        "LAN/Wi-Fi Administration",
        "TCP/IP",
        "Network Administration",
    ),
    "Ticketing": (
        "Ticketing Systems",
        "Jira Service Desk",
        "Jira Service Management",
        "ServiceNow",
        "Zendesk",
    ),
    "Data Cleaning": ("Data Wrangling", "Data Cleansing", "Data Preparation"),
    "Data Visualization": ("Dashboarding", "Data Dashboards"),
    "Statistics": ("Statistical Analysis", "Statistical Modeling"),
    "Redis": (),
    "SQLAlchemy": (),
    "Tailwind CSS": ("TailwindCSS",),
    "Vite": ("Vite.js",),
    "Terraform": (),
    "CI/CD": ("CI CD", "Continuous Integration", "Continuous Delivery"),
    "GitHub Actions": (),
    "Playwright": (),
    "Selenium": (),
    "Postman": (),
    "Android": ("Android SDK",),
    "Jetpack Compose": (),
    "GraphQL": (),
    "GCP": ("Google Cloud", "Google Cloud Platform"),
    "Azure": ("Microsoft Azure",),
    "Golang": ("Go lang",),
    "Rust": ("Rustlang",),
    "Linux": ("Ubuntu", "Debian"),
    "Bash": ("Shell Scripting",),
    "SQLite": (),
    "MongoDB": (),
    "Kafka": ("Apache Kafka",),
}

_SKILL_SECTION = re.compile(
    r"^(?:(?:(?:technical|professional|key|core|soft|hard|computer)\s+)?skills?"
    r"|(?:core\s+)?competencies|expertise|tools)"
    r"(?:\s*(?:&|and)\s*expertise)?(?:\s*(?:[:\-–—]|\t)\s*(.*))?$",
    re.IGNORECASE,
)
_SECTION_HEADINGS = {
    "about me", "academic background", "academic data", "academic history",
    "academic qualifications", "academic projects", "achievements", "activities",
    "additional information", "awards", "awards & certifications",
    "awards and certification", "awards and certifications", "career",
    "career objective", "career summary", "certification", "certifications",
    "certifications & licenses", "certifications & projects",
    "certifications & training", "certifications and licenses",
    "certifications and projects", "certifications and training",
    "competencies", "computer skill", "computer skills", "contact",
    "core competencies", "core skills", "courses", "coursework", "detail",
    "details", "education", "education & certifications",
    "education & projects", "education & training",
    "education and certifications", "education and projects",
    "education and training", "educational background", "employment",
    "employment history", "executive summary", "experience", "expertise",
    "extracurricular", "extracurricular activities", "hard skill", "hard skills",
    "history", "hobbies", "hobbies & interests", "hobbies and interests",
    "honors & awards", "honors and awards", "honours & awards",
    "honours and awards", "industry experience", "interests", "internship",
    "internships", "key skills", "language", "language skill",
    "language skills", "languages", "licenses & certifications",
    "licenses and certifications", "memberships", "more information", "objective",
    "personal details", "personal information", "portfolio",
    "professional experience", "professional memberships",
    "professional profile", "professional qualifications", "professional skills",
    "professional summary", "professional work experience", "profile",
    "project portfolio", "projects", "projects & achievements",
    "projects & certifications", "projects & education",
    "projects & placements", "projects and achievements",
    "projects and certifications", "projects and education",
    "projects and placements", "publications", "qualifications", "reference",
    "references", "relevant experience", "selected works", "seminars", "skills",
    "soft skill", "soft skills", "summary", "technical experience",
    "technical skill", "technical skills", "training",
    "training & certifications", "training & seminars",
    "training and certifications", "training and seminars", "volunteer",
    "volunteer experience", "volunteer experiences", "volunteering", "work",
    "work experience", "work history", "workshops",
}
_EXP_BOUNDARY_STOP_WORDS = {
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
_COMPOUND_SECTION_PARTS = {
    "education", "certifications", "certification", "training", "projects",
    "project", "achievements", "awards", "honors", "honours", "languages",
    "language", "interests", "hobbies", "references", "reference",
    "experience", "work experience", "employment", "placements",
    "activities", "courses", "coursework", "publications", "qualifications",
    "memberships", "seminars", "workshops", "volunteering", "volunteer",
    "licenses", "credentials", "profile", "summary", "background",
}
_COMPACT_HEADING_MAP = {
    re.sub(r"[^a-z&]", "", heading.casefold()): heading
    for heading in (
        _SECTION_HEADINGS
        | {"skill", "skills & expertise", "skills and expertise", "tools"}
    )
}
_NON_SKILL_WORDS = {
    "a", "an", "and", "are", "across", "as", "by", "for", "from", "in",
    "into", "is", "it", "of", "on", "or", "that", "the", "their", "through",
    "to", "was", "were", "which", "with", "within",
    "adipiscing", "aliqua", "aliquam", "aliquip", "amet", "aute", "bibendum",
    "cillum", "commodo", "consectetur", "consequat", "cupidatat", "deserunt",
    "dolor", "duis", "eiusmod", "elit", "enim", "esse", "exercitation",
    "fermentum", "feugiat", "fugiat", "incididunt", "ipsum", "irure",
    "labore", "laboris", "laborum", "lacus", "lorem", "maecenas", "magna",
    "minim", "mollit", "morbi", "nostrud", "nulla", "nunc", "occaecat",
    "officia", "pariatur", "porta", "proident", "quis", "reprehenderit",
    "scelerisque", "sed", "sint", "sit", "sunt", "tempor", "tincidunt",
    "turpis", "ullamco", "ultrices", "vehicula", "velit", "venenatis",
    "veniam", "viverra", "voluptate",
}
_SENTENCE_STARTS = {
    "absorbs", "analyzes", "breaks", "builds", "checks", "clarifies",
    "collaborates", "communicates", "conducted", "connects", "coordinates",
    "created", "delivers", "designs", "developed", "develops", "diagnoses",
    "documents", "drives", "ensured", "ensures", "established", "establishes",
    "explains", "follows", "generated", "guides", "helps", "identifies",
    "implements", "improves", "increased", "launched", "leads", "maintaining",
    "maintains", "managed", "manages", "mentors", "monitors", "operates",
    "operating", "optimizes", "organizes", "partners", "plans", "prepares",
    "presents", "provided", "provides", "reduced", "reduces", "reproduces",
    "resolves", "reviews", "scaled", "scales", "spearheaded", "successfully",
    "supporting", "supports", "tracks", "translates", "uses", "works", "writes",
}
_PROSE_CLAUSE_WORDS = {
    "across", "against", "around", "between", "by", "during", "for",
    "from", "in", "into", "of", "on", "over", "that", "their", "them",
    "through", "to", "toward", "towards", "under", "using", "while",
    "which", "with", "within", "without",
}
_PROFICIENCY_QUALIFIERS = {
    "advanced", "intermediate", "basic", "basics", "beginner", "proficient",
    "expert", "fluent", "native", "conversational", "working", "elementary",
    "strong", "foundational", "familiar", "novice", "competent", "mastery",
    "professional", "bilingual", "high level", "mother tongue", "madrelingua",
    "a1", "a2", "b1", "b2", "c1", "c2",
}
_DURATION_QUALIFIER_RE = re.compile(r"^\d+\+?\s*(?:yrs?|years?|months?)$", re.IGNORECASE)
_CEFR_LANGUAGE_RE = re.compile(r"^[a-z]{3,20}\s+(?:a1|a2|b1|b2|c1|c2)$")
_SKILL_SECTION_ONLY = {
    "Teamwork", "Time Management", "Communication", "Leadership",
    "Problem Solving", "Critical Thinking", "Project Management",
    "Customer Service", "Public Speaking",
}
# Aliases that remain valid in labelled Skills sections and manual normalization,
# but are too ambiguous to match in unrestricted prose (e.g. "binary tree node").
_PROSE_EXCLUDED_ALIASES = frozenset({"node"})
# Short abbreviations / ordinary-word skills that require specific casing in prose
# so ordinary text (e.g. "500 ml", "excel at work") does not produce false matches.
_CASE_SENSITIVE_PROSE_PATTERNS: dict[str, str] = {
    "JS": r"JS",
    "TS": r"TS",
    "ML": r"ML",
    "Excel": r"(?:Excel|EXCEL)",
    "Windows": r"(?:Windows|WINDOWS)",
    "Illustrator": r"Illustrator",
}
_NEGATION_CLAUSE_SPLIT_RE = re.compile(
    r"[.!?\n;—–]|\b(?:but|however|while|although|whereas|yet)\b",
    re.IGNORECASE,
)
_BENIGN_NEGATION_RE = re.compile(
    r"\b(?:not\s+only|no\s+longer|zero\s+downtime|no\s+downtime|no\s+bugs"
    r"|no\s+issues|no\s+errors|without\s+downtime|without\s+errors|without\s+issues)\b",
    re.IGNORECASE,
)
_NEGATION_CUE_RE = re.compile(
    r"\b(?:no|not|never|without|lack|lacks|lacked|lacking|zero|none|neither|nor"
    r"|unfamiliar|non-technical|cannot|can't|don't|doesn't|didn't|haven't|hasn't)\b",
    re.IGNORECASE,
)
_NEGATED_ITEM_PREFIX_RE = re.compile(r"^(?:no|not|never|without)\b", re.IGNORECASE)
_YEAR_OR_LONG_NUMBER = re.compile(r"^\d{2,}$")
_ALPHA_RE = re.compile(r"[a-z]")
_CASEFOLD_ALIASES = {
    alias.casefold(): canonical
    for canonical, aliases in SKILL_ALIASES.items()
    for alias in (canonical, *aliases)
}
SKILL_TERMS = frozenset(_CASEFOLD_ALIASES)


def _build_term_pattern(term: str) -> re.Pattern[str]:
    if term in _CASE_SENSITIVE_PROSE_PATTERNS:
        body = _CASE_SENSITIVE_PROSE_PATTERNS[term]
        flags = 0
    else:
        body = re.escape(term)
        flags = re.IGNORECASE
    return re.compile(rf"(?<![\w.]){body}(?![\w+#])", flags)


_DICTIONARY_PATTERNS = [
    (canonical, _build_term_pattern(term))
    for canonical, aliases in SKILL_ALIASES.items()
    for term in (canonical, *aliases)
    if term.casefold() not in _PROSE_EXCLUDED_ALIASES
]


def canonical_skill(label: str) -> str:
    """Return canonical display spelling for a known skill or normalized custom label."""
    cleaned = re.sub(r"\s+", " ", label).strip()
    return _CASEFOLD_ALIASES.get(cleaned.casefold(), cleaned)


def normalize_skill_list(skills: Iterable[str]) -> list[str]:
    """Normalize aliases and casing, trim blanks, and deduplicate in input order."""
    result: list[str] = []
    seen: set[str] = set()
    for skill in skills:
        normalized = canonical_skill(skill)
        key = normalized.casefold()
        if normalized and key not in seen:
            result.append(normalized)
            seen.add(key)
    return result


_BULLET_CHARS = "•▪◦●○■□▸▹►·\uf0b7\u2023\u2043"
_BULLET_START_RE = re.compile(rf"^\s*(?:[-*{_BULLET_CHARS}]|\d+[.)])\s*")
_ITEM_SPLIT_RE = re.compile(rf"\s*[,;|\t{_BULLET_CHARS}]+\s*")
_NON_HEADING_GLYPH_RE = re.compile(rf"[,;|\t{_BULLET_CHARS}]")
_PARENTHETICAL_SKILL_RE = re.compile(
    r"([A-Za-z0-9+#./-]+(?:\s+[A-Za-z0-9+#./-]+)*)\s*\(([^()]+)\)"
)


def _normalize_spaced_heading_line(line: str) -> str:
    prefix, sep, rest = line.partition(":")
    candidate = re.sub(r"[-–—]+$", "", prefix).strip()
    tokens = candidate.split()
    if len(tokens) >= 3 and all(len(tok) == 1 and tok.isalpha() for tok in tokens):
        compact = "".join(tokens).casefold()
        mapped = _COMPACT_HEADING_MAP.get(compact)
        if mapped:
            return f"{mapped}{sep}{rest}" if sep else mapped
    return line


def _is_proficiency_or_duration(inner: str) -> bool:
    cleaned = re.sub(r"\s+", " ", inner).strip().casefold()
    return cleaned in _PROFICIENCY_QUALIFIERS or bool(_DURATION_QUALIFIER_RE.fullmatch(cleaned))


def _looks_like_prose_sentence(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    words = re.findall(r"[a-z0-9+#.-]+", stripped.casefold())
    if len(words) < 4:
        return False
    first_word = words[0].rstrip(".,;:")
    has_verb_start = first_word in _SENTENCE_STARTS
    has_terminal_punct = stripped.endswith((".", "!", "?"))
    has_list_sep = bool(_ITEM_SPLIT_RE.search(stripped))
    has_clause_word = any(word in _PROSE_CLAUSE_WORDS for word in words)
    if has_verb_start and (has_terminal_punct or (len(words) >= 5 and has_clause_word)):
        return True
    if has_terminal_punct:
        if has_clause_word and len(words) >= 5:
            return True
        if not has_list_sep and len(words) >= 6:
            return True
    return False


def _replace_parenthetical_skill(match: re.Match[str]) -> str:
    outer = match.group(1).strip()
    inner = match.group(2).strip()
    if _is_proficiency_or_duration(inner):
        return outer
    return f"{outer}, {inner}"


def _split_items(line: str) -> list[str]:
    line = _BULLET_START_RE.sub("", line).strip()
    if not line:
        return []
    label_match = re.match(r"^([^:]{1,40}):\s+(.+)$", line)
    if label_match:
        label = label_match.group(1).strip()
        body = label_match.group(2).strip()
        if _looks_like_prose_sentence(body):
            return [label] if _plausible_custom_skill(label) else []
        line = body
        if line.endswith(".") and _ITEM_SPLIT_RE.search(line):
            line = line[:-1].strip()
    else:
        line = re.sub(r"^[^:]{1,30}:\s*", "", line)
        if _looks_like_prose_sentence(line):
            return []
    line = _PARENTHETICAL_SKILL_RE.sub(_replace_parenthetical_skill, line)
    raw_parts = [item.strip() for item in _ITEM_SPLIT_RE.split(line) if item.strip()]
    if len(raw_parts) >= 2:
        cleaned_parts: list[str] = []
        for idx, part in enumerate(raw_parts):
            if idx > 0:
                part = re.sub(r"^(?:and|&)\s+", "", part, flags=re.IGNORECASE).strip()
            if part:
                cleaned_parts.append(part)
        return cleaned_parts
    return raw_parts


def _plausible_custom_skill(item: str) -> bool:
    if len(item) > 80 or item.endswith((".", "!", "?")):
        return False
    if (
        (item.startswith("(") and item.endswith(")"))
        or (item.startswith("[") and item.endswith("]"))
    ):
        return False
    lowered = re.sub(r"\s+", " ", item).strip().casefold()
    if lowered in _PROFICIENCY_QUALIFIERS or _CEFR_LANGUAGE_RE.fullmatch(lowered):
        return False
    if not _ALPHA_RE.search(lowered):
        return False
    words = re.findall(r"[a-z0-9+#.]+", lowered)
    if not words or len(words) > 5:
        return False
    if any(_YEAR_OR_LONG_NUMBER.fullmatch(word) for word in words):
        return False
    if _NEGATED_ITEM_PREFIX_RE.match(item):
        return False
    word_set = set(words)
    bad_words = word_set & _NON_SKILL_WORDS
    if bad_words:
        if not (
            bad_words == {"and"}
            and 3 <= len(words) <= 4
            and words[0] != "and"
            and words[-1] != "and"
        ):
            return False
    return words[0] not in _SENTENCE_STARTS


def _is_negated_match(text: str, start: int) -> bool:
    """Return True when a prose skill match sits inside an active negation clause."""
    window = text[max(0, start - 220) : start]
    clause = _NEGATION_CLAUSE_SPLIT_RE.split(window)[-1]
    cleaned_clause = _BENIGN_NEGATION_RE.sub(" ", clause)
    return bool(_NEGATION_CUE_RE.search(cleaned_clause))


def _is_false_prose_context(canonical: str, text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 60) : start]
    after = text[end : min(len(text), end + 60)]
    if canonical == "Networking":
        if re.search(
            r"\b(?:social|business|professional|client|career|alumni|peer|executive|event)\s+$",
            before,
            re.IGNORECASE,
        ):
            return True
        if re.match(
            r"\s+(?:events?|opportunities?|company|inc\.?|corp\.?|ltd\.?|llc|group|"
            r"sessions?|dinners?|mixers?|skills?|contacts?|platforms?|sites?)\b",
            after,
            re.IGNORECASE,
        ):
            return True
    elif canonical == "Adobe Illustrator":
        if text[start:end].casefold() == "illustrator" and re.search(
            r"\b(?:and|an|a|graphic|freelance|children['’]?s|book|digital|senior|junior|lead)\s+$",
            before,
            re.IGNORECASE,
        ):
            return True
    elif canonical == "Customer Support":
        if re.search(
            r"\b(?:models?|modeling|analytics|workflows?|pipelines?|dashboards?|reporting|"
            r"predictions?|forecasting)\s+for\s+$",
            before,
            re.IGNORECASE,
        ):
            return True
    return False


def _is_single_section_boundary_heading(line: str) -> bool:
    if _NON_HEADING_GLYPH_RE.search(line):
        return False
    if ":" in line:
        prefix, _, rest = line.partition(":")
        if rest.strip():
            return False
        candidate = prefix
    else:
        candidate = line
    candidate = re.sub(r"[:\-–—]+$", "", candidate).strip()
    candidate = re.sub(r"\s*\([^)]*\)$", "", candidate).strip()
    normalized = re.sub(r"\s+", " ", candidate).casefold()
    if normalized in _SECTION_HEADINGS:
        return True
    compound_parts = re.split(r"\s+(?:and|&|/)\s+", normalized)
    if len(compound_parts) == 2 and all(part in _COMPOUND_SECTION_PARTS for part in compound_parts):
        return True
    tokens = normalized.split()
    return (
        normalized.endswith(" experience")
        and 2 <= len(tokens) <= 4
        and not any(tok in _EXP_BOUNDARY_STOP_WORDS for tok in tokens[:-1])
        and not any(tok in _NON_HEADING_EXPERIENCE_PREFIXES for tok in tokens[:-1])
    )


def _is_section_boundary_heading(line: str) -> bool:
    if "\t" in line:
        segs = [seg.strip() for seg in line.split("\t") if seg.strip()]
        if len(segs) >= 2:
            if _is_single_section_boundary_heading(_normalize_spaced_heading_line(segs[0])):
                return True
            return all(
                _is_single_section_boundary_heading(_normalize_spaced_heading_line(seg))
                for seg in segs
            )
        return False
    return _is_single_section_boundary_heading(line)


def _flush_buffered_lines(buffered_lines: list[str], items: list[str]) -> None:
    for buf in buffered_lines:
        items.extend(_split_items(buf))
    buffered_lines.clear()


def _has_unclosed_paren(text: str) -> bool:
    return text.count("(") > text.count(")")


def _skill_section_items(text: str) -> list[str]:
    items: list[str] = []
    buffered_lines: list[str] = []
    prev_started_with_bullet = False
    capturing = False
    blank_streak = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            if capturing:
                blank_streak += 1
                if blank_streak >= 2:
                    _flush_buffered_lines(buffered_lines, items)
                    prev_started_with_bullet = False
                    capturing = False
                    blank_streak = 0
            continue
        heading_line = _normalize_spaced_heading_line(stripped)
        heading = _SKILL_SECTION.match(heading_line)
        tab_skill_headings = (
            "\t" in stripped
            and len(tab_segs := [seg.strip() for seg in stripped.split("\t") if seg.strip()]) >= 2
            and all(_SKILL_SECTION.match(_normalize_spaced_heading_line(seg)) for seg in tab_segs)
        )
        if heading or tab_skill_headings:
            _flush_buffered_lines(buffered_lines, items)
            prev_started_with_bullet = False
            capturing = True
            blank_streak = 0
            if heading and heading.group(1):
                items.extend(_split_items(heading.group(1)))
            continue
        if capturing:
            if _is_section_boundary_heading(heading_line):
                _flush_buffered_lines(buffered_lines, items)
                prev_started_with_bullet = False
                capturing = False
                blank_streak = 0
                continue
            starts_as_bullet = bool(_BULLET_START_RE.match(stripped))
            if (
                blank_streak == 0
                and bool(buffered_lines)
                and not starts_as_bullet
                and "\t" not in stripped
                and ":" not in stripped
            ):
                prev_line = buffered_lines[-1]
                prev_rstrip = prev_line.rstrip()
                if prev_rstrip.endswith("-") and stripped[0].islower():
                    buffered_lines[-1] = f"{prev_rstrip}{stripped}"
                    continue
                if _has_unclosed_paren(prev_line) or (
                    not prev_rstrip.endswith((".", "!", "?"))
                    and (
                        (
                            stripped[0].islower()
                            and (":" in prev_line or "," in prev_line or ";" in prev_line)
                        )
                        or (
                            prev_started_with_bullet
                            and len(stripped.split()) <= 6
                            and stripped.split()[0].casefold().rstrip(".,;:") not in _SENTENCE_STARTS
                        )
                    )
                ):
                    buffered_lines[-1] = f"{prev_line} {stripped}"
                    continue

            if blank_streak > 0:
                line_items = _split_items(stripped)
                if not any(_plausible_custom_skill(item) for item in line_items):
                    _flush_buffered_lines(buffered_lines, items)
                    prev_started_with_bullet = False
                    capturing = False
                    blank_streak = 0
                    continue
                blank_streak = 0
            buffered_lines.append(stripped)
            prev_started_with_bullet = starts_as_bullet
    _flush_buffered_lines(buffered_lines, items)
    return items


def extract_skills(text: str) -> list[str]:
    """Extract skills from declared skill sections and exact dictionary matches.

    Unknown terms are accepted only from an explicitly labelled skill section;
    dictionary terms use case-insensitive whole-term boundaries elsewhere.
    """
    section_items = [
        item for item in _skill_section_items(text) if _plausible_custom_skill(item)
    ]
    skills = normalize_skill_list(section_items)
    seen = {skill.casefold() for skill in skills}
    for canonical, pattern in _DICTIONARY_PATTERNS:
        if (
            canonical in _SKILL_SECTION_ONLY
            and canonical.casefold() not in seen
        ):
            continue
        if canonical.casefold() in seen:
            continue
        if any(
            not _is_negated_match(text, match.start())
            and not _is_false_prose_context(canonical, text, match.start(), match.end())
            for match in pattern.finditer(text)
        ):
            skills.append(canonical)
            seen.add(canonical.casefold())
    if len(skills) <= 50:
        return skills
    known_skills = [skill for skill in skills if skill.casefold() in SKILL_TERMS]
    custom_skills = [skill for skill in skills if skill.casefold() not in SKILL_TERMS]
    return (known_skills + custom_skills)[:50]
