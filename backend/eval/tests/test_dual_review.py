import csv
import hashlib
import json
from pathlib import Path

from eval import adjudicate, agreement, review_synthetic
from eval.dataset import evaluation_readiness_reasons, load
from eval.dual_review import (
    SCHEMA_V2_FIELDS,
    atomic_write_csv,
    atomic_write_json,
    validate_adjudication_records,
    validate_reviewer_submission,
    validate_schema_v2_row,
)
from eval.synthetic_dataset import validate_synthetic
from eval.tests.test_synthetic_dataset import _write_schema_v2_fixture


def _build_submission_rows(
    root: Path,
    *,
    reviewer_id: str,
    positive_mod: int = 10,
    offset_flip: set[int] | None = None,
    pending_indices: set[int] | None = None,
    confidence: str = "high",
    notes_prefix: str = "Independent note",
    id_prefix: str = "rev",
) -> list[dict]:
    with (root / "labels_review_template.csv").open(newline="", encoding="utf-8") as handle:
        template_rows = list(csv.DictReader(handle))

    flip_set = offset_flip or set()
    pending_set = pending_indices or set()
    out: list[dict] = []
    for idx, base in enumerate(template_rows):
        if idx in pending_set:
            out.append(dict(base))
            continue
        label = "1" if idx % positive_mod == 0 else "0"
        if idx in flip_set:
            label = "0" if label == "1" else "1"
        out.append({
            **base,
            "label": label,
            "reviewer": reviewer_id,
            "review_date": "2026-11-22",
            "review_timestamp": "2026-11-22T09:00:00Z",
            "notes": f"{notes_prefix} {idx}",
            "confidence": confidence,
            "review_status": "reviewed",
            "disagreement_status": "",
            "adjudication_status": "",
            "review_id": f"{id_prefix}-{idx}",
        })
    return out


def _refresh_hashes(root: Path, rel_paths: tuple[str, ...]) -> None:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for rel in rel_paths:
        manifest["file_hashes"][rel] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Reviewer Isolation & Blind CLI Behavior
# ---------------------------------------------------------------------------

def test_reviewer_a_cli_never_opens_or_displays_b_legacy_status_results_or_scores(
    tmp_path, monkeypatch, capsys
):
    root = _write_schema_v2_fixture(tmp_path / "iso_a")
    # Populate sentinel artifacts that Reviewer A must never read or display.
    b_rows = _build_submission_rows(
        root, reviewer_id="rev_beta", notes_prefix="REVIEWER_B_SECRET_NOTE", id_prefix="b"
    )
    atomic_write_csv(root / "reviews" / "reviewer_b.csv", SCHEMA_V2_FIELDS, b_rows)
    atomic_write_csv(
        root / "reviews" / "reviewer_b_history.csv",
        SCHEMA_V2_FIELDS + ["record_action", "superseded_by_review_id", "superseded_at"],
        [],
    )
    (root / "labels.csv").write_text("SECRET_LEGACY_LABEL_SENTINEL\n", encoding="utf-8")
    (root / "results").mkdir()
    (root / "results" / "dev_latest.json").write_text("SECRET_EVAL_RESULT_SENTINEL", encoding="utf-8")
    (root / "archive").mkdir()
    (root / "archive" / "old.csv").write_text("SECRET_ARCHIVE_SENTINEL", encoding="utf-8")
    (root / "review_status.json").write_text(
        json.dumps({"secret": "SECRET_STATUS_SENTINEL"}), encoding="utf-8"
    )

    forbidden = {
        (root / "reviews" / "reviewer_b.csv").resolve(),
        (root / "reviews" / "reviewer_b_history.csv").resolve(),
        (root / "reviews" / "agreement_report.json").resolve(),
        (root / "reviews" / "adjudication.csv").resolve(),
        (root / "labels_review_template.csv").resolve(),
        (root / "labels.csv").resolve(),
        (root / "review_status.json").resolve(),
        (root / "results" / "dev_latest.json").resolve(),
        (root / "archive" / "old.csv").resolve(),
    }
    real_open = Path.open

    def guarded_open(self, *args, **kwargs):
        if self.resolve() in forbidden:
            raise AssertionError(f"Blind Reviewer A CLI opened forbidden path: {self}")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
    ])
    answers = iter(["1", "high", "Observed concrete Python REST deliverable", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert review_synthetic.main() == 0
    out = capsys.readouterr().out
    assert "synthetic-test-v2" in out
    assert "as_of=2026-11-22" in out
    for forbidden_token in (
        "REVIEWER_B_SECRET_NOTE",
        "SECRET_LEGACY_LABEL_SENTINEL",
        "SECRET_EVAL_RESULT_SENTINEL",
        "SECRET_ARCHIVE_SENTINEL",
        "SECRET_STATUS_SENTINEL",
        "model score",
        "ranking",
    ):
        assert forbidden_token not in out.lower() and forbidden_token not in out

    with (root / "reviews" / "reviewer_a.csv").open(newline="", encoding="utf-8") as handle:
        rows_a = list(csv.DictReader(handle))
    reviewed_a = [r for r in rows_a if r["review_status"] == "reviewed"]
    assert len(rows_a) == 200
    assert len(reviewed_a) == 1
    assert reviewed_a[0]["label"] == "1"
    assert reviewed_a[0]["confidence"] == "high"
    assert reviewed_a[0]["reviewer"] == "rev_alpha"
    assert reviewed_a[0]["review_timestamp"].endswith("Z")
    assert reviewed_a[0]["dataset_version"] == "synthetic-test-v2"


def test_reviewer_b_cli_never_opens_or_displays_a_submissions(tmp_path, monkeypatch, capsys):
    root = _write_schema_v2_fixture(tmp_path / "iso_b")
    a_rows = _build_submission_rows(
        root, reviewer_id="rev_alpha", notes_prefix="REVIEWER_A_SECRET_NOTE", id_prefix="a"
    )
    atomic_write_csv(root / "reviews" / "reviewer_a.csv", SCHEMA_V2_FIELDS, a_rows)

    forbidden = {
        (root / "reviews" / "reviewer_a.csv").resolve(),
        (root / "reviews" / "reviewer_a_history.csv").resolve(),
        (root / "labels_review_template.csv").resolve(),
        (root / "review_status.json").resolve(),
    }
    real_open = Path.open

    def guarded_open(self, *args, **kwargs):
        if self.resolve() in forbidden:
            raise AssertionError(f"Blind Reviewer B CLI opened forbidden path: {self}")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_b",
        "--reviewer", "rev_beta",
        "--fresh",
        "--job", "job_2",
    ])
    answers = iter(["0", "medium", "Missing core job deliverable evidence", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert review_synthetic.main() == 0
    out = capsys.readouterr().out
    assert "REVIEWER_A_SECRET_NOTE" not in out
    assert (root / "reviews" / "reviewer_b.csv").is_file()


def test_reviewer_slot_ownership_and_explicit_slot_enforcement(tmp_path, monkeypatch, capsys):
    root = _write_schema_v2_fixture(tmp_path / "slot_guard")

    # Missing --reviewer-slot on Schema 2.0 is refused cleanly.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer", "rev_alpha",
        "--fresh",
    ])
    assert review_synthetic.main() == 1
    assert "--reviewer-slot" in capsys.readouterr().out

    # Mismatched slot name (reviewer_b passed to slot reviewer_a) is refused.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "reviewer_b",
        "--fresh",
    ])
    assert review_synthetic.main() == 1
    assert "mismatched reviewer identity" in capsys.readouterr().out.lower()

    # Reviewer Alpha writes one pair into slot reviewer_a.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
        "--resume-id", "SYN-001",
    ])
    answers = iter(["1", "high", "Verified Python work", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    capsys.readouterr()

    before = (root / "reviews" / "reviewer_a.csv").read_bytes()

    # Another reviewer ID cannot write into rev_alpha's slot.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_intruder",
        "--fresh",
        "--job", "job_1",
        "--resume-id", "SYN-002",
    ])
    assert review_synthetic.main() == 1
    assert (root / "reviews" / "reviewer_a.csv").read_bytes() == before
    assert "owned by 'rev_alpha'" in capsys.readouterr().out


def test_specific_pair_list_pending_resume_and_reconsider_history(tmp_path, monkeypatch, capsys):
    root = _write_schema_v2_fixture(tmp_path / "flow")

    # --list-pending does NOT create files prematurely when unstarted.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--list-pending",
        "--job", "job_1",
    ])
    assert review_synthetic.main() == 0
    assert not (root / "reviews" / "reviewer_a.csv").exists()
    assert "PENDING SHOWN: 40" in capsys.readouterr().out

    # Review specific pending pair (job_1, SYN-003).
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
        "--resume-id", "SYN-003",
    ])
    answers = iter(["0", "low", "Initial borderline assessment"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    capsys.readouterr()

    # Trying --fresh --resume-id on an already-reviewed pair refuses silent overwrite.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
        "--resume-id", "SYN-003",
    ])
    assert review_synthetic.main() == 1
    assert "already reviewed" in capsys.readouterr().out

    # Resuming --fresh completes remaining pairs without touching SYN-003, or stops safely after one more.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
    ])
    answers = iter(["1", "high", "Second pair rationale", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    capsys.readouterr()

    # Reconsider (job_1, SYN-003) -> preserves initial rationale in history without displaying it.
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--reconsider",
        "--job", "job_1",
        "--resume-id", "SYN-003",
    ])
    answers = iter(["1", "medium", "Reconsidered after checking project deliverables"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    reconsider_out = capsys.readouterr().out
    assert "Initial borderline assessment" not in reconsider_out

    with (root / "reviews" / "reviewer_a.csv").open(newline="", encoding="utf-8") as handle:
        active_rows = list(csv.DictReader(handle))
    with (root / "reviews" / "reviewer_a_history.csv").open(newline="", encoding="utf-8") as handle:
        hist_rows = list(csv.DictReader(handle))

    updated = next(r for r in active_rows if (r["posting_id"], r["cv_id"]) == ("job_1", "SYN-003"))
    assert updated["label"] == "1"
    assert updated["confidence"] == "medium"
    assert len(hist_rows) == 1
    assert hist_rows[0]["notes"] == "Initial borderline assessment"
    assert hist_rows[0]["superseded_by_review_id"] == updated["review_id"]
    assert hist_rows[0]["record_action"] == "superseded"


# ---------------------------------------------------------------------------
# 2. Strict Schema 2.0 & Enum Validation (No Silent Coercion)
# ---------------------------------------------------------------------------

def test_schema_v2_row_rejects_invalid_enums_whitespace_version_and_coercion():
    valid = {
        "posting_id": "job_1",
        "cv_id": "SYN-001",
        "label": "1",
        "reviewer": "rev_alpha",
        "review_date": "2026-11-22",
        "review_timestamp": "2026-11-22T09:00:00Z",
        "notes": "Evidence observed",
        "confidence": "high",
        "review_status": "reviewed",
        "disagreement_status": "",
        "adjudication_status": "",
        "dataset_version": "synthetic-test-v2",
        "review_id": "r1",
    }
    assert validate_schema_v2_row(valid, "synthetic-test-v2", mode="independent") == []

    # Reject coerced / whitespace / uppercase values rather than mutating them silently.
    for field, bad_val in (
        ("label", "2"),
        ("label", " 1 "),
        ("confidence", "HIGH"),
        ("confidence", "certain"),
        ("review_status", "REVIEWED"),
        ("review_date", "2026/11/22"),
        ("review_timestamp", "2026-11-22"),
        ("review_timestamp", "2026-11-22T09:00:00"),
        ("notes", "   "),
        ("reviewer", ""),
        ("review_id", ""),
        ("dataset_version", "synthetic-test-v1"),
        ("disagreement_status", "agreed"),
        ("adjudication_status", "adjudicated"),
    ):
        broken = {**valid, field: bad_val}
        errs = validate_schema_v2_row(broken, "synthetic-test-v2", mode="independent")
        assert errs, f"Expected rejection for {field}={bad_val!r}"

    # Pending row carrying any judgment metadata fails cleanly.
    pending = {
        "posting_id": "job_1",
        "cv_id": "SYN-001",
        "label": "",
        "reviewer": "",
        "review_date": "",
        "review_timestamp": "",
        "notes": "",
        "confidence": "low",
        "review_status": "pending",
        "disagreement_status": "",
        "adjudication_status": "",
        "dataset_version": "synthetic-test-v2",
        "review_id": "",
    }
    assert any(
        "contains review data" in e
        for e in validate_schema_v2_row(pending, "synthetic-test-v2", mode="independent")
    )


def test_cli_rejects_bad_label_and_confidence_without_coercion(tmp_path, monkeypatch, capsys):
    root = _write_schema_v2_fixture(tmp_path / "cli_strict")
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic",
        "--data-dir", str(root),
        "--reviewer-slot", "reviewer_a",
        "--reviewer", "rev_alpha",
        "--fresh",
        "--job", "job_1",
        "--resume-id", "SYN-001",
    ])
    answers = iter(["r", "yes", " 1 ", "1", "HIGH", "certain", "medium", "   ", "Verified project deliverable"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    out = capsys.readouterr().out
    assert "--- RUBRIC.md ---" in out
    assert "Invalid label" in out
    assert "Invalid confidence" in out
    assert "non-empty rationale is required" in out

    with (root / "reviews" / "reviewer_a.csv").open(newline="", encoding="utf-8") as handle:
        reviewed = [r for r in csv.DictReader(handle) if r["review_status"] == "reviewed"]
    assert len(reviewed) == 1
    assert reviewed[0]["label"] == "1"
    assert reviewed[0]["confidence"] == "medium"


# ---------------------------------------------------------------------------
# 3. Completeness Validation
# ---------------------------------------------------------------------------

def test_incomplete_submissions_missing_or_duplicate_pairs_never_complete(tmp_path):
    root = _write_schema_v2_fixture(tmp_path / "complete_checks")
    with (root / "labels_review_template.csv").open(newline="", encoding="utf-8") as handle:
        base = list(csv.DictReader(handle))
    expected_pairs = {(r["posting_id"], r["cv_id"]) for r in base}

    # Case A: 199 reviewed + 1 pending.
    rows_pending = _build_submission_rows(root, reviewer_id="rev_alpha", pending_indices={199})
    p_pending = root / "reviews" / "a_pending.csv"
    atomic_write_csv(p_pending, SCHEMA_V2_FIELDS, rows_pending)
    res_pending = validate_reviewer_submission(p_pending, expected_pairs, "synthetic-test-v2")
    assert res_pending["reviewed_count"] == 199
    assert res_pending["pending_count"] == 1
    assert not res_pending["complete"]

    # Case B: 199 rows (1 expected pair missing).
    rows_missing = _build_submission_rows(root, reviewer_id="rev_alpha")[:-1]
    p_missing = root / "reviews" / "a_missing.csv"
    atomic_write_csv(p_missing, SCHEMA_V2_FIELDS, rows_missing)
    res_missing = validate_reviewer_submission(p_missing, expected_pairs, "synthetic-test-v2")
    assert len(res_missing["missing_pairs"]) == 1
    assert any("missing 1 expected pair" in e for e in res_missing["errors"])
    assert not res_missing["complete"]

    # Case C: 200 rows created by duplicating row 0 and omitting row 199.
    rows_dup = _build_submission_rows(root, reviewer_id="rev_alpha")
    dup_clone = {**rows_dup[0], "review_id": "dup-clone-id"}
    rows_with_dup = rows_dup[:-1] + [dup_clone]
    p_dup = root / "reviews" / "a_dup.csv"
    atomic_write_csv(p_dup, SCHEMA_V2_FIELDS, rows_with_dup)
    res_dup = validate_reviewer_submission(p_dup, expected_pairs, "synthetic-test-v2")
    assert res_dup["duplicate_pairs"]
    assert res_dup["missing_pairs"]
    assert not res_dup["complete"]

    # Two incomplete reviewer files cannot unlock agreement_complete.
    p_b_pending = root / "reviews" / "b_pending.csv"
    atomic_write_csv(
        p_b_pending,
        SCHEMA_V2_FIELDS,
        _build_submission_rows(root, reviewer_id="rev_beta", pending_indices={0}, id_prefix="b"),
    )
    rep = agreement.compute_dual_agreement(root, p_pending, p_b_pending)
    assert not rep["agreement_complete"]
    assert rep["missing_or_invalid_summary"]["overlapping_valid_pairs"] == 198
    assert rep["missing_or_invalid_summary"]["non_overlapping_or_incomplete_pairs"] == 2


# ---------------------------------------------------------------------------
# 4. Agreement Calculation
# ---------------------------------------------------------------------------

def test_agreement_identical_disagreements_and_original_preservation(tmp_path, monkeypatch, capsys):
    root = _write_schema_v2_fixture(tmp_path / "agree")
    rows_a = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=5, id_prefix="a")
    rows_b_identical = _build_submission_rows(root, reviewer_id="rev_beta", positive_mod=5, id_prefix="b")
    path_a = root / "reviews" / "reviewer_a.csv"
    path_b = root / "reviews" / "reviewer_b.csv"
    atomic_write_csv(path_a, SCHEMA_V2_FIELDS, rows_a)
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_b_identical)
    before_a, before_b = path_a.read_bytes(), path_b.read_bytes()

    identical_rep = agreement.compute_dual_agreement(root)
    assert identical_rep["agreement_complete"]
    assert identical_rep["overall"]["observed_agreement"] == 1.0
    assert identical_rep["overall"]["cohens_kappa"] == 1.0
    assert identical_rep["overall"]["disagreements"] == 0
    assert identical_rep["disagreements"] == []
    assert path_a.read_bytes() == before_a
    assert path_b.read_bytes() == before_b

    # Now introduce 4 exact disagreements on known indices (0, 1, 41, 82).
    flips = {0, 1, 41, 82}
    rows_b_disagree = _build_submission_rows(
        root, reviewer_id="rev_beta", positive_mod=5, offset_flip=flips, id_prefix="b"
    )
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_b_disagree)
    expected_dis_pairs = {
        (rows_a[i]["posting_id"], rows_a[i]["cv_id"]) for i in flips
    }

    report_out = root / "reviews" / "agreement_report.json"
    monkeypatch.setattr("sys.argv", [
        "eval.agreement",
        "--data-dir", str(root),
        "--output", str(report_out),
    ])
    assert agreement.main() == 0
    out = capsys.readouterr().out
    assert "Disagreements: 4" in out
    assert "Statistical limitations:" in out

    saved = json.loads(report_out.read_text(encoding="utf-8"))
    assert saved["agreement_complete"]
    assert saved["overall"]["valid_overlapping_pairs"] == 200
    assert saved["overall"]["agreements"] == 196
    assert saved["overall"]["disagreements"] == 4
    assert saved["overall"]["observed_agreement"] == 0.98
    assert {(d["posting_id"], d["cv_id"]) for d in saved["disagreements"]} == expected_dis_pairs


def test_agreement_handles_missing_pairs_same_reviewer_archive_and_degenerate_kappa(
    tmp_path, monkeypatch
):
    root = _write_schema_v2_fixture(tmp_path / "agree_edge")
    path_a = root / "reviews" / "reviewer_a.csv"
    path_b = root / "reviews" / "reviewer_b.csv"

    # Degenerate constant labels (all "0" from both reviewers -> pe == 1.0 -> kappa is None).
    rows_zero_a = _build_submission_rows(
        root, reviewer_id="rev_alpha", positive_mod=999, offset_flip={0}, id_prefix="a"
    )
    rows_zero_b = _build_submission_rows(
        root, reviewer_id="rev_beta", positive_mod=999, offset_flip={0}, id_prefix="b"
    )
    atomic_write_csv(path_a, SCHEMA_V2_FIELDS, rows_zero_a)
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_zero_b)
    deg = agreement.compute_dual_agreement(root)
    assert deg["agreement_complete"]
    assert deg["overall"]["observed_agreement"] == 1.0
    assert deg["overall"]["cohens_kappa"] is None
    assert deg["overall"]["kappa_status"] == "undefined_degenerate_marginals"
    assert deg["overall"]["class_imbalance_warnings"]

    # Missing pair in Reviewer B (199/200) computes only overlapping 199 pairs and blocks completion.
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_zero_b[:-1])
    missing_rep = agreement.compute_dual_agreement(root)
    assert not missing_rep["agreement_complete"]
    assert missing_rep["overall"]["valid_overlapping_pairs"] == 199
    assert missing_rep["missing_or_invalid_summary"]["reviewer_b_missing_count"] == 1
    assert any("missing 1 expected pair" in e for e in missing_rep["errors"])

    # Class imbalance (5% positive rate) generates explicit imbalance warning + limitations.
    rows_skew_a = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=20, id_prefix="a")
    rows_skew_b = _build_submission_rows(root, reviewer_id="rev_beta", positive_mod=20, id_prefix="b")
    atomic_write_csv(path_a, SCHEMA_V2_FIELDS, rows_skew_a)
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_skew_b)
    skew = agreement.compute_dual_agreement(root)
    assert skew["overall"]["class_imbalance_warnings"]
    assert any("does not prove label correctness" in s for s in skew["statistical_limitations"])

    # Same reviewer identity across A and B fails cleanly.
    rows_same_b = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=20, id_prefix="sb")
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_same_b)
    monkeypatch.setattr("sys.argv", ["eval.agreement", "--data-dir", str(root)])
    assert agreement.main() == 1

    # Archived or AI draft inputs are refused.
    arch_file = root / "archive" / "labels.csv"
    arch_file.parent.mkdir(parents=True)
    atomic_write_csv(arch_file, SCHEMA_V2_FIELDS, rows_zero_b)
    bad_arch = agreement.compute_dual_agreement(root, path_a, arch_file)
    assert not bad_arch["agreement_complete"]
    assert any("archived" in e for e in bad_arch["errors"])


# ---------------------------------------------------------------------------
# 5. Adjudication Workflow
# ---------------------------------------------------------------------------

def test_adjudication_blocks_incomplete_or_same_reviewer_and_preserves_originals(
    tmp_path, monkeypatch, capsys
):
    root = _write_schema_v2_fixture(tmp_path / "adj_guard")
    path_a = root / "reviews" / "reviewer_a.csv"
    path_b = root / "reviews" / "reviewer_b.csv"
    atomic_write_csv(
        path_a,
        SCHEMA_V2_FIELDS,
        _build_submission_rows(root, reviewer_id="rev_alpha", pending_indices={5}, id_prefix="a"),
    )
    atomic_write_csv(
        path_b,
        SCHEMA_V2_FIELDS,
        _build_submission_rows(root, reviewer_id="rev_beta", id_prefix="b"),
    )
    before_a, before_b = path_a.read_bytes(), path_b.read_bytes()

    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--adjudicate",
        "--adjudicator", "adj_lead",
    ])
    assert adjudicate.main() == 1
    assert "100% complete" in capsys.readouterr().out
    assert path_a.read_bytes() == before_a
    assert path_b.read_bytes() == before_b


def test_adjudication_requires_human_decision_validates_provenance_and_blocks_unresolved(
    tmp_path, monkeypatch, capsys
):
    root = _write_schema_v2_fixture(tmp_path / "adj_full")
    path_a = root / "reviews" / "reviewer_a.csv"
    path_b = root / "reviews" / "reviewer_b.csv"
    rows_a = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=10, id_prefix="a")
    rows_b = _build_submission_rows(
        root, reviewer_id="rev_beta", positive_mod=10, offset_flip={0, 40}, id_prefix="b"
    )
    atomic_write_csv(path_a, SCHEMA_V2_FIELDS, rows_a)
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_b)
    before_a, before_b = path_a.read_bytes(), path_b.read_bytes()

    # Interactive adjudication of first disagreement only (stop cleanly with 'q' before second).
    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--adjudicate",
        "--adjudicator", "adj_lead",
    ])
    answers = iter(["2", "1", "HIGH", "high", "  ", "Adjudicated yes based on concrete skills", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert adjudicate.main() == 0
    out = capsys.readouterr().out
    assert "No decision is automatically selected" in out
    assert "Invalid label" in out
    assert "Invalid confidence" in out

    # Consolidate MUST fail while second disagreement remains unresolved.
    cons_out = root / "labels_review_template.csv"
    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--consolidate",
        "--output", str(cons_out),
    ])
    assert adjudicate.main() == 1
    assert "unresolved disagreement" in capsys.readouterr().out.lower()

    # Complete remaining disagreement.
    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--adjudicate",
        "--adjudicator", "adj_lead",
    ])
    answers2 = iter(["0", "medium", "Adjudicated no due to missing database evidence"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers2))
    assert adjudicate.main() == 0
    capsys.readouterr()

    # Reconsider first disagreement (job_1, SYN-001) and verify history preservation.
    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--reconsider",
        "--adjudicator", "adj_lead",
        "--job", rows_a[0]["posting_id"],
        "--resume-id", rows_a[0]["cv_id"],
    ])
    answers3 = iter(["0", "low", "Updated adjudication decision on second review"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers3))
    assert adjudicate.main() == 0
    capsys.readouterr()

    with (root / "reviews" / "adjudication_history.csv").open(newline="", encoding="utf-8") as handle:
        adj_hist = list(csv.DictReader(handle))
    assert len(adj_hist) == 1
    assert adj_hist[0]["adjudicated_label"] == "1"
    assert adj_hist[0]["record_action"] == "superseded"

    # Consolidate succeeds now.
    monkeypatch.setattr("sys.argv", [
        "eval.adjudicate",
        "--data-dir", str(root),
        "--consolidate",
        "--output", str(cons_out),
    ])
    assert adjudicate.main() == 0
    capsys.readouterr()
    assert path_a.read_bytes() == before_a
    assert path_b.read_bytes() == before_b

    with cons_out.open(newline="", encoding="utf-8") as handle:
        consolidated = list(csv.DictReader(handle))
    assert len(consolidated) == 200
    assert consolidated[0]["disagreement_status"] == "disputed"
    assert consolidated[0]["adjudication_status"] == "adjudicated"
    assert consolidated[0]["label"] == "0"
    assert consolidated[1]["disagreement_status"] == "agreed"
    assert consolidated[1]["adjudication_status"] == "not_needed"

    # Tampering Reviewer A review_id makes adjudication provenance stale.
    rows_a[0]["review_id"] = "a-0-stale"
    adj_check = validate_adjudication_records(
        root / "reviews" / "adjudication.csv",
        {(r["posting_id"], r["cv_id"]): r for r in rows_a},
        {(r["posting_id"], r["cv_id"]): r for r in rows_b},
        "synthetic-test-v2",
    )
    assert not adj_check["complete"]
    assert any("stale or mismatched provenance" in e for e in adj_check["errors"])


# ---------------------------------------------------------------------------
# 6. Dataset Readiness Gate Progression
# ---------------------------------------------------------------------------

def test_dataset_readiness_stepwise_blocking_until_all_gates_satisfied(tmp_path):
    root = _write_schema_v2_fixture(tmp_path / "readiness")

    # Stage 0: Zero reviews -> structurally ready, human review pending, evaluation blocked.
    s0 = validate_synthetic(root)
    assert s0["structural_ready"]
    assert not s0["human_review_complete"]
    assert not s0["test_evaluation_ready"]
    assert evaluation_readiness_reasons(load(root))

    # Stage 1: Only Reviewer A complete (200/200) -> still blocked.
    rows_a = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=10, id_prefix="a")
    atomic_write_csv(root / "reviews" / "reviewer_a.csv", SCHEMA_V2_FIELDS, rows_a)
    s1 = validate_synthetic(root)
    assert s1["reviewer_count"] == 1
    assert not s1["dual_review"]["reviewer_b_complete"]
    assert not s1["test_evaluation_ready"]

    # Stage 2: Reviewer B complete under identical reviewer identity -> blocked with error.
    rows_b_same = _build_submission_rows(root, reviewer_id="rev_alpha", positive_mod=10, id_prefix="sb")
    atomic_write_csv(root / "reviews" / "reviewer_b.csv", SCHEMA_V2_FIELDS, rows_b_same)
    s2 = validate_synthetic(root)
    assert any("identical identity" in e for e in s2["errors"])
    assert not s2["test_evaluation_ready"]

    # Stage 3: Distinct Reviewer B complete with 1 disagreement, NO agreement report -> blocked.
    rows_b = _build_submission_rows(
        root, reviewer_id="rev_beta", positive_mod=10, offset_flip={0}, id_prefix="b"
    )
    atomic_write_csv(root / "reviews" / "reviewer_b.csv", SCHEMA_V2_FIELDS, rows_b)
    s3 = validate_synthetic(root)
    assert s3["dual_review"]["reviewer_a_complete"]
    assert s3["dual_review"]["reviewer_b_complete"]
    assert not s3["dual_review"]["agreement_report_valid"]
    assert not s3["test_evaluation_ready"]

    # Stage 4: Agreement report present, disagreement unresolved, even if status JSON falsely claims complete -> blocked.
    rep = agreement.compute_dual_agreement(root)
    atomic_write_json(root / "reviews" / "agreement_report.json", rep)
    split = json.loads((root / "split.json").read_text(encoding="utf-8"))
    split["status"] = "finalized"
    (root / "split.json").write_text(json.dumps(split), encoding="utf-8")
    (root / "review_status.json").write_text(json.dumps({
        "dataset_version": "synthetic-test-v2",
        "status": "approved",
        "candidate_set_reviewed": True,
        "label_blinding_confirmed": True,
        "split_provenance_confirmed": True,
        "review_completion_confirmed": True,
        "reviewer_count": 2,
        "min_required_reviewers": 2,
        "independent_reviewers": ["rev_alpha", "rev_beta"],
        "independent_reviews_completed": 2,
        "agreement_computed": True,
        "disagreements_identified": 1,
        "adjudication_complete": True,
        "labels_frozen": True,
        "label_provenance_record": {"note": "premature claim"},
    }), encoding="utf-8")
    _refresh_hashes(root, ("split.json", "review_status.json"))
    s4 = validate_synthetic(root)
    assert any("unresolved or invalid disagreements remain" in e for e in s4["errors"])
    assert not s4["test_evaluation_ready"]

    # Stage 5: Explicit adjudication + consolidation + refreshed hashes -> evaluation ready!
    adj_rec = adjudicate.build_adjudication_record(
        (rows_a[0]["posting_id"], rows_a[0]["cv_id"]),
        rows_a[0],
        rows_b[0],
        adjudicated_label="1",
        adjudicated_confidence="high",
        adjudication_notes="Confirmed against rubric criteria.",
        adjudicator="adj_lead",
        dataset_version="synthetic-test-v2",
    )
    atomic_write_csv(
        root / "reviews" / "adjudication.csv", adjudicate.ADJUDICATION_FIELDS, [adj_rec]
    )
    _, cons_errs = adjudicate.consolidate_dual_reviews(
        root,
        root / "reviews" / "reviewer_a.csv",
        root / "reviews" / "reviewer_b.csv",
        root / "reviews" / "adjudication.csv",
        root / "labels_review_template.csv",
    )
    assert cons_errs == []
    _refresh_hashes(root, ("labels_review_template.csv",))

    s5 = validate_synthetic(root)
    assert s5["errors"] == []
    assert s5["structural_ready"]
    assert s5["human_review_complete"]
    assert s5["human_review_attested"]
    assert s5["dual_review"]["dual_review_ready"]
    assert s5["test_evaluation_ready"]
    assert evaluation_readiness_reasons(load(root)) == []


def test_consolidate_compares_review_timestamps_by_utc_instant(tmp_path):
    root = _write_schema_v2_fixture(tmp_path / "tz_cons")
    rows_a = _build_submission_rows(root, reviewer_id="rev_a", positive_mod=10, id_prefix="ra")
    rows_b = _build_submission_rows(root, reviewer_id="rev_b", positive_mod=10, id_prefix="rb")

    # 12:00+07:00 == 05:00Z, which is earlier than 10:00Z even though lexicographically larger.
    rows_a[0]["review_timestamp"] = "2026-11-22T12:00:00+07:00"
    rows_a[0]["review_date"] = "2026-11-22"
    rows_b[0]["review_timestamp"] = "2026-11-22T10:00:00Z"
    rows_b[0]["review_date"] = "2026-11-22"

    path_a = root / "reviews" / "reviewer_a.csv"
    path_b = root / "reviews" / "reviewer_b.csv"
    atomic_write_csv(path_a, SCHEMA_V2_FIELDS, rows_a)
    atomic_write_csv(path_b, SCHEMA_V2_FIELDS, rows_b)

    report = agreement.compute_dual_agreement(root, path_a, path_b)
    assert report["overall"]["disagreements"] == 0

    cons_rows, errs = adjudicate.consolidate_dual_reviews(
        root, path_a, path_b, root / "reviews" / "adjudication.csv", root / "out.csv"
    )
    assert errs == []
    assert cons_rows[0]["review_timestamp"] == "2026-11-22T10:00:00Z"
