"""End-to-end TXT vs PDF vs DOCX parsing and ranking parity benchmark.

Renders clean resume texts into realistic single-column PDF, two-column PDF,
paragraph DOCX, and table-layout DOCX files inside a temporary workspace, runs
the production extraction -> parsing -> scoring pipeline, and measures
extraction drift, score drift, and ranking differences.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import textwrap

from docx import Document

from app.services.fields import extract_experience_entries, years_of_experience
from app.services.parser import extract_text, parse_resume
from app.services.scoring import (
    DEFAULT_WEIGHTS,
    Embedder,
    ScoreResult,
    build_batch_embedder,
    build_job_query,
    score_cv,
)
from eval.dataset import load
from eval.metrics import ndcg_at_k, rank_by_score

E2E_AS_OF = date(2026, 11, 22)
FORMATS = (
    "txt",
    "pdf_single_col",
    "pdf_two_col",
    "docx_paragraphs",
    "docx_table",
)

_ASCII_REPLACEMENTS = str.maketrans({
    "–": "-",
    "—": "-",
    "−": "-",
    "’": "'",
    "‘": "'",
    "“": '"',
    "”": '"',
    "•": "-",
    "▪": "-",
    "·": "-",
    "\u00a0": " ",
})

_LEFT_COLUMN_HEADINGS = {
    "skills",
    "technical skills",
    "core skills",
    "key skills",
    "education",
    "educational background",
    "education & certifications",
    "certifications",
}


def _to_pdf_ascii(text: str) -> str:
    cleaned = text.translate(_ASCII_REPLACEMENTS)
    return cleaned.encode("ascii", "replace").decode("ascii")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(lines: Sequence[str], width: int) -> list[str]:
    wrapped: list[str] = []
    for raw_line in lines:
        stripped = raw_line.rstrip()
        if not stripped:
            wrapped.append("")
            continue
        wrapped.extend(
            textwrap.wrap(
                stripped,
                width=width,
                break_long_words=True,
                break_on_hyphens=False,
            )
            or [""]
        )
    return wrapped


def _split_for_two_columns(text: str) -> tuple[list[str], list[str]]:
    """Split CV lines into left-sidebar (header/skills/education) and right-main columns."""
    lines = text.splitlines()
    left: list[str] = []
    right: list[str] = []
    target = left
    saw_first_heading = False

    for line in lines:
        norm = line.strip().rstrip(":").lower()
        if norm in _LEFT_COLUMN_HEADINGS:
            saw_first_heading = True
            target = left
        elif norm in {
            "summary",
            "professional summary",
            "profile",
            "experience",
            "work experience",
            "work history",
            "professional experience",
            "projects",
            "academic projects",
        }:
            saw_first_heading = True
            target = right
        elif not saw_first_heading:
            target = left
        target.append(line)

    if not right:
        midpoint = max(1, len(lines) // 2)
        return lines[:midpoint], lines[midpoint:]
    return left, right


def _build_pdf_bytes(page_streams: Sequence[bytes]) -> bytes:
    """Assemble a valid multi-page PDF 1.4 byte buffer using built-in Helvetica."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pages_placeholder_id = add_obj(b"")
    page_ids: list[int] = []

    for stream in page_streams:
        content_header = f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
        content_id = add_obj(content_header + stream + b"\nendstream")
        page_body = (
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(add_obj(page_body))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    )
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("ascii"))

    buf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_offset = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buf)


def render_text_to_pdf(
    text: str,
    output_path: Path,
    *,
    two_column: bool = False,
) -> Path:
    """Render resume text into a readable single-column or two-column PDF."""
    ascii_text = _to_pdf_ascii(text)
    page_streams: list[bytes] = []

    if not two_column:
        lines = _wrap_lines(ascii_text.splitlines(), width=82)
        lines_per_page = 52
        for start in range(0, max(1, len(lines)), lines_per_page):
            chunk = lines[start : start + lines_per_page]
            ops = ["BT", "/F1 10 Tf"]
            y = 752
            for line in chunk:
                if line:
                    ops.append(f"1 0 0 1 48 {y} Tm ({_pdf_escape(line)}) Tj")
                y -= 13
            ops.append("ET")
            page_streams.append("\n".join(ops).encode("ascii"))
    else:
        left_raw, right_raw = _split_for_two_columns(ascii_text)
        left_lines = _wrap_lines(left_raw, width=33)
        right_lines = _wrap_lines(right_raw, width=46)
        lines_per_page = 52
        total_pages = max(
            1,
            (len(left_lines) + lines_per_page - 1) // lines_per_page,
            (len(right_lines) + lines_per_page - 1) // lines_per_page,
        )
        for page_idx in range(total_pages):
            lo = page_idx * lines_per_page
            hi = lo + lines_per_page
            ops = ["BT", "/F1 9 Tf"]
            y_left = 752
            for line in left_lines[lo:hi]:
                if line:
                    ops.append(f"1 0 0 1 36 {y_left} Tm ({_pdf_escape(line)}) Tj")
                y_left -= 13
            y_right = 752
            for line in right_lines[lo:hi]:
                if line:
                    ops.append(f"1 0 0 1 268 {y_right} Tm ({_pdf_escape(line)}) Tj")
                y_right -= 13
            ops.append("ET")
            page_streams.append("\n".join(ops).encode("ascii"))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(_build_pdf_bytes(page_streams))
    return output_path


def render_text_to_docx(
    text: str,
    output_path: Path,
    *,
    table_layout: bool = False,
) -> Path:
    """Render resume text into a paragraph DOCX or two-column table DOCX."""
    document = Document()
    if not table_layout:
        for line in text.splitlines():
            document.add_paragraph(line)
    else:
        left_lines, right_lines = _split_for_two_columns(text)
        header_line = left_lines[0] if left_lines else ""
        sidebar_lines = left_lines[1:] if len(left_lines) > 1 else []
        if header_line.strip():
            document.add_paragraph(header_line)
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "\n".join(sidebar_lines).strip()
        table.cell(0, 1).text = "\n".join(right_lines).strip()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))
    return output_path


def _production_fields(raw_text: str, parsed: dict, as_of: date) -> dict:
    has_cached_years = "years_experience" in parsed
    if raw_text and (not has_cached_years or extract_experience_entries(raw_text, as_of)):
        years = years_of_experience(raw_text, as_of)
    elif has_cached_years:
        years = parsed.get("years_experience")
    else:
        years = years_of_experience(raw_text, as_of)

    return {
        "years_experience": years,
        "education_level": parsed.get("education_level"),
        "education_in_progress": parsed.get("education_in_progress"),
    }


def score_document_file(
    posting: dict,
    file_path: Path,
    *,
    as_of: date = E2E_AS_OF,
    embed: Embedder | None = None,
    tokenizer=None,
    max_tokens: int | None = None,
) -> tuple[dict, ScoreResult]:
    """Run the production extract_text -> parse_resume -> score_cv pipeline on one file."""
    if file_path.suffix.lower() == ".txt":
        raw_text = file_path.read_text(encoding="utf-8")
    else:
        raw_text = extract_text(str(file_path)).replace("\x00", "")

    parsed = parse_resume(raw_text, as_of=as_of)
    fields = _production_fields(raw_text, parsed, as_of)
    result = score_cv(
        posting,
        raw_text,
        fields=fields,
        weights=DEFAULT_WEIGHTS,
        embed=embed,
        as_of=as_of,
        extracted_skills=(
            parsed.get("skills")
            if isinstance(parsed.get("skills"), list)
            else None
        ),
        tokenizer=tokenizer,
        max_tokens=max_tokens,
    )
    return parsed, result


def _average_ranks(scores: Mapping[str, float]) -> dict[str, float]:
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    ranks: dict[str, float] = {}
    idx = 0
    while idx < len(ordered):
        end = idx + 1
        while end < len(ordered) and ordered[end][1] == ordered[idx][1]:
            end += 1
        avg_rank = (idx + 1 + end) / 2.0
        for pos in range(idx, end):
            ranks[ordered[pos][0]] = avg_rank
        idx = end
    return ranks


def spearman_rank_correlation(
    scores_a: Mapping[str, float],
    scores_b: Mapping[str, float],
) -> float:
    """Compute tie-aware Spearman rank correlation across shared candidate IDs."""
    ids = sorted(set(scores_a) & set(scores_b))
    if len(ids) < 2:
        return 1.0 if len(ids) == 1 else 0.0
    ra = _average_ranks({cid: scores_a[cid] for cid in ids})
    rb = _average_ranks({cid: scores_b[cid] for cid in ids})
    mean_a = sum(ra.values()) / len(ids)
    mean_b = sum(rb.values()) / len(ids)
    num = sum((ra[cid] - mean_a) * (rb[cid] - mean_b) for cid in ids)
    den_a = sum((ra[cid] - mean_a) ** 2 for cid in ids)
    den_b = sum((rb[cid] - mean_b) ** 2 for cid in ids)
    if den_a <= 0.0 or den_b <= 0.0:
        return 1.0 if den_a == den_b else 0.0
    return num / ((den_a * den_b) ** 0.5)


def kendall_tau_b(
    scores_a: Mapping[str, float],
    scores_b: Mapping[str, float],
) -> float:
    """Compute Kendall tau-b rank correlation across shared candidate IDs."""
    ids = sorted(set(scores_a) & set(scores_b))
    n = len(ids)
    if n < 2:
        return 1.0 if n == 1 else 0.0
    concordant = 0
    discordant = 0
    ties_a = 0
    ties_b = 0
    for i in range(n):
        for j in range(i + 1, n):
            da = scores_a[ids[i]] - scores_a[ids[j]]
            db = scores_b[ids[i]] - scores_b[ids[j]]
            if da == 0 and db == 0:
                ties_a += 1
                ties_b += 1
            elif da == 0:
                ties_a += 1
            elif db == 0:
                ties_b += 1
            elif (da > 0 and db > 0) or (da < 0 and db < 0):
                concordant += 1
            else:
                discordant += 1
    total_pairs = n * (n - 1) // 2
    denom = ((total_pairs - ties_a) * (total_pairs - ties_b)) ** 0.5
    return 0.0 if denom <= 0.0 else (concordant - discordant) / denom


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa = {item.casefold() for item in a}
    sb = {item.casefold() for item in b}
    if not sa and not sb:
        return 1.0
    union = sa | sb
    return len(sa & sb) / len(union) if union else 1.0


def default_e2e_cohort() -> tuple[dict, dict[str, str]]:
    """Return a clean self-contained cohort of 6 CVs spanning strong to non-matching."""
    posting = {
        "id": "e2e_backend",
        "title": "Junior Backend Developer",
        "description": (
            "Build Python REST APIs backed by PostgreSQL, write SQL queries and "
            "automated tests, and collaborate with Git on Linux."
        ),
        "required_skills": [
            "Python",
            "REST API",
            "SQL",
            "PostgreSQL",
            "Git",
            "Automated Testing",
        ],
        "min_years_experience": 1,
        "min_education_level": "associate",
    }
    cvs = {
        "CAND-01": (
            "Alex Morgan - Backend Developer\n\nSUMMARY\n"
            "Backend developer building Python FastAPI REST APIs with PostgreSQL.\n\n"
            "EXPERIENCE\nJunior Backend Developer - Birchwood Software\n"
            "January 2024 - Present\n"
            "- Built JSON REST API endpoints with Python and PostgreSQL.\n"
            "- Wrote SQL migrations, pytest automated testing, and Git reviews.\n\n"
            "SKILLS\nPython, REST API, SQL, PostgreSQL, Git, Automated Testing\n\n"
            "EDUCATION\nAssociate Degree in Software Development | 2021 - 2023\n"
        ),
        "CAND-02": (
            "Priya Nair - Python API Engineer\n\nSUMMARY\n"
            "Software developer experienced in Python backend services and databases.\n\n"
            "EXPERIENCE\nBackend Engineer - Windmill Tech\n"
            "June 2023 - Present\n"
            "- Built Python and REST API services with SQL and PostgreSQL.\n"
            "- Collaborated via Git workflows on Linux.\n\n"
            "SKILLS\nPython, REST API, SQL, PostgreSQL, Git, FastAPI\n\n"
            "EDUCATION\nBachelor of Science in Computer Science | 2019 - 2023\n"
        ),
        "CAND-03": (
            "Sokha Chan - Data Analyst\n\nSUMMARY\n"
            "Data analyst turning SQL and Python datasets into executive dashboards.\n\n"
            "EXPERIENCE\nData Analyst - Redbud Analytics\n"
            "August 2022 - Present\n"
            "- Wrote SQL and Python data cleaning scripts against PostgreSQL.\n"
            "- Published Power BI reports.\n\n"
            "SKILLS\nPython, SQL, PostgreSQL, Pandas, Power BI\n\n"
            "EDUCATION\nBachelor of Science in Data Analytics | 2018 - 2022\n"
        ),
        "CAND-04": (
            "Elena Morales - Frontend Developer\n\nSUMMARY\n"
            "Frontend engineer focused on React, TypeScript, and browser accessibility.\n\n"
            "EXPERIENCE\nFrontend Developer - Maple Web\n"
            "March 2023 - Present\n"
            "- Built React UI components consuming REST API backends with Git.\n\n"
            "SKILLS\nJavaScript, TypeScript, React, HTML, CSS, REST API, Git\n\n"
            "EDUCATION\nAssociate Degree in Web Development | 2020 - 2022\n"
        ),
        "CAND-05": (
            "John Smith - IT Support Technician\n\nSUMMARY\n"
            "Desktop support specialist resolving Windows and printer tickets.\n\n"
            "EXPERIENCE\nIT Support Officer - Northgate Clinic\n"
            "February 2021 - Present\n"
            "- Supported Windows workstations, Microsoft Office, and local networking.\n\n"
            "SKILLS\nWindows, Microsoft Office, Active Directory, Customer Service\n\n"
            "EDUCATION\nHigh School Diploma | 2018\n"
        ),
        "CAND-06": (
            "Jordan Lee - Marketing Coordinator\n\nSUMMARY\n"
            "Campaign coordinator managing brand messaging and print collateral.\n\n"
            "EXPERIENCE\nMarketing Coordinator - Brightpath Retail\n"
            "April 2020 - Present\n"
            "- Managed social media calendars, Photoshop assets, and vendor events.\n\n"
            "SKILLS\nCommunication, Leadership, Adobe Photoshop, Microsoft Office\n\n"
            "EDUCATION\nBachelor of Arts in Marketing | 2016 - 2020\n"
        ),
    }
    return posting, cvs


def run_e2e_format_benchmark(
    posting: dict,
    cvs: Mapping[str, str],
    *,
    as_of: date = E2E_AS_OF,
    relevant: Iterable[str] | None = None,
    work_dir: Path | None = None,
    embed: Embedder | None = None,
) -> dict[str, object]:
    """Generate TXT/PDF/DOCX files and measure extraction, score, and ranking parity vs TXT."""
    if work_dir is not None:
        return _execute_e2e(
            posting,
            cvs,
            work_dir=work_dir,
            as_of=as_of,
            relevant=relevant,
            embed=embed,
        )
    with tempfile.TemporaryDirectory(prefix="smart_resume_e2e_") as tmp_name:
        return _execute_e2e(
            posting,
            cvs,
            work_dir=Path(tmp_name),
            as_of=as_of,
            relevant=relevant,
            embed=embed,
        )


def _execute_e2e(
    posting: dict,
    cvs: Mapping[str, str],
    *,
    work_dir: Path,
    as_of: date,
    relevant: Iterable[str] | None,
    embed: Embedder | None,
) -> dict[str, object]:
    sorted_ids = sorted(cvs)
    files_by_format: dict[str, dict[str, Path]] = {fmt: {} for fmt in FORMATS}
    extracted_texts: dict[str, dict[str, str]] = {fmt: {} for fmt in FORMATS}
    parse_failures: dict[str, list[dict[str, str]]] = {fmt: [] for fmt in FORMATS}

    for cid in sorted_ids:
        txt = cvs[cid]
        txt_path = work_dir / "txt" / f"{cid}.txt"
        txt_path.parent.mkdir(parents=True, exist_ok=True)
        txt_path.write_text(txt, encoding="utf-8")
        files_by_format["txt"][cid] = txt_path
        extracted_texts["txt"][cid] = txt

        files_by_format["pdf_single_col"][cid] = render_text_to_pdf(
            txt, work_dir / "pdf_single_col" / f"{cid}.pdf", two_column=False
        )
        files_by_format["pdf_two_col"][cid] = render_text_to_pdf(
            txt, work_dir / "pdf_two_col" / f"{cid}.pdf", two_column=True
        )
        files_by_format["docx_paragraphs"][cid] = render_text_to_docx(
            txt, work_dir / "docx_paragraphs" / f"{cid}.docx", table_layout=False
        )
        files_by_format["docx_table"][cid] = render_text_to_docx(
            txt, work_dir / "docx_table" / f"{cid}.docx", table_layout=True
        )

        for fmt in FORMATS[1:]:
            try:
                extracted_texts[fmt][cid] = extract_text(str(files_by_format[fmt][cid])).replace("\x00", "")
            except Exception as exc:
                extracted_texts[fmt][cid] = ""
                parse_failures[fmt].append({"cv_id": cid, "error": str(exc)})

    tokenizer = None
    max_tokens = None
    active_embed = embed
    if active_embed is None:
        all_texts = [
            raw
            for fmt in FORMATS
            for raw in extracted_texts[fmt].values()
            if raw
        ]
        active_embed, tokenizer, max_tokens = build_batch_embedder(
            build_job_query(posting),
            all_texts,
        )

    parsed_by_fmt: dict[str, dict[str, dict]] = {fmt: {} for fmt in FORMATS}
    scores_by_fmt: dict[str, dict[str, ScoreResult]] = {fmt: {} for fmt in FORMATS}
    for fmt in FORMATS:
        for cid in sorted_ids:
            raw_text = extracted_texts[fmt][cid]
            parsed = parse_resume(raw_text, as_of=as_of)
            fields = _production_fields(raw_text, parsed, as_of)
            res = score_cv(
                posting,
                raw_text,
                fields=fields,
                weights=DEFAULT_WEIGHTS,
                embed=active_embed,
                as_of=as_of,
                extracted_skills=(
                    parsed.get("skills")
                    if isinstance(parsed.get("skills"), list)
                    else None
                ),
                tokenizer=tokenizer,
                max_tokens=max_tokens,
            )
            parsed_by_fmt[fmt][cid] = parsed
            scores_by_fmt[fmt][cid] = res

    txt_overall = {cid: scores_by_fmt["txt"][cid].overall for cid in sorted_ids}
    txt_ranked = rank_by_score(txt_overall)
    rel_set = set(relevant) if relevant is not None else set()
    txt_ndcg5 = ndcg_at_k(txt_ranked, rel_set, 5) if rel_set else None

    format_reports: dict[str, dict[str, object]] = {}
    for fmt in FORMATS:
        fmt_overall = {cid: scores_by_fmt[fmt][cid].overall for cid in sorted_ids}
        fmt_ranked = rank_by_score(fmt_overall)

        overall_deltas = [
            abs(scores_by_fmt[fmt][cid].overall - scores_by_fmt["txt"][cid].overall)
            for cid in sorted_ids
        ]
        component_mae = {
            comp: round(
                sum(
                    abs(getattr(scores_by_fmt[fmt][cid], comp) - getattr(scores_by_fmt["txt"][cid], comp))
                    for cid in sorted_ids
                )
                / len(sorted_ids),
                4,
            )
            for comp in ("skills", "experience", "education", "semantic")
        }
        skills_jaccards = [
            _jaccard(parsed_by_fmt[fmt][cid]["skills"], parsed_by_fmt["txt"][cid]["skills"])
            for cid in sorted_ids
        ]
        edu_matches = [
            (
                parsed_by_fmt[fmt][cid]["education_level"]
                == parsed_by_fmt["txt"][cid]["education_level"]
                and parsed_by_fmt[fmt][cid]["education_in_progress"]
                == parsed_by_fmt["txt"][cid]["education_in_progress"]
            )
            for cid in sorted_ids
        ]
        exp_deltas = [
            abs(
                (parsed_by_fmt[fmt][cid]["years_experience"] or 0.0)
                - (parsed_by_fmt["txt"][cid]["years_experience"] or 0.0)
            )
            for cid in sorted_ids
        ]

        k3 = min(3, len(sorted_ids))
        k5 = min(5, len(sorted_ids))
        fmt_ndcg5 = ndcg_at_k(fmt_ranked, rel_set, 5) if rel_set else None

        format_reports[fmt] = {
            "parse_failure_count": len(parse_failures[fmt]),
            "parse_failures": parse_failures[fmt],
            "mean_skills_jaccard": round(sum(skills_jaccards) / len(sorted_ids), 4),
            "education_exact_match_rate": round(sum(edu_matches) / len(sorted_ids), 4),
            "experience_years_mae": round(sum(exp_deltas) / len(sorted_ids), 4),
            "overall_score_mae": round(sum(overall_deltas) / len(sorted_ids), 4),
            "max_overall_score_delta": round(max(overall_deltas), 4),
            "component_mae": component_mae,
            "spearman_rho_vs_txt": round(spearman_rank_correlation(txt_overall, fmt_overall), 4),
            "kendall_tau_vs_txt": round(kendall_tau_b(txt_overall, fmt_overall), 4),
            "top_3_overlap_vs_txt": round(len(set(fmt_ranked[:k3]) & set(txt_ranked[:k3])) / k3, 4),
            "top_5_overlap_vs_txt": round(len(set(fmt_ranked[:k5]) & set(txt_ranked[:k5])) / k5, 4),
            "exact_rank_order_match": fmt_ranked == txt_ranked,
            "ranked_ids": fmt_ranked,
            "scores": fmt_overall,
            "ndcg@5": round(fmt_ndcg5, 4) if fmt_ndcg5 is not None else None,
            "ndcg@5_delta_vs_txt": (
                round(fmt_ndcg5 - txt_ndcg5, 4)
                if fmt_ndcg5 is not None and txt_ndcg5 is not None
                else None
            ),
        }

    return {
        "posting_id": posting.get("id", "custom"),
        "posting_title": posting.get("title", ""),
        "as_of": as_of.isoformat(),
        "cv_count": len(sorted_ids),
        "cv_ids": sorted_ids,
        "formats": format_reports,
    }


def format_e2e_report(report: dict[str, object]) -> str:
    """Format end-to-end parsing and ranking parity results for terminal display."""
    lines = [
        f"E2E PARSING & RANKING PARITY | posting={report['posting_id']} "
        f"({report['posting_title']}) | cvs={report['cv_count']} | as_of={report['as_of']}",
        "",
        f"{'format':<18}{'sk_jacc':>8}{'edu_eq':>8}{'exp_mae':>9}"
        f"{'ov_mae':>8}{'rho':>8}{'tau':>8}{'top3':>7}{'top5':>7}{'exact':>7}",
    ]
    formats: dict[str, dict[str, object]] = report["formats"]  # type: ignore[assignment]
    for fmt in FORMATS:
        row = formats[fmt]
        lines.append(
            f"{fmt:<18}"
            f"{float(row['mean_skills_jaccard']):8.3f}"
            f"{float(row['education_exact_match_rate']):8.3f}"
            f"{float(row['experience_years_mae']):9.3f}"
            f"{float(row['overall_score_mae']):8.3f}"
            f"{float(row['spearman_rho_vs_txt']):8.3f}"
            f"{float(row['kendall_tau_vs_txt']):8.3f}"
            f"{float(row['top_3_overlap_vs_txt']):7.2f}"
            f"{float(row['top_5_overlap_vs_txt']):7.2f}"
            f"{str(row['exact_rank_order_match']):>7}"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="optional dataset directory (only dev postings may be inspected)",
    )
    parser.add_argument("--posting", help="dev posting ID to evaluate")
    parser.add_argument("--limit", type=int, default=10, help="max number of CVs to render")
    parser.add_argument("--json", action="store_true", help="print full JSON report")
    parser.add_argument("--output", type=Path, help="optional JSON output file path")
    args = parser.parse_args()

    if args.data_dir is not None:
        ds = load(args.data_dir.resolve())
        dev_postings = list(ds.split.get("dev", []))
        pid = args.posting or (dev_postings[0] if dev_postings else "")
        if pid not in dev_postings:
            print(f"Refusing {pid!r}: only dev postings ({dev_postings}) may be inspected.")
            return 1
        posting = ds.postings[pid]
        selected_ids = sorted(ds.cvs)[: max(1, args.limit)]
        cvs = {cid: ds.cvs[cid] for cid in selected_ids}
        as_of = ds.as_of
    else:
        posting, cvs = default_e2e_cohort()
        as_of = E2E_AS_OF

    report = run_e2e_format_benchmark(posting, cvs, as_of=as_of)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_e2e_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
