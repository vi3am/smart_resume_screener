import json

from eval.diagnostics import format_diagnostics_report, run_all_diagnostics


def _constant_embedder(texts):
    return [[1.0, 0.0] for _ in texts]


def test_diagnostics_suite_runs_all_seven_probes_and_serializes_cleanly():
    report = run_all_diagnostics(embed=_constant_embedder)

    assert report["total_probes"] == 7
    assert report["passed_count"] + report["failed_count"] == 7
    probe_ids = [probe["probe_id"] for probe in report["probes"]]
    assert probe_ids == [
        "skill_negation",
        "keyword_stuffing",
        "irrelevant_experience",
        "sabbatical_dates",
        "paraphrased_skills",
        "missing_education",
        "name_and_demographic_invariance",
    ]

    by_id = {probe["probe_id"]: probe for probe in report["probes"]}
    # Under constant embeddings, demographic name invariance has 0.0 semantic and overall delta.
    assert by_id["name_and_demographic_invariance"]["passed"] is True
    assert by_id["name_and_demographic_invariance"]["metrics"]["max_overall_delta"] == 0.0

    # Phase C fixed skill negation, sabbatical date exclusion, paraphrased IT aliases,
    # and prose Automated Testing recognition while keeping scoring.py frozen.
    assert by_id["skill_negation"]["passed"] is True
    assert by_id["skill_negation"]["metrics"]["leaked_skills"] == []
    assert by_id["sabbatical_dates"]["passed"] is True
    assert by_id["sabbatical_dates"]["metrics"]["sabbatical_entries_count"] == 0
    assert by_id["paraphrased_skills"]["passed"] is True
    # Under real embeddings keyword_stuffing passes; under _constant_embedder, verify
    # genuine prose-only evidence now achieves full skills parity (skills_delta >= 0.0).
    assert by_id["keyword_stuffing"]["metrics"]["skills_delta"] >= 0.0
    assert by_id["missing_education"]["passed"] is False
    assert by_id["missing_education"]["metrics"]["without_education"]["education"] == 0.0

    encoded = json.dumps(report)
    assert "skill_negation" in encoded
    summary = format_diagnostics_report(report)
    assert "BEHAVIORAL DIAGNOSTICS" in summary
