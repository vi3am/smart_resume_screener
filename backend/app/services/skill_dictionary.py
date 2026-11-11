"""Curated resume-skill vocabulary, aliases, and deterministic extraction."""
import re
from collections.abc import Iterable

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": (),
    "Java": (),
    "JavaScript": ("JS",),
    "TypeScript": ("TS",),
    "React": (),
    "Node.js": ("Node",),
    "Flutter": (),
    "Firebase": (),
    "LangChain": (),
    "Pinecone": (),
    "Kotlin": (),
    "REST API": ("RESTful API", "REST APIs", "RESTful APIs"),
    "C#": (),
    "C++": (),
    ".NET": (),
    "Laravel": (),
    "SQL": (),
    "PostgreSQL": ("Postgres",),
    "Docker": (),
    "AWS": ("Amazon Web Services",),
    "Machine Learning": ("ML",),
    "Data Analysis": (),
    "HTML": (),
    "CSS": (),
    "FastAPI": (),
    "Django": (),
    "Flask": (),
    "Git": (),
    "Excel": ("Microsoft Excel",),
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
}

_SKILL_SECTION = re.compile(
    r"^(?:(?:(?:technical|professional|key|core|soft|hard|computer|language)\s+)?skills?"
    r"|(?:core\s+)?competencies|expertise|tools)"
    r"(?:\s*(?:&|and)\s*expertise)?(?:\s*[:\-–—]\s*(.*))?$",
    re.IGNORECASE,
)
_SECTION_HEADINGS = {
    "about me", "academic background", "academic history", "career",
    "certification", "certifications", "computer skill", "computer skills",
    "competencies", "contact", "core competencies", "core skills", "detail",
    "details", "education", "educational background", "employment history",
    "experience", "expertise", "history", "interests", "key skills",
    "language", "language skill", "language skills", "languages", "objective",
    "profile", "professional experience", "professional profile",
    "professional summary", "professional skills", "projects", "references",
    "skills", "soft skills", "summary", "technical skills",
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
_CASEFOLD_ALIASES = {
    alias.casefold(): canonical
    for canonical, aliases in SKILL_ALIASES.items()
    for alias in (canonical, *aliases)
}
SKILL_TERMS = frozenset(_CASEFOLD_ALIASES)
_DICTIONARY_PATTERNS = [
    (
        canonical,
        re.compile(
            rf"(?<!\w){re.escape(term)}(?!\w)",
            re.IGNORECASE,
        ),
    )
    for canonical, aliases in SKILL_ALIASES.items()
    for term in (canonical, *aliases)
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
    words = re.findall(r"[a-z0-9+#.]+", item.casefold())
    if not words or len(words) > 5 or any(any(char.isdigit() for char in word) for word in words):
        return False
    word_set = set(words)
    return not (word_set & _NON_SKILL_WORDS) and words[0] not in _SENTENCE_STARTS


def _skill_section_items(text: str) -> list[str]:
    items: list[str] = []
    capturing = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            if capturing:
                break
            continue
        heading = _SKILL_SECTION.match(stripped)
        if heading:
            capturing = True
            if heading.group(1):
                items.extend(_split_items(heading.group(1)))
            continue
        if capturing:
            normalized_heading = re.sub(r"[:\-–—]+$", "", stripped).strip().casefold()
            if normalized_heading in _SECTION_HEADINGS or any(
                normalized_heading.startswith(f"{heading} ")
                for heading in _SECTION_HEADINGS
            ):
                break
            items.extend(_split_items(stripped))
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
        if pattern.search(text) and canonical.casefold() not in seen:
            skills.append(canonical)
            seen.add(canonical.casefold())
    return skills[:50]
