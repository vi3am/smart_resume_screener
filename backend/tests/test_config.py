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


def test_quota_settings_defaults_overrides_and_validation():
    default_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert default_settings.USER_MAX_OWNED_ORGANIZATIONS == 1
    assert default_settings.ORG_MAX_JOBS == 3

    custom_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
        USER_MAX_OWNED_ORGANIZATIONS=2,
        ORG_MAX_JOBS=5,
    )
    assert custom_settings.USER_MAX_OWNED_ORGANIZATIONS == 2
    assert custom_settings.ORG_MAX_JOBS == 5

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            USER_MAX_OWNED_ORGANIZATIONS=0,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            ORG_MAX_JOBS=0,
        )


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
    assert response.headers.get("X-Request-ID")

    echoed = client.get("/auth/config", headers={"X-Request-ID": "req-smoke_123"})
    assert echoed.status_code == 200
    assert echoed.headers.get("X-Request-ID") == "req-smoke_123"


def test_ops_admin_path_reserves_health_and_json_logging_formats_request_id():
    import json
    import logging

    from app.core.logging_config import JsonLogFormatter, RequestIdFilter, request_id_var

    with pytest.raises(ValidationError, match="conflicts with application API routes"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            OPS_ADMIN_PATH="/health",
        )

    token = request_id_var.set("req-json-42")
    try:
        record = logging.LogRecord(
            name="test.logger",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello %s",
            args=("world",),
            exc_info=None,
        )
        assert RequestIdFilter().filter(record) is True
        parsed = json.loads(JsonLogFormatter().format(record))
        assert parsed["level"] == "INFO"
        assert parsed["request_id"] == "req-json-42"
        assert parsed["message"] == "hello world"
    finally:
        request_id_var.reset(token)


def test_unhandled_exception_handler_returns_safe_500_envelope():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import main as main_module

    temp_app = FastAPI()
    temp_app.middleware("http")(main_module.request_context_and_security_headers)
    temp_app.add_exception_handler(Exception, main_module.unhandled_exception_handler)

    @temp_app.get("/boom")
    def _boom():
        raise RuntimeError("sensitive internal detail")

    client = TestClient(temp_app, raise_server_exceptions=False)
    res = client.get("/boom", headers={"X-Request-ID": "req-err-99"})
    assert res.status_code == 500
    assert res.headers.get("X-Request-ID") == "req-err-99"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.json() == {"detail": "Internal server error", "request_id": "req-err-99"}


def test_embedding_device_defaults_to_cpu_and_validates_allowed_values():
    default_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert default_settings.EMBEDDING_DEVICE == "cpu"

    for raw, expected in [
        ("cpu", "cpu"),
        (" CPU ", "cpu"),
        ("cuda", "cuda"),
        ("cuda:0", "cuda:0"),
        ("CUDA:1", "cuda:1"),
        ("mps", "mps"),
        ("auto", "auto"),
    ]:
        parsed = Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            EMBEDDING_DEVICE=raw,
        )
        assert parsed.EMBEDDING_DEVICE == expected

    for invalid in ["", "   ", "gpu", "tpu", "cuda:-1", "cuda:abc", "mps:0"]:
        with pytest.raises(ValidationError, match="EMBEDDING_DEVICE"):
            Settings(
                _env_file=None,
                JWT_SECRET_KEY=VALID_TEST_SECRET,
                DATABASE_URL="postgresql://localhost/resume_screener_test",
                EMBEDDING_DEVICE=invalid,
            )


def test_email_provider_validation_and_resend_prod_requirements():
    with pytest.raises(ValidationError, match="EMAIL_PROVIDER"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            EMAIL_PROVIDER="mailgun",
        )

    normalized = Settings(
        _env_file=None,
        DEBUG=True,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
        EMAIL_PROVIDER="  Resend ",
    )
    assert normalized.EMAIL_PROVIDER == "resend"

    with pytest.raises(ValidationError, match="RESEND_API_KEY"):
        Settings(
            _env_file=None,
            DEBUG=False,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            EMAIL_PROVIDER="resend",
            RESEND_API_KEY="",
        )

    with pytest.raises(ValidationError, match="EMAIL_FROM"):
        Settings(
            _env_file=None,
            DEBUG=False,
            JWT_SECRET_KEY=VALID_TEST_SECRET,
            DATABASE_URL="postgresql://localhost/resume_screener_test",
            EMAIL_PROVIDER="resend",
            RESEND_API_KEY="re_test_123",
            EMAIL_FROM="   ",
        )

    valid_prod = Settings(
        _env_file=None,
        DEBUG=False,
        JWT_SECRET_KEY=VALID_TEST_SECRET,
        DATABASE_URL="postgresql://localhost/resume_screener_test",
        EMAIL_PROVIDER="resend",
        RESEND_API_KEY="re_test_123",
        EMAIL_FROM="no-reply@example.com",
    )
    assert valid_prod.EMAIL_PROVIDER == "resend"


def test_email_resend_provider_success_and_error_handling(monkeypatch, caplog):
    from app.services import email as email_service

    monkeypatch.setattr(email_service.settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(email_service.settings, "RESEND_API_KEY", "")
    monkeypatch.setattr(email_service.settings, "EMAIL_FROM", "onboarding@resend.dev")

    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        email_service.send_otp_email("user@example.com", "654321", "login_2fa", 5)

    monkeypatch.setattr(email_service.settings, "RESEND_API_KEY", "re_live_secret")
    monkeypatch.setattr(email_service.settings, "EMAIL_FROM", "   ")
    with pytest.raises(RuntimeError, match="EMAIL_FROM"):
        email_service.send_otp_email("user@example.com", "654321", "login_2fa", 5)

    monkeypatch.setattr(email_service.settings, "EMAIL_FROM", "onboarding@resend.dev")
    captured_calls: list[dict] = []

    class _FakeResponse:
        def __init__(self, *, status_code: int, is_error: bool, payload: dict | None, text: str):
            self.status_code = status_code
            self.is_error = is_error
            self._payload = payload
            self.text = text

        def json(self):
            if self._payload is None:
                raise ValueError("not json")
            return self._payload

    def _fake_post_ok(url, *, headers=None, json=None, timeout=None):
        captured_calls.append(
            {"url": url, "headers": headers, "json": json, "timeout": timeout}
        )
        return _FakeResponse(status_code=200, is_error=False, payload={"id": "email_1"}, text='{"id":"email_1"}')

    monkeypatch.setattr(email_service.httpx, "post", _fake_post_ok)
    email_service.send_otp_email("user@example.com", "654321", "login_2fa", 5)

    assert len(captured_calls) == 1
    call = captured_calls[0]
    assert call["url"] == "https://api.resend.com/emails"
    assert call["headers"] == {"Authorization": "Bearer re_live_secret"}
    assert call["json"]["from"] == "onboarding@resend.dev"
    assert call["json"]["to"] == ["user@example.com"]
    assert "654321" in call["json"]["text"]
    assert call["timeout"] == 10.0

    def _fake_post_err(url, *, headers=None, json=None, timeout=None):
        return _FakeResponse(
            status_code=403,
            is_error=True,
            payload={
                "statusCode": 403,
                "name": "validation_error",
                "message": "The gmail.com domain is not verified.",
            },
            text="The gmail.com domain is not verified.",
        )

    monkeypatch.setattr(email_service.httpx, "post", _fake_post_err)
    with caplog.at_level("WARNING"):
        with pytest.raises(RuntimeError) as exc_info:
            email_service.send_otp_email("user@example.com", "654321", "login_2fa", 5)

    err_msg = str(exc_info.value)
    assert "403" in err_msg
    assert "not verified" in err_msg
    assert "re_live_secret" not in err_msg
    assert "654321" not in err_msg
    assert "re_live_secret" not in caplog.text
    assert "654321" not in caplog.text
