from app.config import Settings


def test_google_oauth_settings_are_optional():
    settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )

    assert settings.GOOGLE_CLIENT_ID is None
    assert settings.GOOGLE_CLIENT_SECRET is None


def test_resume_batch_capacity_defaults():
    settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-secret",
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
        JWT_SECRET_KEY="test-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
    )
    assert default_settings.cors_origins_list == ["http://localhost:5173"]

    custom_settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-secret",
        DATABASE_URL="postgresql://localhost/resume_screener_test",
        CORS_ORIGINS=" https://app.example.com , http://localhost:5173, ",
    )
    assert custom_settings.cors_origins_list == [
        "https://app.example.com",
        "http://localhost:5173",
    ]
