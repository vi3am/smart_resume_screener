from app.services.parser import extract_text, parse_resume
from eval.e2e_docs import (
    FORMATS,
    default_e2e_cohort,
    format_e2e_report,
    kendall_tau_b,
    render_text_to_docx,
    render_text_to_pdf,
    run_e2e_format_benchmark,
    spearman_rank_correlation,
)


def _deterministic_embedder(texts):
    vectors = []
    for text in texts:
        low = text.lower()
        vectors.append([
            float(sum(word in low for word in ("python", "rest", "sql", "postgres", "git"))),
            float(sum(word in low for word in ("react", "windows", "marketing", "photoshop"))),
            1.0,
        ])
    return vectors


def test_pdf_and_docx_renderers_round_trip_through_production_parser(tmp_path):
    _, cvs = default_e2e_cohort()
    sample = cvs["CAND-01"]

    pdf_single = render_text_to_pdf(sample, tmp_path / "single.pdf", two_column=False)
    pdf_two = render_text_to_pdf(sample, tmp_path / "two.pdf", two_column=True)
    docx_para = render_text_to_docx(sample, tmp_path / "para.docx", table_layout=False)
    docx_tbl = render_text_to_docx(sample, tmp_path / "table.docx", table_layout=True)

    for path in (pdf_single, pdf_two, docx_para, docx_tbl):
        raw = extract_text(str(path))
        parsed = parse_resume(raw)
        assert "Python" in parsed["skills"]
        assert "PostgreSQL" in parsed["skills"]
        assert parsed["education_level"] == "associate"


def test_e2e_format_benchmark_measures_extraction_score_and_ranking_parity():
    posting, cvs = default_e2e_cohort()
    report = run_e2e_format_benchmark(
        posting,
        cvs,
        relevant={"CAND-01", "CAND-02"},
        embed=_deterministic_embedder,
    )

    assert report["cv_count"] == 6
    assert set(report["formats"]) == set(FORMATS)

    txt = report["formats"]["txt"]
    assert txt["overall_score_mae"] == 0.0
    assert txt["spearman_rho_vs_txt"] == 1.0
    assert txt["kendall_tau_vs_txt"] == 1.0
    assert txt["exact_rank_order_match"] is True
    assert txt["ndcg@5_delta_vs_txt"] == 0.0

    for fmt in FORMATS[1:]:
        row = report["formats"][fmt]
        assert row["parse_failure_count"] == 0
        assert 0.0 <= row["mean_skills_jaccard"] <= 1.0
        assert 0.0 <= row["education_exact_match_rate"] <= 1.0
        assert -1.0 <= row["spearman_rho_vs_txt"] <= 1.0
        assert -1.0 <= row["kendall_tau_vs_txt"] <= 1.0

    summary = format_e2e_report(report)
    assert "E2E PARSING & RANKING PARITY" in summary
    assert spearman_rank_correlation({"a": 3.0, "b": 2.0, "c": 1.0}, {"a": 1.0, "b": 2.0, "c": 3.0}) == -1.0
    assert kendall_tau_b({"a": 3.0, "b": 2.0, "c": 1.0}, {"a": 1.0, "b": 2.0, "c": 3.0}) == -1.0
