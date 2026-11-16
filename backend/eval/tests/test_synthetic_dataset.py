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
    assert result["profile_count"] == 30
    assert result["pair_count"] == 150
    assert result["pending_count"] + result["reviewed_count"] == 150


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
