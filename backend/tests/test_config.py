import pytest
from pydantic import ValidationError

from app.config import Settings

VALID_TEST_SECRET = "test-secret-key-at-least-32-chars!"


def test_google_oauth_settings_are_optional():
    settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )

    assert settings.GOOGLE_CLIENT_ID is None
    assert settings.GOOGLE_CLIENT_SECRET is None


def test_resume_batch_capacity_defaults():
    settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )

    assert settings.RESUME_BATCH_MAX_FILES == 100
    assert settings.RESUME_BATCH_MAX_BYTES == 100 * 1024 * 1024
    assert settings.RESUME_BATCH_CHUNK_SIZE == 10
    assert settings.RESUME_MAX_UPLOAD_FILES_PER_MINUTE == 100
    assert settings.RESUME_OCR_ENABLED is False


def test_cors_origins_parsing():
    default_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert default_settings.cors_origins_list == ["http://localhost:5173"]

    custom_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
        CORS_ORIGINS=" https://app.example.com , http://localhost:5173, ",
    )
    assert custom_settings.cors_origins_list == [
        "https://app.example.com",
        "http://localhost:5173",
    ]


def test_settings_reject_weak_non_debug_secret_bad_algorithm_and_wildcard_cors():
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(
            _env_file=None,
            DEBUG=False,
            JWT_SECRET_KEY="short-secret",
            DATABASE_URL="postgresql://localhost/resume_screener_test",
        )

    debug_settings = Settings(
        _env_file=None,
        DEBUG=True,
        JWT_SECRET_KEY="short-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert debug_settings.JWT_SECRET_KEY == "short-secret"

    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            JWT_ALGORITHM="none",
        )

    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            CORS_ORIGINS="*,http://localhost:5173",
        )


def test_cookie_secure_defaults_and_overrides():
    assert Settings(
        _env_file=None,
        DEBUG=False,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    ).cookie_secure is True

    assert Settings(
        _env_file=None,
        DEBUG=True,
        JWT_SECRET_KEY="short-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    ).cookie_secure is False

    assert Settings(
        _env_file=None,
        DEBUG=False,
        COOKIE_SECURE=False,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    ).cookie_secure is False

    assert Settings(
        _env_file=None,
        DEBUG=True,
        COOKIE_SECURE=True,
        JWT_SECRET_KEY="short-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    ).cookie_secure is True


def test_allow_console_otp_and_api_docs_defaults_and_overrides():
    prod_default = Settings(
        _env_file=None,
        DEBUG=False,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert prod_default.allow_console_otp is False
    assert prod_default.api_docs_enabled is False

    debug_default = Settings(
        _env_file=None,
        DEBUG=True,
        JWT_SECRET_KEY="short-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert debug_default.allow_console_otp is True
    assert debug_default.api_docs_enabled is True

    prod_override = Settings(
        _env_file=None,
        DEBUG=False,
        ALLOW_CONSOLE_OTP=True,
        ENABLE_API_DOCS=True,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert prod_override.allow_console_otp is True
    assert prod_override.api_docs_enabled is True

    debug_override = Settings(
        _env_file=None,
        DEBUG=True,
        ALLOW_CONSOLE_OTP=False,
        ENABLE_API_DOCS=False,
        JWT_SECRET_KEY="short-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert debug_override.allow_console_otp is False
    assert debug_override.api_docs_enabled is False


def test_email_console_provider_respects_allow_console_otp(monkeypatch):
    from app.services import email as email_service

    monkeypatch.setattr(email_service.settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(email_service.settings, "DEBUG", False)
    monkeypatch.setattr(email_service.settings, "ALLOW_CONSOLE_OTP", None)
    with pytest.raises(RuntimeError, match="console"):
        email_service.send_otp_email("user@example.com", "123456", "register_verify", 5)

    monkeypatch.setattr(email_service.settings, "ALLOW_CONSOLE_OTP", True)
    email_service.send_otp_email("user@example.com", "123456", "register_verify", 5)


def test_app_adds_baseline_security_headers():
    from fastapi.testclient import TestClient

    import main as main_module

    client = TestClient(main_module.app)
    response = client.get("/auth/config")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
