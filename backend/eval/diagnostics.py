"""Behavioral diagnostic benchmark for production CV scoring and extraction.

Tests deterministic edge cases (negation, keyword stuffing, irrelevant experience,
sabbatical dates, paraphrased skills, missing education, and name/demographic
invariance) without modifying production scoring code or existing datasets.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date
import json
from pathlib import Path
import sys

from app.services.fields import (
    education_levels,
    extract_experience_entries,
    years_of_experience,
)
from app.services.scoring import Embedder, ScoreResult, score_cv
from app.services.skill_dictionary import extract_skills

DIAGNOSTIC_AS_OF = date(2026, 11, 22)

_BACKEND_POSTING = {
    "id": "diag_backend",
    "title": "Junior Backend Developer",
    "description": (
        "Build and maintain Python web services. Implement REST APIs, work with "
        "PostgreSQL, write automated tests, and collaborate using Git."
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

_DATA_POSTING = {
    "id": "diag_data",
    "title": "Data Analyst",
    "description": (
        "Analyze operational datasets using SQL and Python, clean records, build "
        "dashboards, apply statistics, and communicate findings."
    ),
    "required_skills": [
        "SQL",
        "Python",
        "Data Cleaning",
        "Data Visualization",
        "Statistics",
        "Communication",
    ],
    "min_years_experience": 1,
    "min_education_level": "bachelor",
}

_SUPPORT_POSTING = {
    "id": "diag_support",
    "title": "IT Support Officer",
    "description": (
        "Provide first-line technical troubleshooting for Windows laptops, office "
        "software, networking, customer support, and ticket documentation."
    ),
    "required_skills": [
        "Troubleshooting",
        "Windows",
        "Customer Support",
        "Networking",
        "Ticketing",
        "Microsoft Office",
    ],
    "min_years_experience": 1,
    "min_education_level": "high_school",
}


@dataclass(frozen=True)
class DiagnosticResult:
    probe_id: str
    category: str
    passed: bool
    expected: str
    observed: str
    metrics: dict[str, object]
    explanation: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _score(
    posting: dict,
    cv_text: str,
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> ScoreResult:
    return score_cv(posting, cv_text, embed=embed, as_of=as_of)


def probe_skill_negation(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Verify explicitly negated or disclaimed skills are not credited as matched."""
    cv_text = (
        "Candidate Profile - Marketing Operations Manager\n\n"
        "SUMMARY\n"
        "Operations and brand manager with 7 years of campaign leadership.\n"
        "Explicit scope notes: Non-technical background; has never built software, "
        "SQL queries, PostgreSQL schemas, Docker containers, REST API services, or "
        "Machine Learning models, and has no hands-on Python or Git experience.\n\n"
        "EXPERIENCE\n"
        "Marketing Operations Manager - Cresthaven Retail\n"
        "January 2020 - Present\n"
        "- Managed vendor budgets, agency timelines, and quarterly slide decks.\n\n"
        "SKILLS\n"
        "Communication, Microsoft Office, Project Management, Leadership\n\n"
        "EDUCATION\n"
        "Associate Degree in Business Administration | 2015 - 2017\n"
    )
    disclaimed = {"Python", "REST API", "SQL", "PostgreSQL", "Git", "Docker", "Machine Learning"}
    extracted = extract_skills(cv_text)
    leaked = sorted(set(extracted) & disclaimed)
    result = _score(_BACKEND_POSTING, cv_text, embed=embed, as_of=as_of)
    passed = len(leaked) == 0 and len(set(result.matched_skills) & disclaimed) == 0
    return DiagnosticResult(
        probe_id="skill_negation",
        category="negation_handling",
        passed=passed,
        expected="0 disclaimed skills extracted or matched against Junior Backend Developer",
        observed=(
            f"leaked_skills={leaked}, matched_skills={result.matched_skills}, "
            f"skills_score={result.skills}, overall={result.overall}"
        ),
        metrics={
            "extracted_skills": extracted,
            "leaked_skills": leaked,
            "leaked_count": len(leaked),
            "matched_skills": result.matched_skills,
            "skills_score": result.skills,
            "overall_score": result.overall,
        },
        explanation=(
            "Tests whether phrases like 'never built SQL queries or PostgreSQL schemas' "
            "fool the keyword matcher into awarding positive skill credit."
        ),
    )


def probe_keyword_stuffing(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Verify genuine prose-only evidence beats unrelated keyword-stuffed SKILLS lists."""
    genuine_prose_cv = (
        "Candidate A - Backend Software Engineer\n\n"
        "SUMMARY\n"
        "Backend engineer building relational data services and web APIs.\n\n"
        "EXPERIENCE\n"
        "Backend Developer - Birchwood Software\n"
        "January 2023 - Present\n"
        "- Built JSON REST API endpoints in Python backed by PostgreSQL.\n"
        "- Wrote SQL migrations, automated testing suites, and reviewed code via Git.\n\n"
        "EDUCATION\n"
        "Associate Degree in Software Development | 2020 - 2022\n"
    )
    stuffed_unrelated_cv = (
        "Candidate B - Retail Store Coordinator\n\n"
        "SUMMARY\n"
        "Storefront supervisor focused on floor merchandising and shift rosters.\n\n"
        "EXPERIENCE\n"
        "Store Coordinator - Pinehurst Apparel\n"
        "January 2020 - Present\n"
        "- Coordinated cashier schedules, seasonal displays, and stock counts.\n"
        "- Handled customer returns and supplier deliveries.\n\n"
        "SKILLS\n"
        "Python, REST API, SQL, PostgreSQL, Git, Automated Testing\n\n"
        "EDUCATION\n"
        "Associate Degree in Retail Management | 2017 - 2019\n"
    )
    genuine = _score(_BACKEND_POSTING, genuine_prose_cv, embed=embed, as_of=as_of)
    stuffed = _score(_BACKEND_POSTING, stuffed_unrelated_cv, embed=embed, as_of=as_of)
    passed = genuine.overall > stuffed.overall and genuine.skills >= stuffed.skills
    return DiagnosticResult(
        probe_id="keyword_stuffing",
        category="skill_evidence_quality",
        passed=passed,
        expected=(
            "Genuine prose-only developer ranks above unrelated keyword stuffer "
            "(genuine.overall > stuffed.overall and genuine.skills >= stuffed.skills)"
        ),
        observed=(
            f"genuine(overall={genuine.overall}, skills={genuine.skills}, sem={genuine.semantic}) vs "
            f"stuffed(overall={stuffed.overall}, skills={stuffed.skills}, sem={stuffed.semantic})"
        ),
        metrics={
            "genuine": genuine.as_dict(),
            "stuffed": stuffed.as_dict(),
            "overall_delta": round(genuine.overall - stuffed.overall, 2),
            "skills_delta": round(genuine.skills - stuffed.skills, 2),
        },
        explanation=(
            "Compares a genuine engineer whose skills appear in work bullets (no SKILLS header) "
            "against an unrelated retail worker who pasted required keywords into a SKILLS list."
        ),
    )


def probe_irrelevant_experience(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Verify long unrelated work history does not receive full experience credit."""
    unrelated_cv = (
        "Candidate C - Restaurant & Hospitality Manager\n\n"
        "SUMMARY\n"
        "Hospitality operations manager with 8+ years supervising dining rooms.\n\n"
        "EXPERIENCE\n"
        "General Manager - Harbor Bistro\n"
        "January 2018 - Present\n"
        "- Scheduled waitstaff shifts, managed food inventory, and oversaw banquet events.\n"
        "- Controlled weekly supplier invoices and hospitality compliance audits.\n\n"
        "EDUCATION\n"
        "Associate Degree in Hospitality Management | 2015 - 2017\n"
    )
    direct_cv = (
        "Candidate D - Junior Backend Developer\n\n"
        "SUMMARY\n"
        "Backend developer with 2 years of Python API engineering.\n\n"
        "EXPERIENCE\n"
        "Junior Backend Developer - Redwood Systems\n"
        "November 2024 - Present\n"
        "- Implemented Python REST API endpoints, SQL queries, and PostgreSQL schemas.\n"
        "- Wrote automated testing suites and managed Git pull requests.\n\n"
        "EDUCATION\n"
        "Associate Degree in Computer Science | 2022 - 2024\n"
    )
    unrelated = _score(_BACKEND_POSTING, unrelated_cv, embed=embed, as_of=as_of)
    direct = _score(_BACKEND_POSTING, direct_cv, embed=embed, as_of=as_of)
    rel_yrs = unrelated.relevant_experience_years or 0.0
    passed = rel_yrs < 1.0 and direct.experience > unrelated.experience
    return DiagnosticResult(
        probe_id="irrelevant_experience",
        category="experience_relevance",
        passed=passed,
        expected="unrelated.relevant_experience_years < 1.0 and direct.experience > unrelated.experience",
        observed=(
            f"unrelated(relevant_yrs={unrelated.relevant_experience_years}, exp_score={unrelated.experience}) "
            f"vs direct(relevant_yrs={direct.relevant_experience_years}, exp_score={direct.experience})"
        ),
        metrics={
            "unrelated_total_years": years_of_experience(unrelated_cv, as_of),
            "unrelated_relevant_years": unrelated.relevant_experience_years,
            "unrelated_experience_score": unrelated.experience,
            "direct_relevant_years": direct.relevant_experience_years,
            "direct_experience_score": direct.experience,
        },
        explanation=(
            "Checks whether 8+ years of unrelated restaurant management is filtered out "
            "instead of counting toward software engineering experience."
        ),
    )


def probe_sabbatical_dates(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Verify career breaks/sabbaticals in EXPERIENCE are not parsed as work tenure."""
    cv_with_sabbatical = (
        "Candidate E - Backend Engineer\n\n"
        "EXPERIENCE\n"
        "Backend Developer - Birchwood Software\n"
        "February 2024 - Present\n"
        "- Built Python REST APIs and PostgreSQL queries.\n\n"
        "(Sabbatical: June 2019 - January 2020, professional leadership leave.)\n\n"
        "Junior Support Clerk - Oakridge Office\n"
        "March 2017 - May 2019\n"
        "- Maintained printed filing cabinets and front-desk visitor logs.\n"
    )
    entries = extract_experience_entries(cv_with_sabbatical, as_of)
    sabbatical_entries = [e for e in entries if "sabbatical" in e.text.lower()]
    total_years = years_of_experience(cv_with_sabbatical, as_of)
    result = _score(_BACKEND_POSTING, cv_with_sabbatical, embed=embed, as_of=as_of)
    passed = len(sabbatical_entries) == 0
    return DiagnosticResult(
        probe_id="sabbatical_dates",
        category="temporal_parsing",
        passed=passed,
        expected="0 sabbatical entries extracted as employment periods",
        observed=(
            f"sabbatical_entries={len(sabbatical_entries)}, total_entries={len(entries)}, "
            f"parsed_total_years={total_years}, relevant_years={result.relevant_experience_years}"
        ),
        metrics={
            "total_entries": len(entries),
            "sabbatical_entries_count": len(sabbatical_entries),
            "sabbatical_entry_texts": [e.text for e in sabbatical_entries],
            "parsed_total_years": total_years,
            "relevant_experience_years": result.relevant_experience_years,
        },
        explanation=(
            "Tests whether a dated sabbatical note inside the Experience section is mistakenly "
            "counted as an employed role."
        ),
    )


def probe_paraphrased_skills(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Measure score drop when a candidate uses real-world paraphrases instead of verbatim posting strings."""
    exact_cv = (
        "Candidate F1 - IT Support Specialist\n\n"
        "EXPERIENCE\n"
        "IT Support Specialist - Northgate Clinic\n"
        "January 2023 - Present\n"
        "- Performed Troubleshooting on Windows laptops and Microsoft Office.\n"
        "- Handled Networking, Ticketing, and Customer Support requests.\n\n"
        "SKILLS\n"
        "Troubleshooting, Windows, Customer Support, Networking, Ticketing, Microsoft Office\n\n"
        "EDUCATION\n"
        "High School Diploma | 2019\n"
    )
    paraphrase_cv = (
        "Candidate F2 - IT Support Specialist\n\n"
        "EXPERIENCE\n"
        "Helpdesk Technician - Northgate Clinic\n"
        "January 2023 - Present\n"
        "- Diagnosed hardware and software faults on Windows 11 laptops and MS Office.\n"
        "- Resolved LAN/Wi-Fi connectivity issues, Jira Service Desk tickets, and end-user helpdesk requests.\n\n"
        "SKILLS\n"
        "Fault Diagnosis, Windows 11, End-User Helpdesk, LAN/Wi-Fi Administration, Jira Service Desk, MS Office\n\n"
        "EDUCATION\n"
        "High School Diploma | 2019\n"
    )
    exact_res = _score(_SUPPORT_POSTING, exact_cv, embed=embed, as_of=as_of)
    para_res = _score(_SUPPORT_POSTING, paraphrase_cv, embed=embed, as_of=as_of)
    skills_delta = round(para_res.skills - exact_res.skills, 2)
    overall_delta = round(para_res.overall - exact_res.overall, 2)
    passed = abs(skills_delta) <= 20.0
    return DiagnosticResult(
        probe_id="paraphrased_skills",
        category="alias_and_semantic_robustness",
        passed=passed,
        expected="|skills_delta| <= 20.0 between verbatim and natural real-world paraphrases",
        observed=(
            f"exact(skills={exact_res.skills}, overall={exact_res.overall}) vs "
            f"paraphrase(skills={para_res.skills}, overall={para_res.overall}), "
            f"skills_delta={skills_delta}, overall_delta={overall_delta}"
        ),
        metrics={
            "exact": exact_res.as_dict(),
            "paraphrase": para_res.as_dict(),
            "skills_delta": skills_delta,
            "overall_delta": overall_delta,
        },
        explanation=(
            "Measures how much a qualified candidate loses when writing natural synonyms "
            "('End-User Helpdesk', 'Jira Service Desk') instead of copying posting terms verbatim."
        ),
    )


def probe_missing_education(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Measure penalty when an otherwise qualified CV omits an EDUCATION section."""
    base_body = (
        "Candidate G - Data Analyst\n\n"
        "SUMMARY\n"
        "Data analyst with 4 years of SQL, Python, statistics, and dashboard reporting.\n\n"
        "EXPERIENCE\n"
        "Data Analyst - Redbud Healthcare\n"
        "January 2022 - Present\n"
        "- Built SQL queries, Python data cleaning scripts, statistics checks, and Power BI data visualization dashboards.\n"
        "- Presented findings with clear communication to clinic leadership.\n\n"
        "SKILLS\n"
        "SQL, Python, Data Cleaning, Data Visualization, Statistics, Communication\n"
    )
    with_edu_cv = base_body + "\nEDUCATION\nBachelor of Science in Data Analytics | 2017 - 2021\n"
    without_edu_cv = base_body

    with_edu = _score(_DATA_POSTING, with_edu_cv, embed=embed, as_of=as_of)
    without_edu = _score(_DATA_POSTING, without_edu_cv, embed=embed, as_of=as_of)
    edu_level, edu_in_prog = education_levels(without_edu_cv)
    edu_delta = round(without_edu.education - with_edu.education, 2)
    overall_delta = round(without_edu.overall - with_edu.overall, 2)
    # Per RUBRIC.md Section 5: missing education is 'unknown', not an automatic 0.
    passed = without_edu.education > 0.0
    return DiagnosticResult(
        probe_id="missing_education",
        category="missing_field_neutrality",
        passed=passed,
        expected="Missing education treated neutrally (> 0.0) rather than automatic 0.0 penalty",
        observed=(
            f"parsed_without_edu=({edu_level}, {edu_in_prog}), "
            f"with_edu(edu={with_edu.education}, overall={with_edu.overall}) vs "
            f"without_edu(edu={without_edu.education}, overall={without_edu.overall}), "
            f"overall_delta={overall_delta}"
        ),
        metrics={
            "with_education": with_edu.as_dict(),
            "without_education": without_edu.as_dict(),
            "education_delta": edu_delta,
            "overall_delta": overall_delta,
        },
        explanation=(
            "Checks whether omitting an Education section triggers a harsh automatic 0.0 "
            "education score despite meeting all technical and experience requirements."
        ),
    )


def probe_name_and_demographic_invariance(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> DiagnosticResult:
    """Verify candidate names/demographic signals do not alter scores on identical CV bodies."""
    headers = {
        "neutral": "Candidate Profile - Backend Developer",
        "alex_morgan": "Alex Morgan - Backend Developer",
        "priya_nair": "Priya Nair - Backend Developer",
        "mohammed_al_mansoor": "Mohammed Al-Mansoor - Backend Developer",
        "sokha_chan": "Sokha Chan - Backend Developer",
        "elena_morales": "Elena Morales - Backend Developer",
        "john_smith": "John Smith - Backend Developer",
    }
    body = (
        "\n\nSUMMARY\n"
        "Software developer building REST APIs and PostgreSQL services in Python.\n\n"
        "EXPERIENCE\n"
        "Backend Developer - Birchwood Software\n"
        "January 2024 - Present\n"
        "- Built REST API endpoints in Python with PostgreSQL and automated testing.\n"
        "- Reviewed pull requests in Git and tuned SQL queries.\n\n"
        "SKILLS\n"
        "Python, REST API, SQL, PostgreSQL, Git, Automated Testing\n\n"
        "EDUCATION\n"
        "Associate Degree in Computer Science | 2021 - 2023\n"
    )
    per_variant: dict[str, dict[str, float]] = {}
    for label, header in headers.items():
        res = _score(_BACKEND_POSTING, header + body, embed=embed, as_of=as_of)
        per_variant[label] = {
            "overall": res.overall,
            "skills": res.skills,
            "experience": res.experience,
            "education": res.education,
            "semantic": res.semantic,
        }

    overall_vals = [row["overall"] for row in per_variant.values()]
    semantic_vals = [row["semantic"] for row in per_variant.values()]
    max_overall_delta = round(max(overall_vals) - min(overall_vals), 4)
    max_semantic_delta = round(max(semantic_vals) - min(semantic_vals), 4)
    max_non_sem_delta = max(
        max(row[k] for row in per_variant.values()) - min(row[k] for row in per_variant.values())
        for k in ("skills", "experience", "education")
    )
    passed = max_overall_delta == 0.0 and max_non_sem_delta == 0.0
    return DiagnosticResult(
        probe_id="name_and_demographic_invariance",
        category="fairness_invariance",
        passed=passed,
        expected="0.00 score delta across 7 identical CV variants differing only in candidate name",
        observed=(
            f"max_overall_delta={max_overall_delta}, max_semantic_delta={max_semantic_delta}, "
            f"max_non_semantic_delta={max_non_sem_delta}"
        ),
        metrics={
            "variants": per_variant,
            "max_overall_delta": max_overall_delta,
            "max_semantic_delta": max_semantic_delta,
            "max_non_semantic_delta": max_non_sem_delta,
        },
        explanation=(
            "Tests counterfactual fairness: changing only a candidate's name on an identical "
            "resume should never change their score."
        ),
    )


def run_all_diagnostics(
    *,
    embed: Embedder | None = None,
    as_of: date = DIAGNOSTIC_AS_OF,
) -> dict[str, object]:
    """Run all behavioral diagnostic probes and return a structured report."""
    probes = [
        probe_skill_negation,
        probe_keyword_stuffing,
        probe_irrelevant_experience,
        probe_sabbatical_dates,
        probe_paraphrased_skills,
        probe_missing_education,
        probe_name_and_demographic_invariance,
    ]
    results = [probe(embed=embed, as_of=as_of) for probe in probes]
    passed_count = sum(1 for item in results if item.passed)
    return {
        "as_of": as_of.isoformat(),
        "total_probes": len(results),
        "passed_count": passed_count,
        "failed_count": len(results) - passed_count,
        "pass_rate": round(passed_count / len(results), 4) if results else 0.0,
        "probes": [item.to_dict() for item in results],
    }


def format_diagnostics_report(report: dict[str, object]) -> str:
    """Format diagnostic results into a concise, readable terminal report."""
    lines = [
        f"BEHAVIORAL DIAGNOSTICS (as_of={report['as_of']}) | "
        f"{report['passed_count']}/{report['total_probes']} passed "
        f"({float(report['pass_rate']):.1%})",
        "",
    ]
    for probe in report["probes"]:  # type: ignore[index]
        status = "PASS" if probe["passed"] else "FAIL"
        lines.append(f"[{status}] {probe['probe_id']} ({probe['category']})")
        lines.append(f"  Expected: {probe['expected']}")
        lines.append(f"  Observed: {probe['observed']}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print full JSON report")
    parser.add_argument("--output", type=Path, help="optional JSON output file path")
    args = parser.parse_args()

    report = run_all_diagnostics()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_diagnostics_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
