import argparse
import json
import sys
from datetime import date
from pathlib import Path

from eval.dataset import format_dataset_identity, load, resolve_review_files, validate
from eval.synthetic_dataset import validate_synthetic


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate evaluation dataset structure and review readiness.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    parser.add_argument("--review-file", help="review CSV to validate (defaults to dataset manifest or labels.csv)")
    parser.add_argument("--review-status-file", help="attestation JSON (defaults to dataset manifest or selected review version)")
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()
    if (data_dir / "manifest.json").exists():
        try:
            review_file, review_status_file = resolve_review_files(
                data_dir, args.review_file, args.review_status_file
            )
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"FAIL: could not select review inputs: {exc}")
            return 1
        result = validate_synthetic(data_dir, review_file, review_status_file)
        print(
            format_dataset_identity(
                data_dir,
                dataset_version=result["dataset_version"] or "unknown",
                schema_version=result["schema_version"],
                as_of=date.fromisoformat(result["experience_reference_date"]),
                postings_count=result["job_count"],
                profiles_count=result["profile_count"],
                pairs_count=result["pair_count"],
                review_file=review_file,
                review_status_file=review_status_file,
            )
        )
        for error in result["errors"]:
            print(f"ERROR: {error}")
        for warning in result["warnings"]:
            print(f"WARN:  {warning}")
        print(
            f"STRUCTURE: {'ready' if result['structural_ready'] else 'not ready'}; "
            f"{result['job_count']} jobs, {result['profile_count']} distinct resumes, "
            f"{result['pair_count']} pairs"
        )
        print(
            f"HUMAN REVIEW: {'complete' if result['human_review_complete'] else 'pending'}; "
            f"{result['reviewed_count']} reviewed, {result['pending_count']} pending"
        )
        if result.get("dual_review"):
            dr = result["dual_review"]
            print(
                f"DUAL REVIEW: A={dr['reviewer_a_reviewed']}/{result['pair_count']} "
                f"({'complete' if dr['reviewer_a_complete'] else 'pending'}), "
                f"B={dr['reviewer_b_reviewed']}/{result['pair_count']} "
                f"({'complete' if dr['reviewer_b_complete'] else 'pending'}), "
                f"agreement={'verified' if dr['agreement_report_valid'] else 'pending'}, "
                f"adjudication={'complete' if dr['adjudication_complete'] else 'pending'}"
            )
        print(f"REVIEW ATTESTATION: {'confirmed' if result['human_review_attested'] else 'unconfirmed'}")
        print(f"EVALUATION: {'ready' if result['test_evaluation_ready'] else 'blocked'}")
        print(f"SHA-256: {result['fingerprint']}")
        return 1 if result["errors"] else 0

    try:
        ds = load(data_dir, args.review_file, args.review_status_file)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"FAIL: could not load dataset: {exc!r}")
        return 1
    print(
        format_dataset_identity(
            data_dir,
            dataset_version=ds.dataset_version,
            schema_version=ds.schema_version,
            as_of=ds.as_of,
            postings_count=len(ds.postings),
            profiles_count=len(ds.cvs),
            pairs_count=len(ds.labels),
            review_file=ds.review_file,
            review_status_file=ds.review_status_file,
        )
    )
    errors, warnings = validate(ds)
    for w in warnings:
        print(f"WARN:  {w}")
    for e in errors:
        print(f"ERROR: {e}")
    if errors:
        print(f"FAIL: {len(errors)} error(s)")
        return 1
    print(
        f"PASS: structurally valid dataset: {len(ds.postings)} postings x "
        f"{len(ds.cvs)} CVs = {len(ds.labels)} labelled pairs"
    )
    if warnings:
        print("LIMITATION: Evaluation evidence is exploratory; resolve the warnings before claiming accuracy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
