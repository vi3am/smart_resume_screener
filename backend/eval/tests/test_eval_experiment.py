from pathlib import Path
import json
from types import SimpleNamespace

from app.services.scoring import DEFAULT_WEIGHTS, score_cv
from eval import run
from eval.config import DATASET_VERSION, EVALUATOR_VERSION, SCORING_METHOD_VERSION
from eval.dataset import Dataset


def test_combine_matches_production_score_cv_rounding():
    posting = {
        "title": "Data Analyst",
        "description": "Analyze SQL datasets",
        "required_skills": ["SQL", "Python", "Statistics"],
        "min_years_experience": 1,
        "min_education_level": "bachelor",
    }
    cv = (
        "SUMMARY\nAnalyst\nEXPERIENCE\nAnalyst 2024 - Present\n"
        "- SQL queries\nSKILLS\nSQL, Python\nEDUCATION\nAssociate Degree\n"
    )
    res = score_cv(posting, cv, embed=lambda texts: [[1.0, 0.0]] * len(texts))
    combined = run.combine({"cv1": res}, DEFAULT_WEIGHTS)
    assert combined["cv1"] == res.overall


def test_stale_v1_results_are_quarantined_out_of_active_results_root():
    results_dir = Path(__file__).resolve().parents[1] / "data" / "synthetic_v1" / "results"
    assert not (results_dir / "dev_latest.json").exists()
    assert not (results_dir / "test_latest.json").exists()
    quarantined = results_dir / "quarantined_v1"
    assert (quarantined / "dev_latest.json").is_file()
    assert (quarantined / "test_latest.json").is_file()
    assert (quarantined / "README.md").is_file()


def test_ablation_configs_zero_one_component_without_mutating_production_weights():
    original = DEFAULT_WEIGHTS.copy()
    configs = run.ablation_configs()

    assert set(configs) == {f"hybrid_without_{key}" for key in original}
    for name, weights in configs.items():
        removed = name.removeprefix("hybrid_without_")
        assert weights[removed] == 0.0
        assert all(weights[key] == value for key, value in original.items() if key != removed)
    assert DEFAULT_WEIGHTS == original


def test_repeated_dev_evaluation_is_reproducible_and_records_manifest(
    tmp_path, monkeypatch
):
    dataset = Dataset(
        postings={"p1": {"title": "Synthetic role"}},
        cvs={"cv_a": "synthetic profile A", "cv_b": "synthetic profile B"},
        labels={("p1", "cv_a"): "1", ("p1", "cv_b"): "0"},
        split={"dev": ["p1"], "test": []},
    )
    components = {
        "p1": {
            "cv_a": SimpleNamespace(skills=80, experience=60, education=40, semantic=70),
            "cv_b": SimpleNamespace(skills=20, experience=30, education=20, semantic=10),
        }
    }
    monkeypatch.setattr(run, "load", lambda *_: dataset)
    monkeypatch.setattr(run, "validate", lambda _: ([], []))
    monkeypatch.setattr(run, "evaluation_readiness_reasons", lambda _: [])
    monkeypatch.setattr(run, "compute", lambda *_: components)

    reports = []
    for index in (1, 2):
        output = tmp_path / f"run-{index}.json"
        monkeypatch.setattr("sys.argv", ["eval.run", "--data-dir", str(tmp_path), "--output", str(output)])
        assert run.main() == 0
        reports.append(json.loads(output.read_text(encoding="utf-8")))

    assert reports[0]["results"] == reports[1]["results"]
    assert reports[0]["tie_aware_results"] == reports[1]["tie_aware_results"]
    assert set(reports[0]["results"]) == {
        "random (exact expectation)",
        "bm25",
        "tfidf",
        "skill_overlap",
        "semantic_only",
        "equal_weight_hybrid",
        "hybrid",
        *run.ablation_configs(),
    }
    assert reports[0]["results"]["skill_overlap"]["p1"]["p@3"] == 1 / 3
    assert reports[0]["results"]["semantic_only"]["p1"]["rr"] == 1.0
    assert reports[0]["results"]["hybrid"]["p1"]["p@5"] == 0.2
    assert reports[0]["results"]["hybrid"]["p1"]["r@5"] == 1.0
    assert reports[0]["results"]["hybrid"]["p1"]["ndcg@5"] == 1.0
    assert reports[0]["results"]["hybrid"]["p1"]["ap"] == 1.0
    assert reports[0]["results"]["hybrid"]["p1"]["roc_auc"] == 1.0
    assert reports[0]["results"]["random (exact expectation)"]["p1"]["p@5"] == 0.2
    assert reports[0]["macro_average"] == reports[1]["macro_average"]
    assert reports[0]["tie_aware_macro_average"] == reports[1]["tie_aware_macro_average"]
    assert set(reports[0]["scoring_method"]["dependency_sha256"]) == {
        "app/core/education.py",
        "app/services/fields.py",
        "app/services/matcher.py",
        "app/services/scoring.py",
        "app/services/skill_dictionary.py",
    }
    assert all(len(digest) == 64 for digest in reports[0]["scoring_method"]["dependency_sha256"].values())
    assert reports[0]["dataset"]["sha256"] == reports[1]["dataset"]["sha256"]
    assert reports[0]["dataset"]["version"] == DATASET_VERSION
    assert reports[0]["evaluator"]["version"] == EVALUATOR_VERSION
    assert reports[0]["evaluator"]["source_sha256"] == reports[1]["evaluator"]["source_sha256"]
    assert len(reports[0]["evaluator"]["source_sha256"]) == 64
    assert reports[0]["evaluator"]["random_seed"] is None
    assert reports[0]["evaluator"]["random_baseline"] == "exact expectation; no sampling"
    assert reports[0]["scoring_method"]["version"] == SCORING_METHOD_VERSION
    assert reports[0]["scoring_method"]["semantic_model"] == (
        "sentence-transformers/all-MiniLM-L6-v2"
    )
    assert reports[0]["experiment"]["job_level_split"] is True
    assert reports[0]["experiment"]["weights"] == DEFAULT_WEIGHTS
    assert reports[0]["experiment"]["ablations"] == {
        key: {component: (0.0 if component in key else value)
              for component, value in DEFAULT_WEIGHTS.items()}
        for key in run.ablation_configs()
    }
    assert not reports[0]["dataset"]["directory"].startswith("/")


def test_components_compute_batches_embeddings_and_evidence_respects_as_of(monkeypatch):
    from datetime import date
    from eval import components, evidence

    batch_calls = []

    def fake_build_batch_embedder(query, cv_texts):
        batch_calls.append((query, list(cv_texts)))
        return (lambda texts: [[1.0, 0.0]] * len(texts)), None, None

    scored_calls = []

    def fake_score_cv(posting, text, *, embed=None, as_of=None, tokenizer=None, max_tokens=None):
        scored_calls.append((posting["id"], as_of, embed is not None))
        return SimpleNamespace(skills=50, experience=50, education=50, semantic=50)

    monkeypatch.setattr("app.services.scoring.build_batch_embedder", fake_build_batch_embedder)
    monkeypatch.setattr(components, "build_batch_embedder", fake_build_batch_embedder)
    monkeypatch.setattr(components, "score_cv", fake_score_cv)

    ds = Dataset(
        postings={
            "p1": {"id": "p1", "title": "Role 1", "description": "Desc", "required_skills": ["Python"]},
        },
        cvs={
            "cv_01": "Experience\nDeveloper 2022 - Present",
            "cv_02": "Experience\nDeveloper 2023 - Present",
        },
        labels={("p1", "cv_01"): "1", ("p1", "cv_02"): "0"},
        split={"dev": ["p1"], "test": []},
        as_of=date(2025, 1, 1),
    )

    out = components.compute(ds, ["p1"])
    assert len(batch_calls) == 1
    assert len(batch_calls[0][1]) == 2
    assert set(out["p1"]) == {"cv_01", "cv_02"}
    assert scored_calls == [("p1", date(2025, 1, 1), True), ("p1", date(2025, 1, 1), True)]

    lines = evidence.parsing_section(ds)
    assert "| cv_01 | 35 | 3.0 |" in "\n".join(lines)
    assert "| cv_02 | 35 | 2.0 |" in "\n".join(lines)
