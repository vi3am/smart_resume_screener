import csv
import json
from types import SimpleNamespace

import pytest

from eval import run
from eval.dataset import load, validate
from eval.synthetic_dataset import validate_synthetic

V2_LABELS = "labels_owner_review_v2.csv"
V2_STATUS = "review_status_owner_review_v2.json"
JOB_IDS = [f"synthetic_job_{index:02}" for index in range(1, 6)]
CV_IDS = [f"SYN-{index:03}" for index in range(1, 31)]


def make_synthetic_fixture(root):
    cvs = root / "cvs"
    cvs.mkdir(parents=True)
    postings = [
        {
            "id": job_id,
            "title": f"Synthetic job {index}",
            "description": "Fictional role for evaluator tests",
            "required_skills": ["Python"],
            "min_years_experience": 1,
            "min_education_level": "bachelor",
        }
        for index, job_id in enumerate(JOB_IDS, start=1)
    ]
    (root / "postings.json").write_text(json.dumps(postings), encoding="utf-8")
    for cv_id in CV_IDS:
        (cvs / f"{cv_id}.txt").write_text(f"Synthetic resume {cv_id}", encoding="utf-8")
    version = "synthetic-fixture-v1"
    (root / "manifest.json").write_text(json.dumps({
        "dataset_version": version,
        "source": "Synthetic test fixture",
        "job_ids": JOB_IDS,
        "profile_ids": CV_IDS,
        "historical_test_jobs_excluded": ["p3"],
        "split_locked_before_tuning": True,
        "labeling": {"final_labels_generated_by_agent": False},
    }), encoding="utf-8")
    (root / "split.json").write_text(json.dumps({
        "dev": JOB_IDS[:2],
        "test": JOB_IDS[2:],
        "historical_test_jobs_excluded": ["p3"],
    }), encoding="utf-8")
    (root / "RUBRIC.md").write_text("Synthetic fixture rubric", encoding="utf-8")
    (root / "PROVENANCE.md").write_text("Synthetic fixture provenance", encoding="utf-8")

    legacy_fields = [
        "posting_id", "cv_id", "label", "notes", "reviewer", "review_status",
        "review_date", "dataset_version",
    ]
    v2_fields = legacy_fields + ["review_id"]
    legacy_rows, v2_rows = [], []
    for job_id in JOB_IDS:
        for index, cv_id in enumerate(CV_IDS):
            base = {
                "posting_id": job_id,
                "cv_id": cv_id,
                "reviewer": "fixture reviewer",
                "review_status": "reviewed",
                "review_date": "2026-11-14",
                "dataset_version": version,
                "notes": f"Synthetic evidence rationale for {cv_id}",
            }
            legacy_rows.append({**base, "label": "1" if index >= 25 else "0"})
            v2_rows.append({
                **base,
                "label": "1" if index < 5 else "0",
                "review_id": f"{job_id}-{cv_id}",
            })
    for filename, fields, rows in (
        ("labels.csv", legacy_fields, legacy_rows),
        (V2_LABELS, v2_fields, v2_rows),
    ):
        with (root / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    (root / "review_status.json").write_text(json.dumps({
        "candidate_set_reviewed": False,
        "label_blinding_confirmed": False,
        "split_provenance_confirmed": False,
        "review_completion_confirmed": False,
        "reviewer_count": 0,
    }), encoding="utf-8")
    (root / V2_STATUS).write_text(json.dumps({
        "candidate_set_reviewed": True,
        "label_blinding_confirmed": True,
        "split_provenance_confirmed": True,
        "review_completion_confirmed": True,
        "reviewer_count": 1,
    }), encoding="utf-8")
    return root


def fake_components(_dataset, posting_ids):
    return {
        pid: {
            cv_id: SimpleNamespace(
                skills=100 - index,
                experience=100 - index,
                education=100 - index,
                semantic=100 - index,
            )
            for index, cv_id in enumerate(CV_IDS)
        }
        for pid in posting_ids
    }


def test_synthetic_loader_defaults_to_v2_labels_and_status(tmp_path):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")

    dataset = load(root)

    assert dataset.review_file == V2_LABELS
    assert dataset.review_status_file == V2_STATUS
    assert dataset.review_status["label_blinding_confirmed"] is True
    assert len(dataset.relevant(JOB_IDS[0])) == 5
    assert dataset.relevant(JOB_IDS[0]) == set(CV_IDS[:5])


@pytest.mark.parametrize("missing_name", [V2_LABELS, V2_STATUS])
def test_synthetic_loader_fails_without_v2_input_and_never_falls_back(tmp_path, missing_name):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    (root / missing_name).unlink()

    with pytest.raises(FileNotFoundError, match=missing_name):
        load(root)


def test_dev_evaluation_uses_v2_metrics_and_records_selected_sources(
    tmp_path, monkeypatch
):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    output = tmp_path / "dev-v2.json"
    captured = {}
    monkeypatch.setattr(run, "compute", lambda ds, pids: (captured.update(jobs=list(pids)) or fake_components(ds, pids)))
    monkeypatch.setattr("sys.argv", [
        "eval.run", "--data-dir", str(root), "--output", str(output),
    ])

    assert run.main() == 0
    report = json.loads(output.read_text(encoding="utf-8"))

    assert captured["jobs"] == JOB_IDS[:2]
    assert report["dataset"]["review_file"] == V2_LABELS
    assert report["dataset"]["review_status_file"] == V2_STATUS
    assert report["experiment"]["job_ids"] == JOB_IDS[:2]
    assert report["results"]["hybrid"][JOB_IDS[0]]["p@5"] == 1.0
    assert report["macro_average"]["hybrid"]["p@5"] == 1.0


def test_validator_and_evaluator_share_selected_fingerprint(tmp_path):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    validated = validate_synthetic(root, V2_LABELS, V2_STATUS)
    evaluator_fingerprint = run.dataset_fingerprint(root)
    assert evaluator_fingerprint == validated["fingerprint"]

    labels_path = root / V2_LABELS
    with labels_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["label"] = "0"
    with labels_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    assert run.dataset_fingerprint(root) != evaluator_fingerprint
    assert run.dataset_fingerprint(root) == validate_synthetic(root, V2_LABELS, V2_STATUS)["fingerprint"]


def test_dev_and_mocked_final_select_expected_disjoint_jobs_and_isolate_log(
    tmp_path, monkeypatch, capsys
):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    output = tmp_path / "final.json"
    captured = []

    def compute(_ds, pids):
        captured.append(list(pids))
        return fake_components(_ds, pids)

    monkeypatch.setattr(run, "compute", compute)
    monkeypatch.setattr("sys.argv", [
        "eval.run", "--data-dir", str(root), "--final", "--output", str(output),
    ])

    assert run.main() == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert captured == [JOB_IDS[2:]]
    assert report["experiment"]["job_ids"] == JOB_IDS[2:]
    assert set(JOB_IDS[:2]).isdisjoint(report["experiment"]["job_ids"])
    assert (root / "test_runs.log").is_file()
    assert (root / "test_runs.log").parent == root
    assert run.TEST_LOG.resolve() != (root / "test_runs.log").resolve()
    assert "Logged to" in capsys.readouterr().out


def test_final_repeats_block_by_default_and_again_warns_and_logs(tmp_path, monkeypatch, capsys):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    log = root / "test_runs.log"
    log.write_text("prior fixture run\n", encoding="utf-8")
    output = tmp_path / "final.json"
    calls = []
    monkeypatch.setattr(run, "compute", lambda ds, pids: (calls.append(list(pids)) or fake_components(ds, pids)))
    monkeypatch.setattr("sys.argv", [
        "eval.run", "--data-dir", str(root), "--final", "--output", str(output),
    ])

    assert run.main() == 1
    assert calls == []
    assert "already evaluated" in capsys.readouterr().out

    monkeypatch.setattr("sys.argv", [
        "eval.run", "--data-dir", str(root), "--final", "--again", "--output", str(output),
    ])
    assert run.main() == 0
    out = capsys.readouterr().out
    assert "WARNING: --again authorizes another final test run" in out
    assert calls == [JOB_IDS[2:]]
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_runner_validation_rejects_historical_job_in_test_split(tmp_path):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    split_path = root / "split.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))
    split["test"][-1] = "p3"
    split_path.write_text(json.dumps(split), encoding="utf-8")
    dataset = load(root)

    errors, _ = validate(dataset)

    assert any("historically excluded jobs: p3" in error for error in errors)
    assert any("split must cover exactly" in error for error in errors)


def test_runner_validation_keeps_dev_test_overlap_check(tmp_path):
    root = make_synthetic_fixture(tmp_path / "synthetic_v1")
    split_path = root / "split.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))
    split["test"][0] = JOB_IDS[0]
    split_path.write_text(json.dumps(split), encoding="utf-8")

    errors, _ = validate(load(root))

    assert any("a posting is in both dev and test" in error for error in errors)


def test_legacy_dataset_keeps_legacy_review_defaults(tmp_path):
    root = tmp_path / "legacy"
    root.mkdir()
    (root / "postings.json").write_text("[]", encoding="utf-8")
    (root / "split.json").write_text(json.dumps({"dev": [], "test": []}), encoding="utf-8")
    (root / "labels.csv").write_text(
        "posting_id,cv_id,label,notes\n", encoding="utf-8"
    )
    (root / "review_status.json").write_text("{}", encoding="utf-8")

    dataset = load(root)

    assert dataset.review_file == "labels.csv"
    assert dataset.review_status_file == "review_status.json"
