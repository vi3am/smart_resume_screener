"""Structural, human-review, and evaluation-readiness checks for synthetic data."""
import csv
import json
import re
from datetime import date
from pathlib import Path

from eval.fingerprint import dataset_fingerprint
from eval.pii import find_pii

REQUIRED_REVIEW_COLUMNS = {
    "posting_id", "cv_id", "label", "notes", "reviewer", "review_status",
    "review_date", "dataset_version",
}
FRESH_REVIEW_COLUMNS = REQUIRED_REVIEW_COLUMNS | {"review_id"}
MIN_JOBS = 5
MIN_PROFILES = 30


def fingerprint(
    data_dir: Path,
    review_file: str = "labels.csv",
    review_status_file: str = "review_status.json",
) -> str:
    """Hash selected dataset and review inputs without emitting their contents."""
    return dataset_fingerprint(data_dir, review_file, review_status_file)


def validate_synthetic(
    data_dir: Path,
    review_file: str = "labels.csv",
    review_status_file: str = "review_status.json",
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
    exact_duplicates = [ids for ids in normalized.values() if len(ids) > 1]
    if exact_duplicates:
        errors.append(f"resume profiles have duplicate normalized text: {exact_duplicates}")

    rows = []
    labels_path = data_dir / review_file
    if not labels_path.exists():
        errors.append("missing required file: labels.csv")
    else:
        with labels_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            missing_columns = REQUIRED_REVIEW_COLUMNS - set(reader.fieldnames or [])
            if missing_columns:
                errors.append(f"labels.csv is missing columns: {sorted(missing_columns)}")
            rows = list(reader)
    pairs = [(row.get("posting_id", "").strip(), row.get("cv_id", "").strip()) for row in rows]
    duplicate_pairs = sorted({pair for pair in pairs if pairs.count(pair) > 1})
    if duplicate_pairs:
        errors.append(f"duplicate job-resume pairs: {duplicate_pairs[:5]}")
    expected_pairs = {(pid, cid) for pid in postings for cid in profiles}
    given_pairs = set(pairs)
    missing_pairs = expected_pairs - given_pairs
    unknown_pairs = given_pairs - expected_pairs
    if missing_pairs:
        errors.append(f"{len(missing_pairs)} job-resume combinations are missing")
    if unknown_pairs:
        errors.append(f"job-resume pairs reference unknown IDs: {sorted(unknown_pairs)[:5]}")
    fresh_review = review_file == "labels_owner_review_v2.csv"
    required_columns = FRESH_REVIEW_COLUMNS if fresh_review else REQUIRED_REVIEW_COLUMNS
    if not labels_path.exists():
        pass
    else:
        # Recheck selected header here so fresh files require their unique event IDs.
        with labels_path.open(newline="", encoding="utf-8") as handle:
            columns = set(csv.DictReader(handle).fieldnames or [])
        missing_columns = required_columns - columns
        if missing_columns:
            errors.append(f"{review_file} is missing columns: {sorted(missing_columns)}")
    if len(rows) < 150:
        errors.append(f"expected at least 150 pair rows; found {len(rows)}")

    reviewed = 0
    pending = 0
    reviewer_ids = set()
    review_ids = set()
    for row in rows:
        pair = (row.get("posting_id", "").strip(), row.get("cv_id", "").strip())
        label = row.get("label", "").strip()
        status = row.get("review_status", "").strip().casefold()
        rationale = row.get("notes", "").strip()
        reviewer = row.get("reviewer", "").strip()
        review_date = row.get("review_date", "").strip()
        if label and label not in {"0", "1"}:
            errors.append(f"pair {pair} has non-binary label {label!r}")
        if status == "reviewed":
            reviewed += 1
            if label not in {"0", "1"}:
                errors.append(f"reviewed pair {pair} must have label 0 or 1")
            if not rationale:
                errors.append(f"reviewed pair {pair} is missing a rationale")
            if not reviewer:
                errors.append(f"reviewed pair {pair} is missing reviewer metadata")
            else:
                reviewer_ids.add(reviewer)
            review_id = row.get("review_id", "").strip()
            if fresh_review and not review_id:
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
        elif status == "pending":
            pending += 1
            if label or rationale or reviewer or review_date or row.get("review_id", "").strip():
                errors.append(f"pending pair {pair} contains review data; mark it reviewed only after human review")
        else:
            errors.append(f"pair {pair} must have review_status pending or reviewed")
        version = row.get("dataset_version", "").strip()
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

    structural_ready = not errors
    human_review_complete = (
        structural_ready and pending == 0 and reviewed == len(expected_pairs)
    )
    human_review_attested = (
        human_review_complete
        and review_status.get("review_completion_confirmed") is True
        and review_status.get("label_blinding_confirmed") is True
    )
    reviewer_count_matches = review_status.get("reviewer_count") == len(reviewer_ids)
    historical_log = data_dir / "test_runs.log"
    test_evaluation_ready = (
        human_review_attested
        and review_status.get("candidate_set_reviewed") is True
        and review_status.get("split_provenance_confirmed") is True
        and reviewer_count_matches
        and len(test) >= 3
        and not historical_log.exists()
    )
    if pending:
        warnings.append(f"{pending} pair(s) are pending human review")
    if reviewed:
        warnings.append(f"{reviewed} pair(s) marked reviewed; verify reviewer records before evaluation")
    if not review_status.get("review_completion_confirmed", False):
        warnings.append("review_completion_confirmed is not attested in review_status.json")
    if not review_status.get("label_blinding_confirmed", False):
        warnings.append("label_blinding_confirmed is not attested in review_status.json")
    if not review_status.get("candidate_set_reviewed", False):
        warnings.append("candidate_set_reviewed is not attested in review_status.json")
    if not review_status.get("split_provenance_confirmed", False):
        warnings.append("split_provenance_confirmed is not attested in review_status.json")
    if not reviewer_count_matches:
        warnings.append(
            f"review_status.json declares {review_status.get('reviewer_count')!r} reviewers, "
            f"but labels.csv records {len(reviewer_ids)}"
        )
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
        "reviewer_count": len(reviewer_ids),
        "dev_jobs": dev,
        "test_jobs": test,
        "fingerprint": fingerprint(data_dir, review_file, review_status_file),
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
    dev, test = split.get("dev", []), split.get("test", [])
    historical = set(manifest.get("historical_test_jobs_excluded", []))
    if not dev or not test or set(dev) & set(test) or set(dev) | set(test) != set(postings):
        errors.append("dev/test split must be complete, non-empty, and job-disjoint")
    if set(test) & historical:
        errors.append("historical test jobs are present in the fresh test split")
    return errors
