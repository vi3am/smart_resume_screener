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
    monkeypatch.setattr(run, "load", lambda: dataset)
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
