"""Isolated blind human review CLI for synthetic benchmarks (Schema 1.0 & Schema 2.0)."""
import argparse
import csv
import json
import random
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from eval.dataset import format_dataset_identity
from eval.dual_review import (
    SCHEMA_V2_FIELDS,
    SCHEMA_V2_HISTORY_FIELDS,
    VALID_CONFIDENCE_VALUES,
    atomic_write_csv,
    expected_pair_list,
    load_dataset_source,
    reviewer_slot_paths,
    validate_schema_v2_row,
)
from eval.synthetic_dataset import validate_synthetic_source

DATA_ROOT = Path(__file__).parent / "data"
DEFAULT_DATA_DIR = DATA_ROOT / "synthetic_v1"
OUTPUT_NAME = "labels_owner_review_v2.csv"
HISTORY_NAME = "labels_owner_review_v2_history.csv"
FIELDS = [
    "posting_id",
    "cv_id",
    "label",
    "notes",
    "reviewer",
    "review_status",
    "review_date",
    "dataset_version",
    "review_id",
]
HISTORY_FIELDS = FIELDS + ["record_action", "superseded_by_review_id", "superseded_at"]


def expected_pairs(postings: list[dict], profiles: dict[str, str]) -> list[tuple[str, str]]:
    """Return sorted list of expected (posting_id, cv_id) pairs."""
    return expected_pair_list(postings, profiles)


def initialize_or_load_review(data_dir: Path, pairs: list[tuple[str, str]], version: str):
    """Schema 1.0 helper preserved for legacy single-reviewer test fixtures."""
    output = data_dir / OUTPUT_NAME
    if output.exists():
        with output.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != FIELDS:
                raise ValueError(f"{OUTPUT_NAME} has an unexpected header; refusing to overwrite it")
            rows = list(reader)
        actual = [(row["posting_id"], row["cv_id"]) for row in rows]
        if len(actual) != len(set(actual)):
            raise ValueError(f"{OUTPUT_NAME} contains duplicate pairs; refusing to continue")
        review_ids = [row["review_id"] for row in rows if row["review_id"]]
        if len(review_ids) != len(set(review_ids)):
            raise ValueError(f"{OUTPUT_NAME} contains duplicate review IDs; refusing to continue")
        if set(actual) != set(pairs) or len(actual) != len(pairs):
            raise ValueError(f"{OUTPUT_NAME} does not contain the exact dataset pair set; refusing to continue")
        for row in rows:
            if row["dataset_version"] != version:
                raise ValueError("fresh review output has a mismatched dataset version")
            if row["review_status"] == "reviewed":
                if row["label"] not in {"0", "1"} or not row["notes"].strip():
                    raise ValueError("reviewed fresh row has an invalid label or empty rationale")
                if not row["reviewer"].strip() or not row["review_date"].strip() or not row["review_id"].strip():
                    raise ValueError("reviewed fresh row is missing reviewer, date, or review_id")
                try:
                    if date.fromisoformat(row["review_date"]).isoformat() != row["review_date"]:
                        raise ValueError("review date must use YYYY-MM-DD format")
                except ValueError as exc:
                    raise ValueError("reviewed fresh row has an invalid review date") from exc
            elif row["review_status"] != "pending":
                raise ValueError("fresh review status must be pending or reviewed")
        return output, rows

    rows = [
        {
            "posting_id": posting_id,
            "cv_id": cv_id,
            "label": "",
            "notes": "",
            "reviewer": "",
            "review_status": "pending",
            "review_date": "",
            "dataset_version": version,
            "review_id": "",
        }
        for posting_id, cv_id in pairs
    ]
    atomic_write_csv(output, FIELDS, rows)
    return output, rows


def load_history(path: Path, *, expected_fields: list[str] | None = None) -> list[dict]:
    """Load an audit history CSV, validating its header and review_id uniqueness."""
    fields = expected_fields or HISTORY_FIELDS
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != fields:
            raise ValueError(f"{path.name} has an unexpected header; refusing to alter history")
        rows = list(reader)
    ids = [row["review_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name} contains duplicate review IDs")
    return rows


def _blank_schema_v2_rows(pairs: list[tuple[str, str]], version: str) -> list[dict]:
    return [
        {
            "posting_id": posting_id,
            "cv_id": cv_id,
            "label": "",
            "reviewer": "",
            "review_date": "",
            "review_timestamp": "",
            "notes": "",
            "confidence": "",
            "review_status": "pending",
            "disagreement_status": "",
            "adjudication_status": "",
            "dataset_version": version,
            "review_id": "",
        }
        for posting_id, cv_id in pairs
    ]


def _load_or_init_slot_v2(
    data_dir: Path,
    slot: str,
    reviewer_id: str,
    pairs: list[tuple[str, str]],
    version: str,
    *,
    create_if_missing: bool,
) -> tuple[Path, list[dict], bool]:
    """Load and validate an isolated Schema 2.0 slot CSV without reading any other review file."""
    output, _ = reviewer_slot_paths(data_dir, slot)
    if not output.exists():
        rows = _blank_schema_v2_rows(pairs, version)
        if create_if_missing:
            atomic_write_csv(output, SCHEMA_V2_FIELDS, rows)
        return output, rows, False

    with output.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != SCHEMA_V2_FIELDS:
            raise ValueError(f"{output.name} does not match Schema 2.0 header; refusing to continue")
        rows = list(reader)

    actual_pairs = [(row["posting_id"], row["cv_id"]) for row in rows]
    if len(actual_pairs) != len(set(actual_pairs)):
        raise ValueError(f"{output.name} contains duplicate pairs; refusing to continue")
    if set(actual_pairs) != set(pairs) or len(actual_pairs) != len(pairs):
        raise ValueError(f"{output.name} does not contain the exact dataset pair inventory; refusing to continue")

    review_ids = [row["review_id"] for row in rows if row.get("review_id")]
    if len(review_ids) != len(set(review_ids)):
        raise ValueError(f"{output.name} contains duplicate review IDs; refusing to continue")

    existing_owners: set[str] = set()
    for row in rows:
        if None in row or any(val is None for val in row.values()):
            raise ValueError(f"{output.name} has a malformed CSV row")
        row_errors = validate_schema_v2_row(row, version, mode="independent")
        if row_errors:
            raise ValueError("; ".join(row_errors[:3]))
        if row["review_status"] == "reviewed":
            existing_owners.add(row["reviewer"])

    if len(existing_owners) > 1:
        raise ValueError(
            f"{output.name} contains mixed reviewer identities ({sorted(existing_owners)}); manual inspection required"
        )
    if len(existing_owners) == 1:
        owner = next(iter(existing_owners))
        if owner != reviewer_id:
            raise ValueError(
                f"Slot '{slot}' already has reviewed records owned by '{owner}'; "
                f"refusing to write under reviewer '{reviewer_id}'."
            )

    return output, rows, True


def show_pair(posting: dict, cv_id: str, profile_text: str, position: str) -> None:
    """Display one blind job-candidate pair using only posting and CV evidence."""
    print("\n" + "=" * 78)
    print(f"JOB {posting['id']} — {posting['title']} ({position})")
    print(posting["description"])
    print("Required skills: " + ", ".join(posting["required_skills"]))
    print("Preferred skills: " + ", ".join(posting.get("preferred_skills", [])))
    print(f"Minimum experience: {posting['min_years_experience']} years")
    print(f"Education guidance: {posting['min_education_level']}")
    print("Responsibilities: " + "; ".join(posting.get("responsibilities", [])))
    print(f"\nRESUME {cv_id} (synthetic)\n{profile_text}")
    print("\nUse only this job, resume, and dataset rubric. No external decision is shown.")


def ask_decision() -> tuple[str, str] | None:
    """Prompt for Schema 1.0 label and non-empty rationale."""
    while True:
        label = input("Shortlist relevance? Enter 0, 1, or q to save and stop: ").strip().lower()
        if label == "q":
            return None
        if label not in {"0", "1"}:
            print("Invalid label. Enter exactly 0, 1, or q.")
            continue
        while True:
            rationale = input("Evidence-based rationale (required; q saves and stops): ").strip()
            if rationale.lower() == "q":
                return None
            if not rationale:
                print("A non-empty rationale is required.")
                continue
            return label, rationale


def ask_decision_v2(rubric_path: Path) -> tuple[str, str, str] | None:
    """Prompt for Schema 2.0 label, confidence, and non-empty rationale without coercing invalid values."""
    while True:
        raw_label = input("Shortlist relevance? Enter 0, 1, r (show rubric), or q to save and stop: ")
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
            raw_conf = input("Confidence (high, medium, low, or q to save and stop): ")
            if raw_conf == "q":
                return None
            if raw_conf not in VALID_CONFIDENCE_VALUES:
                print(f"Invalid confidence {raw_conf!r}. Enter exactly one of: high, medium, low, or q.")
                continue
            break

        while True:
            rationale = input("Evidence-based rationale (required; q saves and stops): ").strip()
            if rationale == "q":
                return None
            if not rationale:
                print("A non-empty rationale is required.")
                continue
            return raw_label, raw_conf, rationale


def _run_legacy_v1(args, data_dir: Path, source: dict) -> int:
    """Preserve single-reviewer Schema 1.0 workflow for existing isolated test fixtures."""
    postings = source["postings"]
    posting_map = source["posting_map"]
    profiles = source["profiles"]
    version = source["version"]
    pairs = source["expected_pairs"]
    output = data_dir / OUTPUT_NAME
    history_path = data_dir / HISTORY_NAME
    reviewer_id = args.reviewer.strip()

    if args.list_pending:
        if not output.exists():
            pending_pairs = [
                p for p in pairs if not args.job or p[0] == args.job
            ]
        else:
            _, rows = initialize_or_load_review(data_dir, pairs, version)
            pending_pairs = [
                (r["posting_id"], r["cv_id"])
                for r in rows
                if r["review_status"] == "pending" and (not args.job or r["posting_id"] == args.job)
            ]
        print(f"Pending pairs: {len(pending_pairs)}")
        for pid, cid in pending_pairs:
            print(f"  {pid}  {cid}")
        return 0

    if args.fresh:
        try:
            output, rows = initialize_or_load_review(data_dir, pairs, version)
        except (OSError, ValueError, KeyError) as exc:
            print(f"Cannot safely start or resume fresh review: {exc}")
            return 1
        by_pair = {(row["posting_id"], row["cv_id"]): row for row in rows}
        selected_jobs = [args.job] if args.job else list(posting_map)
        session_count = 0
        for job_id in selected_jobs:
            candidates = [cv_id for pid, cv_id in pairs if pid == job_id]
            random.Random(f"{version}:fresh-v2:{job_id}").shuffle(candidates)
            for index, cv_id in enumerate(candidates, start=1):
                if args.resume_id and cv_id != args.resume_id:
                    continue
                row = by_pair[(job_id, cv_id)]
                if row["review_status"] == "reviewed":
                    if args.resume_id:
                        print(f"Pair ({job_id}, {cv_id}) is already reviewed; use --reconsider to update it.")
                        return 1
                    continue
                show_pair(posting_map[job_id], cv_id, profiles[cv_id], f"{index}/{len(candidates)}")
                decision = ask_decision()
                if decision is None:
                    print(f"Saved progress; {session_count} pair(s) completed in this session.")
                    return 0
                label, rationale = decision
                row.update({
                    "label": label,
                    "notes": rationale,
                    "reviewer": reviewer_id,
                    "review_status": "reviewed",
                    "review_date": date.today().isoformat(),
                    "dataset_version": version,
                    "review_id": uuid.uuid4().hex,
                })
                atomic_write_csv(output, FIELDS, rows)
                session_count += 1
        print(f"Saved progress; {session_count} pair(s) completed in this session.")
        return 0

    if not output.exists():
        print(f"Fresh review file does not exist: {output.name}; start with --fresh first.")
        return 1
    try:
        with output.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != FIELDS:
                raise ValueError("fresh review output has an unexpected header")
            rows = list(reader)
        by_pair = {(row["posting_id"], row["cv_id"]): row for row in rows}
        if len(by_pair) != len(rows) or set(by_pair) != set(pairs):
            raise ValueError("fresh review output has duplicate or missing pairs")
        pair = (args.job, args.resume_id)
        row = by_pair.get(pair)
        if row is None or row["review_status"] != "reviewed":
            raise ValueError("the selected pair is not marked reviewed in the v2 output")
        history = load_history(history_path, expected_fields=HISTORY_FIELDS)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cannot safely reconsider pair: {exc}")
        return 1

    show_pair(posting_map[args.job], args.resume_id, profiles[args.resume_id], "reconsideration")
    decision = ask_decision()
    if decision is None:
        print("No reconsideration was saved.")
        return 0
    label, rationale = decision
    new_review_id = uuid.uuid4().hex
    old_review_id = row["review_id"]
    if not old_review_id:
        print("Cannot preserve prior review history: selected v2 row has no review_id.")
        return 1
    history_ids = {record["review_id"] for record in history}
    if old_review_id in history_ids:
        print("Cannot safely reconsider pair: its active review_id already appears in history; manual reconciliation is required.")
        return 1
    history.append({
        **row,
        "record_action": "superseded",
        "superseded_by_review_id": new_review_id,
        "superseded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    atomic_write_csv(history_path, HISTORY_FIELDS, history)
    row.update({
        "label": label,
        "notes": rationale,
        "reviewer": reviewer_id,
        "review_status": "reviewed",
        "review_date": date.today().isoformat(),
        "dataset_version": version,
        "review_id": new_review_id,
    })
    atomic_write_csv(output, FIELDS, rows)
    print("Reconsidered pair saved; the prior v2 decision is retained in the history file.")
    return 0


def _run_dual_v2(args, data_dir: Path, source: dict) -> int:
    """Execute isolated Schema 2.0 blind review for one independent reviewer slot."""
    slot = args.reviewer_slot
    reviewer_id = args.reviewer.strip()
    if (slot == "reviewer_a" and reviewer_id.casefold() == "reviewer_b") or (
        slot == "reviewer_b" and reviewer_id.casefold() == "reviewer_a"
    ):
        print(
            f"Refusing mismatched reviewer identity {reviewer_id!r} inside slot {slot!r}; "
            "each reviewer must supply their own distinct identifier inside their matching slot."
        )
        return 1

    posting_map = source["posting_map"]
    profiles = source["profiles"]
    version = source["version"]
    schema_version = source["schema_version"]
    as_of = source["as_of"]
    pairs = source["expected_pairs"]
    rubric_path = data_dir / "RUBRIC.md"

    output, history_path = reviewer_slot_paths(data_dir, slot)
    print(
        format_dataset_identity(
            data_dir,
            dataset_version=version,
            schema_version=schema_version,
            as_of=as_of,
            postings_count=len(source["postings"]),
            profiles_count=len(profiles),
            pairs_count=len(pairs),
            review_file=f"reviews/{slot}.csv",
            review_status_file="isolated-blind-slot",
        )
    )
    print(f"REVIEW SLOT: {slot} | REVIEWER: {reviewer_id} | RUBRIC: {rubric_path}")

    if args.list_pending:
        try:
            _, rows, existed = _load_or_init_slot_v2(
                data_dir, slot, reviewer_id, pairs, version, create_if_missing=False
            )
        except (OSError, ValueError, KeyError) as exc:
            print(f"Cannot inspect pending pairs for {slot}: {exc}")
            return 1
        pending = [
            (row["posting_id"], row["cv_id"])
            for row in rows
            if row["review_status"] == "pending" and (not args.job or row["posting_id"] == args.job)
        ]
        reviewed_total = sum(1 for row in rows if row["review_status"] == "reviewed")
        state_note = "initialized on disk" if existed else "not yet started on disk"
        print(f"PROGRESS ({slot}, {state_note}): {reviewed_total}/{len(pairs)} reviewed, {len(pairs) - reviewed_total} pending total")
        print(f"PENDING SHOWN: {len(pending)}")
        for pid, cid in pending:
            print(f"  {pid}  {cid}")
        return 0

    if args.fresh:
        try:
            _, rows, _ = _load_or_init_slot_v2(
                data_dir, slot, reviewer_id, pairs, version, create_if_missing=True
            )
        except (OSError, ValueError, KeyError) as exc:
            print(f"Cannot safely start or resume blind review for {slot}: {exc}")
            return 1
        by_pair = {(row["posting_id"], row["cv_id"]): row for row in rows}
        reviewed_so_far = sum(1 for row in rows if row["review_status"] == "reviewed")
        print(f"PROGRESS ({slot}): {reviewed_so_far}/{len(pairs)} reviewed, {len(pairs) - reviewed_so_far} pending")

        if args.resume_id:
            row = by_pair[(args.job, args.resume_id)]
            if row["review_status"] == "reviewed":
                print(
                    f"Pair ({args.job}, {args.resume_id}) is already reviewed in {output.name}; "
                    "refusing to overwrite silently. Use --reconsider to update it."
                )
                return 1
            show_pair(posting_map[args.job], args.resume_id, profiles[args.resume_id], "selected pending pair")
            decision = ask_decision_v2(rubric_path)
            if decision is None:
                print("Saved progress; 0 pair(s) completed in this session.")
                return 0
            label, confidence, rationale = decision
            now_utc = datetime.now(timezone.utc)
            row.update({
                "label": label,
                "reviewer": reviewer_id,
                "review_date": now_utc.date().isoformat(),
                "review_timestamp": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "notes": rationale,
                "confidence": confidence,
                "review_status": "reviewed",
                "disagreement_status": "",
                "adjudication_status": "",
                "dataset_version": version,
                "review_id": uuid.uuid4().hex,
            })
            atomic_write_csv(output, SCHEMA_V2_FIELDS, rows)
            print("Saved progress; 1 pair(s) completed in this session.")
            return 0

        selected_jobs = [args.job] if args.job else list(posting_map)
        session_count = 0
        for job_id in selected_jobs:
            candidates = [cv_id for pid, cv_id in pairs if pid == job_id]
            random.Random(f"{version}:{slot}:{job_id}").shuffle(candidates)
            for index, cv_id in enumerate(candidates, start=1):
                row = by_pair[(job_id, cv_id)]
                if row["review_status"] == "reviewed":
                    continue
                show_pair(posting_map[job_id], cv_id, profiles[cv_id], f"{index}/{len(candidates)}")
                decision = ask_decision_v2(rubric_path)
                if decision is None:
                    print(f"Saved progress; {session_count} pair(s) completed in this session.")
                    return 0
                label, confidence, rationale = decision
                now_utc = datetime.now(timezone.utc)
                row.update({
                    "label": label,
                    "reviewer": reviewer_id,
                    "review_date": now_utc.date().isoformat(),
                    "review_timestamp": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "notes": rationale,
                    "confidence": confidence,
                    "review_status": "reviewed",
                    "disagreement_status": "",
                    "adjudication_status": "",
                    "dataset_version": version,
                    "review_id": uuid.uuid4().hex,
                })
                atomic_write_csv(output, SCHEMA_V2_FIELDS, rows)
                session_count += 1
        print(f"Saved progress; {session_count} pair(s) completed in this session.")
        return 0

    # --reconsider
    if not output.exists():
        print(f"Review file for slot {slot!r} does not exist ({output.name}); start with --fresh first.")
        return 1
    try:
        _, rows, _ = _load_or_init_slot_v2(
            data_dir, slot, reviewer_id, pairs, version, create_if_missing=False
        )
        by_pair = {(row["posting_id"], row["cv_id"]): row for row in rows}
        pair = (args.job, args.resume_id)
        row = by_pair.get(pair)
        if row is None or row["review_status"] != "reviewed":
            raise ValueError(f"pair {pair} is not currently marked reviewed in {output.name}")
        history = load_history(history_path, expected_fields=SCHEMA_V2_HISTORY_FIELDS)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cannot safely reconsider pair for {slot}: {exc}")
        return 1

    old_review_id = row["review_id"]
    if not old_review_id:
        print("Cannot preserve prior review history: selected row has no review_id.")
        return 1
    history_ids = {record["review_id"] for record in history}
    if old_review_id in history_ids:
        print(
            "Cannot safely reconsider pair: its active review_id already appears in history; "
            "manual reconciliation is required."
        )
        return 1

    show_pair(posting_map[args.job], args.resume_id, profiles[args.resume_id], "reconsideration")
    decision = ask_decision_v2(rubric_path)
    if decision is None:
        print("No reconsideration was saved.")
        return 0
    label, confidence, rationale = decision
    now_utc = datetime.now(timezone.utc)
    now_ts = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    new_review_id = uuid.uuid4().hex
    history.append({
        **row,
        "record_action": "superseded",
        "superseded_by_review_id": new_review_id,
        "superseded_at": now_ts,
    })
    atomic_write_csv(history_path, SCHEMA_V2_HISTORY_FIELDS, history)
    row.update({
        "label": label,
        "reviewer": reviewer_id,
        "review_date": now_utc.date().isoformat(),
        "review_timestamp": now_ts,
        "notes": rationale,
        "confidence": confidence,
        "review_status": "reviewed",
        "disagreement_status": "",
        "adjudication_status": "",
        "dataset_version": version,
        "review_id": new_review_id,
    })
    atomic_write_csv(output, SCHEMA_V2_FIELDS, rows)
    print(f"Reconsidered pair saved to {output.name}; prior decision retained in {history_path.name}.")
    return 0


def main() -> int:
    """CLI entry point requiring explicit --data-dir and blind reviewer isolation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fresh", action="store_true", help="start or resume blind review queue")
    mode.add_argument("--list-pending", action="store_true", help="list remaining pending pairs for the selected reviewer slot")
    mode.add_argument("--reconsider", action="store_true", help="reconsider one reviewed pair and retain history")
    parser.add_argument(
        "--reviewer-slot",
        choices=["reviewer_a", "reviewer_b"],
        help="independent reviewer slot (required for Schema 2.0 datasets)",
    )
    parser.add_argument("--reviewer", required=True, help="explicit reviewer identifier")
    parser.add_argument("--job", help="limit review to one posting ID; required for --reconsider or specific --resume-id")
    parser.add_argument("--resume-id", help="CV ID (SYN-NNN); required for --reconsider, optional with --fresh --job")
    args = parser.parse_args()

    if not args.reviewer.strip():
        parser.error("--reviewer must not be blank")
    if args.reconsider and (not args.job or not args.resume_id):
        parser.error("--reconsider requires both --job and --resume-id")
    if args.resume_id and not args.job:
        parser.error("--resume-id requires --job")
    if args.list_pending and args.resume_id:
        parser.error("--resume-id is not valid with --list-pending")

    data_dir = args.data_dir.resolve()
    source_errors = validate_synthetic_source(data_dir)
    if source_errors:
        print("Dataset source validation failed:")
        for error in source_errors:
            print(f"  - {error}")
        return 1

    try:
        source = load_dataset_source(data_dir)
    except (FileNotFoundError, KeyError, json.JSONDecodeError, ValueError) as exc:
        print(f"Cannot load dataset source: {exc}")
        return 1

    posting_map = source["posting_map"]
    profiles = source["profiles"]
    if args.job and args.job not in posting_map:
        print(f"Unknown job {args.job!r}; known IDs: {', '.join(posting_map)}")
        return 1
    if args.resume_id and args.resume_id not in profiles:
        print(f"Unknown resume ID {args.resume_id!r}.")
        return 1

    use_dual_v2 = source["is_schema_v2"] or args.reviewer_slot is not None
    if source["is_schema_v2"] and not args.reviewer_slot:
        print(
            "Schema 2.0 dual-review datasets require explicit --reviewer-slot "
            "(reviewer_a or reviewer_b) to preserve reviewer isolation."
        )
        return 1

    if use_dual_v2:
        return _run_dual_v2(args, data_dir, source)
    return _run_legacy_v1(args, data_dir, source)


if __name__ == "__main__":
    sys.exit(main())
