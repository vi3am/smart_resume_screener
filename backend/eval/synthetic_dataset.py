"""Structural, human-review, and evaluation-readiness checks for synthetic data."""
import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from app.services.fields import _RANGE_RE, _experience_lines, _months
from eval.config import AS_OF
from eval.dataset import resolve_experience_reference_date, select_review_filenames
from eval.dual_review import (
    APPROVED_REVIEW_STATUSES,
    VALID_ADJUDICATION_VALUES,
    VALID_CONFIDENCE_VALUES,
    VALID_DISAGREEMENT_VALUES,
    is_valid_iso_timestamp,
    resolve_dual_review_paths,
    validate_adjudication_records,
    validate_reviewer_submission,
)
from eval.fingerprint import dataset_fingerprint
from eval.pii import find_pii

REQUIRED_REVIEW_COLUMNS = {
    "posting_id", "cv_id", "label", "notes", "reviewer", "review_status",
    "review_date", "dataset_version",
}
FRESH_REVIEW_COLUMNS = REQUIRED_REVIEW_COLUMNS | {"review_id"}
EXTENDED_REVIEW_COLUMNS = FRESH_REVIEW_COLUMNS | {
    "review_timestamp",
    "confidence",
    "disagreement_status",
    "adjudication_status",
}
MIN_JOBS = 5
MIN_PROFILES = 30
MIN_YEAR = 1970


def _resolve_declared_review_files(
    data_dir: Path,
    manifest: dict | None = None,
    review_file: str | None = None,
    review_status_file: str | None = None,
) -> tuple[str, str]:
    selected_review, selected_status, _, _ = select_review_filenames(
        data_dir,
        manifest=manifest,
        review_file=review_file,
        review_status_file=review_status_file,
        default_synthetic_review="labels.csv",
    )
    return selected_review, selected_status


def _match_start_and_end(
    match: re.Match[str],
) -> tuple[int, int, int | None]:
    """Extract start year, start month-index, and optional numeric end month-index."""
    if match["y_same"]:
        y1 = int(match["y_same"])
        return y1, _months(y1, match["m1_same"]), _months(y1, match["m2_same"])

    if match["y1_num"]:
        y1 = int(match["y1_num"])
        start = y1 * 12 + int(match["m1_num"])
    elif match["y1_iso"]:
        y1 = int(match["y1_iso"])
        start = y1 * 12 + int(match["m1_iso"])
    else:
        y1 = int(match["y1"])
        start = _months(y1, match["m1"])

    if match["y2_num"]:
        end: int | None = int(match["y2_num"]) * 12 + int(match["m2_num"])
    elif match["y2_iso"]:
        end = int(match["y2_iso"]) * 12 + int(match["m2_iso"])
    else:
        end_raw = match["y2"].lower()
        end = _months(int(end_raw), match["m2"]) if end_raw.isdigit() else None
    return y1, start, end


def check_cv_dates(text: str, as_of: date = AS_OF) -> list[str]:
    """Validate chronological consistency of experience date ranges against as_of."""
    errors: list[str] = []
    now = as_of.year * 12 + as_of.month
    for line in _experience_lines(text.splitlines()):
        for match in _RANGE_RE.finditer(line):
            y1, start, end = _match_start_and_end(match)
            if y1 < MIN_YEAR:
                errors.append(f"experience start year {y1} precedes {MIN_YEAR}: {match.group(0)!r}")
            if start >= now:
                errors.append(
                    f"experience start date {match.group(0)!r} is in the future relative to {as_of.isoformat()}"
                )
            if end is not None:
                if end <= start:
                    errors.append(f"experience date range end precedes or equals start: {match.group(0)!r}")
                elif end > now:
                    errors.append(
                        f"experience end date {match.group(0)!r} exceeds fixed reference date {as_of.isoformat()}"
                    )
    return errors


def fingerprint(
    data_dir: Path,
    review_file: str | None = None,
    review_status_file: str | None = None,
) -> str:
    """Hash selected dataset and review inputs without emitting their contents."""
    resolved_review, resolved_status = _resolve_declared_review_files(
        data_dir, None, review_file, review_status_file
    )
    return dataset_fingerprint(data_dir, resolved_review, resolved_status)


def _validate_manifest_integrity(
    data_dir: Path,
    manifest: dict,
    postings: dict[str, dict],
    profiles: dict[str, str],
    expected_pair_count: int,
    errors: list[str],
) -> None:
    """Verify manifest counts, cv_files inventory, and per-file SHA-256 hashes when declared."""
    if "job_count" in manifest and manifest["job_count"] != len(postings):
        errors.append(f"manifest job_count ({manifest['job_count']}) does not match postings ({len(postings)})")
    if "profile_count" in manifest and manifest["profile_count"] != len(profiles):
        errors.append(
            f"manifest profile_count ({manifest['profile_count']}) does not match resumes ({len(profiles)})"
        )
    if "pair_count" in manifest and manifest["pair_count"] != expected_pair_count:
        errors.append(
            f"manifest pair_count ({manifest['pair_count']}) does not match expected pairs ({expected_pair_count})"
        )
    if "cv_files" in manifest:
        declared_cv_files = manifest["cv_files"]
        expected_cv_files = [f"cvs/{cid}.txt" for cid in sorted(profiles)]
        if len(declared_cv_files) != len(set(declared_cv_files)) or sorted(declared_cv_files) != expected_cv_files:
            errors.append("manifest cv_files list does not match active cvs/*.txt files")
    if "file_hashes" in manifest:
        file_hashes = manifest["file_hashes"]
        if not isinstance(file_hashes, dict) or not file_hashes:
            errors.append("manifest file_hashes must be a non-empty mapping")
            return
        for rel_path, expected_digest in file_hashes.items():
            target = data_dir / rel_path
            if not target.is_file():
                errors.append(f"manifest file_hashes references missing file: {rel_path}")
                continue
            actual_digest = hashlib.sha256(target.read_bytes()).hexdigest()
            if actual_digest != expected_digest:
                errors.append(f"SHA-256 mismatch for {rel_path}")
        for cid in sorted(profiles):
            cv_rel = f"cvs/{cid}.txt"
            if cv_rel not in file_hashes:
                errors.append(f"manifest file_hashes is missing {cv_rel}")
    if "postings_freeze" in manifest:
        freeze = manifest["postings_freeze"]
        if not isinstance(freeze, dict) or freeze.get("frozen") is not True:
            errors.append("manifest postings_freeze must mark frozen=true")
        else:
            if freeze.get("job_count") != len(postings):
                errors.append(
                    f"manifest postings_freeze job_count ({freeze.get('job_count')}) "
                    f"does not match postings ({len(postings)})"
                )
            postings_path = data_dir / freeze.get("postings_file", "postings.json")
            if not postings_path.is_file():
                errors.append("manifest postings_freeze references missing postings file")
            else:
                actual_postings_sha = hashlib.sha256(postings_path.read_bytes()).hexdigest()
                if actual_postings_sha != freeze.get("postings_sha256"):
                    errors.append("frozen postings.json SHA-256 mismatch against manifest postings_freeze")


def _validate_agreement_artifact(
    agreement_path: Path,
    dataset_version: str,
    expected_count: int,
    sub_a: dict,
    sub_b: dict,
    actual_disagreement_count: int | None,
    review_status: dict,
    errors: list[str],
    warnings: list[str],
) -> bool:
    """Validate inter-rater agreement report presence, freshness, and consistency."""
    claimed_computed = review_status.get("agreement_computed") is True
    if not agreement_path.is_file():
        warnings.append(f"inter-rater agreement report missing: {agreement_path.name}")
        if claimed_computed:
            errors.append(
                f"review_status declares agreement_computed=true, but {agreement_path.name} is missing"
            )
        return False

    try:
        report = json.loads(agreement_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        errors.append(f"cannot read agreement report {agreement_path.name}: {exc.__class__.__name__}")
        return False

    if not isinstance(report, dict):
        errors.append(f"agreement report {agreement_path.name} must be a JSON object")
        return False

    issues: list[str] = []
    if report.get("agreement_complete") is not True:
        issues.append("agreement_complete is not true")
    if report.get("dataset_version") != dataset_version:
        issues.append("dataset_version mismatch")
    if report.get("expected_pair_count") != expected_count:
        issues.append("expected_pair_count mismatch")
    if report.get("overall", {}).get("valid_overlapping_pairs") != expected_count:
        issues.append("valid_overlapping_pairs does not cover full pair inventory")
    if not sub_a["sha256"] or report.get("reviewer_a_sha256") != sub_a["sha256"]:
        issues.append("reviewer_a SHA-256 mismatch (report is stale or mismatched)")
    if not sub_b["sha256"] or report.get("reviewer_b_sha256") != sub_b["sha256"]:
        issues.append("reviewer_b SHA-256 mismatch (report is stale or mismatched)")
    if not sub_a["reviewer_id"] or report.get("reviewer_a_id") != sub_a["reviewer_id"]:
        issues.append("reviewer_a_id mismatch")
    if not sub_b["reviewer_id"] or report.get("reviewer_b_id") != sub_b["reviewer_id"]:
        issues.append("reviewer_b_id mismatch")
    if actual_disagreement_count is not None:
        if len(report.get("disagreements", [])) != actual_disagreement_count:
            issues.append("disagreement pair count does not match independent submissions")
        if report.get("overall", {}).get("disagreements") != actual_disagreement_count:
            issues.append("overall disagreement count does not match independent submissions")

    if issues:
        errors.append(
            f"agreement report {agreement_path.name} failed verification: " + "; ".join(issues)
        )
        return False
    return True


def _validate_consolidated_against_dual(
    consolidated_rows: list[dict],
    expected_pairs: set[tuple[str, str]],
    sub_a: dict,
    sub_b: dict,
    adj_records: dict[tuple[str, str], dict],
    errors: list[str],
) -> bool:
    """Verify consolidated Schema 2.0 rows preserve exact agreed and adjudicated decisions."""
    by_pair = {(r.get("posting_id", ""), r.get("cv_id", "")): r for r in consolidated_rows}
    if len(by_pair) != len(consolidated_rows) or set(by_pair) != expected_pairs:
        return False

    rows_a = sub_a["rows_by_pair"]
    rows_b = sub_b["rows_by_pair"]
    reviewed_rows = 0
    consistent = True
    for pair in sorted(expected_pairs):
        cons = by_pair[pair]
        if cons.get("review_status") != "reviewed":
            consistent = False
            continue
        reviewed_rows += 1
        row_a = rows_a[pair]
        row_b = rows_b[pair]
        if row_a["label"] == row_b["label"]:
            if (
                cons.get("label") != row_a["label"]
                or cons.get("disagreement_status") != "agreed"
                or cons.get("adjudication_status") != "not_needed"
            ):
                errors.append(
                    f"consolidated pair {pair} disagrees with agreed label/status from Reviewer A & B"
                )
                consistent = False
        else:
            adj = adj_records.get(pair)
            if adj is None:
                errors.append(
                    f"consolidated pair {pair} is marked reviewed despite lacking valid adjudication"
                )
                consistent = False
            elif (
                cons.get("label") != adj["adjudicated_label"]
                or cons.get("disagreement_status") != "disputed"
                or cons.get("adjudication_status") != "adjudicated"
            ):
                errors.append(
                    f"consolidated pair {pair} does not match adjudicated label/status provenance"
                )
                consistent = False
    return consistent and reviewed_rows == len(expected_pairs)


def _validate_dual_review_readiness(
    data_dir: Path,
    dataset_version: str,
    expected_pairs: set[tuple[str, str]],
    consolidated_rows: list[dict],
    review_status: dict,
    min_required_reviewers: int,
    errors: list[str],
    warnings: list[str],
) -> tuple[dict, set[str]]:
    """Enforce isolated Reviewer A/B completeness, agreement, adjudication, and provenance gates."""
    try:
        paths = resolve_dual_review_paths(data_dir, review_status)
    except ValueError as exc:
        errors.append(f"invalid dual_review_files configuration: {exc}")
        return {
            "reviewer_a_reviewed": 0,
            "reviewer_b_reviewed": 0,
            "reviewer_a_complete": False,
            "reviewer_b_complete": False,
            "distinct_reviewers": False,
            "agreement_report_valid": False,
            "disagreement_count": None,
            "unresolved_disagreements": None,
            "adjudication_complete": False,
            "consolidated_consistent": False,
            "dual_review_ready": False,
        }, set()

    sub_a = validate_reviewer_submission(
        paths["reviewer_a"], expected_pairs, dataset_version, slot_label="reviewer_a"
    )
    sub_b = validate_reviewer_submission(
        paths["reviewer_b"], expected_pairs, dataset_version, slot_label="reviewer_b"
    )
    errors.extend(sub_a["errors"])
    errors.extend(sub_b["errors"])
    warnings.extend(sub_a["warnings"])
    warnings.extend(sub_b["warnings"])

    independent_ids: list[str] = []
    seen_casefold: set[str] = set()
    for candidate in (sub_a["reviewer_id"], sub_b["reviewer_id"]):
        if candidate and candidate.casefold() not in seen_casefold:
            independent_ids.append(candidate)
            seen_casefold.add(candidate.casefold())

    distinct_reviewers = bool(
        sub_a["reviewer_id"]
        and sub_b["reviewer_id"]
        and sub_a["reviewer_id"].casefold() != sub_b["reviewer_id"].casefold()
    )
    if (
        sub_a["reviewer_id"]
        and sub_b["reviewer_id"]
        and sub_a["reviewer_id"].casefold() == sub_b["reviewer_id"].casefold()
    ):
        errors.append(
            f"independent reviewer submissions share identical identity ({sub_a['reviewer_id']!r}); "
            "distinct human reviewers are required"
        )

    both_complete = sub_a["complete"] and sub_b["complete"] and distinct_reviewers
    actual_disagreement_count = (
        sum(
            1
            for pair in expected_pairs
            if sub_a["rows_by_pair"][pair]["label"] != sub_b["rows_by_pair"][pair]["label"]
        )
        if both_complete
        else None
    )

    agreement_report_valid = _validate_agreement_artifact(
        paths["agreement_report"],
        dataset_version,
        len(expected_pairs),
        sub_a,
        sub_b,
        actual_disagreement_count,
        review_status,
        errors,
        warnings,
    )

    if (
        both_complete
        and review_status.get("disagreements_identified") is not None
        and review_status.get("disagreements_identified") != actual_disagreement_count
    ):
        errors.append(
            f"review_status disagreements_identified ({review_status.get('disagreements_identified')!r}) "
            f"does not match independent submissions ({actual_disagreement_count})"
        )

    if both_complete:
        adj_res = validate_adjudication_records(
            paths["adjudication"], sub_a["rows_by_pair"], sub_b["rows_by_pair"], dataset_version
        )
        errors.extend(adj_res["errors"])
        warnings.extend(adj_res["warnings"])
        if review_status.get("adjudication_complete") is True and not adj_res["complete"]:
            errors.append(
                "review_status declares adjudication_complete=true, but unresolved or invalid disagreements remain"
            )
    else:
        adj_res = {
            "disagreement_count": None,
            "unresolved_pairs": [],
            "complete": False,
            "records_by_pair": {},
        }
        if review_status.get("adjudication_complete") is True:
            errors.append(
                "review_status declares adjudication_complete=true before both independent submissions are complete"
            )

    consolidated_consistent = (
        _validate_consolidated_against_dual(
            consolidated_rows,
            expected_pairs,
            sub_a,
            sub_b,
            adj_res["records_by_pair"],
            errors,
        )
        if both_complete
        else False
    )

    approved_status = review_status.get("status") in APPROVED_REVIEW_STATUSES
    if not approved_status:
        warnings.append(
            f"review_status status is {review_status.get('status')!r}, not an approved/frozen state"
        )

    prov = review_status.get("label_provenance_record")
    has_provenance_record = (
        isinstance(prov, dict) and len(prov) > 0
    ) or (
        isinstance(prov, str) and bool(prov.strip())
    )
    if not has_provenance_record:
        warnings.append("label_provenance_record is missing from review_status")

    declared_reviewers = review_status.get("independent_reviewers")
    reviewers_list_valid = (
        isinstance(declared_reviewers, list)
        and all(isinstance(item, str) and item.strip() for item in declared_reviewers)
        and len({item.strip().casefold() for item in declared_reviewers}) >= min_required_reviewers
        and ({item.strip().casefold() for item in declared_reviewers} == seen_casefold if both_complete else False)
    )
    if declared_reviewers is not None and both_complete and not reviewers_list_valid:
        warnings.append("review_status independent_reviewers does not match independent submission identities")

    completed_declared = review_status.get("independent_reviews_completed")
    reviews_completed_valid = (
        isinstance(completed_declared, int)
        and not isinstance(completed_declared, bool)
        and completed_declared >= min_required_reviewers
        if completed_declared is not None
        else both_complete
    )

    dual_review_ready = (
        both_complete
        and len(independent_ids) >= min_required_reviewers
        and agreement_report_valid
        and adj_res["complete"]
        and consolidated_consistent
        and approved_status
        and has_provenance_record
        and (reviewers_list_valid if "independent_reviewers" in review_status else True)
        and reviews_completed_valid
        and review_status.get("agreement_computed") is True
        and review_status.get("adjudication_complete") is True
        and review_status.get("labels_frozen") is True
    )
    summary = {
        "reviewer_a_reviewed": sub_a["reviewed_count"],
        "reviewer_b_reviewed": sub_b["reviewed_count"],
        "reviewer_a_complete": sub_a["complete"],
        "reviewer_b_complete": sub_b["complete"],
        "distinct_reviewers": distinct_reviewers,
        "agreement_report_valid": agreement_report_valid,
        "disagreement_count": adj_res["disagreement_count"],
        "unresolved_disagreements": len(adj_res["unresolved_pairs"]),
        "adjudication_complete": adj_res["complete"],
        "consolidated_consistent": consolidated_consistent,
        "dual_review_ready": dual_review_ready,
    }
    return summary, set(independent_ids)


def validate_synthetic(
    data_dir: Path,
    review_file: str | None = None,
    review_status_file: str | None = None,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    def read_json(name, fallback):
        path = data_dir / name
        if not path.exists():
            errors.append(f"missing required file: {name}")
            return fallback
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            errors.append(f"cannot read {name}: {exc.__class__.__name__}")
            return fallback

    manifest = read_json("manifest.json", {})
    try:
        ref_date = resolve_experience_reference_date(data_dir, manifest)
    except ValueError as exc:
        errors.append(str(exc))
        ref_date = AS_OF
    review_file, review_status_file = _resolve_declared_review_files(
        data_dir, manifest, review_file, review_status_file
    )
    postings_list = read_json("postings.json", [])
    split = read_json("split.json", {})
    review_status = read_json(review_status_file, {})
    if not isinstance(postings_list, list):
        errors.append("postings.json must contain a list")
        postings_list = []

    job_ids = [p.get("id") for p in postings_list if isinstance(p, dict)]
    duplicate_jobs = sorted({item for item in job_ids if job_ids.count(item) > 1})
    if duplicate_jobs:
        errors.append(f"duplicate job IDs: {duplicate_jobs}")
    postings = {p.get("id"): p for p in postings_list if isinstance(p, dict) and p.get("id")}
    profiles = {}
    profile_dir = data_dir / "cvs"
    if not profile_dir.is_dir():
        errors.append("missing synthetic resume directory: cvs/")
    else:
        for profile_path in sorted(profile_dir.glob("*.txt")):
            profiles[profile_path.stem] = profile_path.read_text(encoding="utf-8")

    if len(postings) < MIN_JOBS:
        errors.append(f"expected at least {MIN_JOBS} distinct jobs; found {len(postings)}")
    if len(profiles) < MIN_PROFILES:
        errors.append(f"expected at least {MIN_PROFILES} distinct resumes; found {len(profiles)}")
    declared_profile_ids = manifest.get("profile_ids", [])
    duplicate_profile_ids = sorted({item for item in declared_profile_ids if declared_profile_ids.count(item) > 1})
    if duplicate_profile_ids:
        errors.append(f"duplicate synthetic profile IDs in manifest: {duplicate_profile_ids}")
    if declared_profile_ids and set(declared_profile_ids) != set(profiles):
        errors.append("manifest profile_ids do not match resume filenames")
    declared_job_ids = manifest.get("job_ids", [])
    duplicate_job_manifest_ids = sorted({item for item in declared_job_ids if declared_job_ids.count(item) > 1})
    if duplicate_job_manifest_ids:
        errors.append(f"duplicate job IDs in manifest: {duplicate_job_manifest_ids}")
    if declared_job_ids and set(declared_job_ids) != set(postings):
        errors.append("manifest job_ids do not match postings.json")
    if any(not re.fullmatch(r"SYN-\d{3}", cid) for cid in profiles):
        errors.append("every profile filename must use a unique SYN-NNN identifier")
    for pid, posting in postings.items():
        if not posting.get("synthetic"):
            errors.append(f"job {pid} is not marked synthetic")
        for key in ("title", "description", "required_skills", "min_years_experience", "min_education_level"):
            if key not in posting:
                errors.append(f"job {pid} is missing required field {key}")
    normalized = {}
    for cid, text in profiles.items():
        if not text.strip():
            errors.append(f"profile {cid} is empty")
        normalized_text = re.sub(r"\s+", " ", text).strip().casefold()
        normalized.setdefault(normalized_text, []).append(cid)
        pii_kinds = sorted({kind for kind, _ in find_pii(text)})
        if pii_kinds:
            errors.append(f"profile {cid} has possible personal data: {', '.join(pii_kinds)}")
        for date_err in check_cv_dates(text, as_of=ref_date):
            errors.append(f"profile {cid}: {date_err}")
    exact_duplicates = [ids for ids in normalized.values() if len(ids) > 1]
    if exact_duplicates:
        errors.append(f"resume profiles have duplicate normalized text: {exact_duplicates}")

    expected_pairs = {(pid, cid) for pid in postings for cid in profiles}
    _validate_manifest_integrity(
        data_dir, manifest, postings, profiles, len(expected_pairs), errors
    )

    extended_review = (
        manifest.get("schema_version") == "2.0"
        or review_file == "labels_review_template.csv"
    )
    fresh_review = review_file == "labels_owner_review_v2.csv"
    required_columns = (
        EXTENDED_REVIEW_COLUMNS
        if extended_review
        else (FRESH_REVIEW_COLUMNS if fresh_review else REQUIRED_REVIEW_COLUMNS)
    )

    rows = []
    labels_path = data_dir / review_file
    if not labels_path.exists():
        errors.append(f"missing required file: {review_file}")
    else:
        with labels_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            missing_columns = required_columns - set(reader.fieldnames or [])
            if missing_columns:
                errors.append(f"{review_file} is missing columns: {sorted(missing_columns)}")
            rows = list(reader)
    pairs = [(row.get("posting_id", "").strip(), row.get("cv_id", "").strip()) for row in rows]
    duplicate_pairs = sorted({pair for pair in pairs if pairs.count(pair) > 1})
    if duplicate_pairs:
        errors.append(f"duplicate job-resume pairs: {duplicate_pairs[:5]}")
    given_pairs = set(pairs)
    missing_pairs = expected_pairs - given_pairs
    unknown_pairs = given_pairs - expected_pairs
    if missing_pairs:
        errors.append(f"{len(missing_pairs)} job-resume combinations are missing")
    if unknown_pairs:
        errors.append(f"job-resume pairs reference unknown IDs: {sorted(unknown_pairs)[:5]}")
    if len(rows) < 150:
        errors.append(f"expected at least 150 pair rows; found {len(rows)}")

    reviewed = 0
    pending = 0
    reviewer_ids = set()
    review_ids = set()
    for row in rows:
        pair = (row.get("posting_id", "").strip(), row.get("cv_id", "").strip())
        if extended_review:
            label = row.get("label", "")
            status = row.get("review_status", "")
            rationale = row.get("notes", "").strip()
            reviewer = row.get("reviewer", "")
            review_date = row.get("review_date", "")
            review_timestamp = row.get("review_timestamp", "")
            confidence = row.get("confidence", "")
            disagreement_status = row.get("disagreement_status", "")
            adjudication_status = row.get("adjudication_status", "")
            review_id = row.get("review_id", "")
            version = row.get("dataset_version", "")
        else:
            label = row.get("label", "").strip()
            status = row.get("review_status", "").strip().casefold()
            rationale = row.get("notes", "").strip()
            reviewer = row.get("reviewer", "").strip()
            review_date = row.get("review_date", "").strip()
            review_timestamp = row.get("review_timestamp", "").strip()
            confidence = row.get("confidence", "").strip().casefold()
            disagreement_status = row.get("disagreement_status", "").strip().casefold()
            adjudication_status = row.get("adjudication_status", "").strip().casefold()
            review_id = row.get("review_id", "").strip()
            version = row.get("dataset_version", "").strip()

        if label and label not in {"0", "1"}:
            errors.append(f"pair {pair} has non-binary label {label!r}")
        if status == "reviewed":
            reviewed += 1
            if label not in {"0", "1"}:
                errors.append(f"reviewed pair {pair} must have label 0 or 1")
            if not rationale:
                errors.append(f"reviewed pair {pair} is missing a rationale")
            if not reviewer or reviewer != reviewer.strip():
                errors.append(f"reviewed pair {pair} is missing reviewer metadata")
            else:
                reviewer_ids.add(reviewer)
            if (fresh_review or extended_review) and (not review_id or review_id != review_id.strip()):
                errors.append(f"reviewed pair {pair} is missing review_id")
            if review_id:
                if review_id in review_ids:
                    errors.append(f"duplicate review_id {review_id!r}")
                review_ids.add(review_id)
            try:
                valid_date = date.fromisoformat(review_date).isoformat() == review_date
            except ValueError:
                valid_date = False
            if not valid_date:
                errors.append(f"reviewed pair {pair} is missing ISO review date YYYY-MM-DD")
            if extended_review:
                if not review_timestamp:
                    errors.append(f"reviewed pair {pair} is missing review_timestamp")
                elif not is_valid_iso_timestamp(review_timestamp):
                    errors.append(f"reviewed pair {pair} has invalid ISO review_timestamp")
                if confidence not in VALID_CONFIDENCE_VALUES:
                    errors.append(
                        f"reviewed pair {pair} confidence must be one of {sorted(VALID_CONFIDENCE_VALUES)}"
                    )
                if disagreement_status not in VALID_DISAGREEMENT_VALUES:
                    errors.append(f"reviewed pair {pair} has invalid disagreement_status {disagreement_status!r}")
                if adjudication_status not in VALID_ADJUDICATION_VALUES:
                    errors.append(f"reviewed pair {pair} has invalid adjudication_status {adjudication_status!r}")
        elif status == "pending":
            pending += 1
            if extended_review:
                has_data = any(
                    row.get(col, "") != ""
                    for col in (
                        "label", "notes", "reviewer", "review_date", "review_id",
                        "review_timestamp", "confidence", "disagreement_status", "adjudication_status",
                    )
                )
            else:
                has_data = any((label, rationale, reviewer, review_date, review_id))
            if has_data:
                errors.append(f"pending pair {pair} contains review data; mark it reviewed only after human review")
        else:
            errors.append(f"pair {pair} must have review_status pending or reviewed")
        if version != manifest.get("dataset_version"):
            errors.append(f"pair {pair} has missing or mismatched dataset_version")

    if len(rows) != len(expected_pairs):
        warnings.append(f"expected one row per pair ({len(expected_pairs)}); found {len(rows)} rows")

    if not manifest.get("dataset_version") or not manifest.get("source"):
        errors.append("manifest.json must declare dataset_version and source/provenance")
    if manifest.get("labeling", {}).get("final_labels_generated_by_agent") is not False:
        errors.append("manifest must confirm that final labels were not generated by the agent")
    if manifest.get("split_locked_before_tuning") is not True:
        errors.append("manifest must state that the job split was fixed before tuning")
    if (
        isinstance(review_status, dict)
        and "dataset_version" in review_status
        and review_status["dataset_version"] != manifest.get("dataset_version")
    ):
        errors.append(f"{review_status_file} dataset_version does not match manifest.json")
    if (
        isinstance(split, dict)
        and "dataset_version" in split
        and split["dataset_version"] != manifest.get("dataset_version")
    ):
        errors.append("split.json dataset_version does not match manifest.json")

    dev = split.get("dev", []) if isinstance(split, dict) else []
    test = split.get("test", []) if isinstance(split, dict) else []
    historical = set(manifest.get("historical_test_jobs_excluded", []))
    split_historical = set(split.get("historical_test_jobs_excluded", [])) if isinstance(split, dict) else set()
    if not dev or not test:
        errors.append("split must contain non-empty dev and test job lists")
    if len(dev) != len(set(dev)) or len(test) != len(set(test)):
        errors.append("split contains duplicate job IDs")
    if set(dev) & set(test):
        errors.append("job-level split leakage: a job appears in both dev and test")
    if set(dev) | set(test) != set(postings):
        errors.append("dev/test split must cover exactly all synthetic jobs")
    if set(test) & historical:
        errors.append("historical test job reused as fresh evidence: " + ", ".join(sorted(set(test) & historical)))
    if not historical:
        errors.append("manifest must list historical test jobs that are excluded from the new test split")
    elif split_historical != historical:
        errors.append("split and manifest historical-test exclusion lists do not match")
    if len(test) < 3:
        warnings.append("fewer than three test jobs; job-level generalization evidence will be very weak")

    min_required_reviewers = review_status.get(
        "min_required_reviewers",
        manifest.get("labeling", {}).get("min_independent_reviewers", 1),
    )
    dual_review_summary: dict | None = None
    effective_reviewer_ids = reviewer_ids
    dual_review_ready = True
    if min_required_reviewers >= 2:
        dual_review_summary, effective_reviewer_ids = _validate_dual_review_readiness(
            data_dir,
            str(manifest.get("dataset_version") or ""),
            expected_pairs,
            rows,
            review_status if isinstance(review_status, dict) else {},
            min_required_reviewers,
            errors,
            warnings,
        )
        dual_review_ready = dual_review_summary["dual_review_ready"]

    structural_ready = not errors
    human_review_complete = (
        structural_ready and pending == 0 and reviewed == len(expected_pairs)
    )
    human_review_attested = (
        human_review_complete
        and review_status.get("review_completion_confirmed") is True
        and review_status.get("label_blinding_confirmed") is True
    )
    reviewer_count_matches = review_status.get("reviewer_count") == len(effective_reviewer_ids)
    meets_min_reviewers = len(effective_reviewer_ids) >= min_required_reviewers
    multi_review_ready = meets_min_reviewers and (
        min_required_reviewers < 2
        or dual_review_ready
    )
    split_confirmed = (split.get("status") == "finalized") if isinstance(split, dict) and "status" in split else True
    historical_log = data_dir / "test_runs.log"
    test_evaluation_ready = (
        human_review_attested
        and review_status.get("candidate_set_reviewed") is True
        and review_status.get("split_provenance_confirmed") is True
        and reviewer_count_matches
        and multi_review_ready
        and split_confirmed
        and len(test) >= 3
        and not historical_log.exists()
    )
    if pending:
        warnings.append(f"{pending} pair(s) are pending human review")
    if reviewed:
        warnings.append(f"{reviewed} pair(s) marked reviewed; verify reviewer records before evaluation")
    if not review_status.get("review_completion_confirmed", False):
        warnings.append(f"review_completion_confirmed is not attested in {review_status_file}")
    if not review_status.get("label_blinding_confirmed", False):
        warnings.append(f"label_blinding_confirmed is not attested in {review_status_file}")
    if not review_status.get("candidate_set_reviewed", False):
        warnings.append(f"candidate_set_reviewed is not attested in {review_status_file}")
    if not review_status.get("split_provenance_confirmed", False):
        warnings.append(f"split_provenance_confirmed is not attested in {review_status_file}")
    if not reviewer_count_matches:
        source_label = "independent reviewer submissions record" if min_required_reviewers >= 2 else f"{review_file} records"
        warnings.append(
            f"{review_status_file} declares {review_status.get('reviewer_count')!r} reviewers, "
            f"but {source_label} {len(effective_reviewer_ids)}"
        )
    if not meets_min_reviewers:
        warnings.append(
            f"dataset requires at least {min_required_reviewers} independent reviewer(s); "
            f"found {len(effective_reviewer_ids)}"
        )
    if min_required_reviewers >= 2:
        if not review_status.get("agreement_computed", False):
            warnings.append("inter-rater agreement has not been computed")
        if not review_status.get("adjudication_complete", False):
            warnings.append("disagreement adjudication is not complete")
        if not review_status.get("labels_frozen", False):
            warnings.append("reviewed labels have not been frozen")
    if isinstance(split, dict) and "status" in split and split["status"] != "finalized":
        warnings.append(f"split status is {split['status']!r}, not 'finalized'")
    if historical_log.exists():
        warnings.append("this dataset already has a test run log; its test split is no longer fresh")
    if not human_review_complete:
        warnings.append("human-review completion is not confirmed; labels cannot be used as ground truth")
    elif not human_review_attested:
        warnings.append("review rows are complete, but blind-review/completion attestations are not confirmed")

    return {
        "errors": errors,
        "warnings": warnings,
        "structural_ready": structural_ready,
        "human_review_complete": human_review_complete,
        "human_review_attested": human_review_attested,
        "test_evaluation_ready": test_evaluation_ready,
        "job_count": len(postings),
        "profile_count": len(profiles),
        "pair_count": len(rows),
        "pending_count": pending,
        "reviewed_count": reviewed,
        "reviewer_count": len(effective_reviewer_ids),
        "dev_jobs": dev,
        "test_jobs": test,
        "dataset_version": manifest.get("dataset_version", ""),
        "schema_version": str(manifest.get("schema_version") or "1.0"),
        "experience_reference_date": ref_date.isoformat(),
        "fingerprint": fingerprint(data_dir, review_file, review_status_file),
        "dual_review": dual_review_summary,
    }


def validate_synthetic_source(data_dir: Path) -> list[str]:
    """Validate job/profile inputs without opening legacy labels or review status."""
    errors: list[str] = []
    try:
        manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
        postings_list = json.loads((data_dir / "postings.json").read_text(encoding="utf-8"))
        split = json.loads((data_dir / "split.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return ["dataset source files are missing or invalid"]
    try:
        ref_date = resolve_experience_reference_date(data_dir, manifest)
    except ValueError as exc:
        errors.append(str(exc))
        ref_date = AS_OF
    if not isinstance(postings_list, list):
        return ["postings.json must contain a list"]
    job_ids = [posting.get("id") for posting in postings_list if isinstance(posting, dict)]
    postings = {posting.get("id"): posting for posting in postings_list
                if isinstance(posting, dict) and posting.get("id")}
    profiles = {}
    profile_dir = data_dir / "cvs"
    if profile_dir.is_dir():
        profiles = {path.stem: path.read_text(encoding="utf-8")
                    for path in sorted(profile_dir.glob("*.txt"))}
    else:
        errors.append("missing synthetic resume directory: cvs/")
    if len(job_ids) != len(set(job_ids)) or len(postings) < MIN_JOBS:
        errors.append("job IDs must be unique and include at least five jobs")
    if len(profiles) < MIN_PROFILES or any(not re.fullmatch(r"SYN-\d{3}", cid) for cid in profiles):
        errors.append("resume IDs must be unique SYN-NNN IDs and include at least 30 profiles")
    if "profile_count" in manifest and manifest["profile_count"] != len(profiles):
        errors.append("manifest profile_count does not match resume filenames")
    if set(manifest.get("job_ids", [])) != set(postings):
        errors.append("manifest job_ids do not match postings.json")
    if set(manifest.get("profile_ids", [])) != set(profiles):
        errors.append("manifest profile_ids do not match resume filenames")
    if not manifest.get("dataset_version") or not manifest.get("source"):
        errors.append("manifest must declare dataset_version and source/provenance")
    if manifest.get("split_locked_before_tuning") is not True:
        errors.append("manifest must declare the split was locked before tuning")
    for pid, posting in postings.items():
        if not posting.get("synthetic"):
            errors.append(f"job {pid} is not marked synthetic")
        if not all(posting.get(key) for key in ("title", "description", "required_skills")):
            errors.append(f"job {pid} is missing title, description, or required skills")
    normalized = [re.sub(r"\s+", " ", text).strip().casefold() for text in profiles.values()]
    if len(normalized) != len(set(normalized)):
        errors.append("resume profiles contain exact normalized duplicates")
    if any(find_pii(text) for text in profiles.values()):
        errors.append("resume profiles contain possible personal data")
    for cid, text in profiles.items():
        for date_err in check_cv_dates(text, as_of=ref_date):
            errors.append(f"profile {cid}: {date_err}")
    dev, test = split.get("dev", []), split.get("test", [])
    historical = set(manifest.get("historical_test_jobs_excluded", []))
    if not dev or not test or set(dev) & set(test) or set(dev) | set(test) != set(postings):
        errors.append("dev/test split must be complete, non-empty, and job-disjoint")
    if set(test) & historical:
        errors.append("historical test jobs are present in the fresh test split")
    return errors
