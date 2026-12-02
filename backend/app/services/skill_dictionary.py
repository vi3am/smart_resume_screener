"""Curated resume-skill vocabulary, aliases, and deterministic extraction."""
import re
from collections.abc import Iterable

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": (),
    "Java": (),
    "JavaScript": ("JS",),
    "TypeScript": ("TS",),
    "React": ("React.js", "ReactJS"),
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
}

_SKILL_SECTION = re.compile(
    r"^(?:(?:(?:technical|professional|key|core|soft|hard|computer|language)\s+)?skills?"
    r"|(?:core\s+)?competencies|expertise|tools)"
    r"(?:\s*(?:&|and)\s*expertise)?(?:\s*[:\-–—]\s*(.*))?$",
    re.IGNORECASE,
)
_SECTION_HEADINGS = {
    "about me", "academic background", "academic history", "academic projects",
    "achievements", "awards", "career", "certification", "certifications",
    "computer skill", "computer skills", "competencies", "contact",
    "core competencies", "core skills", "detail", "details", "education",
    "educational background", "employment history", "experience", "expertise",
    "history", "industry experience", "interests", "key skills", "language",
    "language skill", "language skills", "languages", "objective",
    "professional experience", "professional profile", "professional summary",
    "professional skills", "professional work experience", "projects",
    "references", "relevant experience", "skills", "soft skills", "summary",
    "technical experience", "technical skills", "training",
    "volunteer experience", "volunteer experiences", "work", "work experience",
    "work history",
}
_NON_SKILL_WORDS = {
    "a", "an", "and", "are", "across", "as", "by", "for", "from", "in",
    "into", "is", "it", "of", "on", "or", "that", "the", "their", "through",
    "to", "was", "were", "which", "with", "within", "aliquam", "adipiscing",
    "bibendum", "consectetur", "dolor", "elit", "feugiat", "ipsum", "lacus",
    "lorem", "morbi", "nunc", "porta", "scelerisque", "tempor", "turpis",
    "ultrices", "venenatis",
}
_SENTENCE_STARTS = {
    "conducted", "created", "developed", "ensured", "established", "generated",
    "increased", "launched", "maintaining", "managed", "operating", "provided",
    "reduced", "scaled", "spearheaded", "successfully", "supporting",
}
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


def _split_items(line: str) -> list[str]:
    line = re.sub(r"^\s*(?:[-*•▪◦]|\d+[.)])\s*", "", line).strip()
    if not line:
        return []
    line = re.sub(r"^[^:]{1,30}:\s*", "", line)
    return [
        item.strip()
        for item in re.split(r"\s*[,;|\t•▪◦]+\s*", line)
        if item.strip()
    ]


def _plausible_custom_skill(item: str) -> bool:
    if len(item) > 80 or item.endswith((".", "!", "?")):
        return False
    if (
        (item.startswith("(") and item.endswith(")"))
        or (item.startswith("[") and item.endswith("]"))
    ):
        return False
    lowered = item.casefold()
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
    return not (word_set & _NON_SKILL_WORDS) and words[0] not in _SENTENCE_STARTS


def _is_negated_match(text: str, start: int) -> bool:
    """Return True when a prose skill match sits inside an active negation clause."""
    window = text[max(0, start - 220) : start]
    clause = _NEGATION_CLAUSE_SPLIT_RE.split(window)[-1]
    cleaned_clause = _BENIGN_NEGATION_RE.sub(" ", clause)
    return bool(_NEGATION_CUE_RE.search(cleaned_clause))


def _is_section_boundary_heading(line: str) -> bool:
    if re.search(r"[,;|\t•▪◦]", line):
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
    return normalized in _SECTION_HEADINGS


def _skill_section_items(text: str) -> list[str]:
    items: list[str] = []
    capturing = False
    blank_streak = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            if capturing:
                blank_streak += 1
                if blank_streak >= 2:
                    capturing = False
                    blank_streak = 0
            continue
        heading = _SKILL_SECTION.match(stripped)
        if heading:
            capturing = True
            blank_streak = 0
            if heading.group(1):
                items.extend(_split_items(heading.group(1)))
            continue
        if capturing:
            if _is_section_boundary_heading(stripped):
                capturing = False
                blank_streak = 0
                continue
            line_items = _split_items(stripped)
            if blank_streak > 0:
                if not any(_plausible_custom_skill(item) for item in line_items):
                    capturing = False
                    blank_streak = 0
                    continue
                blank_streak = 0
            items.extend(line_items)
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
        if any(not _is_negated_match(text, match.start()) for match in pattern.finditer(text)):
            skills.append(canonical)
            seen.add(canonical.casefold())
    if len(skills) <= 50:
        return skills
    known_skills = [skill for skill in skills if skill.casefold() in SKILL_TERMS]
    custom_skills = [skill for skill in skills if skill.casefold() not in SKILL_TERMS]
    return (known_skills + custom_skills)[:50]
