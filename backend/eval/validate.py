import argparse
import json
import sys
from pathlib import Path

from eval.dataset import DATA_DIR, load, resolve_review_files, validate
from eval.synthetic_dataset import validate_synthetic


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate evaluation dataset structure and review readiness.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--review-file", help="review CSV to validate (defaults to labels.csv)")
    parser.add_argument("--review-status-file", help="attestation JSON (defaults to the selected review version's file)")
    args = parser.parse_args()
    if (args.data_dir / "manifest.json").exists():
        try:
            review_file, review_status_file = resolve_review_files(
                args.data_dir, args.review_file, args.review_status_file
            )
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"FAIL: could not select review inputs: {exc}")
            return 1
        result = validate_synthetic(args.data_dir, review_file, review_status_file)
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
        print(f"REVIEW ATTESTATION: {'confirmed' if result['human_review_attested'] else 'unconfirmed'}")
        print(f"EVALUATION: {'ready' if result['test_evaluation_ready'] else 'blocked'}")
        print(f"SHA-256: {result['fingerprint']}")
        return 1 if result["errors"] else 0

    try:
        ds = load(args.data_dir)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"FAIL: could not load dataset: {exc!r}")
        return 1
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
