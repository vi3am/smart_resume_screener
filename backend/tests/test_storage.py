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
    _sigv4_headers,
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

    # Non-matching filename and protected active_keys are ignored; expired orphan is pruned.
    protected_key = "8_fedcba9876543210fedcba9876543210.pdf"
    protected_file = tmp_path / protected_key
    protected_file.write_bytes(b"%PDF-1.4\nin-flight")
    stale_orphan = tmp_path / "9_abcdef0123456789abcdef0123456789.docx"
    stale_orphan.write_bytes(b"stale")
    note_file = tmp_path / "readme.txt"
    note_file.write_text("keep")

    future_now = datetime.now(timezone.utc) + timedelta(hours=48)
    deleted = backend.delete_expired_orphans(
        now=future_now,
        max_age_hours=24,
        active_keys={protected_key},
    )
    assert deleted == 2
    assert not stored_path.exists()
    assert not stale_orphan.exists()
    assert protected_file.exists()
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
    active_key = "3_0123456789abcdef0123456789abcdef.docx"
    client_before = backend._client
    backend.store(io.BytesIO(b"%PDF-1.4\nbody"), pdf_key, content_type="application/pdf")
    backend.store(io.BytesIO(b"PK\x03\x04"), stale_key, content_type="application/octet-stream")
    backend.store(io.BytesIO(b"PK\x03\x04active"), active_key, content_type="application/octet-stream")
    assert backend._client is client_before

    with backend.open_local_path(pdf_key) as tmp_file:
        assert tmp_file.exists()
        assert tmp_file.suffix == ".pdf"
        assert tmp_file.read_bytes() == b"%PDF-1.4\nbody"
        assert stat.S_IMODE(tmp_file.stat().st_mode) == 0o600
    assert not tmp_file.exists()

    deleted_orphans = backend.delete_expired_orphans(
        now=fresh_ts,
        max_age_hours=24,
        active_keys={active_key},
    )
    assert deleted_orphans == 1
    assert f"uploads/{stale_key}" not in objects
    assert f"uploads/{active_key}" in objects
    assert f"uploads/{pdf_key}" in objects

    backend.delete(pdf_key)
    assert f"uploads/{pdf_key}" not in objects
    backend.delete(pdf_key)  # idempotent 404 delete
    backend.close()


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


def test_sigv4_canonical_query_sorts_and_percent_encodes_unreserved_only():
    fixed_ts = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)
    # Build URL via S3CompatibleStorageBackend helper with spaces, '/', '+', '=' in query values.
    backend = S3CompatibleStorageBackend(
        bucket="my-bucket",
        access_key_id="ak",
        secret_access_key="sk",
        region="us-east-1",
        endpoint_url="https://minio.local:9000",
        prefix="uploads/team a",
    )
    url = backend._bucket_and_object_url(
        query={"list-type": "2", "prefix": "uploads/team a/", "continuation-token": "abc+1/2="}
    )
    assert "continuation-token=abc%2B1%2F2%3D" in url
    assert "list-type=2" in url
    assert "prefix=uploads%2Fteam%20a%2F" in url

    headers_from_encoded = _sigv4_headers(
        method="GET",
        url=url,
        payload=b"",
        access_key="ak",
        secret_key="sk",
        region="us-east-1",
        now_utc=fixed_ts,
    )
    # Signing an equivalent URL with unencoded order differences produces the identical signature.
    alt_url = (
        "https://minio.local:9000/my-bucket"
        "?prefix=uploads%2Fteam%20a%2F&list-type=2&continuation-token=abc%2B1%2F2%3D"
    )
    headers_from_alt = _sigv4_headers(
        method="GET",
        url=alt_url,
        payload=b"",
        access_key="ak",
        secret_key="sk",
        region="us-east-1",
        now_utc=fixed_ts,
    )
    assert headers_from_encoded["authorization"] == headers_from_alt["authorization"]


def test_s3_storage_factory_reuses_clients_closes_on_shutdown_and_guards_inflight(monkeypatch):
    import threading
    from app.services.storage import close_storage_backends

    validate_error = None
    try:
        validate_storage_key("bad\x00key.pdf")
    except StorageError as exc:
        validate_error = exc
    assert validate_error is not None

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "s3")
    monkeypatch.setattr(settings, "S3_BUCKET_NAME", "bucket-a")
    monkeypatch.setattr(settings, "S3_ACCESS_KEY_ID", "ak-1")
    monkeypatch.setattr(settings, "S3_SECRET_ACCESS_KEY", "sk-1")
    monkeypatch.setattr(settings, "S3_REGION", "us-east-1")
    monkeypatch.setattr(settings, "S3_ENDPOINT_URL", "https://minio.local:9000")
    monkeypatch.setattr(settings, "S3_PREFIX", "resumes/")
    monkeypatch.setattr(settings, "S3_FORCE_PATH_STYLE", True)

    try:
        b1 = get_storage_backend()
        b2 = get_storage_backend()
        assert b1 is b2
        assert b1._client is b2._client

        monkeypatch.setattr(settings, "S3_BUCKET_NAME", "bucket-b")
        b3 = get_storage_backend()
        assert b3 is not b1
    finally:
        close_storage_backends()

    assert b1.is_closed is True
    assert b3.is_closed is True

    # Failed HTTP request keeps client usable on subsequent calls until closed
    calls = 0

    def flaky_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectTimeout("simulated timeout")
        return httpx.Response(200)

    reusable = S3CompatibleStorageBackend(
        bucket="b",
        access_key_id="ak",
        secret_access_key="sk",
        transport=httpx.MockTransport(flaky_handler),
    )
    with pytest.raises(StorageError, match="S3 transport error"):
        reusable.store(io.BytesIO(b"%PDF-1.4"), "1_0123456789abcdef0123456789abcdef.pdf")
    assert reusable.is_closed is False
    reusable.store(io.BytesIO(b"%PDF-1.4"), "2_0123456789abcdef0123456789abcdef.pdf")
    reusable.close()
    assert reusable.is_closed is True

    # Closing while a request is in flight defers _client.close() until the call finishes
    started = threading.Event()
    release = threading.Event()

    def blocking_handler(_request: httpx.Request) -> httpx.Response:
        started.set()
        assert release.wait(timeout=5)
        return httpx.Response(204)

    blocking_backend = S3CompatibleStorageBackend(
        bucket="b",
        access_key_id="ak",
        secret_access_key="sk",
        transport=httpx.MockTransport(blocking_handler),
    )

    err_holder: list[Exception] = []

    def do_delete():
        try:
            blocking_backend.delete("1_0123456789abcdef0123456789abcdef.pdf")
        except Exception as exc:
            err_holder.append(exc)

    t = threading.Thread(target=do_delete)
    t.start()
    assert started.wait(timeout=5)
    blocking_backend.close()
    assert blocking_backend.is_closed is False  # not closed prematurely while in flight
    release.set()
    t.join(timeout=5)
    assert err_holder == []
    assert blocking_backend.is_closed is True
