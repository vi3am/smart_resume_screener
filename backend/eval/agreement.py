"""Inter-rater agreement analysis across two independent Schema 2.0 human reviewer submissions."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from eval.dataset import format_dataset_identity
from eval.dual_review import (
    atomic_write_json,
    load_dataset_source,
    resolve_dual_review_paths,
    validate_reviewer_submission,
)

STATISTICAL_HONESTY_LIMITATIONS = [
    (
        "Inter-rater agreement measures consistency between human reviewers applying "
        "RUBRIC.md; high agreement does not prove label correctness or real-world hiring accuracy."
    ),
    (
        "This benchmark covers 5 synthetic job postings and 40 fictional CVs (2 dev, 3 test); "
        "results cannot establish statistical significance or broad real-world generalization."
    ),
    (
        "Cohen's kappa can be depressed or undefined under severe class skew (prevalence paradox); "
        "inspect observed agreement, 2x2 counts, positive-class agreement, PABAK, and marginals together."
    ),
]


def _resolve_input_submission_path(data_dir: Path, raw_path: Path | None, default_path: Path) -> Path:
    if raw_path is None:
        return default_path
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate.resolve()
    cwd_candidate = Path.cwd() / candidate
    if cwd_candidate.exists() or not (data_dir / candidate).exists():
        return cwd_candidate.resolve()
    return (data_dir / candidate).resolve()


def _guard_independent_input_path(path: Path, role_label: str) -> list[str]:
    errors: list[str] = []
    resolved = Path(path).resolve()
    if "archive" in resolved.parts:
        errors.append(
            f"{role_label} path references archived v1 data ({resolved}); archived labels must not be used for agreement"
        )
    if resolved.name in {"labels_ai_first_pass.csv", "labels.csv"}:
        errors.append(
            f"{role_label} path ({resolved.name}) is a legacy/AI artifact, not an independent Schema 2.0 human review"
        )
    return errors


def compute_pair_metrics(pairs_data: list[tuple[str, str]]) -> dict:
    """Compute binary agreement, 2x2 confusion matrix, Cohen's kappa, PABAK, and imbalance caveats."""
    n = len(pairs_data)
    if n == 0:
        return {
            "valid_overlapping_pairs": 0,
            "agreements": 0,
            "disagreements": 0,
            "observed_agreement": None,
            "confusion_matrix": {"both_1": 0, "a1_b0": 0, "a0_b1": 0, "both_0": 0},
            "reviewer_a_distribution": {"positive_1": 0, "negative_0": 0, "positive_rate": None},
            "reviewer_b_distribution": {"positive_1": 0, "negative_0": 0, "positive_rate": None},
            "positive_agreement": None,
            "expected_chance_agreement": None,
            "cohens_kappa": None,
            "kappa_status": "undefined_no_overlapping_pairs",
            "kappa_note": "No valid overlapping reviewed pairs exist to compute Cohen's kappa.",
            "pabak": None,
            "class_imbalance_warnings": ["No valid overlapping reviewed pairs found."],
        }

    n11 = sum(1 for la, lb in pairs_data if la == "1" and lb == "1")
    n10 = sum(1 for la, lb in pairs_data if la == "1" and lb == "0")
    n01 = sum(1 for la, lb in pairs_data if la == "0" and lb == "1")
    n00 = sum(1 for la, lb in pairs_data if la == "0" and lb == "0")

    agreements = n11 + n00
    disagreements = n10 + n01
    p_o = agreements / n

    a1 = n11 + n10
    a0 = n01 + n00
    b1 = n11 + n01
    b0 = n10 + n00
    p_a1 = a1 / n
    p_b1 = b1 / n
    p_e = p_a1 * p_b1 + (1.0 - p_a1) * (1.0 - p_b1)

    pos_denom = 2 * n11 + n10 + n01
    positive_agreement = (2 * n11) / pos_denom if pos_denom > 0 else None

    if abs(1.0 - p_e) < 1e-12:
        cohens_kappa = None
        kappa_status = "undefined_degenerate_marginals"
        kappa_note = (
            "Cohen's kappa is undefined because expected chance agreement pe == 1.0 "
            "(all evaluated decisions fall into the same single constant class)."
        )
    else:
        cohens_kappa = round((p_o - p_e) / (1.0 - p_e), 6)
        kappa_status = "valid"
        kappa_note = ""

    pabak = round(2.0 * p_o - 1.0, 6)

    imbalance_warnings: list[str] = []
    if a1 == 0 or a0 == 0 or b1 == 0 or b0 == 0:
        imbalance_warnings.append(
            "Degenerate zero-count class detected for at least one reviewer; kappa may be undefined or uninformative."
        )
    elif p_a1 < 0.15 or p_a1 > 0.85 or p_b1 < 0.15 or p_b1 > 0.85:
        imbalance_warnings.append(
            f"Marked class prevalence skew (Reviewer A positive rate={p_a1:.3f}, Reviewer B={p_b1:.3f}); "
            "interpret kappa alongside observed agreement and PABAK."
        )
    if abs(p_a1 - p_b1) >= 0.15:
        imbalance_warnings.append(
            f"Substantial marginal threshold difference between reviewers (|pA - pB|={abs(p_a1 - p_b1):.3f})."
        )
    if cohens_kappa is not None and p_o >= 0.80 and cohens_kappa < 0.40:
        imbalance_warnings.append(
            f"Prevalence paradox present: observed agreement is {p_o:.3f} while Cohen's kappa is {cohens_kappa:.3f}."
        )

    return {
        "valid_overlapping_pairs": n,
        "agreements": agreements,
        "disagreements": disagreements,
        "observed_agreement": round(p_o, 6),
        "confusion_matrix": {"both_1": n11, "a1_b0": n10, "a0_b1": n01, "both_0": n00},
        "reviewer_a_distribution": {
            "positive_1": a1,
            "negative_0": a0,
            "positive_rate": round(p_a1, 6),
        },
        "reviewer_b_distribution": {
            "positive_1": b1,
            "negative_0": b0,
            "positive_rate": round(p_b1, 6),
        },
        "positive_agreement": round(positive_agreement, 6) if positive_agreement is not None else None,
        "expected_chance_agreement": round(p_e, 6),
        "cohens_kappa": cohens_kappa,
        "kappa_status": kappa_status,
        "kappa_note": kappa_note,
        "pabak": pabak,
        "class_imbalance_warnings": imbalance_warnings,
    }


def compute_dual_agreement(
    data_dir: Path,
    reviewer_a_path: Path | None = None,
    reviewer_b_path: Path | None = None,
) -> dict:
    """Load Reviewer A & B submissions independently, verify provenance/completeness, and compute agreement."""
    data_dir = Path(data_dir).resolve()
    source = load_dataset_source(data_dir)
    defaults = resolve_dual_review_paths(data_dir)

    path_a = _resolve_input_submission_path(data_dir, reviewer_a_path, defaults["reviewer_a"])
    path_b = _resolve_input_submission_path(data_dir, reviewer_b_path, defaults["reviewer_b"])

    errors: list[str] = []
    warnings: list[str] = []
    errors.extend(_guard_independent_input_path(path_a, "Reviewer A"))
    errors.extend(_guard_independent_input_path(path_b, "Reviewer B"))
    if path_a.resolve() == path_b.resolve():
        errors.append("Reviewer A and Reviewer B paths must refer to two separate files")

    expected_set = set(source["expected_pairs"])
    version = source["version"]
    sub_a = validate_reviewer_submission(path_a, expected_set, version, slot_label="reviewer_a")
    sub_b = validate_reviewer_submission(path_b, expected_set, version, slot_label="reviewer_b")

    errors.extend(sub_a["errors"])
    errors.extend(sub_b["errors"])
    warnings.extend(sub_a["warnings"])
    warnings.extend(sub_b["warnings"])

    id_a = sub_a["reviewer_id"]
    id_b = sub_b["reviewer_id"]
    distinct_reviewers = bool(id_a and id_b and id_a.casefold() != id_b.casefold())
    if id_a and id_b and id_a.casefold() == id_b.casefold():
        errors.append(
            f"Reviewer A and Reviewer B submissions share the same reviewer identity ({id_a!r}); "
            "two distinct independent human reviewers are required."
        )

    rows_a = sub_a["rows_by_pair"]
    rows_b = sub_b["rows_by_pair"]
    overlap_pairs = sorted(set(rows_a) & set(rows_b))
    overall = compute_pair_metrics([(rows_a[p]["label"], rows_b[p]["label"]) for p in overlap_pairs])

    per_job: dict[str, dict] = {}
    for posting in source["postings"]:
        pid = posting["id"]
        job_pairs = [p for p in overlap_pairs if p[0] == pid]
        job_expected_count = len(source["profiles"])
        metrics = compute_pair_metrics([(rows_a[p]["label"], rows_b[p]["label"]) for p in job_pairs])
        metrics["expected_pairs"] = job_expected_count
        metrics["missing_or_unreviewed_pairs"] = job_expected_count - len(job_pairs)
        per_job[pid] = metrics

    disagreements = []
    for pair in overlap_pairs:
        row_a = rows_a[pair]
        row_b = rows_b[pair]
        if row_a["label"] != row_b["label"]:
            disagreements.append({
                "posting_id": pair[0],
                "cv_id": pair[1],
                "reviewer_a_id": row_a["reviewer"],
                "reviewer_a_label": row_a["label"],
                "reviewer_a_confidence": row_a["confidence"],
                "reviewer_a_review_id": row_a["review_id"],
                "reviewer_b_id": row_b["reviewer"],
                "reviewer_b_label": row_b["label"],
                "reviewer_b_confidence": row_b["confidence"],
                "reviewer_b_review_id": row_b["review_id"],
            })

    agreement_complete = (
        sub_a["complete"]
        and sub_b["complete"]
        and distinct_reviewers
        and not errors
        and len(overlap_pairs) == len(expected_set)
    )
    if not agreement_complete and not errors:
        warnings.append(
            f"Agreement analysis is incomplete: {len(overlap_pairs)}/{len(expected_set)} valid overlapping pairs."
        )

    return {
        "dataset_version": version,
        "schema_version": source["schema_version"],
        "experience_reference_date": source["as_of"].isoformat(),
        "computed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected_pair_count": len(expected_set),
        "agreement_complete": agreement_complete,
        "distinct_reviewers": distinct_reviewers,
        "reviewer_a_file": str(path_a),
        "reviewer_a_sha256": sub_a["sha256"],
        "reviewer_a_id": id_a,
        "reviewer_a_complete": sub_a["complete"],
        "reviewer_a_reviewed": sub_a["reviewed_count"],
        "reviewer_a_pending": sub_a["pending_count"],
        "reviewer_b_file": str(path_b),
        "reviewer_b_sha256": sub_b["sha256"],
        "reviewer_b_id": id_b,
        "reviewer_b_complete": sub_b["complete"],
        "reviewer_b_reviewed": sub_b["reviewed_count"],
        "reviewer_b_pending": sub_b["pending_count"],
        "missing_or_invalid_summary": {
            "reviewer_a_missing_count": len(sub_a["missing_pairs"]),
            "reviewer_a_duplicate_count": len(sub_a["duplicate_pairs"]),
            "reviewer_a_unknown_count": len(sub_a["unknown_pairs"]),
            "reviewer_b_missing_count": len(sub_b["missing_pairs"]),
            "reviewer_b_duplicate_count": len(sub_b["duplicate_pairs"]),
            "reviewer_b_unknown_count": len(sub_b["unknown_pairs"]),
            "overlapping_valid_pairs": len(overlap_pairs),
            "non_overlapping_or_incomplete_pairs": len(expected_set) - len(overlap_pairs),
        },
        "overall": overall,
        "per_job": per_job,
        "disagreements": disagreements,
        "errors": errors,
        "warnings": warnings,
        "statistical_limitations": list(STATISTICAL_HONESTY_LIMITATIONS),
    }


def format_agreement_summary(report: dict) -> str:
    """Format a clear human-readable summary without hiding missingness or limitations."""
    ov = report["overall"]
    cm = ov["confusion_matrix"]
    lines = [
        f"AGREEMENT REPORT: {report['dataset_version']} (schema={report['schema_version']}, as_of={report['experience_reference_date']})",
        f"STATUS: {'COMPLETE' if report['agreement_complete'] else 'INCOMPLETE / BLOCKED'}",
        f"Reviewer A ({report['reviewer_a_id'] or 'unassigned'}): {report['reviewer_a_reviewed']}/{report['expected_pair_count']} valid reviewed | file={report['reviewer_a_file']}",
        f"Reviewer B ({report['reviewer_b_id'] or 'unassigned'}): {report['reviewer_b_reviewed']}/{report['expected_pair_count']} valid reviewed | file={report['reviewer_b_file']}",
        f"Overlapping valid pairs: {ov['valid_overlapping_pairs']}/{report['expected_pair_count']}",
    ]
    if ov["observed_agreement"] is not None:
        kappa_str = (
            f"{ov['cohens_kappa']:.4f}"
            if ov["cohens_kappa"] is not None
            else f"undefined ({ov['kappa_status']})"
        )
        pos_str = (
            f"{ov['positive_agreement']:.4f}"
            if ov["positive_agreement"] is not None
            else "undefined (no positive overlap)"
        )
        lines.extend([
            f"Agreements: {ov['agreements']} | Disagreements: {ov['disagreements']} | Observed agreement (p_o): {ov['observed_agreement']:.4f}",
            f"Cohen's kappa: {kappa_str} | PABAK: {ov['pabak']:.4f} | Positive-class agreement: {pos_str}",
            f"2x2 matrix: both_1={cm['both_1']}, A1_B0={cm['a1_b0']}, A0_B1={cm['a0_b1']}, both_0={cm['both_0']}",
            f"Distributions: A positive={ov['reviewer_a_distribution']['positive_1']} ({ov['reviewer_a_distribution']['positive_rate']:.3f}), "
            f"B positive={ov['reviewer_b_distribution']['positive_1']} ({ov['reviewer_b_distribution']['positive_rate']:.3f})",
        ])
    else:
        lines.append(f"Cohen's kappa: undefined ({ov['kappa_status']})")

    if report["per_job"]:
        lines.append("Per-job breakdown:")
        for pid, jm in report["per_job"].items():
            po = f"{jm['observed_agreement']:.3f}" if jm["observed_agreement"] is not None else "n/a"
            kp = f"{jm['cohens_kappa']:.3f}" if jm["cohens_kappa"] is not None else jm["kappa_status"]
            lines.append(
                f"  {pid}: {jm['valid_overlapping_pairs']}/{jm['expected_pairs']} valid, "
                f"{jm['agreements']} agree, {jm['disagreements']} disagree, p_o={po}, kappa={kp}"
            )

    if report["disagreements"]:
        lines.append(f"Disagreement pairs ({len(report['disagreements'])}):")
        for item in report["disagreements"]:
            lines.append(
                f"  {item['posting_id']}  {item['cv_id']} | "
                f"A={item['reviewer_a_label']} ({item['reviewer_a_confidence']}) vs "
                f"B={item['reviewer_b_label']} ({item['reviewer_b_confidence']})"
            )

    for err in report["errors"]:
        lines.append(f"ERROR: {err}")
    for warn in report["warnings"] + ov["class_imbalance_warnings"]:
        lines.append(f"WARN:  {warn}")
    lines.append("Statistical limitations:")
    for note in report["statistical_limitations"]:
        lines.append(f"  - {note}")
    return "\n".join(lines)


def main() -> int:
    """CLI entry point for dual-reviewer agreement calculation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    parser.add_argument("--reviewer-a", type=Path, help="path to Reviewer A CSV (defaults to <data-dir>/reviews/reviewer_a.csv)")
    parser.add_argument("--reviewer-b", type=Path, help="path to Reviewer B CSV (defaults to <data-dir>/reviews/reviewer_b.csv)")
    parser.add_argument("--output", type=Path, help="optional JSON output path (defaults to stdout only)")
    parser.add_argument("--json", action="store_true", help="print full JSON report instead of summary text")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    try:
        source = load_dataset_source(data_dir)
    except (FileNotFoundError, KeyError, json.JSONDecodeError, ValueError) as exc:
        print(f"Cannot load dataset source: {exc}")
        return 1

    print(
        format_dataset_identity(
            data_dir,
            dataset_version=source["version"],
            schema_version=source["schema_version"],
            as_of=source["as_of"],
            postings_count=len(source["postings"]),
            profiles_count=len(source["profiles"]),
            pairs_count=len(source["expected_pairs"]),
            review_file="reviews/reviewer_a.csv vs reviews/reviewer_b.csv",
            review_status_file="independent-agreement",
        )
    )

    try:
        report = compute_dual_agreement(data_dir, args.reviewer_a, args.reviewer_b)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Agreement calculation failed: {exc}")
        return 1

    if args.output:
        out_path = args.output.resolve()
        if out_path in {Path(report["reviewer_a_file"]).resolve(), Path(report["reviewer_b_file"]).resolve()}:
            print("Refusing --output pointing to an independent reviewer file.")
            return 1
        atomic_write_json(out_path, report)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_agreement_summary(report))

    return 0 if report["agreement_complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
