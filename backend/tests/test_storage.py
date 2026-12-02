from datetime import datetime, timedelta, timezone
import io
import stat

import httpx
from pydantic import ValidationError
import pytest

from app.config import Settings, settings
from app.services.storage import (
    LocalStorageBackend,
    S3CompatibleStorageBackend,
    StorageError,
    get_storage_backend,
    validate_storage_key,
)


def test_validate_storage_key_rejects_traversal_and_nested_paths():
    assert validate_storage_key("12_0123456789abcdef0123456789abcdef.pdf") == (
        "12_0123456789abcdef0123456789abcdef.pdf"
    )
    for bad in ("", "   ", "../evil.pdf", "a/b.pdf", r"a\b.pdf", ".."):
        with pytest.raises(StorageError, match="Invalid storage key"):
            validate_storage_key(bad)


def test_local_storage_backend_enforces_0600_and_cleans_expired_orphans(tmp_path):
    backend = LocalStorageBackend(tmp_path)
    key = "7_0123456789abcdef0123456789abcdef.pdf"
    stored_path = backend.store(io.BytesIO(b"%PDF-1.4\nhello"), key)

    assert stored_path == tmp_path / key
    assert stored_path.read_bytes().startswith(b"%PDF-1.4")
    assert stat.S_IMODE(stored_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o700

    with backend.open_local_path(key) as local_path:
        assert local_path == stored_path
        assert local_path.is_file()

    # Non-matching filename is ignored by orphan sweep; expired matching file is pruned.
    stale_orphan = tmp_path / "9_abcdef0123456789abcdef0123456789.docx"
    stale_orphan.write_bytes(b"stale")
    note_file = tmp_path / "readme.txt"
    note_file.write_text("keep")

    future_now = datetime.now(timezone.utc) + timedelta(hours=48)
    deleted = backend.delete_expired_orphans(now=future_now, max_age_hours=24)
    assert deleted == 2
    assert not stored_path.exists()
    assert not stale_orphan.exists()
    assert note_file.exists()

    with pytest.raises(FileNotFoundError):
        with backend.open_local_path(key):
            pass


def test_s3_storage_backend_signs_sigv4_and_cleans_temp_files():
    objects: dict[str, tuple[bytes, datetime]] = {}
    requests_seen: list[tuple[str, str, dict[str, str]]] = []
    old_ts = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    fresh_ts = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append((request.method, str(request.url), dict(request.headers)))
        auth = request.headers.get("authorization", "")
        assert auth.startswith("AWS4-HMAC-SHA256 Credential=test-ak/")
        assert "SignedHeaders=" in auth and "Signature=" in auth
        assert "x-amz-date" in request.headers
        assert "x-amz-content-sha256" in request.headers

        if request.url.params.get("list-type") == "2":
            contents_xml = "".join(
                f"<Contents><Key>{k}</Key><LastModified>{ts.strftime('%Y-%m-%dT%H:%M:%SZ')}</LastModified></Contents>"
                for k, (_body, ts) in objects.items()
            )
            xml_body = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"{contents_xml}<IsTruncated>false</IsTruncated></ListBucketResult>"
            )
            return httpx.Response(200, content=xml_body.encode("utf-8"))

        object_key = request.url.path.split("/my-bucket/", 1)[1]
        if request.method == "PUT":
            objects[object_key] = (request.content, old_ts if object_key.endswith(".docx") else fresh_ts)
            return httpx.Response(200)
        if request.method == "GET":
            if object_key not in objects:
                return httpx.Response(404)
            return httpx.Response(200, content=objects[object_key][0])
        if request.method == "DELETE":
            objects.pop(object_key, None)
            return httpx.Response(204)
        return httpx.Response(405)

    transport = httpx.MockTransport(handler)
    backend = S3CompatibleStorageBackend(
        bucket="my-bucket",
        access_key_id="test-ak",
        secret_access_key="test-sk",
        region="us-east-1",
        endpoint_url="https://minio.local:9000",
        prefix="uploads",
        transport=transport,
    )

    pdf_key = "1_0123456789abcdef0123456789abcdef.pdf"
    stale_key = "2_0123456789abcdef0123456789abcdef.docx"
    backend.store(io.BytesIO(b"%PDF-1.4\nbody"), pdf_key, content_type="application/pdf")
    backend.store(io.BytesIO(b"PK\x03\x04"), stale_key, content_type="application/octet-stream")

    with backend.open_local_path(pdf_key) as tmp_file:
        assert tmp_file.exists()
        assert tmp_file.suffix == ".pdf"
        assert tmp_file.read_bytes() == b"%PDF-1.4\nbody"
        assert stat.S_IMODE(tmp_file.stat().st_mode) == 0o600
    assert not tmp_file.exists()

    deleted_orphans = backend.delete_expired_orphans(now=fresh_ts, max_age_hours=24)
    assert deleted_orphans == 1
    assert f"uploads/{stale_key}" not in objects
    assert f"uploads/{pdf_key}" in objects

    backend.delete(pdf_key)
    assert f"uploads/{pdf_key}" not in objects
    backend.delete(pdf_key)  # idempotent 404 delete


def test_s3_storage_error_and_config_validation(monkeypatch, tmp_path):
    failing = S3CompatibleStorageBackend(
        bucket="b",
        access_key_id="ak",
        secret_access_key="sk",
        transport=httpx.MockTransport(lambda _req: httpx.Response(503)),
    )
    with pytest.raises(StorageError, match="S3 PUT failed"):
        failing.store(io.BytesIO(b"data"), "1_0123456789abcdef0123456789abcdef.pdf")

    with pytest.raises(ValidationError, match="STORAGE_BACKEND"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY="x" * 32,
            DATABASE_URL="postgresql://u:p@localhost/db_test",
            STORAGE_BACKEND="gcs",
        )

    with pytest.raises(ValidationError, match="S3_BUCKET_NAME"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY="x" * 32,
            DATABASE_URL="postgresql://u:p@localhost/db_test",
            STORAGE_BACKEND="s3",
        )

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    assert isinstance(get_storage_backend(tmp_path), LocalStorageBackend)
