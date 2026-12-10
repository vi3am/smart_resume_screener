import csv
import json

from eval.synthetic_dataset import fingerprint, validate_synthetic


def write_fixture(root, jobs=5, profiles=30):
    (root / "cvs").mkdir(parents=True)
    job_ids = [f"job_{index}" for index in range(jobs)]
    profile_ids = [f"SYN-{index:03}" for index in range(1, profiles + 1)]
    postings = [
        {
            "id": job_id, "title": f"Synthetic job {index}", "description": "Fictional role",
            "required_skills": ["Python"], "min_years_experience": 0,
            "min_education_level": "bachelor", "synthetic": True,
        }
        for index, job_id in enumerate(job_ids)
    ]
    (root / "postings.json").write_text(json.dumps(postings), encoding="utf-8")
    for index, profile_id in enumerate(profile_ids):
        (root / "cvs" / f"{profile_id}.txt").write_text(
            f"SYNTHETIC profile {profile_id}; distinct project {index}", encoding="utf-8"
        )
    version = "synthetic-test-v1"
    (root / "manifest.json").write_text(json.dumps({
        "dataset_version": version,
        "source": "Synthetic fixture created in a test",
        "job_ids": job_ids,
        "profile_ids": profile_ids,
        "historical_test_jobs_excluded": ["p3"],
        "split_locked_before_tuning": True,
        "labeling": {"final_labels_generated_by_agent": False},
    }), encoding="utf-8")
    (root / "split.json").write_text(json.dumps({
        "dev": job_ids[:2], "test": job_ids[2:],
        "historical_test_jobs_excluded": ["p3"],
    }), encoding="utf-8")
    (root / "review_status.json").write_text(json.dumps({
        "candidate_set_reviewed": False,
        "label_blinding_confirmed": False,
        "split_provenance_confirmed": True,
        "review_completion_confirmed": False,
    }), encoding="utf-8")
    (root / "review_status_owner_review_v2.json").write_text(json.dumps({
        "candidate_set_reviewed": False,
        "label_blinding_confirmed": False,
        "split_provenance_confirmed": True,
        "reviewer_count": 0,
        "review_completion_confirmed": False,
    }), encoding="utf-8")
    fields = ["posting_id", "cv_id", "label", "notes", "reviewer", "review_status", "review_date", "dataset_version"]
    rows = []
    for job_id in job_ids:
        for profile_id in profile_ids:
            rows.append({
                "posting_id": job_id, "cv_id": profile_id, "label": "", "notes": "",
                "reviewer": "", "review_status": "pending", "review_date": "",
                "dataset_version": version,
            })
    with (root / "labels.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    fresh_fields = fields + ["review_id"]
    with (root / "labels_owner_review_v2.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fresh_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows([{**row, "review_id": ""} for row in rows])
    (root / "RUBRIC.md").write_text("synthetic rubric", encoding="utf-8")
    (root / "PROVENANCE.md").write_text("synthetic provenance", encoding="utf-8")
    return root


def read_rows(root):
    with (root / "labels.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def save_rows(root, rows):
    fields = list(rows[0])
    with (root / "labels.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_fresh_rows(root):
    with (root / "labels_owner_review_v2.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def fresh_status(root, reviewer_count=0):
    (root / "review_status_owner_review_v2.json").write_text(json.dumps({
        "candidate_set_reviewed": False,
        "label_blinding_confirmed": False,
        "split_provenance_confirmed": True,
        "reviewer_count": reviewer_count,
        "review_completion_confirmed": False,
    }), encoding="utf-8")


def test_checked_in_synthetic_dataset_keeps_complete_pair_inventory():
    from eval.synthetic_dataset import validate_synthetic
    from eval.review_synthetic import DEFAULT_DATA_DIR

    result = validate_synthetic(DEFAULT_DATA_DIR)
    assert result["structural_ready"]
    assert result["job_count"] == 5
    assert result["profile_count"] == 40
    assert result["pair_count"] == 200
    assert result["pending_count"] == 0
    assert result["reviewed_count"] == 200
    assert result["human_review_complete"]
    assert result["human_review_attested"]
    assert result["dual_review"]["dual_review_ready"]
    assert result["test_evaluation_ready"] is (not (DEFAULT_DATA_DIR / "test_runs.log").exists())


def test_minimum_job_count_is_enforced(tmp_path):
    root = write_fixture(tmp_path / "data", jobs=4)
    result = validate_synthetic(root)
    assert any("at least 5 distinct jobs" in error for error in result["errors"])


def test_minimum_distinct_profile_count_is_enforced(tmp_path):
    root = write_fixture(tmp_path / "data", profiles=29)
    result = validate_synthetic(root)
    assert any("at least 30 distinct resumes" in error for error in result["errors"])


def test_duplicate_manifest_profile_id_is_rejected(tmp_path):
    root = write_fixture(tmp_path / "data")
    manifest = json.loads((root / "manifest.json").read_text())
    manifest["profile_ids"].append(manifest["profile_ids"][0])
    (root / "manifest.json").write_text(json.dumps(manifest))
    assert any("duplicate synthetic profile IDs" in error for error in validate_synthetic(root)["errors"])


def test_duplicate_job_id_is_rejected(tmp_path):
    root = write_fixture(tmp_path / "data")
    postings = json.loads((root / "postings.json").read_text())
    postings.append(dict(postings[0]))
    (root / "postings.json").write_text(json.dumps(postings))
    assert any("duplicate job IDs" in error for error in validate_synthetic(root)["errors"])


def test_missing_pair_and_duplicate_pair_are_reported(tmp_path):
    root = write_fixture(tmp_path / "data")
    rows = read_rows(root)
    save_rows(root, rows[:-1])
    result = validate_synthetic(root)
    assert any("job-resume combinations are missing" in error for error in result["errors"])
    assert any("expected at least 150 pair rows" in error for error in result["errors"])

    rows = read_rows(root)
    rows.append(dict(rows[0]))
    save_rows(root, rows)
    assert any("duplicate job-resume pairs" in error for error in validate_synthetic(root)["errors"])


def test_unknown_pair_references_and_non_binary_label_are_rejected(tmp_path):
    root = write_fixture(tmp_path / "data")
    rows = read_rows(root)
    rows[0]["cv_id"] = "SYN-999"
    rows[1]["label"] = "maybe"
    save_rows(root, rows)
    errors = validate_synthetic(root)["errors"]
    assert any("unknown IDs" in error for error in errors)
    assert any("non-binary label" in error for error in errors)


def test_reviewed_pair_requires_rationale_reviewer_and_valid_date(tmp_path):
    root = write_fixture(tmp_path / "data")
    rows = read_rows(root)
    rows[0].update({
        "label": "1", "notes": "", "reviewer": "", "review_status": "reviewed",
        "review_date": "2026-99-99",
    })
    save_rows(root, rows)
    errors = validate_synthetic(root)["errors"]
    assert any("missing a rationale" in error for error in errors)
    assert any("missing reviewer metadata" in error for error in errors)
    assert any("missing ISO review date" in error for error in errors)


def test_pending_pair_with_a_label_is_not_human_review_evidence(tmp_path):
    root = write_fixture(tmp_path / "data")
    rows = read_rows(root)
    rows[0]["label"] = "1"
    save_rows(root, rows)
    result = validate_synthetic(root)
    assert any("contains review data" in error for error in result["errors"])
    assert not result["human_review_complete"]


def test_job_split_leakage_and_historical_test_reuse_are_rejected(tmp_path):
    root = write_fixture(tmp_path / "data")
    split = json.loads((root / "split.json").read_text())
    split["test"][0] = split["dev"][0]
    (root / "split.json").write_text(json.dumps(split))
    assert any("split leakage" in error for error in validate_synthetic(root)["errors"])

    manifest = json.loads((root / "manifest.json").read_text())
    manifest["historical_test_jobs_excluded"] = ["job_3"]
    (root / "manifest.json").write_text(json.dumps(manifest))
    assert any("historical test job reused" in error for error in validate_synthetic(root)["errors"])


def test_fingerprint_is_stable_and_changes_with_dataset_content(tmp_path):
    root = write_fixture(tmp_path / "data")
    first = fingerprint(root)
    assert fingerprint(root) == first
    (root / "cvs" / "SYN-001.txt").write_text("different synthetic text", encoding="utf-8")
    assert fingerprint(root) != first


def test_evaluation_runner_refuses_pending_dataset_before_scoring(tmp_path, monkeypatch, capsys):
    from eval import run

    root = write_fixture(tmp_path / "pending-data")
    monkeypatch.setattr("sys.argv", [
        "eval.run", "--data-dir", str(root), "--final",
    ])
    monkeypatch.setattr(run, "compute", lambda *_: (_ for _ in ()).throw(AssertionError("scoring must not run")))

    assert run.main() == 1
    output = capsys.readouterr().out
    assert "Dataset is not valid" in output
    assert "must be 0 or 1" in output


def test_complete_review_rows_still_require_human_attestations(tmp_path):
    root = write_fixture(tmp_path / "data")
    rows = read_rows(root)
    for row in rows:
        row.update({
            "label": "0", "notes": "Test fixture rationale", "reviewer": "reviewer",
            "review_status": "reviewed", "review_date": "2026-11-13",
        })
    save_rows(root, rows)

    result = validate_synthetic(root)

    assert result["human_review_complete"]
    assert not result["human_review_attested"]
    assert not result["test_evaluation_ready"]


def test_review_cli_records_entered_decision_without_touching_original_labels(tmp_path, monkeypatch):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    original_path = root / "labels.csv"
    original_path.write_text(
        "posting_id,cv_id,label,notes,reviewer,review_status,review_date,dataset_version\n"
        "job_0,SYN-001,0,LEGACY_RATIONALE,old reviewer,reviewed,2026-01-01,legacy-v0\n",
        encoding="utf-8",
    )
    original_before = original_path.read_bytes()
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--job", "job_0",
        "--reviewer", "project owner",
    ])
    answers = iter(["1", "Evidence observed by the test reviewer", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert review_synthetic.main() == 0
    reviewed = [row for row in read_fresh_rows(root) if row["review_status"] == "reviewed"]
    assert len(reviewed) == 1
    assert reviewed[0]["label"] == "1"
    assert reviewed[0]["notes"] == "Evidence observed by the test reviewer"
    assert reviewed[0]["reviewer"] == "project owner"
    assert reviewed[0]["review_date"]
    assert reviewed[0]["review_id"]
    assert original_path.read_bytes() == original_before


def test_fresh_cli_never_reads_or_displays_legacy_labels_or_scores(tmp_path, monkeypatch, capsys):
    from pathlib import Path
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    (root / "labels.csv").write_text(
        "posting_id,cv_id,label,notes,reviewer,review_status,review_date,dataset_version\n"
        "job_0,SYN-001,LEGACY_LABEL_SENTINEL,LEGACY_RATIONALE_SENTINEL,r,reviewed,2026-01-01,v0\n",
        encoding="utf-8",
    )
    real_open = Path.open

    def guarded_open(path, *args, **kwargs):
        if path in {root / "labels.csv", root / "review_status.json"}:
            raise AssertionError(f"fresh review accessed legacy file {path.name}")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--job", "job_0",
        "--reviewer", "reviewer",
    ])
    answers = iter(["q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert review_synthetic.main() == 0
    output = capsys.readouterr().out
    assert "LEGACY_LABEL_SENTINEL" not in output
    assert "LEGACY_RATIONALE_SENTINEL" not in output
    assert "model score" not in output.lower()
    assert "ranking" not in output.lower()


def test_fresh_cli_rejects_bad_labels_and_requires_rationale(tmp_path, monkeypatch, capsys):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--job", "job_0",
        "--reviewer", "reviewer",
    ])
    answers = iter(["maybe", "2", "0", "   ", "A cited Python project and test evidence", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert review_synthetic.main() == 0
    output = capsys.readouterr().out
    assert "Invalid label" in output
    assert "non-empty rationale is required" in output
    reviewed = [row for row in read_fresh_rows(root) if row["review_status"] == "reviewed"]
    assert len(reviewed) == 1
    assert reviewed[0]["label"] == "0"
    assert reviewed[0]["notes"] == "A cited Python project and test evidence"


def test_review_can_resume_after_interruption_without_duplicate_pairs(tmp_path, monkeypatch):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    command = ["eval.review_synthetic", "--data-dir", str(root), "--fresh", "--reviewer", "reviewer"]
    monkeypatch.setattr("sys.argv", command)
    first_answers = iter(["1", "Reviewed in first session", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(first_answers))
    assert review_synthetic.main() == 0
    first_rows = read_fresh_rows(root)
    previously_reviewed = next(row for row in first_rows if row["review_status"] == "reviewed")

    monkeypatch.setattr("sys.argv", command)
    rest_answers = iter([answer for _ in range(149) for answer in ("0", "Reviewed in resumed session")])
    monkeypatch.setattr("builtins.input", lambda _: next(rest_answers))
    assert review_synthetic.main() == 0

    rows = read_fresh_rows(root)
    pairs = [(row["posting_id"], row["cv_id"]) for row in rows]
    assert len(rows) == 150
    assert len(set(pairs)) == 150
    assert all(row["review_status"] == "reviewed" for row in rows)
    retained = next(row for row in rows if row["review_id"] == previously_reviewed["review_id"])
    assert retained["notes"] == "Reviewed in first session"


def test_reconsideration_preserves_old_v2_record_in_history(tmp_path, monkeypatch, capsys):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--job", "job_0",
        "--reviewer", "reviewer",
    ])
    answers = iter(["1", "Initial independent rationale", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    old = next(row for row in read_fresh_rows(root) if row["review_status"] == "reviewed")

    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--reconsider", "--job", old["posting_id"],
        "--resume-id", old["cv_id"], "--reviewer", "reviewer",
    ])
    answers = iter(["0", "Reconsidered from the job requirements and resume evidence"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert review_synthetic.main() == 0
    reconsideration_output = capsys.readouterr().out

    active = next(row for row in read_fresh_rows(root) if row["cv_id"] == old["cv_id"] and row["posting_id"] == old["posting_id"])
    with (root / "labels_owner_review_v2_history.csv").open(newline="", encoding="utf-8") as handle:
        history = list(csv.DictReader(handle))
    assert active["label"] == "0"
    assert active["review_id"] != old["review_id"]
    assert len(history) == 1
    assert history[0]["review_id"] == old["review_id"]
    assert history[0]["notes"] == "Initial independent rationale"
    assert history[0]["superseded_by_review_id"] == active["review_id"]
    assert "Initial independent rationale" not in reconsideration_output


def test_duplicate_fresh_pair_records_are_not_overwritten(tmp_path, monkeypatch, capsys):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    with (root / "labels_owner_review_v2.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = review_synthetic.FIELDS
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        row = {field: "" for field in fields}
        row.update({"posting_id": "job_0", "cv_id": "SYN-001", "review_status": "pending", "dataset_version": "synthetic-test-v1"})
        writer.writerow(row)
        writer.writerow(row)
    before = (root / "labels_owner_review_v2.csv").read_bytes()
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--reviewer", "reviewer",
    ])

    assert review_synthetic.main() == 1
    assert (root / "labels_owner_review_v2.csv").read_bytes() == before
    assert "duplicate pairs" in capsys.readouterr().out


def test_duplicate_fresh_review_ids_are_not_resumed(tmp_path, monkeypatch, capsys):
    from eval import review_synthetic

    root = write_fixture(tmp_path / "data")
    from eval.review_synthetic import expected_pairs
    postings = json.loads((root / "postings.json").read_text())
    profiles = {path.stem: path.read_text() for path in (root / "cvs").glob("*.txt")}
    version = json.loads((root / "manifest.json").read_text())["dataset_version"]
    _, rows = review_synthetic.initialize_or_load_review(root, expected_pairs(postings, profiles), version)
    for row in rows[:2]:
        row.update({
            "label": "1", "notes": "Evidence in the synthetic fixture", "reviewer": "reviewer",
            "review_status": "reviewed", "review_date": "2026-11-13", "review_id": "same-id",
        })
    review_synthetic.atomic_write_csv(root / "labels_owner_review_v2.csv", review_synthetic.FIELDS, rows)
    before = (root / "labels_owner_review_v2.csv").read_bytes()
    monkeypatch.setattr("sys.argv", [
        "eval.review_synthetic", "--data-dir", str(root), "--fresh", "--reviewer", "reviewer",
    ])

    assert review_synthetic.main() == 1
    assert (root / "labels_owner_review_v2.csv").read_bytes() == before
    assert "duplicate review IDs" in capsys.readouterr().out


def test_validator_accepts_selected_fresh_review_output(tmp_path):
    root = write_fixture(tmp_path / "data")
    fresh_status(root)
    from eval.review_synthetic import initialize_or_load_review, expected_pairs
    postings = json.loads((root / "postings.json").read_text())
    profiles = {path.stem: path.read_text() for path in (root / "cvs").glob("*.txt")}
    version = json.loads((root / "manifest.json").read_text())["dataset_version"]
    initialize_or_load_review(root, expected_pairs(postings, profiles), version)

    result = validate_synthetic(
        root,
        review_file="labels_owner_review_v2.csv",
        review_status_file="review_status_owner_review_v2.json",
    )

    assert result["structural_ready"]
    assert result["pair_count"] == 150
    assert result["pending_count"] == 150
    assert not result["human_review_complete"]
    assert not result["test_evaluation_ready"]


def _write_schema_v2_fixture(root):
    import hashlib

    (root / "cvs").mkdir(parents=True)
    job_ids = [f"job_{index}" for index in range(1, 6)]
    profile_ids = [f"SYN-{index:03}" for index in range(1, 41)]
    postings = [
        {
            "id": job_id,
            "title": f"Synthetic role {index}",
            "description": "Fictional role",
            "required_skills": ["Python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
            "synthetic": True,
        }
        for index, job_id in enumerate(job_ids, start=1)
    ]
    (root / "postings.json").write_text(json.dumps(postings), encoding="utf-8")
    for index, profile_id in enumerate(profile_ids):
        (root / "cvs" / f"{profile_id}.txt").write_text(
            f"{profile_id} Profile\n\nEXPERIENCE\nDeveloper (Jan 2024 - Dec 2025)\n- Project {index}\n",
            encoding="utf-8",
        )
    version = "synthetic-test-v2"
    (root / "split.json").write_text(json.dumps({
        "dataset_version": version,
        "status": "pending_owner_confirmation",
        "dev": job_ids[:2],
        "test": job_ids[2:],
        "historical_test_jobs_excluded": ["p3"],
    }), encoding="utf-8")
    (root / "review_status.json").write_text(json.dumps({
        "dataset_version": version,
        "status": "pending_human_review",
        "candidate_set_reviewed": False,
        "label_blinding_confirmed": False,
        "split_provenance_confirmed": False,
        "review_completion_confirmed": False,
        "reviewer_count": 0,
        "min_required_reviewers": 2,
        "agreement_computed": False,
        "adjudication_complete": False,
        "labels_frozen": False,
    }), encoding="utf-8")
    fields = [
        "posting_id", "cv_id", "label", "reviewer", "review_date",
        "review_timestamp", "notes", "confidence", "review_status",
        "disagreement_status", "adjudication_status", "dataset_version", "review_id",
    ]
    rows = [
        {
            "posting_id": job_id,
            "cv_id": profile_id,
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
        for job_id in job_ids
        for profile_id in profile_ids
    ]
    with (root / "labels_review_template.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (root / "RUBRIC.md").write_text("synthetic rubric", encoding="utf-8")
    (root / "PROVENANCE.md").write_text("synthetic provenance", encoding="utf-8")

    hash_targets = [
        "PROVENANCE.md",
        "RUBRIC.md",
        "labels_review_template.csv",
        "postings.json",
        "review_status.json",
        "split.json",
        *[f"cvs/{cid}.txt" for cid in profile_ids],
    ]
    file_hashes = {
        rel: hashlib.sha256((root / rel).read_bytes()).hexdigest()
        for rel in sorted(hash_targets)
    }
    (root / "manifest.json").write_text(json.dumps({
        "schema_version": "2.0",
        "dataset_version": version,
        "experience_reference_date": "2026-11-22",
        "source": "Synthetic schema 2.0 test fixture",
        "postings_freeze": {
            "frozen": True,
            "frozen_date": "2026-11-22",
            "postings_file": "postings.json",
            "postings_sha256": hashlib.sha256((root / "postings.json").read_bytes()).hexdigest(),
            "job_count": 5,
        },
        "job_count": 5,
        "profile_count": 40,
        "pair_count": 200,
        "job_ids": job_ids,
        "profile_ids": profile_ids,
        "cv_files": [f"cvs/{cid}.txt" for cid in profile_ids],
        "historical_test_jobs_excluded": ["p3"],
        "split_locked_before_tuning": True,
        "labeling": {
            "status": "pending_human_review",
            "review_file": "labels_review_template.csv",
            "review_status_file": "review_status.json",
            "min_independent_reviewers": 2,
            "final_labels_generated_by_agent": False,
        },
        "file_hashes": file_hashes,
    }), encoding="utf-8")
    return root


def test_schema_v2_manifest_file_hashes_and_cv_inventory_checks(tmp_path):
    root = _write_schema_v2_fixture(tmp_path / "v2")
    baseline = validate_synthetic(root)
    assert baseline["structural_ready"]
    assert baseline["profile_count"] == 40
    assert baseline["pair_count"] == 200
    assert baseline["pending_count"] == 200

    # Tamper a CV without updating file_hashes -> SHA-256 mismatch caught.
    (root / "cvs" / "SYN-001.txt").write_text("SYN-001 modified content", encoding="utf-8")
    tampered = validate_synthetic(root)
    assert any("SHA-256 mismatch for cvs/SYN-001.txt" in error for error in tampered["errors"])

    # Pending row carrying extra schema 2.0 fields must fail.
    root2 = _write_schema_v2_fixture(tmp_path / "v2_pending")
    template_path = root2 / "labels_review_template.csv"
    with template_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["confidence"] = "high"
    with template_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    pending_err = validate_synthetic(root2)
    assert any("contains review data" in error for error in pending_err["errors"])


def test_schema_v2_requires_multi_reviewer_agreement_adjudication_and_freeze(tmp_path):
    import hashlib
    from eval.adjudicate import build_adjudication_record, consolidate_dual_reviews
    from eval.agreement import compute_dual_agreement
    from eval.dual_review import (
        ADJUDICATION_FIELDS,
        SCHEMA_V2_FIELDS,
        atomic_write_csv,
        atomic_write_json,
    )

    root = _write_schema_v2_fixture(tmp_path / "v2_ready")
    template_path = root / "labels_review_template.csv"
    with template_path.open(newline="", encoding="utf-8") as handle:
        base_rows = list(csv.DictReader(handle))

    # Shortcut consolidated CSV without isolated Reviewer A / B submissions remains blocked.
    shortcut_rows = [
        {
            **row,
            "label": "1" if idx % 10 == 0 else "0",
            "reviewer": "rev_a" if idx % 2 == 0 else "rev_b",
            "review_date": "2026-11-22",
            "review_timestamp": "2026-11-22T09:00:00Z",
            "notes": f"Shortcut rationale {idx}",
            "confidence": "high",
            "review_status": "reviewed",
            "disagreement_status": "agreed",
            "adjudication_status": "not_needed",
            "review_id": f"shortcut-{idx}",
        }
        for idx, row in enumerate(base_rows)
    ]
    atomic_write_csv(template_path, SCHEMA_V2_FIELDS, shortcut_rows)
    (root / "review_status.json").write_text(json.dumps({
        "dataset_version": "synthetic-test-v2",
        "status": "approved",
        "candidate_set_reviewed": True,
        "label_blinding_confirmed": True,
        "split_provenance_confirmed": True,
        "review_completion_confirmed": True,
        "reviewer_count": 2,
        "min_required_reviewers": 2,
        "independent_reviewers": ["rev_a", "rev_b"],
        "independent_reviews_completed": 2,
        "agreement_computed": True,
        "adjudication_complete": True,
        "labels_frozen": True,
        "label_provenance_record": {"method": "test"},
    }), encoding="utf-8")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for rel in ("labels_review_template.csv", "review_status.json"):
        manifest["file_hashes"][rel] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    blocked_shortcut = validate_synthetic(root)
    assert not blocked_shortcut["test_evaluation_ready"]

    # Build genuine independent Reviewer A & Reviewer B submissions with one disagreement at index 0.
    rev_a_rows = []
    rev_b_rows = []
    for idx, row in enumerate(base_rows):
        label_a = "1" if idx % 10 == 0 else "0"
        label_b = "0" if idx == 0 else label_a
        rev_a_rows.append({
            **row,
            "label": label_a,
            "reviewer": "rev_a",
            "review_date": "2026-11-22",
            "review_timestamp": "2026-11-22T09:00:00Z",
            "notes": f"Independent A evidence {idx}",
            "confidence": "high",
            "review_status": "reviewed",
            "disagreement_status": "",
            "adjudication_status": "",
            "review_id": f"rev-a-{idx}",
        })
        rev_b_rows.append({
            **row,
            "label": label_b,
            "reviewer": "rev_b",
            "review_date": "2026-11-22",
            "review_timestamp": "2026-11-22T10:00:00Z",
            "notes": f"Independent B evidence {idx}",
            "confidence": "medium",
            "review_status": "reviewed",
            "disagreement_status": "",
            "adjudication_status": "",
            "review_id": f"rev-b-{idx}",
        })

    atomic_write_csv(root / "reviews" / "reviewer_a.csv", SCHEMA_V2_FIELDS, rev_a_rows)
    atomic_write_csv(root / "reviews" / "reviewer_b.csv", SCHEMA_V2_FIELDS, rev_b_rows)
    agreement_report = compute_dual_agreement(root)
    assert agreement_report["agreement_complete"]
    assert agreement_report["overall"]["disagreements"] == 1
    atomic_write_json(root / "reviews" / "agreement_report.json", agreement_report)

    # Restore pending consolidated template while disagreement is still unresolved.
    atomic_write_csv(template_path, SCHEMA_V2_FIELDS, base_rows)
    (root / "review_status.json").write_text(json.dumps({
        "dataset_version": "synthetic-test-v2",
        "status": "reviewed_pending_adjudication",
        "candidate_set_reviewed": True,
        "label_blinding_confirmed": True,
        "split_provenance_confirmed": True,
        "review_completion_confirmed": True,
        "reviewer_count": 2,
        "min_required_reviewers": 2,
        "independent_reviewers": ["rev_a", "rev_b"],
        "independent_reviews_completed": 2,
        "agreement_computed": True,
        "disagreements_identified": 1,
        "adjudication_complete": False,
        "labels_frozen": False,
        "label_provenance_record": None,
    }), encoding="utf-8")
    for rel in ("labels_review_template.csv", "review_status.json"):
        manifest["file_hashes"][rel] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    partial = validate_synthetic(root)
    assert partial["structural_ready"]
    assert not partial["test_evaluation_ready"]
    assert any("disagreement adjudication is not complete" in w for w in partial["warnings"])
    assert any("split status is 'pending_owner_confirmation'" in w for w in partial["warnings"])

    # Adjudicate disagreement explicitly, consolidate, finalize split/status -> evaluation ready.
    adj_rec = build_adjudication_record(
        (rev_a_rows[0]["posting_id"], rev_a_rows[0]["cv_id"]),
        rev_a_rows[0],
        rev_b_rows[0],
        adjudicated_label="1",
        adjudicated_confidence="high",
        adjudication_notes="Explicit rubric verification confirms required competencies.",
        adjudicator="adj_owner",
        dataset_version="synthetic-test-v2",
    )
    atomic_write_csv(root / "reviews" / "adjudication.csv", ADJUDICATION_FIELDS, [adj_rec])
    _, cons_errors = consolidate_dual_reviews(
        root,
        root / "reviews" / "reviewer_a.csv",
        root / "reviews" / "reviewer_b.csv",
        root / "reviews" / "adjudication.csv",
        template_path,
    )
    assert cons_errors == []

    split = json.loads((root / "split.json").read_text(encoding="utf-8"))
    split["status"] = "finalized"
    (root / "split.json").write_text(json.dumps(split), encoding="utf-8")
    status = json.loads((root / "review_status.json").read_text(encoding="utf-8"))
    status.update({
        "status": "approved",
        "adjudication_complete": True,
        "labels_frozen": True,
        "label_provenance_record": {
            "adjudicated_pairs": 1,
            "agreed_pairs": 199,
            "agreement_report": "reviews/agreement_report.json",
        },
    })
    (root / "review_status.json").write_text(json.dumps(status), encoding="utf-8")
    for rel in ("split.json", "labels_review_template.csv", "review_status.json"):
        manifest["file_hashes"][rel] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    ready = validate_synthetic(root)
    assert ready["structural_ready"]
    assert ready["human_review_complete"]
    assert ready["human_review_attested"]
    assert ready["dual_review"]["dual_review_ready"]
    assert ready["test_evaluation_ready"]


def test_check_cv_dates_rejects_reversed_and_future_experience_dates():
    from eval.synthetic_dataset import check_cv_dates

    reversed_cv = "EXPERIENCE\nDeveloper\nMay 2025 - January 2025\n"
    future_cv = "EXPERIENCE\nDeveloper\nNovember 2026 - Present\n"
    project_only_future_like = (
        "EXPERIENCE\nDeveloper\nJan 2024 - Jun 2025\n"
        "PROJECTS\nFuture concept (May 2025 - Jan 2025)\n"
    )
    assert any("precedes or equals start" in msg for msg in check_cv_dates(reversed_cv))
    assert any("in the future" in msg for msg in check_cv_dates(future_cv))
    assert check_cv_dates(project_only_future_like) == []


def test_active_synthetic_dataset_integrity_dates_split_and_isolation():
    import re
    from eval.dataset import load
    from eval.pii import find_pii
    from eval.review_synthetic import DEFAULT_DATA_DIR
    from eval.synthetic_dataset import check_cv_dates

    manifest = json.loads((DEFAULT_DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    split = json.loads((DEFAULT_DATA_DIR / "split.json").read_text(encoding="utf-8"))
    assert manifest["dataset_version"] == "synthetic-it-roles-v2"
    assert manifest["profile_count"] == 40
    assert manifest["job_count"] == 5
    assert manifest["pair_count"] == 200
    assert manifest["labeling"]["status"] == "pending_human_review"
    assert manifest["labeling"]["inherited_labels_from_v1"] is False

    expected_ids = [f"SYN-{i:03}" for i in range(1, 41)]
    cv_files = sorted((DEFAULT_DATA_DIR / "cvs").glob("*.txt"))
    assert [p.stem for p in cv_files] == expected_ids
    assert manifest["profile_ids"] == expected_ids
    assert manifest["cv_files"] == [f"cvs/{cid}.txt" for cid in expected_ids]

    raw_manifest = DEFAULT_DATA_DIR.parents[1] / "raw" / "manifest.csv"
    raw_names = set()
    if raw_manifest.is_file():
        with raw_manifest.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                for part in (row.get("names") or "").split(";"):
                    if part.strip():
                        raw_names.add(part.strip())

    normalized_set = set()
    for path in cv_files:
        text = path.read_text(encoding="utf-8")
        assert find_pii(text) == [], f"PII detected in {path.name}"
        assert check_cv_dates(text) == [], f"Date issue in {path.name}"
        norm = re.sub(r"\s+", " ", text).strip().casefold()
        assert norm not in normalized_set, f"Duplicate normalized text in {path.name}"
        normalized_set.add(norm)
        for name in raw_names:
            pattern = r"\s+".join(re.escape(part) for part in name.split())
            assert not re.search(rf"\b{pattern}\b", text, re.IGNORECASE), (
                f"Name leak {name!r} in {path.name}"
            )

    assert split["dev"] == ["synthetic_job_02", "synthetic_job_03"]
    assert split["test"] == ["synthetic_job_01", "synthetic_job_04", "synthetic_job_05"]
    assert set(split["dev"]).isdisjoint(split["test"])
    assert "p3" in split["historical_test_jobs_excluded"]

    ds = load(DEFAULT_DATA_DIR)
    assert ds.review_file == "labels_review_template.csv"
    assert ds.review_status_file == "review_status.json"
    assert sorted(ds.cvs) == expected_ids


def test_evaluation_runner_refuses_active_pending_synthetic_dataset_before_scoring(
    tmp_path, monkeypatch, capsys
):
    from eval import run

    pending_dir = _write_schema_v2_fixture(tmp_path / "pending_v2")
    monkeypatch.setattr(
        run,
        "compute",
        lambda *_: (_ for _ in ()).throw(AssertionError("scoring must not run on pending dataset")),
    )
    for argv in (
        ["eval.run", "--data-dir", str(pending_dir)],
        ["eval.run", "--data-dir", str(pending_dir), "--final"],
    ):
        monkeypatch.setattr("sys.argv", argv)
        assert run.main() == 1
        out = capsys.readouterr().out
        assert "Dataset is not valid" in out
        assert "must be 0 or 1" in out


def test_parent_archive_integrity_and_original_v1_validation():
    import hashlib
    from eval.review_synthetic import DEFAULT_DATA_DIR

    manifest = json.loads((DEFAULT_DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    parent = manifest["parent_archive"]
    repo_root = DEFAULT_DATA_DIR.parents[3]
    archive_dir = repo_root / parent["archive_path"]
    archive_manifest = json.loads((repo_root / parent["archive_manifest"]).read_text(encoding="utf-8"))

    assert archive_dir.is_dir()
    assert archive_manifest["file_count"] == 43
    for rel_path, info in archive_manifest["files"].items():
        archived_file = archive_dir / rel_path
        assert archived_file.is_file()
        assert hashlib.sha256(archived_file.read_bytes()).hexdigest() == info["sha256"]
        assert archived_file.stat().st_size == info["bytes"]

    v1_check = validate_synthetic(
        archive_dir,
        review_file="labels_owner_review_v2.csv",
        review_status_file="review_status_owner_review_v2.json",
    )
    assert v1_check["structural_ready"]
    assert v1_check["job_count"] == 5
    assert v1_check["profile_count"] == 30
    assert v1_check["pair_count"] == 150
    assert v1_check["fingerprint"] == parent["archived_dataset_fingerprint_sha256"]


def test_experience_reference_date_resolution_and_determinism(tmp_path):
    from datetime import date
    import pytest
    from app.services.fields import years_of_experience
    from eval.config import AS_OF
    from eval.dataset import load, resolve_experience_reference_date
    from eval.review_synthetic import DEFAULT_DATA_DIR

    # Active v2 dataset pins 2026-11-22 and propagates it deterministically.
    ds = load(DEFAULT_DATA_DIR)
    assert ds.as_of == date(2026, 11, 22)
    assert ds.schema_version == "2.0"
    assert ds.dataset_version == "synthetic-it-roles-v2"

    # Present roles resolve deterministically against ds.as_of (2026-11-22).
    assert years_of_experience(ds.cvs["SYN-001"], as_of=ds.as_of) == 1.7
    assert years_of_experience(ds.cvs["SYN-001"], as_of=ds.as_of) == 1.7
    assert years_of_experience(ds.cvs["SYN-033"], as_of=ds.as_of) == 6.8

    # Archived v1 falls back to historical AS_OF (2026-10-20).
    manifest = json.loads((DEFAULT_DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    archive_dir = DEFAULT_DATA_DIR.parents[3] / manifest["parent_archive"]["archive_path"]
    assert resolve_experience_reference_date(archive_dir) == AS_OF

    # Missing or malformed experience_reference_date fails loudly on schema 2.0.
    bad_missing = _write_schema_v2_fixture(tmp_path / "missing_date")
    m = json.loads((bad_missing / "manifest.json").read_text(encoding="utf-8"))
    del m["experience_reference_date"]
    (bad_missing / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(ValueError, match="experience_reference_date"):
        resolve_experience_reference_date(bad_missing)
    assert any("experience_reference_date" in e for e in validate_synthetic(bad_missing)["errors"])

    for invalid_val in ("2026/11/22", "2026-13-40", 20261122):
        bad_fmt = _write_schema_v2_fixture(tmp_path / f"bad_{invalid_val}")
        m2 = json.loads((bad_fmt / "manifest.json").read_text(encoding="utf-8"))
        m2["experience_reference_date"] = invalid_val
        (bad_fmt / "manifest.json").write_text(json.dumps(m2), encoding="utf-8")
        with pytest.raises(ValueError, match="invalid experience_reference_date"):
            resolve_experience_reference_date(bad_fmt)
        assert any("invalid experience_reference_date" in e for e in validate_synthetic(bad_fmt)["errors"])


def test_frozen_postings_digest_and_tamper_detection(tmp_path):
    import hashlib
    from eval.review_synthetic import DEFAULT_DATA_DIR

    manifest = json.loads((DEFAULT_DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    actual_sha = hashlib.sha256((DEFAULT_DATA_DIR / "postings.json").read_bytes()).hexdigest()
    assert actual_sha == "0606e8c6990adc5ca3639e63e7898595b3d97fe9670fdc149d6fa6f8d88820ef"
    assert manifest["postings_freeze"]["frozen"] is True
    assert manifest["postings_freeze"]["postings_sha256"] == actual_sha
    assert manifest["postings_freeze"]["job_count"] == 5

    # Tampering postings.json in a schema 2.0 fixture fails freeze validation.
    root = _write_schema_v2_fixture(tmp_path / "tampered_postings")
    postings = json.loads((root / "postings.json").read_text(encoding="utf-8"))
    postings[0]["min_years_experience"] = 3
    (root / "postings.json").write_text(json.dumps(postings), encoding="utf-8")
    errs = validate_synthetic(root)["errors"]
    assert any("postings_freeze" in e or "SHA-256 mismatch for postings.json" in e for e in errs)


def test_finalized_split_and_active_rubric_evidence_and_enums():
    from eval.review_synthetic import DEFAULT_DATA_DIR
    from eval.synthetic_dataset import (
        VALID_ADJUDICATION_VALUES,
        VALID_CONFIDENCE_VALUES,
        VALID_DISAGREEMENT_VALUES,
    )

    split = json.loads((DEFAULT_DATA_DIR / "split.json").read_text(encoding="utf-8"))
    assert split["status"] == "finalized"
    assert split["split_type"] == "job_disjoint_shared_cv_pool"
    assert split["dev"] == ["synthetic_job_02", "synthetic_job_03"]
    assert split["test"] == ["synthetic_job_01", "synthetic_job_04", "synthetic_job_05"]
    assert split["historical_test_jobs_excluded"] == ["p3"]

    validated = validate_synthetic(DEFAULT_DATA_DIR)
    assert validated["structural_ready"]
    assert validated["experience_reference_date"] == "2026-11-22"
    assert not any("split status" in w for w in validated["warnings"])
    assert validated["human_review_complete"]
    assert validated["human_review_attested"]
    assert validated["dual_review"]["dual_review_ready"]
    assert validated["test_evaluation_ready"] is (not (DEFAULT_DATA_DIR / "test_runs.log").exists())

    rubric = (DEFAULT_DATA_DIR / "RUBRIC.md").read_text(encoding="utf-8")
    for phrase in (
        "2026-11-22",
        "Demonstrated professional skill",
        "Demonstrated academic project skill",
        "Unsupported keyword-list skill",
        "Familiarity-only skill",
        "Explicitly negated or disclaimed skill",
        "Required vs. Preferred Skills",
        "Missing education section",
        "Unsupported Self-Reported Experience Claims",
    ):
        assert phrase in rubric
    for enum_set in (VALID_CONFIDENCE_VALUES, VALID_DISAGREEMENT_VALUES, VALID_ADJUDICATION_VALUES):
        for val in enum_set:
            if val:
                assert f'"{val}"' in rubric


def test_eval_clis_require_explicit_data_dir_and_print_identity(monkeypatch, capsys):
    import pytest
    from eval import adjudicate, agreement, evidence, peek, review_synthetic, run, tune, validate as eval_validate
    from eval.review_synthetic import DEFAULT_DATA_DIR

    for mod in (eval_validate, run, tune, peek, evidence, review_synthetic, agreement, adjudicate):
        monkeypatch.setattr("sys.argv", [mod.__name__])
        with pytest.raises(SystemExit) as exc:
            mod.main()
        assert exc.value.code == 2
        capsys.readouterr()

    # Active benchmark explicit selection prints v2 identity.
    monkeypatch.setattr("sys.argv", ["eval.validate", "--data-dir", str(DEFAULT_DATA_DIR)])
    assert eval_validate.main() == 0
    out_v2 = capsys.readouterr().out
    assert "DATASET [ACTIVE]: synthetic-it-roles-v2" in out_v2
    assert "schema=2.0" in out_v2
    assert "as_of=2026-11-22" in out_v2
    assert "5 jobs, 40 distinct resumes, 200 pairs" in out_v2
    assert "HUMAN REVIEW: complete; 200 reviewed, 0 pending" in out_v2
    assert "REVIEW ATTESTATION: confirmed" in out_v2
    expected_eval_line = (
        "EVALUATION: blocked"
        if (DEFAULT_DATA_DIR / "test_runs.log").exists()
        else "EVALUATION: ready"
    )
    assert expected_eval_line in out_v2

    # Archive explicit selection remains deliberate and isolated.
    manifest = json.loads((DEFAULT_DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    archive_dir = DEFAULT_DATA_DIR.parents[3] / manifest["parent_archive"]["archive_path"]
    monkeypatch.setattr("sys.argv", ["eval.validate", "--data-dir", str(archive_dir)])
    assert eval_validate.main() == 0
    out_arch = capsys.readouterr().out
    assert "DATASET [ARCHIVE]: synthetic-it-roles-v1" in out_arch
    assert "as_of=2026-10-20" in out_arch
    assert "5 jobs, 30 distinct resumes, 150 pairs" in out_arch
    assert manifest["parent_archive"]["archived_dataset_fingerprint_sha256"] in out_arch


def test_check_cv_dates_handles_same_year_numeric_and_iso_ranges():
    from datetime import date
    from eval.synthetic_dataset import check_cv_dates

    as_of = date(2026, 11, 22)
    valid_cv = (
        "WORK EXPERIENCE\n"
        "Freelance Dev (Jan–Feb 2024)\n"
        "Backend Engineer 03/2024 - 09/2025\n"
        "Data Analyst 2025-10 - 2026-06\n"
    )
    assert check_cv_dates(valid_cv, as_of=as_of) == []

    invalid_cv = (
        "WORK EXPERIENCE\n"
        "Reversed Range (Mar–Jan 2024)\n"
        "Future Range (Jan–Feb 2027)\n"
    )
    errors = check_cv_dates(invalid_cv, as_of=as_of)
    assert any("precedes or equals start" in err for err in errors)
    assert any("future relative to 2026-11-22" in err for err in errors)
