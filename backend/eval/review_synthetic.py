"""Fresh blind review for synthetic jobs, isolated from legacy labels and scores."""
import argparse
import csv
import json
import random
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from eval.synthetic_dataset import validate_synthetic_source

DATA_ROOT = Path(__file__).parent / "data"
DEFAULT_DATA_DIR = DATA_ROOT / "synthetic_v1"
OUTPUT_NAME = "labels_owner_review_v2.csv"
HISTORY_NAME = "labels_owner_review_v2_history.csv"
FIELDS = [
    "posting_id", "cv_id", "label", "notes", "reviewer", "review_status",
    "review_date", "dataset_version", "review_id",
]
HISTORY_FIELDS = FIELDS + ["record_action", "superseded_by_review_id", "superseded_at"]


def atomic_write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def expected_pairs(postings: list[dict], profiles: dict[str, str]) -> list[tuple[str, str]]:
    return sorted((posting["id"], cv_id) for posting in postings for cv_id in profiles)


def initialize_or_load_review(data_dir: Path, pairs: list[tuple[str, str]], version: str):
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


def load_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != HISTORY_FIELDS:
            raise ValueError(f"{path.name} has an unexpected header; refusing to alter history")
        rows = list(reader)
    ids = [row["review_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name} contains duplicate review IDs")
    return rows


def show_pair(posting: dict, cv_id: str, profile_text: str, position: str) -> None:
    print("\n" + "=" * 78)
    print(f"JOB {posting['id']} — {posting['title']} ({position})")
    print(posting["description"])
    print("Required skills: " + ", ".join(posting["required_skills"]))
    print("Preferred skills: " + ", ".join(posting.get("preferred_skills", [])))
    print(f"Minimum experience: {posting['min_years_experience']} years")
    print(f"Education guidance: {posting['min_education_level']}")
    print("Responsibilities: " + "; ".join(posting.get("responsibilities", [])))
    print(f"\nRESUME {cv_id} (synthetic)\n{profile_text}")
    print("\nUse only this job and resume with the dataset rubric. No prior decision or score is shown.")


def ask_decision() -> tuple[str, str] | None:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="synthetic_v1", help="dataset folder name under eval/data")
    parser.add_argument("--data-dir", type=Path, help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fresh", action="store_true", help="create or continue the isolated v2 review queue")
    mode.add_argument("--reconsider", action="store_true", help="reconsider one v2 pair and preserve its prior v2 decision")
    parser.add_argument("--job", help="limit fresh review to one job; required for reconsideration")
    parser.add_argument("--resume-id", help="profile ID to reconsider; use with --reconsider")
    parser.add_argument("--reviewer", required=True, help="reviewer identifier or role")
    args = parser.parse_args()
    if not args.reviewer.strip():
        parser.error("--reviewer must not be blank")
    if args.data_dir:
        data_dir = args.data_dir
    else:
        if Path(args.dataset).name != args.dataset or args.dataset in {"", ".", ".."}:
            parser.error("--dataset must be a dataset folder name")
        data_dir = DATA_ROOT / args.dataset
    if args.reconsider and (not args.job or not args.resume_id):
        parser.error("--reconsider requires both --job and --resume-id")
    if args.fresh and args.resume_id:
        parser.error("--resume-id is only valid with --reconsider")

    source_errors = validate_synthetic_source(data_dir)
    if source_errors:
        print("Dataset source validation failed:")
        for error in source_errors:
            print(f"  - {error}")
        return 1

    postings = json.loads((data_dir / "postings.json").read_text(encoding="utf-8"))
    posting_map = {posting["id"]: posting for posting in postings}
    profiles = {path.stem: path.read_text(encoding="utf-8")
                for path in sorted((data_dir / "cvs").glob("*.txt"))}
    version = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))["dataset_version"]
    pairs = expected_pairs(postings, profiles)
    if args.job and args.job not in posting_map:
        print(f"Unknown job {args.job!r}; known IDs: {', '.join(posting_map)}")
        return 1

    output = data_dir / OUTPUT_NAME
    history_path = data_dir / HISTORY_NAME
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
                row = by_pair[(job_id, cv_id)]
                if row["review_status"] == "reviewed":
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
                    "reviewer": args.reviewer.strip(),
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
        history = load_history(history_path)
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
        "reviewer": args.reviewer.strip(),
        "review_status": "reviewed",
        "review_date": date.today().isoformat(),
        "dataset_version": version,
        "review_id": new_review_id,
    })
    atomic_write_csv(output, FIELDS, rows)
    print("Reconsidered pair saved; the prior v2 decision is retained in the history file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
