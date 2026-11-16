from eval.dataset import Dataset, evaluation_readiness_reasons, validate
from eval import run


def test_validation_requires_review_of_ai_draft_labels():
    dataset = Dataset(
        postings={},
        cvs={},
        labels={
            ("p1", "cv_01"): "1"
        },
        split={},
        draft_labels={("p1", "cv_01")},
    )

    errors, _ = validate(dataset)

    assert any("AI drafts and require student review" in error for error in errors)


def test_validation_warns_when_label_rationales_are_missing():
    dataset = Dataset(
        postings={},
        cvs={},
        labels={("p1", "cv_01"): "1"},
        split={},
        label_notes={("p1", "cv_01"): ""},
    )

    _, warnings = validate(dataset)

    assert any("no recorded human rationale" in warning for warning in warnings)


def test_evaluation_readiness_stays_exploratory_without_review_evidence():
    dataset = Dataset(
        postings={"p1": {}},
        cvs={"cv_01": "resume"},
        labels={("p1", "cv_01"): "1"},
        split={"dev": [], "test": ["p1"]},
    )

    reasons = evaluation_readiness_reasons(dataset)

    assert any("candidate independence" in reason for reason in reasons)
    assert any("blind human review" in reason for reason in reasons)
    assert any("split's independence" in reason for reason in reasons)


def test_reporting_readiness_requires_the_documented_dataset_target():
    dataset = Dataset(
        postings={f"p{i}": {} for i in range(1, 5)},
        cvs={f"cv_{i:02}": "resume" for i in range(1, 31)},
        labels={},
        split={"dev": ["p1"], "test": ["p2", "p3", "p4"]},
    )

    reasons = evaluation_readiness_reasons(dataset)

    assert any("at least 5" in reason and "postings" in reason for reason in reasons)
    assert not any("reporting target" in reason and "resumes" in reason for reason in reasons)


def test_relevance_labels_are_selected_per_posting():
    dataset = Dataset(
        postings={"p1": {}, "p2": {}},
        cvs={"cv_01": "a", "cv_02": "b"},
        labels={("p1", "cv_01"): "1", ("p1", "cv_02"): "0",
                ("p2", "cv_01"): "0", ("p2", "cv_02"): "1"},
        split={"dev": ["p1"], "test": ["p2"]},
    )
    assert dataset.relevant("p1") == {"cv_01"}
    assert dataset.relevant("p2") == {"cv_02"}


def test_validation_rejects_pair_level_or_overlapping_job_split():
    postings = {
        f"p{i}": {
            "id": f"p{i}", "title": f"Job {i}", "description": "role",
            "required_skills": ["skill"], "min_years_experience": 1,
            "min_education_level": "bachelor",
        }
        for i in range(3)
    }
    cvs = {f"cv_{i:02}": "synthetic resume" for i in range(20)}
    labels = {(pid, cid): ("1" if cid == "cv_00" else "0")
              for pid in postings for cid in cvs}
    dataset = Dataset(
        postings, cvs, labels,
        split={"dev": ["p0", "p1"], "test": ["p1", "p2"]},
    )

    errors, _ = validate(dataset)

    assert "a posting is in both dev and test" in errors


def test_dataset_without_postings_or_labels_is_reported_as_incomplete():
    errors, _ = validate(Dataset({}, {}, {}, {}))
    assert any("expected at least" in error for error in errors)
    assert any("split must contain" in error for error in errors)


def test_final_evaluation_is_blocked_while_readiness_gates_fail(
    tmp_path, monkeypatch, capsys
):
    dataset = Dataset(
        postings={"p1": {}},
        cvs={"cv_01": "resume"},
        labels={},
        split={"dev": [], "test": ["p1"]},
    )
    test_log = tmp_path / "test_runs.log"
    monkeypatch.setattr(run, "load", lambda *_: dataset)
    monkeypatch.setattr(run, "validate", lambda _: ([], []))
    monkeypatch.setattr(
        run,
        "evaluation_readiness_reasons",
        lambda _: ["human review is not confirmed"],
    )
    monkeypatch.setattr(run, "TEST_LOG", test_log)
    monkeypatch.setattr("sys.argv", ["eval.run", "--final"])

    assert run.main() == 1
    assert "Final evaluation blocked" in capsys.readouterr().out
    assert not test_log.exists()
