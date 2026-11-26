"""Separate disagreement adjudication and Schema 2.0 consolidation CLI."""
import argparse
import csv
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from eval.agreement import _guard_independent_input_path, _resolve_input_submission_path
from eval.dataset import format_dataset_identity
from eval.dual_review import (
    ADJUDICATION_FIELDS,
    ADJUDICATION_HISTORY_FIELDS,
    SCHEMA_V2_FIELDS,
    VALID_CONFIDENCE_VALUES,
    atomic_write_csv,
    load_dataset_source,
    min_confidence,
    resolve_dual_review_paths,
    validate_adjudication_records,
    validate_reviewer_submission,
)


def _parse_iso_timestamp(value: str) -> datetime:
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_verified_independent_pair(
    data_dir: Path,
    reviewer_a_path: Path | None = None,
    reviewer_b_path: Path | None = None,
) -> tuple[dict, dict, dict, dict[str, Path], list[str]]:
    """Verify both Reviewer A and Reviewer B submissions are complete, valid, and distinct."""
    data_dir = Path(data_dir).resolve()
    source = load_dataset_source(data_dir)
    defaults = resolve_dual_review_paths(data_dir)

    path_a = _resolve_input_submission_path(data_dir, reviewer_a_path, defaults["reviewer_a"])
    path_b = _resolve_input_submission_path(data_dir, reviewer_b_path, defaults["reviewer_b"])

    errors: list[str] = []
    errors.extend(_guard_independent_input_path(path_a, "Reviewer A"))
    errors.extend(_guard_independent_input_path(path_b, "Reviewer B"))
    if path_a.resolve() == path_b.resolve():
        errors.append("Reviewer A and Reviewer B paths must be distinct files")

    expected_set = set(source["expected_pairs"])
    version = source["version"]
    sub_a = validate_reviewer_submission(path_a, expected_set, version, slot_label="reviewer_a")
    sub_b = validate_reviewer_submission(path_b, expected_set, version, slot_label="reviewer_b")

    errors.extend(sub_a["errors"])
    errors.extend(sub_b["errors"])
    if not sub_a["complete"]:
        errors.append(
            f"Reviewer A submission is incomplete ({sub_a['reviewed_count']}/{len(expected_set)} reviewed); "
            "both independent reviews must be 100% complete before adjudication."
        )
    if not sub_b["complete"]:
        errors.append(
            f"Reviewer B submission is incomplete ({sub_b['reviewed_count']}/{len(expected_set)} reviewed); "
            "both independent reviews must be 100% complete before adjudication."
        )
    if (
        sub_a["reviewer_id"]
        and sub_b["reviewer_id"]
        and sub_a["reviewer_id"].casefold() == sub_b["reviewer_id"].casefold()
    ):
        errors.append(
            f"Reviewer A and Reviewer B share the same reviewer identity ({sub_a['reviewer_id']!r}); "
            "distinct reviewers are required."
        )

    paths = {
        "reviewer_a": path_a,
        "reviewer_b": path_b,
        "adjudication": defaults["adjudication"],
    }
    return source, sub_a, sub_b, paths, errors


def list_disagreement_pairs(rows_a: dict[tuple[str, str], dict], rows_b: dict[tuple[str, str], dict]) -> list[tuple[str, str]]:
    """Return sorted (posting_id, cv_id) pairs where Reviewer A and Reviewer B assigned different labels."""
    return sorted(
        pair
        for pair in rows_a
        if pair in rows_b and rows_a[pair]["label"] != rows_b[pair]["label"]
    )


def load_existing_adjudications(path: Path) -> list[dict]:
    """Read existing adjudication records strictly checking header integrity."""
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ADJUDICATION_FIELDS:
            raise ValueError(f"{path.name} does not match expected adjudication header")
        return list(reader)


def load_adjudication_history(path: Path) -> list[dict]:
    """Read adjudication audit history strictly checking header and unique IDs."""
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ADJUDICATION_HISTORY_FIELDS:
            raise ValueError(f"{path.name} does not match expected adjudication history header")
        rows = list(reader)
    ids = [r["adjudication_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name} contains duplicate adjudication IDs")
    return rows


def build_adjudication_record(
    pair: tuple[str, str],
    row_a: dict,
    row_b: dict,
    *,
    adjudicated_label: str,
    adjudicated_confidence: str,
    adjudication_notes: str,
    adjudicator: str,
    dataset_version: str,
) -> dict:
    """Create one immutable-provenance adjudication record linking both independent reviews."""
    now_utc = datetime.now(timezone.utc)
    return {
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
        "adjudicated_label": adjudicated_label,
        "adjudicated_confidence": adjudicated_confidence,
        "adjudication_notes": adjudication_notes,
        "adjudicator": adjudicator,
        "adjudication_date": now_utc.date().isoformat(),
        "adjudication_timestamp": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "adjudication_id": uuid.uuid4().hex,
        "dataset_version": dataset_version,
    }


def consolidate_dual_reviews(
    data_dir: Path,
    reviewer_a_path: Path | None,
    reviewer_b_path: Path | None,
    adjudication_path: Path,
    output_path: Path,
) -> tuple[list[dict], list[str]]:
    """Build consolidated 200-row Schema 2.0 CSV after complete review and disagreement adjudication."""
    source, sub_a, sub_b, paths, errors = load_verified_independent_pair(
        data_dir, reviewer_a_path, reviewer_b_path
    )
    if errors:
        return [], errors

    adj_path = Path(adjudication_path).resolve()
    out_path = Path(output_path).resolve()
    protected = {
        paths["reviewer_a"].resolve(),
        paths["reviewer_b"].resolve(),
        adj_path,
        (Path(data_dir).resolve() / "postings.json").resolve(),
        (Path(data_dir).resolve() / "manifest.json").resolve(),
        (Path(data_dir).resolve() / "split.json").resolve(),
    }
    if out_path in protected or "archive" in out_path.parts or "cvs" in out_path.parts:
        return [], [f"Refusing --output pointing to protected dataset or reviewer file: {out_path}"]

    rows_a = sub_a["rows_by_pair"]
    rows_b = sub_b["rows_by_pair"]
    version = source["version"]
    adj_check = validate_adjudication_records(adj_path, rows_a, rows_b, version)
    if adj_check["errors"] or not adj_check["complete"]:
        blocking = list(adj_check["errors"])
        if adj_check["unresolved_pairs"]:
            blocking.append(
                f"{len(adj_check['unresolved_pairs'])} unresolved disagreement(s) remain: "
                f"{adj_check['unresolved_pairs'][:5]}"
            )
        return [], blocking

    consolidated: list[dict] = []
    adj_by_pair = adj_check["records_by_pair"]
    for pair in source["expected_pairs"]:
        row_a = rows_a[pair]
        row_b = rows_b[pair]
        id_a = row_a["reviewer"]
        id_b = row_b["reviewer"]
        if row_a["label"] == row_b["label"]:
            ts_a = row_a["review_timestamp"]
            ts_b = row_b["review_timestamp"]
            review_ts = ts_a if _parse_iso_timestamp(ts_a) >= _parse_iso_timestamp(ts_b) else ts_b
            review_date = _parse_iso_timestamp(review_ts).date().isoformat()
            notes = (
                f"[Agreed: A={id_a} ({row_a['confidence']}, rev={row_a['review_id']}) | "
                f"B={id_b} ({row_b['confidence']}, rev={row_b['review_id']})] "
                f"A: {row_a['notes']} || B: {row_b['notes']}"
            )
            consolidated.append({
                "posting_id": pair[0],
                "cv_id": pair[1],
                "label": row_a["label"],
                "reviewer": f"{id_a};{id_b}",
                "review_date": review_date,
                "review_timestamp": review_ts,
                "notes": notes,
                "confidence": min_confidence(row_a["confidence"], row_b["confidence"]),
                "review_status": "reviewed",
                "disagreement_status": "agreed",
                "adjudication_status": "not_needed",
                "dataset_version": version,
                "review_id": f"cons-{uuid.uuid4().hex}",
            })
        else:
            adj = adj_by_pair[pair]
            notes = (
                f"[Adjudicated by {adj['adjudicator']}; adj_id={adj['adjudication_id']}; "
                f"A={id_a}:{row_a['label']} ({row_a['review_id']}); "
                f"B={id_b}:{row_b['label']} ({row_b['review_id']})] "
                f"{adj['adjudication_notes']}"
            )
            consolidated.append({
                "posting_id": pair[0],
                "cv_id": pair[1],
                "label": adj["adjudicated_label"],
                "reviewer": adj["adjudicator"],
                "review_date": adj["adjudication_date"],
                "review_timestamp": adj["adjudication_timestamp"],
                "notes": notes,
                "confidence": adj["adjudicated_confidence"],
                "review_status": "reviewed",
                "disagreement_status": "disputed",
                "adjudication_status": "adjudicated",
                "dataset_version": version,
                "review_id": adj["adjudication_id"],
            })

    atomic_write_csv(out_path, SCHEMA_V2_FIELDS, consolidated)
    return consolidated, []


def _show_adjudication_pair(
    posting: dict,
    cv_id: str,
    profile_text: str,
    row_a: dict,
    row_b: dict,
    position: str,
) -> None:
    print("\n" + "=" * 78)
    print(f"ADJUDICATION PAIR {posting['id']} / {cv_id} ({position})")
    print(f"ROLE: {posting['title']}")
    print(posting["description"])
    print("Required skills: " + ", ".join(posting["required_skills"]))
    print("Preferred skills: " + ", ".join(posting.get("preferred_skills", [])))
    print(f"Minimum experience: {posting['min_years_experience']} years")
    print(f"Education guidance: {posting['min_education_level']}")
    print(f"\nRESUME {cv_id} (synthetic)\n{profile_text}")
    print("\n--- INDEPENDENT REVIEWER SUBMISSIONS ---")
    print(
        f"Reviewer A ({row_a['reviewer']} | id={row_a['review_id']}): "
        f"label={row_a['label']} | confidence={row_a['confidence']}\n"
        f"  notes: {row_a['notes']}"
    )
    print(
        f"Reviewer B ({row_b['reviewer']} | id={row_b['review_id']}): "
        f"label={row_b['label']} | confidence={row_b['confidence']}\n"
        f"  notes: {row_b['notes']}"
    )
    print("\nExplicit human adjudication is required. No decision is automatically selected.")


def _ask_adjudication_decision(rubric_path: Path) -> tuple[str, str, str] | None:
    while True:
        raw_label = input("Adjudicated label? Enter 0, 1, r (show rubric), or q to save and stop: ")
        if raw_label == "q":
            return None
        if raw_label == "r":
            if rubric_path.is_file():
                print("\n--- RUBRIC.md ---\n" + rubric_path.read_text(encoding="utf-8") + "\n--- END RUBRIC ---")
            else:
                print(f"Rubric file not found at {rubric_path}")
            continue
        if raw_label not in {"0", "1"}:
            print("Invalid label. Enter exactly 0, 1, r, or q.")
            continue

        while True:
            raw_conf = input("Adjudicated confidence (high, medium, low, or q to save and stop): ")
            if raw_conf == "q":
                return None
            if raw_conf not in VALID_CONFIDENCE_VALUES:
                print(f"Invalid confidence {raw_conf!r}. Enter high, medium, low, or q.")
                continue
            break

        while True:
            notes = input("Adjudication rationale referencing both reviews/rubric (required; q saves and stops): ").strip()
            if notes == "q":
                return None
            if not notes:
                print("A non-empty adjudication rationale is required.")
                continue
            return raw_label, raw_conf, notes


def main() -> int:
    """CLI entry point for disagreement listing, adjudication, reconsideration, and consolidation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list-disagreements", action="store_true", help="list conflicting pairs and adjudication status")
    mode.add_argument("--adjudicate", action="store_true", help="interactively adjudicate unresolved disagreement pairs")
    mode.add_argument("--reconsider", action="store_true", help="reconsider one adjudicated disagreement with audit history")
    mode.add_argument("--consolidate", action="store_true", help="write consolidated 200-row Schema 2.0 CSV after full adjudication")
    parser.add_argument("--reviewer-a", type=Path, help="path to Reviewer A CSV (defaults to <data-dir>/reviews/reviewer_a.csv)")
    parser.add_argument("--reviewer-b", type=Path, help="path to Reviewer B CSV (defaults to <data-dir>/reviews/reviewer_b.csv)")
    parser.add_argument("--adjudication-file", type=Path, help="path to adjudication CSV (defaults to <data-dir>/reviews/adjudication.csv)")
    parser.add_argument("--adjudicator", help="explicit human adjudicator identifier (required for --adjudicate and --reconsider)")
    parser.add_argument("--job", help="limit to a single posting ID; required for --reconsider")
    parser.add_argument("--resume-id", help="CV ID (SYN-NNN); required for --reconsider, optional with --adjudicate --job")
    parser.add_argument("--output", type=Path, help="consolidated Schema 2.0 CSV output path (required for --consolidate)")
    args = parser.parse_args()

    if (args.adjudicate or args.reconsider) and (not args.adjudicator or not args.adjudicator.strip()):
        parser.error("--adjudicator must be provided and non-blank for --adjudicate and --reconsider")
    if args.reconsider and (not args.job or not args.resume_id):
        parser.error("--reconsider requires both --job and --resume-id")
    if args.resume_id and not args.job:
        parser.error("--resume-id requires --job")
    if args.consolidate and not args.output:
        parser.error("--consolidate requires --output")

    data_dir = args.data_dir.resolve()
    try:
        source, sub_a, sub_b, paths, errors = load_verified_independent_pair(
            data_dir, args.reviewer_a, args.reviewer_b
        )
    except (FileNotFoundError, KeyError, json.JSONDecodeError, ValueError) as exc:
        print(f"Cannot load dataset or independent reviews: {exc}")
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
            review_file="reviews/reviewer_a.csv + reviews/reviewer_b.csv",
            review_status_file="adjudication",
        )
    )

    if errors:
        print("Adjudication blocked until both independent reviews are complete and valid:")
        for err in errors:
            print(f"  - {err}")
        return 1

    posting_map = source["posting_map"]
    profiles = source["profiles"]
    if args.job and args.job not in posting_map:
        print(f"Unknown job {args.job!r}; known IDs: {', '.join(posting_map)}")
        return 1
    if args.resume_id and args.resume_id not in profiles:
        print(f"Unknown resume ID {args.resume_id!r}.")
        return 1

    adj_path = (
        _resolve_input_submission_path(data_dir, args.adjudication_file, paths["adjudication"])
        if args.adjudication_file
        else paths["adjudication"]
    )
    if adj_path.resolve() in {paths["reviewer_a"].resolve(), paths["reviewer_b"].resolve()}:
        print("Adjudication file must not overwrite Reviewer A or Reviewer B submissions.")
        return 1
    adj_history_path = adj_path.with_name(f"{adj_path.stem}_history.csv")

    rows_a = sub_a["rows_by_pair"]
    rows_b = sub_b["rows_by_pair"]
    version = source["version"]
    disagreed_pairs = list_disagreement_pairs(rows_a, rows_b)

    if args.list_disagreements:
        adj_check = validate_adjudication_records(adj_path, rows_a, rows_b, version)
        filtered = [p for p in disagreed_pairs if not args.job or p[0] == args.job]
        print(
            f"DISAGREEMENTS: {len(disagreed_pairs)} total, "
            f"{adj_check['adjudicated_count']} adjudicated, {len(adj_check['unresolved_pairs'])} pending"
        )
        for pid, cid in filtered:
            status = "adjudicated" if (pid, cid) in adj_check["records_by_pair"] else "pending"
            print(
                f"  {pid}  {cid} | A={rows_a[(pid, cid)]['label']} vs B={rows_b[(pid, cid)]['label']} | {status}"
            )
        for err in adj_check["errors"]:
            print(f"ERROR: {err}")
        return 1 if adj_check["errors"] else 0

    if args.consolidate:
        consolidated, cons_errors = consolidate_dual_reviews(
            data_dir, args.reviewer_a, args.reviewer_b, adj_path, args.output
        )
        if cons_errors:
            print("Consolidation blocked:")
            for err in cons_errors:
                print(f"  - {err}")
            return 1
        print(
            f"Consolidated {len(consolidated)} pairs into {args.output.resolve()}. "
            "Remember: review_status.json attestations, label_provenance_record, and manifest file_hashes "
            "must be explicitly verified/frozen before evaluation."
        )
        return 0

    try:
        existing_rows = load_existing_adjudications(adj_path)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Cannot safely read {adj_path.name}: {exc}")
        return 1

    existing_by_pair = {(r["posting_id"], r["cv_id"]): r for r in existing_rows}
    adjudicator_id = args.adjudicator.strip()
    rubric_path = data_dir / "RUBRIC.md"

    if args.adjudicate:
        if args.job and args.resume_id:
            target = (args.job, args.resume_id)
            if target not in disagreed_pairs:
                print(f"Pair {target} is not a disagreement between Reviewer A and Reviewer B.")
                return 1
            if target in existing_by_pair:
                print(
                    f"Pair {target} is already adjudicated in {adj_path.name}; "
                    "use --reconsider to update it with audit history."
                )
                return 1
            queue = [target]
        else:
            queue = [
                pair
                for pair in disagreed_pairs
                if pair not in existing_by_pair and (not args.job or pair[0] == args.job)
            ]

        if not queue:
            print("No unresolved disagreements remain for the selected filter.")
            return 0

        completed = 0
        for idx, pair in enumerate(queue, start=1):
            pid, cid = pair
            _show_adjudication_pair(
                posting_map[pid], cid, profiles[cid], rows_a[pair], rows_b[pair], f"{idx}/{len(queue)}"
            )
            decision = _ask_adjudication_decision(rubric_path)
            if decision is None:
                print(f"Saved progress; {completed} pair(s) adjudicated in this session.")
                return 0
            adj_label, adj_conf, adj_notes = decision
            existing_by_pair[pair] = build_adjudication_record(
                pair,
                rows_a[pair],
                rows_b[pair],
                adjudicated_label=adj_label,
                adjudicated_confidence=adj_conf,
                adjudication_notes=adj_notes,
                adjudicator=adjudicator_id,
                dataset_version=version,
            )
            ordered = [existing_by_pair[p] for p in sorted(existing_by_pair)]
            atomic_write_csv(adj_path, ADJUDICATION_FIELDS, ordered)
            completed += 1

        print(f"Saved progress; {completed} pair(s) adjudicated in this session.")
        return 0

    # --reconsider
    target = (args.job, args.resume_id)
    if target not in disagreed_pairs:
        print(f"Pair {target} is not an active disagreement between Reviewer A and Reviewer B.")
        return 1
    if target not in existing_by_pair:
        print(f"Pair {target} has not been adjudicated yet in {adj_path.name}; use --adjudicate first.")
        return 1
    try:
        history = load_adjudication_history(adj_history_path)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Cannot safely read {adj_history_path.name}: {exc}")
        return 1

    old_rec = existing_by_pair[target]
    if old_rec["adjudication_id"] in {h["adjudication_id"] for h in history}:
        print("Existing adjudication_id already recorded in history; manual reconciliation required.")
        return 1

    _show_adjudication_pair(
        posting_map[target[0]], target[1], profiles[target[1]], rows_a[target], rows_b[target], "reconsideration"
    )
    decision = _ask_adjudication_decision(rubric_path)
    if decision is None:
        print("No adjudication change was saved.")
        return 0
    adj_label, adj_conf, adj_notes = decision
    new_rec = build_adjudication_record(
        target,
        rows_a[target],
        rows_b[target],
        adjudicated_label=adj_label,
        adjudicated_confidence=adj_conf,
        adjudication_notes=adj_notes,
        adjudicator=adjudicator_id,
        dataset_version=version,
    )
    history.append({
        **old_rec,
        "record_action": "superseded",
        "superseded_by_adjudication_id": new_rec["adjudication_id"],
        "superseded_at": new_rec["adjudication_timestamp"],
    })
    atomic_write_csv(adj_history_path, ADJUDICATION_HISTORY_FIELDS, history)
    existing_by_pair[target] = new_rec
    ordered = [existing_by_pair[p] for p in sorted(existing_by_pair)]
    atomic_write_csv(adj_path, ADJUDICATION_FIELDS, ordered)
    print(f"Reconsidered adjudication saved to {adj_path.name}; prior decision retained in {adj_history_path.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
