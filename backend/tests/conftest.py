import os

import pytest
from sqlalchemy.exc import ArgumentError
from sqlalchemy.engine import make_url


def pytest_configure() -> None:
    test_database_url = os.environ.get("TEST_DATABASE_URL")
    if not test_database_url:
        raise pytest.UsageError(
            "Set TEST_DATABASE_URL to a dedicated PostgreSQL database whose name "
            "ends in '_test' before running backend tests."
        )

    try:
        database_url = make_url(test_database_url)
    except ArgumentError as exc:
        raise pytest.UsageError("TEST_DATABASE_URL is not a valid SQLAlchemy URL.") from exc

    if (
        database_url.get_backend_name() != "postgresql"
        or not (database_url.database or "").endswith("_test")
    ):
        raise pytest.UsageError(
            "Backend tests require a PostgreSQL TEST_DATABASE_URL whose database "
            "name ends in '_test'; refusing to use any other database."
        )

    # Settings reads DATABASE_URL from the environment before backend/.env.
    os.environ["DATABASE_URL"] = test_database_url
    os.environ.setdefault("AUTH_ALLOW_UNVERIFIED_REGISTER", "true")
    # Isolate tests from developer overrides in backend/.env.
    os.environ["OPS_ADMIN_ENABLED"] = "false"
    os.environ["OPS_ADMIN_PATH"] = "/admin"
    os.environ["EMAIL_PROVIDER"] = "console"
    os.environ["AUTH_REQUIRE_2FA_DEFAULT"] = "false"
    os.environ["SCORING_ASYNC_ENABLED"] = "false"
    os.environ["STORAGE_BACKEND"] = "local"
    os.environ["RESUME_OCR_ENABLED"] = "false"
    os.environ["USER_MAX_OWNED_ORGANIZATIONS"] = "1"
    os.environ["ORG_MAX_JOBS"] = "3"
