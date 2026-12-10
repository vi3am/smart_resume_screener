from pathlib import Path
import re

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.database import Base, engine
import app.models.models  # noqa: F401 — ensure all ORM models are registered


EXPECTED_NEW_INDEXES = {
    ("job_postings", "ix_job_postings_recruiter_id"),
    ("resumes", "ix_resumes_job_id_status"),
    ("resumes", "ix_resumes_uploaded_at"),
    ("resume_batches", "ix_resume_batches_job_created"),
    ("resume_batch_items", "ix_resume_batch_items_active_status"),
    ("scoring_runs", "ix_scoring_runs_job_id_id"),
    ("scoring_results", "ix_scoring_results_run_rank"),
    ("refresh_tokens", "ix_refresh_tokens_expires_at"),
    ("refresh_tokens", "ix_refresh_tokens_revoked_at"),
    ("resume_batches", "ix_resume_batches_created_at"),
    ("candidate_decisions", "ix_candidate_decisions_resume_id"),
}

DROPPED_REDUNDANT_INDEXES = {
    ("users", "ix_users_id"),
    ("job_postings", "ix_job_postings_id"),
    ("resumes", "ix_resumes_id"),
    ("match_scores", "ix_match_scores_id"),
    ("organization_memberships", "ix_organization_memberships_organization_id"),
    ("resume_batches", "ix_resume_batches_job_id"),
    ("scoring_runs", "ix_scoring_runs_job_id"),
    ("scoring_results", "ix_scoring_results_scoring_run_id"),
    ("candidate_decisions", "ix_candidate_decisions_id"),
    ("candidate_decisions", "ix_candidate_decisions_job_id"),
}


def test_orm_metadata_has_zero_drift_against_test_database():
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn,
            opts={"compare_type": True, "compare_server_default": True},
        )
        diffs = compare_metadata(context, Base.metadata)

    assert diffs == []


def test_expected_indexes_exist_and_redundant_indexes_are_removed():
    inspector = inspect(engine)
    existing = {
        (table_name, index["name"])
        for table_name in inspector.get_table_names()
        for index in inspector.get_indexes(table_name)
    }

    missing = EXPECTED_NEW_INDEXES - existing
    assert missing == set()

    still_present_redundant = DROPPED_REDUNDANT_INDEXES & existing
    assert still_present_redundant == set()

    # Core uniqueness indexes must remain intact.
    assert ("users", "uq_users_email_lower") in existing
    assert ("users", "ix_users_email") in existing
    assert ("resumes", "uq_resumes_job_filename_active") in existing
    assert ("organization_memberships", "uq_org_membership_org_user") in existing
    assert ("scoring_results", "uq_scoring_results_run_resume") in existing
    assert ("candidate_decisions", "uq_candidate_decision_job_resume") in existing


def test_foreign_key_and_check_constraints_remain_intact():
    inspector = inspect(engine)

    user_cols = {col["name"] for col in inspector.get_columns("users")}
    assert "token_version" in user_cols

    decision_fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"], fk.get("options", {}).get("ondelete"))
        for fk in inspector.get_foreign_keys("candidate_decisions")
    }
    assert (("job_id",), "job_postings", "CASCADE") in decision_fks
    assert (("resume_id",), "resumes", "CASCADE") in decision_fks
    assert (("updated_by",), "users", "SET NULL") in decision_fks
    decision_checks = {ck["name"] for ck in inspector.get_check_constraints("candidate_decisions")}
    assert "ck_candidate_decision_stage" in decision_checks

    job_fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"])
        for fk in inspector.get_foreign_keys("job_postings")
    }
    assert (("organization_id",), "organizations") in job_fks
    assert (("recruiter_id",), "users") in job_fks

    resume_fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"])
        for fk in inspector.get_foreign_keys("resumes")
    }
    assert (("job_id",), "job_postings") in resume_fks

    batch_item_fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"], fk.get("options", {}).get("ondelete"))
        for fk in inspector.get_foreign_keys("resume_batch_items")
    }
    assert (("batch_id",), "resume_batches", "CASCADE") in batch_item_fks
    assert (("resume_id",), "resumes", "SET NULL") in batch_item_fks

    scoring_result_fks = {
        (tuple(fk["constrained_columns"]), fk["referred_table"], fk.get("options", {}).get("ondelete"))
        for fk in inspector.get_foreign_keys("scoring_results")
    }
    assert (("scoring_run_id",), "scoring_runs", "CASCADE") in scoring_result_fks
    assert (("resume_id",), "resumes", "CASCADE") in scoring_result_fks

    resume_checks = {ck["name"] for ck in inspector.get_check_constraints("resumes")}
    assert "ck_resumes_status" in resume_checks


def test_alembic_history_has_single_head_matching_test_database():
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(alembic_cfg)
    heads = script.get_heads()
    assert len(heads) == 1

    with engine.connect() as conn:
        current = [row[0] for row in conn.execute(text("SELECT version_num FROM alembic_version"))]
    assert current == heads


EXPECTED_NEW_INDEX_SPECS: dict[str, dict[str, object]] = {
    "ix_job_postings_recruiter_id": {
        "schema": "public",
        "table": "job_postings",
        "keys": (("recruiter_id", "ASC"),),
        "partial_values": None,
    },
    "ix_resumes_job_id_status": {
        "schema": "public",
        "table": "resumes",
        "keys": (("job_id", "ASC"), ("status", "ASC")),
        "partial_values": None,
    },
    "ix_resumes_uploaded_at": {
        "schema": "public",
        "table": "resumes",
        "keys": (("uploaded_at", "ASC"),),
        "partial_values": None,
    },
    "ix_resume_batches_job_created": {
        "schema": "public",
        "table": "resume_batches",
        "keys": (("job_id", "ASC"), ("created_at", "DESC"), ("id", "DESC")),
        "partial_values": None,
    },
    "ix_resume_batch_items_active_status": {
        "schema": "public",
        "table": "resume_batch_items",
        "keys": (("status", "ASC"), ("id", "ASC")),
        "partial_values": ("status", ("queued", "processing")),
    },
    "ix_scoring_runs_job_id_id": {
        "schema": "public",
        "table": "scoring_runs",
        "keys": (("job_id", "ASC"), ("id", "DESC")),
        "partial_values": None,
    },
    "ix_scoring_results_run_rank": {
        "schema": "public",
        "table": "scoring_results",
        "keys": (("scoring_run_id", "ASC"), ("overall_score", "DESC"), ("resume_id", "ASC")),
        "partial_values": None,
    },
}


def test_new_indexes_have_expected_postgresql_definitions():
    catalog_query = text(
        """
        SELECT
            n.nspname AS schema_name,
            t.relname AS table_name,
            c.relname AS index_name,
            am.amname AS access_method,
            i.indisvalid,
            i.indisready,
            i.indnkeyatts,
            i.indnatts,
            pg_get_expr(i.indpred, i.indrelid) AS predicate,
            ARRAY(
                SELECT a.attname
                FROM generate_series(1, i.indnkeyatts) AS k
                LEFT JOIN pg_attribute a
                  ON a.attrelid = i.indrelid AND a.attnum = i.indkey[k - 1]
            ) AS key_columns,
            ARRAY(
                SELECT CASE WHEN (i.indoption[k - 1] & 1) = 1 THEN 'DESC' ELSE 'ASC' END
                FROM generate_series(1, i.indnkeyatts) AS k
            ) AS key_directions,
            pg_get_indexdef(i.indexrelid) AS indexdef
        FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        JOIN pg_class t ON t.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN pg_am am ON am.oid = c.relam
        WHERE c.relname = ANY(:index_names)
        """
    )

    with engine.connect() as conn:
        rows = conn.execute(
            catalog_query,
            {"index_names": list(EXPECTED_NEW_INDEX_SPECS)},
        ).mappings().all()

    by_name = {row["index_name"]: row for row in rows}
    missing = set(EXPECTED_NEW_INDEX_SPECS) - set(by_name)
    assert missing == set(), f"Missing expected indexes in pg_index: {sorted(missing)}"

    for index_name, expected in EXPECTED_NEW_INDEX_SPECS.items():
        actual = by_name[index_name]
        assert actual["schema_name"] == expected["schema"], (
            f"{index_name}: expected schema {expected['schema']!r}, got {actual['schema_name']!r}"
        )
        assert actual["table_name"] == expected["table"], (
            f"{index_name}: expected table {expected['table']!r}, got {actual['table_name']!r}"
        )
        assert actual["access_method"] == "btree", (
            f"{index_name}: expected btree access method, got {actual['access_method']!r}"
        )
        assert actual["indisvalid"] is True, f"{index_name}: index is not valid (indisvalid=False)"
        assert actual["indisready"] is True, f"{index_name}: index is not ready (indisready=False)"

        expected_keys = expected["keys"]
        assert actual["indnkeyatts"] == len(expected_keys), (
            f"{index_name}: expected {len(expected_keys)} key columns, "
            f"got indnkeyatts={actual['indnkeyatts']} ({actual['indexdef']})"
        )
        assert actual["indnatts"] == len(expected_keys), (
            f"{index_name}: expected no extra INCLUDE columns (indnatts={len(expected_keys)}), "
            f"got indnatts={actual['indnatts']} ({actual['indexdef']})"
        )

        actual_keys = tuple(zip(actual["key_columns"], actual["key_directions"], strict=True))
        assert actual_keys == expected_keys, (
            f"{index_name}: expected key order/directions {expected_keys}, "
            f"got {actual_keys} ({actual['indexdef']})"
        )

        expected_partial = expected["partial_values"]
        actual_predicate = actual["predicate"]
        if expected_partial is None:
            assert actual_predicate is None, (
                f"{index_name}: expected non-partial index, got predicate {actual_predicate!r}"
            )
        else:
            column_name, allowed_values = expected_partial
            assert actual_predicate is not None, (
                f"{index_name}: expected partial predicate on {column_name!r}, got None"
            )
            normalized = re.sub(r"\s+", " ", actual_predicate).strip()
            assert column_name in normalized, (
                f"{index_name}: expected predicate on column {column_name!r}, got {normalized!r}"
            )
            assert ("= ANY" in normalized or " IN " in normalized.upper()), (
                f"{index_name}: expected IN / = ANY predicate, got {normalized!r}"
            )
            assert "!=" not in normalized and "<>" not in normalized and " NOT " not in normalized.upper(), (
                f"{index_name}: unexpected negation in predicate {normalized!r}"
            )
            found_literals = tuple(re.findall(r"'([^']*)'", normalized))
            assert set(found_literals) == set(allowed_values) and len(found_literals) == len(allowed_values), (
                f"{index_name}: expected predicate values {allowed_values}, "
                f"got {found_literals} in {normalized!r}"
            )


def test_postgresql_planner_can_use_new_indexes_for_core_queries():
    query_expectations: list[tuple[str, str, tuple[str, ...]]] = [
        (
            "resumes",
            "SELECT id FROM resumes WHERE job_id = 1 AND status = 'done'",
            # Both indexes lead with job_id and cover status = 'done'
            # (uq_resumes_job_filename_active has predicate status IN ('queued','processing','done'));
            # for tiny estimated cardinalities (e.g. rows=1) PostgreSQL's cost tie (~8.30) can
            # legitimately select either. Exact key order of ix_resumes_job_id_status is verified
            # deterministically above.
            ("ix_resumes_job_id_status", "uq_resumes_job_filename_active"),
        ),
        (
            "resumes",
            "SELECT id FROM resumes WHERE uploaded_at < now() - interval '180 days'",
            ("ix_resumes_uploaded_at",),
        ),
        (
            "resume_batch_items",
            "SELECT id FROM resume_batch_items WHERE status = 'queued' ORDER BY id",
            ("ix_resume_batch_items_active_status",),
        ),
        (
            "scoring_runs",
            "SELECT id FROM scoring_runs WHERE job_id = 1 ORDER BY id DESC LIMIT 1",
            ("ix_scoring_runs_job_id_id",),
        ),
        (
            "scoring_results",
            "SELECT resume_id FROM scoring_results WHERE scoring_run_id = 1 "
            "ORDER BY overall_score DESC, resume_id ASC",
            # Both indexes lead with scoring_run_id; for tiny estimated cardinalities
            # (e.g. rows=1) PostgreSQL can legitimately prefer the smaller unique index
            # + Sort over the wider ranking index. Exact key/DESC order of
            # ix_scoring_results_run_rank is verified deterministically above.
            ("ix_scoring_results_run_rank", "uq_scoring_results_run_resume"),
        ),
        (
            "resume_batches",
            "SELECT id FROM resume_batches WHERE job_id = 1 "
            "ORDER BY created_at DESC, id DESC LIMIT 10",
            ("ix_resume_batches_job_created",),
        ),
    ]

    with engine.connect() as conn:
        conn.execute(text("SET LOCAL enable_seqscan = off"))
        for table_name, query, allowed_indexes in query_expectations:
            plan_text = "\n".join(
                row[0] for row in conn.execute(text(f"EXPLAIN {query}")).fetchall()
            )
            assert table_name in plan_text, f"Expected table {table_name} in:\n{plan_text}"
            assert any(
                f"using {index_name} on {table_name}" in plan_text
                or f"Bitmap Index Scan on {index_name}" in plan_text
                for index_name in allowed_indexes
            ), f"None of {allowed_indexes} used for index-backed access on {table_name} in:\n{plan_text}"
        conn.rollback()
