"""Shared Schema 2.0 dual-reviewer contracts, file layout, and strict validators."""
import csv
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from eval.dataset import resolve_experience_reference_date

SCHEMA_V2_FIELDS = [
    "posting_id",
    "cv_id",
    "label",
    "reviewer",
    "review_date",
    "review_timestamp",
    "notes",
    "confidence",
    "review_status",
    "disagreement_status",
    "adjudication_status",
    "dataset_version",
    "review_id",
]
SCHEMA_V2_HISTORY_FIELDS = SCHEMA_V2_FIELDS + [
    "record_action",
    "superseded_by_review_id",
    "superseded_at",
]

ADJUDICATION_FIELDS = [
    "posting_id",
    "cv_id",
    "reviewer_a_id",
    "reviewer_a_label",
    "reviewer_a_confidence",
    "reviewer_a_review_id",
    "reviewer_b_id",
    "reviewer_b_label",
    "reviewer_b_confidence",
    "reviewer_b_review_id",
    "adjudicated_label",
    "adjudicated_confidence",
    "adjudication_notes",
    "adjudicator",
    "adjudication_date",
    "adjudication_timestamp",
    "adjudication_id",
    "dataset_version",
]
ADJUDICATION_HISTORY_FIELDS = ADJUDICATION_FIELDS + [
    "record_action",
    "superseded_by_adjudication_id",
    "superseded_at",
]

VALID_LABELS = {"0", "1"}
VALID_CONFIDENCE_VALUES = {"high", "medium", "low"}
VALID_REVIEW_STATUSES = {"pending", "reviewed"}
VALID_DISAGREEMENT_VALUES = {"", "none", "agreed", "disputed"}
VALID_ADJUDICATION_VALUES = {"", "not_needed", "pending", "adjudicated"}
APPROVED_REVIEW_STATUSES = {"approved", "frozen", "complete", "human_review_complete"}

REVIEWER_SLOTS = ("reviewer_a", "reviewer_b")
REVIEWS_DIRNAME = "reviews"
DEFAULT_REVIEWER_FILES = {
    "reviewer_a": f"{REVIEWS_DIRNAME}/reviewer_a.csv",
    "reviewer_b": f"{REVIEWS_DIRNAME}/reviewer_b.csv",
}
DEFAULT_AGREEMENT_REPORT = f"{REVIEWS_DIRNAME}/agreement_report.json"
DEFAULT_ADJUDICATION_FILE = f"{REVIEWS_DIRNAME}/adjudication.csv"

_PENDING_BLANK_COLUMNS = (
    "label",
    "reviewer",
    "review_date",
    "review_timestamp",
    "notes",
    "confidence",
    "disagreement_status",
    "adjudication_status",
    "review_id",
)
_CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}


def min_confidence(conf_a: str, conf_b: str) -> str:
    """Return the lower confidence level between two valid confidence enums."""
    if conf_a not in _CONFIDENCE_RANK or conf_b not in _CONFIDENCE_RANK:
        raise ValueError("confidence values must be one of high, medium, low")
    return conf_a if _CONFIDENCE_RANK[conf_a] <= _CONFIDENCE_RANK[conf_b] else conf_b


def atomic_write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    """Write CSV atomically using a temporary sibling file and rename."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def atomic_write_json(path: Path, payload: dict) -> None:
    """Write formatted JSON atomically using a temporary sibling file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def file_sha256(path: Path) -> str:
    """Return lowercase hexadecimal SHA-256 digest of a file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resolve_safe_relative_path(data_dir: Path, rel_path: str) -> Path:
    """Resolve a dataset-relative path and reject directory traversal."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("declared relative path must be a non-empty string")
    candidate = Path(rel_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"path must remain inside dataset directory: {rel_path!r}")
    root = Path(data_dir).resolve()
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path escapes dataset directory: {rel_path!r}") from exc
    return resolved


def reviewer_slot_paths(data_dir: Path, slot: str) -> tuple[Path, Path]:
    """Return (active_csv_path, history_csv_path) for an independent reviewer slot."""
    if slot not in REVIEWER_SLOTS:
        raise ValueError(f"reviewer slot must be one of {REVIEWER_SLOTS}, got {slot!r}")
    reviews_dir = Path(data_dir) / REVIEWS_DIRNAME
    return reviews_dir / f"{slot}.csv", reviews_dir / f"{slot}_history.csv"


def resolve_dual_review_paths(
    data_dir: Path,
    review_status: dict | None = None,
) -> dict[str, Path]:
    """Resolve reviewer A/B, agreement report, and adjudication paths inside data_dir."""
    data_dir = Path(data_dir)
    declared = (
        review_status.get("dual_review_files", {})
        if isinstance(review_status, dict) and isinstance(review_status.get("dual_review_files"), dict)
        else {}
    )
    rel_map = {
        "reviewer_a": declared.get("reviewer_a") or DEFAULT_REVIEWER_FILES["reviewer_a"],
        "reviewer_b": declared.get("reviewer_b") or DEFAULT_REVIEWER_FILES["reviewer_b"],
        "agreement_report": declared.get("agreement_report") or DEFAULT_AGREEMENT_REPORT,
        "adjudication": declared.get("adjudication") or DEFAULT_ADJUDICATION_FILE,
    }
    return {key: resolve_safe_relative_path(data_dir, rel) for key, rel in rel_map.items()}


def is_valid_iso_date(value: str) -> bool:
    """Check strict YYYY-MM-DD calendar date formatting."""
    if not isinstance(value, str) or not value:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def is_valid_iso_timestamp(value: str) -> bool:
    """Check ISO-8601 date-time timestamp including time and UTC/timezone offset."""
    if not isinstance(value, str) or "T" not in value:
        return False
    if not (value.endswith("Z") or "+" in value.split("T", 1)[1] or "-" in value.split("T", 1)[1]):
        return False
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return False
    return parsed.tzinfo is not None


def expected_pair_list(postings: list[dict], profiles: dict[str, str]) -> list[tuple[str, str]]:
    """Return deterministically sorted (posting_id, cv_id) inventory."""
    return sorted((posting["id"], cv_id) for posting in postings for cv_id in profiles)


def load_dataset_source(data_dir: Path) -> dict:
    """Load only dataset inputs needed for blind review/agreement without reading labels or scores."""
    data_dir = Path(data_dir)
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    postings = json.loads((data_dir / "postings.json").read_text(encoding="utf-8"))
    posting_map = {posting["id"]: posting for posting in postings}
    profiles = {
        path.stem: path.read_text(encoding="utf-8")
        for path in sorted((data_dir / "cvs").glob("*.txt"))
    }
    version = manifest["dataset_version"]
    schema_version = str(manifest.get("schema_version") or "1.0")
    as_of = resolve_experience_reference_date(data_dir, manifest)
    labeling = manifest.get("labeling", {}) if isinstance(manifest.get("labeling"), dict) else {}
    min_reviewers = labeling.get("min_independent_reviewers", 1)
    is_schema_v2 = schema_version == "2.0" or (isinstance(min_reviewers, int) and min_reviewers >= 2)
    return {
        "data_dir": data_dir,
        "manifest": manifest,
        "postings": postings,
        "posting_map": posting_map,
        "profiles": profiles,
        "expected_pairs": expected_pair_list(postings, profiles),
        "version": version,
        "schema_version": schema_version,
        "as_of": as_of,
        "is_schema_v2": is_schema_v2,
    }


def validate_schema_v2_row(
    row: dict,
    expected_version: str,
    *,
    mode: str = "independent",
) -> list[str]:
    """Strictly validate one Schema 2.0 CSV row without silently coercing invalid values."""
    errors: list[str] = []
    pair = (row.get("posting_id", ""), row.get("cv_id", ""))

    version = row.get("dataset_version", "")
    if version != expected_version:
        errors.append(
            f"pair {pair} has missing or mismatched dataset_version {version!r} (expected {expected_version!r})"
        )

    status = row.get("review_status", "")
    label = row.get("label", "")
    reviewer = row.get("reviewer", "")
    review_date = row.get("review_date", "")
    review_timestamp = row.get("review_timestamp", "")
    notes = row.get("notes", "")
    confidence = row.get("confidence", "")
    disagreement_status = row.get("disagreement_status", "")
    adjudication_status = row.get("adjudication_status", "")
    review_id = row.get("review_id", "")

    if status == "pending":
        if any(row.get(col, "") != "" for col in _PENDING_BLANK_COLUMNS):
            errors.append(f"pending pair {pair} contains review data; mark it reviewed only after human review")
        return errors

    if status != "reviewed":
        errors.append(f"pair {pair} has invalid review_status {status!r}; expected 'pending' or 'reviewed'")
        return errors

    if label not in VALID_LABELS:
        errors.append(f"reviewed pair {pair} has invalid binary label {label!r}; expected '0' or '1'")
    if confidence not in VALID_CONFIDENCE_VALUES:
        errors.append(
            f"reviewed pair {pair} has invalid confidence {confidence!r}; "
            f"expected one of {sorted(VALID_CONFIDENCE_VALUES)}"
        )
    if not reviewer or reviewer != reviewer.strip():
        errors.append(f"reviewed pair {pair} is missing valid non-blank reviewer metadata")
    if not notes.strip():
        errors.append(f"reviewed pair {pair} is missing a non-empty evidence rationale")
    if not is_valid_iso_date(review_date):
        errors.append(f"reviewed pair {pair} has invalid ISO review_date {review_date!r} (expected YYYY-MM-DD)")
    if not is_valid_iso_timestamp(review_timestamp):
        errors.append(
            f"reviewed pair {pair} has invalid ISO review_timestamp {review_timestamp!r} "
            "(expected YYYY-MM-DDTHH:MM:SSZ or explicit offset)"
        )
    if not review_id or review_id != review_id.strip():
        errors.append(f"reviewed pair {pair} is missing valid non-empty review_id")
    if disagreement_status not in VALID_DISAGREEMENT_VALUES:
        errors.append(f"reviewed pair {pair} has invalid disagreement_status {disagreement_status!r}")
    elif mode == "independent" and disagreement_status not in {"", "none"}:
        errors.append(
            f"independent submission pair {pair} cannot set disagreement_status={disagreement_status!r}"
        )
    if adjudication_status not in VALID_ADJUDICATION_VALUES:
        errors.append(f"reviewed pair {pair} has invalid adjudication_status {adjudication_status!r}")
    elif mode == "independent" and adjudication_status not in {"", "not_needed"}:
        errors.append(
            f"independent submission pair {pair} cannot set adjudication_status={adjudication_status!r}"
        )
    return errors


def validate_reviewer_submission(
    path: Path,
    expected_pairs: set[tuple[str, str]],
    expected_version: str,
    *,
    slot_label: str = "reviewer",
) -> dict:
    """Validate an independent Schema 2.0 reviewer CSV for schema, provenance, and completeness."""
    path = Path(path)
    result = {
        "exists": path.exists(),
        "path": str(path),
        "sha256": None,
        "errors": [],
        "warnings": [],
        "complete": False,
        "reviewer_id": None,
        "reviewer_ids": [],
        "row_count": 0,
        "reviewed_count": 0,
        "pending_count": 0,
        "missing_pairs": sorted(expected_pairs),
        "duplicate_pairs": [],
        "unknown_pairs": [],
        "rows_by_pair": {},
        "all_rows": [],
    }
    if not path.is_file():
        result["warnings"].append(f"{slot_label} submission not found: {path.name}")
        return result

    result["sha256"] = file_sha256(path)
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != SCHEMA_V2_FIELDS:
                result["errors"].append(
                    f"{slot_label} file {path.name} does not match Schema 2.0 header"
                )
                return result
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        result["errors"].append(f"cannot read {slot_label} file {path.name}: {exc}")
        return result

    result["row_count"] = len(rows)
    result["all_rows"] = rows

    seen_pairs: dict[tuple[str, str], int] = {}
    duplicate_pairs: set[tuple[str, str]] = set()
    unknown_pairs: set[tuple[str, str]] = set()
    review_ids_seen: set[str] = set()
    reviewer_ids_seen: set[str] = set()
    rows_by_pair: dict[tuple[str, str], dict] = {}
    reviewed_count = 0
    pending_count = 0

    for row in rows:
        if None in row or any(val is None for val in row.values()):
            result["errors"].append(f"{slot_label} file {path.name} contains malformed CSV column count")
            continue
        pair = (row.get("posting_id", ""), row.get("cv_id", ""))
        if pair != (pair[0].strip(), pair[1].strip()):
            result["errors"].append(f"{slot_label} pair {pair} contains surrounding whitespace")
        seen_pairs[pair] = seen_pairs.get(pair, 0) + 1
        if seen_pairs[pair] > 1:
            duplicate_pairs.add(pair)
        if pair not in expected_pairs:
            unknown_pairs.add(pair)

        row_errors = validate_schema_v2_row(row, expected_version, mode="independent")
        for err in row_errors:
            result["errors"].append(f"{slot_label}: {err}")

        status = row.get("review_status", "")
        if status == "reviewed":
            reviewed_count += 1
            reviewer = row.get("reviewer", "")
            if reviewer and reviewer == reviewer.strip():
                reviewer_ids_seen.add(reviewer)
            rev_id = row.get("review_id", "")
            if rev_id:
                if rev_id in review_ids_seen:
                    result["errors"].append(f"{slot_label}: duplicate review_id {rev_id!r}")
                review_ids_seen.add(rev_id)
            if not row_errors and pair in expected_pairs and pair not in duplicate_pairs:
                rows_by_pair[pair] = row
        elif status == "pending":
            pending_count += 1

    if duplicate_pairs:
        sorted_dups = sorted(duplicate_pairs)
        result["duplicate_pairs"] = sorted_dups
        result["errors"].append(
            f"{slot_label} file contains duplicate pair records: {sorted_dups[:5]}"
        )
    if unknown_pairs:
        sorted_unknown = sorted(unknown_pairs)
        result["unknown_pairs"] = sorted_unknown
        result["errors"].append(
            f"{slot_label} file references unknown pairs: {sorted_unknown[:5]}"
        )

    missing_pairs = sorted(expected_pairs - set(seen_pairs))
    result["missing_pairs"] = missing_pairs
    if missing_pairs:
        result["errors"].append(
            f"{slot_label} file is missing {len(missing_pairs)} expected pair(s)"
        )

    sorted_reviewers = sorted(reviewer_ids_seen)
    result["reviewer_ids"] = sorted_reviewers
    if len(sorted_reviewers) > 1:
        result["errors"].append(
            f"{slot_label} file mixes multiple reviewer identities: {sorted_reviewers}"
        )
    elif len(sorted_reviewers) == 1:
        result["reviewer_id"] = sorted_reviewers[0]

    result["reviewed_count"] = reviewed_count
    result["pending_count"] = pending_count
    result["rows_by_pair"] = rows_by_pair

    if pending_count > 0:
        result["warnings"].append(f"{slot_label} still has {pending_count} pending pair(s)")

    result["complete"] = (
        not result["errors"]
        and not missing_pairs
        and pending_count == 0
        and reviewed_count == len(expected_pairs)
        and len(rows_by_pair) == len(expected_pairs)
        and result["reviewer_id"] is not None
    )
    return result


def validate_adjudication_records(
    path: Path,
    rows_a: dict[tuple[str, str], dict],
    rows_b: dict[tuple[str, str], dict],
    expected_version: str,
) -> dict:
    """Validate explicit adjudication records against current independent reviewer submissions."""
    path = Path(path)
    disagreed_pairs = sorted(
        pair
        for pair in rows_a
        if pair in rows_b and rows_a[pair]["label"] != rows_b[pair]["label"]
    )
    disagreed_set = set(disagreed_pairs)
    result = {
        "exists": path.exists(),
        "path": str(path),
        "disagreement_count": len(disagreed_pairs),
        "disagreed_pairs": disagreed_pairs,
        "adjudicated_count": 0,
        "unresolved_pairs": list(disagreed_pairs),
        "errors": [],
        "warnings": [],
        "records_by_pair": {},
        "complete": False,
    }

    if not disagreed_pairs:
        if not path.exists():
            result["complete"] = True
            return result
        try:
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames != ADJUDICATION_FIELDS:
                    result["errors"].append(
                        f"adjudication file {path.name} has unexpected header"
                    )
                    return result
                extra_rows = list(reader)
            if extra_rows:
                result["errors"].append(
                    f"adjudication file {path.name} contains {len(extra_rows)} record(s) even though zero disagreements exist"
                )
                return result
        except (OSError, csv.Error) as exc:
            result["errors"].append(f"cannot read adjudication file {path.name}: {exc}")
            return result
        result["complete"] = True
        return result

    if not path.is_file():
        result["warnings"].append(
            f"{len(disagreed_pairs)} disagreement pair(s) await explicit human adjudication"
        )
        return result

    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != ADJUDICATION_FIELDS:
                result["errors"].append(f"adjudication file {path.name} does not match required header")
                return result
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        result["errors"].append(f"cannot read adjudication file {path.name}: {exc}")
        return result

    seen_pairs: dict[tuple[str, str], int] = {}
    adj_ids: set[str] = set()
    records_by_pair: dict[tuple[str, str], dict] = {}

    for row in rows:
        if None in row or any(val is None for val in row.values()):
            result["errors"].append(f"adjudication file {path.name} contains malformed CSV column count")
            continue
        pair = (row.get("posting_id", ""), row.get("cv_id", ""))
        seen_pairs[pair] = seen_pairs.get(pair, 0) + 1
        if seen_pairs[pair] > 1:
            result["errors"].append(f"duplicate adjudication record for pair {pair}")
            continue
        if pair not in disagreed_set:
            result["errors"].append(
                f"adjudication record references pair {pair} which is not an active disagreement"
            )
            continue

        row_errs: list[str] = []
        if row.get("dataset_version", "") != expected_version:
            row_errs.append(f"mismatched dataset_version {row.get('dataset_version')!r}")
        row_a = rows_a[pair]
        row_b = rows_b[pair]
        expected_provenance = {
            "reviewer_a_id": row_a["reviewer"],
            "reviewer_a_label": row_a["label"],
            "reviewer_a_confidence": row_a["confidence"],
            "reviewer_a_review_id": row_a["review_id"],
            "reviewer_b_id": row_b["reviewer"],
            "reviewer_b_label": row_b["label"],
            "reviewer_b_confidence": row_b["confidence"],
            "reviewer_b_review_id": row_b["review_id"],
        }
        for field_name, exp_val in expected_provenance.items():
            if row.get(field_name, "") != exp_val:
                row_errs.append(
                    f"stale or mismatched provenance {field_name}={row.get(field_name)!r} (expected {exp_val!r})"
                )

        if row.get("adjudicated_label", "") not in VALID_LABELS:
            row_errs.append(f"invalid adjudicated_label {row.get('adjudicated_label')!r}")
        if row.get("adjudicated_confidence", "") not in VALID_CONFIDENCE_VALUES:
            row_errs.append(f"invalid adjudicated_confidence {row.get('adjudicated_confidence')!r}")
        if not row.get("adjudication_notes", "").strip():
            row_errs.append("missing non-empty adjudication_notes")
        adjudicator = row.get("adjudicator", "")
        if not adjudicator or adjudicator != adjudicator.strip():
            row_errs.append("missing valid non-blank adjudicator")
        if not is_valid_iso_date(row.get("adjudication_date", "")):
            row_errs.append(f"invalid ISO adjudication_date {row.get('adjudication_date')!r}")
        if not is_valid_iso_timestamp(row.get("adjudication_timestamp", "")):
            row_errs.append(f"invalid ISO adjudication_timestamp {row.get('adjudication_timestamp')!r}")
        adj_id = row.get("adjudication_id", "")
        if not adj_id or adj_id != adj_id.strip():
            row_errs.append("missing non-empty adjudication_id")
        elif adj_id in adj_ids:
            row_errs.append(f"duplicate adjudication_id {adj_id!r}")
        adj_ids.add(adj_id)

        if row_errs:
            result["errors"].append(f"adjudication {pair}: " + "; ".join(row_errs))
        else:
            records_by_pair[pair] = row

    unresolved = [pair for pair in disagreed_pairs if pair not in records_by_pair]
    result["records_by_pair"] = records_by_pair
    result["adjudicated_count"] = len(records_by_pair)
    result["unresolved_pairs"] = unresolved
    if unresolved and not result["errors"]:
        result["warnings"].append(
            f"{len(unresolved)} disagreement pair(s) still await explicit adjudication"
        )
    result["complete"] = not result["errors"] and len(unresolved) == 0
    return result
