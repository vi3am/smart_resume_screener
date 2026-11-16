"""Load and validate the labelled dataset in eval/data/."""
import csv
import json
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path

from app.core.education import EDUCATION_LEVELS
from eval.fingerprint import dataset_fingerprint
from eval.pii import find_pii

DATA_DIR = Path(__file__).parent / "data"
MIN_POSTINGS = 3
MIN_CVS = 20
REPORTING_POSTINGS = 5
REPORTING_CVS = 30
REQUIRED_POSTING_KEYS = {
    "id", "title", "description", "required_skills",
    "min_years_experience", "min_education_level",
}


@dataclass
class Dataset:
    postings: dict[str, dict]
    cvs: dict[str, str]
    labels: dict[tuple[str, str], str]
    split: dict
    label_notes: dict[tuple[str, str], str] = field(default_factory=dict)
    review_status: dict = field(default_factory=dict)
    duplicate_labels: list[tuple[str, str]] = field(default_factory=list)
    draft_labels: set[tuple[str, str]] = field(default_factory=set)
    ai_reviewed_labels: set[tuple[str, str]] = field(default_factory=set)
    review_file: str = "labels.csv"
    review_status_file: str = "review_status.json"
    historical_test_jobs_excluded: set[str] = field(default_factory=set)

    def relevant(self, posting_id: str) -> set[str]:
        return {cv for (pid, cv), y in self.labels.items() if pid == posting_id and y == "1"}


def evaluation_readiness_reasons(ds: Dataset) -> list[str]:
    """Return limits that make ranking metrics exploratory rather than conclusive."""
    reasons = []
    if len(ds.postings) < REPORTING_POSTINGS:
        reasons.append(
            f"the evaluation set has {len(ds.postings)} postings; "
            f"the reporting target is at least {REPORTING_POSTINGS}"
        )
    if len(ds.cvs) < REPORTING_CVS:
        reasons.append(
            f"the evaluation set has {len(ds.cvs)} resumes; "
            f"the reporting target is at least {REPORTING_CVS}"
        )
    missing_notes = sum(not ds.label_notes.get(key, "").strip() for key in ds.labels)
    if missing_notes:
        reasons.append(
            f"{missing_notes} of {len(ds.labels)} labels have no recorded human rationale"
        )
    if not ds.review_status.get("candidate_set_reviewed", False):
        reasons.append("candidate independence and source quality have not been verified")
    if not ds.review_status.get("label_blinding_confirmed", False):
        reasons.append("blind human review of the active labels has not been confirmed")
    if not ds.review_status.get("split_provenance_confirmed", False):
        reasons.append("the held-out split's independence from prior tuning has not been confirmed")
    test_count = len(ds.split.get("test", []))
    if test_count < 3:
        reasons.append(
            f"the held-out split has {test_count} posting(s); results cannot establish "
            "generalization across jobs"
        )
    for pid in ds.postings:
        relevant_count = len(ds.relevant(pid))
        if relevant_count < 3 or relevant_count > 10:
            reasons.append(
                f"{pid} has {relevant_count} relevant CVs out of {len(ds.cvs)}"
            )
    return reasons


LEGACY_REVIEW_FILE = "labels.csv"
LEGACY_REVIEW_STATUS_FILE = "review_status.json"
FRESH_REVIEW_FILE = "labels_owner_review_v2.csv"
FRESH_REVIEW_STATUS_FILE = "review_status_owner_review_v2.json"


def resolve_review_files(
    data_dir: Path,
    review_file: str | None = None,
    review_status_file: str | None = None,
) -> tuple[str, str]:
    """Select review inputs explicitly, defaulting synthetic manifests to v2."""
    data_dir = Path(data_dir)
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    dataset_version = manifest.get("dataset_version", "")
    is_synthetic = isinstance(dataset_version, str) and dataset_version.startswith("synthetic-")

    default_review = FRESH_REVIEW_FILE if is_synthetic else LEGACY_REVIEW_FILE
    selected_review = review_file or default_review
    default_status = (
        FRESH_REVIEW_STATUS_FILE
        if selected_review == FRESH_REVIEW_FILE
        else LEGACY_REVIEW_STATUS_FILE
    )
    selected_status = review_status_file or default_status

    for selected in (selected_review, selected_status):
        if Path(selected).name != selected or selected in {"", ".", ".."}:
            raise ValueError("review input options must be filenames inside the dataset directory")
    if is_synthetic and review_file is None and selected_review != FRESH_REVIEW_FILE:
        raise ValueError("synthetic datasets must use the fresh v2 review file by default")
    if not (data_dir / selected_review).is_file():
        raise FileNotFoundError(f"selected review file is missing: {selected_review}")
    if not (data_dir / selected_status).is_file():
        raise FileNotFoundError(f"selected review-status file is missing: {selected_status}")
    return selected_review, selected_status


def load(
    data_dir: Path = DATA_DIR,
    review_file: str | None = None,
    review_status_file: str | None = None,
) -> Dataset:
    data_dir = Path(data_dir)
    review_file, review_status_file = resolve_review_files(
        data_dir, review_file, review_status_file
    )
    postings_list = json.loads((data_dir / "postings.json").read_text(encoding="utf-8"))
    postings = {p["id"]: p for p in postings_list}
    if len(postings) != len(postings_list):
        raise ValueError("duplicate posting ids in postings.json")

    cvs = {f.stem: f.read_text(encoding="utf-8") for f in sorted((data_dir / "cvs").glob("*.txt"))}

    labels: dict[tuple[str, str], str] = {}
    label_notes: dict[tuple[str, str], str] = {}
    duplicates: list[tuple[str, str]] = []
    draft_labels: set[tuple[str, str]] = set()
    ai_reviewed_labels: set[tuple[str, str]] = set()
    with open(data_dir / review_file, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            key = (row["posting_id"].strip(), row["cv_id"].strip())
            if key in labels:
                duplicates.append(key)
            labels[key] = row["label"].strip()
            notes = row.get("notes", "").strip()
            label_notes[key] = notes
            if notes.startswith("[AI-DRAFT]"):
                draft_labels.add(key)
            elif notes.startswith("[AI-REVIEWED]"):
                ai_reviewed_labels.add(key)

    split = json.loads((data_dir / "split.json").read_text(encoding="utf-8"))
    review_status = json.loads((data_dir / review_status_file).read_text(encoding="utf-8"))
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    return Dataset(
        postings,
        cvs,
        labels,
        split,
        label_notes,
        review_status,
        duplicates,
        draft_labels,
        ai_reviewed_labels,
        review_file,
        review_status_file,
        set(manifest.get("historical_test_jobs_excluded", [])),
    )


def validate(ds: Dataset) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if len(ds.postings) < MIN_POSTINGS:
        errors.append(f"expected at least {MIN_POSTINGS} postings, found {len(ds.postings)}")
    for pid, p in ds.postings.items():
        missing = REQUIRED_POSTING_KEYS - p.keys()
        if missing:
            errors.append(f"posting {pid}: missing {sorted(missing)}")
            continue
        skills = p["required_skills"]
        if not (isinstance(skills, list) and skills
                and all(isinstance(s, str) and s.strip() for s in skills)):
            errors.append(f"posting {pid}: required_skills must be a non-empty list of strings")
        years = p["min_years_experience"]
        if isinstance(years, bool) or not isinstance(years, int) or years < 0:
            errors.append(f"posting {pid}: min_years_experience must be an integer >= 0")
        if p["min_education_level"] not in EDUCATION_LEVELS:
            errors.append(f"posting {pid}: min_education_level must be one of {EDUCATION_LEVELS}")

    if len(ds.cvs) < MIN_CVS:
        errors.append(f"expected at least {MIN_CVS} CVs, found {len(ds.cvs)}")
    for cv_id, text in ds.cvs.items():
        if not text.strip():
            errors.append(f"{cv_id}: file is empty")
        kinds = sorted({kind for kind, _ in find_pii(text)})
        if kinds:
            errors.append(f"{cv_id}: contains personal data ({', '.join(kinds)})")

    expected = set(product(ds.postings, ds.cvs))
    given = set(ds.labels)
    missing = sorted(expected - given)
    if len(missing) > 5:
        errors.append(f"{len(missing)} of {len(expected)} pairs have no label (run: python -m eval.label)")
    else:
        for pid, cid in missing:
            errors.append(f"missing label for ({pid}, {cid})")
    for pid, cid in sorted(given - expected):
        errors.append(f"label for unknown pair ({pid}, {cid})")
    for pid, cid in ds.duplicate_labels:
        errors.append(f"duplicate label for ({pid}, {cid})")
    for (pid, cid), value in ds.labels.items():
        if value not in {"0", "1"}:
            errors.append(f"label for ({pid}, {cid}) must be 0 or 1, got {value!r}")

    draft_count = len(ds.draft_labels)
    if draft_count:
        errors.append(
            f"{draft_count} label(s) are AI drafts and require student review "
            "(run: python -m eval.label --review)"
        )
    if ds.ai_reviewed_labels:
        warnings.append(
            f"{len(ds.ai_reviewed_labels)} label(s) were reviewed by AI, not a student; "
            "ranking metrics are exploratory and are not human-verified ground truth"
        )
    if ds.labels:
        missing_notes = sum(not ds.label_notes.get(key, "").strip() for key in ds.labels)
        if missing_notes:
            warnings.append(
                f"{missing_notes} of {len(ds.labels)} labels have no recorded human rationale; "
                "reference judgements are not independently auditable"
            )
    if not ds.review_status.get("candidate_set_reviewed", False):
        warnings.append(
            "candidate independence and source quality have not been verified; "
            "ranking evidence remains exploratory"
        )
    if not ds.review_status.get("label_blinding_confirmed", False):
        warnings.append(
            "blind human review of active labels has not been confirmed"
        )
    if not ds.review_status.get("split_provenance_confirmed", False):
        warnings.append(
            "the held-out split's independence from prior tuning has not been confirmed"
        )

    for pid in ds.postings:
        labelled = {cv for (p, cv), y in ds.labels.items() if p == pid and y in {"0", "1"}}
        if len(labelled) < len(ds.cvs):
            continue  # unfinished posting, already reported above
        n_rel, n_all = len(ds.relevant(pid)), len(ds.cvs)
        if n_rel == 0 or n_rel == n_all:
            errors.append(f"posting {pid}: {n_rel}/{n_all} relevant, ranking metrics would be meaningless")
        elif n_rel < 3 or n_rel > 10:
            warnings.append(f"posting {pid}: {n_rel} relevant of {n_all}; 3-10 gives a more informative P@5/MRR")

    dev, test = ds.split.get("dev", []), ds.split.get("test", [])
    if not dev or not test:
        errors.append("split must contain at least one dev posting and one test posting")
    if len(test) < 3:
        warnings.append(
            f"test split has {len(test)} posting(s); held-out results cannot establish "
            "generalization across jobs"
        )
    if set(dev) & set(test):
        errors.append("a posting is in both dev and test")
    if set(dev) | set(test) != set(ds.postings):
        errors.append("split must cover exactly the postings in postings.json")
    if len(dev) != len(set(dev)) or len(test) != len(set(test)):
        errors.append("split contains duplicate posting IDs")
    historical_in_test = set(test) & ds.historical_test_jobs_excluded
    if historical_in_test:
        errors.append(
            "test split includes historically excluded jobs: "
            + ", ".join(sorted(historical_in_test))
        )

    return errors, warnings
