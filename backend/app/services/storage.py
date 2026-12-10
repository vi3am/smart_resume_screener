"""Pluggable temporary resume upload storage backends (Local disk & S3-compatible SigV4)."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
from typing import BinaryIO, Iterator
from urllib.parse import parse_qsl, quote, urlencode, urlparse
import xml.etree.ElementTree as ET

import httpx

from app.config import settings

logger = logging.getLogger(__name__)
DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads"
UPLOAD_KEY_RE = re.compile(r"\A\d+_[0-9a-f]{32}\.(?:pdf|docx)\Z")
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class StorageError(OSError):
    """Raised when reading, writing, or deleting stored resume files fails."""


def validate_storage_key(storage_key: str | None) -> str:
    """Ensure a storage key is a flat filename without directory traversal segments."""
    if storage_key and "\x00" in storage_key:
        raise StorageError("Invalid storage key")
    key = (storage_key or "").strip()
    if (
        not key
        or "\x00" in key
        or "/" in key
        or "\\" in key
        or ".." in key
        or Path(key).name != key
    ):
        raise StorageError("Invalid storage key")
    return key


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(
    *,
    method: str,
    url: str,
    payload: bytes,
    access_key: str,
    secret_key: str,
    region: str,
    extra_headers: dict[str, str] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, str]:
    """Build AWS Signature Version 4 headers for S3 REST requests."""
    timestamp = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = timestamp.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = timestamp.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    parsed = urlparse(url)
    host = parsed.netloc
    canonical_uri = quote(parsed.path or "/", safe="/~-._")

    query_pairs = sorted(parse_qsl(parsed.query, keep_blank_values=True)) if parsed.query else []
    canonical_query = "&".join(
        f"{quote(k, safe='~-._')}={quote(v, safe='~-._')}" for k, v in query_pairs
    )

    headers: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if extra_headers:
        for k, v in extra_headers.items():
            if v is not None:
                headers[k.lower()] = str(v).strip()

    sorted_names = sorted(headers)
    canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted_names)
    signed_headers = ";".join(sorted_names)

    canonical_request = "\n".join(
        (
            method.upper(),
            canonical_uri,
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_hash,
        )
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        (
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        )
    )
    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, "s3")
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return headers


class LocalStorageBackend:
    """Single-node filesystem storage backend preserving 0700/0600 exclusive file creation."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def close(self) -> None:
        return None

    def __enter__(self) -> "LocalStorageBackend":
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def store(
        self,
        file_obj: BinaryIO,
        storage_key: str,
        content_type: str | None = None,
    ) -> Path:
        del content_type
        key = validate_storage_key(storage_key)
        self.base_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.base_dir, 0o700)
        path = self.base_dir / key
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stored_file:
                shutil.copyfileobj(file_obj, stored_file)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path

    def delete(self, storage_key_or_path: str | Path | None) -> None:
        if storage_key_or_path is None:
            return
        if isinstance(storage_key_or_path, Path):
            path = storage_key_or_path
        else:
            key = validate_storage_key(storage_key_or_path)
            path = self.base_dir / key
        path.unlink(missing_ok=True)

    @contextmanager
    def open_local_path(self, storage_key: str) -> Iterator[Path]:
        key = validate_storage_key(storage_key)
        path = self.base_dir / key
        if not path.is_file():
            raise FileNotFoundError(f"Stored file missing for key {key}")
        yield path

    def delete_expired_orphans(
        self,
        now: datetime | None = None,
        *,
        max_age_hours: int | None = None,
        active_keys: set[str] | frozenset[str] | None = None,
    ) -> int:
        current_time = now or datetime.now(timezone.utc)
        age_hours = (
            settings.RESUME_ORPHAN_UPLOAD_HOURS
            if max_age_hours is None
            else max_age_hours
        )
        cutoff_timestamp = (current_time - timedelta(hours=age_hours)).timestamp()
        protected = active_keys or frozenset()
        if not self.base_dir.exists():
            return 0

        deleted = 0
        for path in self.base_dir.iterdir():
            if (
                path.is_symlink()
                or not UPLOAD_KEY_RE.fullmatch(path.name)
                or path.name in protected
                or not path.is_file()
            ):
                continue
            try:
                mtime = path.stat().st_mtime
            except FileNotFoundError:
                continue
            if mtime < cutoff_timestamp:
                try:
                    path.unlink(missing_ok=True)
                    deleted += 1
                except OSError as exc:
                    logger.warning(
                        "Could not delete expired upload file %s: %s",
                        path.name,
                        type(exc).__name__,
                    )
        return deleted


class S3CompatibleStorageBackend:
    """S3-compatible object storage backend signed with AWS SigV4 over httpx."""

    def __init__(
        self,
        *,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        prefix: str = "resumes/",
        force_path_style: bool = True,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.bucket = bucket.strip()
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.region = (region or "us-east-1").strip()
        self.endpoint_url = (endpoint_url or "").strip().rstrip("/") or None
        clean_prefix = (prefix or "").strip().strip("/")
        self.prefix = f"{clean_prefix}/" if clean_prefix else ""
        self.force_path_style = bool(force_path_style or self.endpoint_url)
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._lifecycle_lock = threading.Lock()
        self._in_flight = 0
        self._closed = False
        self._close_pending = False
        self._client = httpx.Client(
            timeout=self.timeout_seconds,
            transport=self.transport,
        )

    @property
    def is_closed(self) -> bool:
        with self._lifecycle_lock:
            return self._closed

    def close(self) -> None:
        """Close the underlying pooled httpx client safely once in-flight calls finish."""
        should_close = False
        with self._lifecycle_lock:
            if self._closed:
                return
            self._close_pending = True
            if self._in_flight == 0:
                self._closed = True
                should_close = True
        if should_close:
            self._client.close()

    def __enter__(self) -> "S3CompatibleStorageBackend":
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def _object_key(self, storage_key: str) -> str:
        return f"{self.prefix}{validate_storage_key(storage_key)}"

    def _bucket_and_object_url(self, object_key: str = "", query: dict[str, str] | None = None) -> str:
        encoded_key = quote(object_key, safe="/~-._") if object_key else ""
        if self.endpoint_url:
            base = f"{self.endpoint_url}/{self.bucket}"
        elif self.force_path_style:
            base = f"https://s3.{self.region}.amazonaws.com/{self.bucket}"
        else:
            base = f"https://{self.bucket}.s3.{self.region}.amazonaws.com"
        url = f"{base}/{encoded_key}" if encoded_key else base
        if query:
            url = f"{url}?{urlencode(sorted(query.items()), quote_via=lambda s, safe='', encoding=None, errors=None: quote(s, safe='~-._'))}"
        return url

    def _send(
        self,
        method: str,
        url: str,
        *,
        payload: bytes = b"",
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        signed_headers = _sigv4_headers(
            method=method,
            url=url,
            payload=payload,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            region=self.region,
            extra_headers=extra_headers,
        )
        with self._lifecycle_lock:
            if self._closed or self._close_pending:
                raise StorageError("Storage backend is closed")
            self._in_flight += 1
        try:
            return self._client.request(
                method,
                url,
                content=payload if payload else None,
                headers=signed_headers,
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"S3 transport error during {method}: {type(exc).__name__}") from exc
        finally:
            should_close = False
            with self._lifecycle_lock:
                self._in_flight -= 1
                if self._close_pending and self._in_flight == 0 and not self._closed:
                    self._closed = True
                    should_close = True
            if should_close:
                self._client.close()

    def store(
        self,
        file_obj: BinaryIO,
        storage_key: str,
        content_type: str | None = None,
    ) -> Path:
        key = validate_storage_key(storage_key)
        file_obj.seek(0)
        payload = file_obj.read()
        file_obj.seek(0)
        url = self._bucket_and_object_url(self._object_key(key))
        extra = {"content-type": content_type or "application/octet-stream"}
        response = self._send("PUT", url, payload=payload, extra_headers=extra)
        if response.status_code not in (200, 201):
            raise StorageError(f"S3 PUT failed with status {response.status_code}")
        return Path(key)

    def delete(self, storage_key_or_path: str | Path | None) -> None:
        if storage_key_or_path is None:
            return
        raw = storage_key_or_path.name if isinstance(storage_key_or_path, Path) else storage_key_or_path
        key = validate_storage_key(raw)
        url = self._bucket_and_object_url(self._object_key(key))
        response = self._send("DELETE", url)
        if response.status_code not in (200, 204, 404):
            raise StorageError(f"S3 DELETE failed with status {response.status_code}")

    @contextmanager
    def open_local_path(self, storage_key: str) -> Iterator[Path]:
        key = validate_storage_key(storage_key)
        url = self._bucket_and_object_url(self._object_key(key))
        response = self._send("GET", url)
        if response.status_code == 404:
            raise FileNotFoundError(f"Stored S3 object missing for key {key}")
        if response.status_code != 200:
            raise StorageError(f"S3 GET failed with status {response.status_code}")

        suffix = Path(key).suffix or ".bin"
        fd, tmp_name = tempfile.mkstemp(prefix="srs_s3_", suffix=suffix)
        tmp_path = Path(tmp_name)
        try:
            os.chmod(tmp_path, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(response.content)
            yield tmp_path
        finally:
            tmp_path.unlink(missing_ok=True)

    def delete_expired_orphans(
        self,
        now: datetime | None = None,
        *,
        max_age_hours: int | None = None,
        active_keys: set[str] | frozenset[str] | None = None,
    ) -> int:
        current_time = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        age_hours = (
            settings.RESUME_ORPHAN_UPLOAD_HOURS
            if max_age_hours is None
            else max_age_hours
        )
        cutoff = current_time - timedelta(hours=age_hours)
        protected = active_keys or frozenset()

        deleted = 0
        continuation_token: str | None = None
        while True:
            query: dict[str, str] = {"list-type": "2"}
            if self.prefix:
                query["prefix"] = self.prefix
            if continuation_token:
                query["continuation-token"] = continuation_token
            url = self._bucket_and_object_url(query=query)
            response = self._send("GET", url)
            if response.status_code != 200:
                raise StorageError(f"S3 ListObjectsV2 failed with status {response.status_code}")

            root = ET.fromstring(response.content)
            ns = ""
            if root.tag.startswith("{"):
                ns = root.tag.split("}", 1)[0] + "}"

            for item in root.findall(f"{ns}Contents"):
                key_text = item.findtext(f"{ns}Key") or ""
                mod_text = item.findtext(f"{ns}LastModified") or ""
                short_key = key_text[len(self.prefix):] if key_text.startswith(self.prefix) else key_text
                if not UPLOAD_KEY_RE.fullmatch(short_key) or short_key in protected or not mod_text:
                    continue
                last_modified = datetime.fromisoformat(mod_text.replace("Z", "+00:00"))
                if last_modified < cutoff:
                    try:
                        self.delete(short_key)
                        deleted += 1
                    except StorageError as exc:
                        logger.warning(
                            "Could not delete expired S3 upload %s: %s",
                            short_key,
                            type(exc).__name__,
                        )

            truncated = (root.findtext(f"{ns}IsTruncated") or "").strip().lower() == "true"
            continuation_token = root.findtext(f"{ns}NextContinuationToken") if truncated else None
            if not continuation_token:
                break
        return deleted


_s3_backend_lock = threading.Lock()
_s3_backend_cache: dict[tuple, S3CompatibleStorageBackend] = {}


def get_storage_backend(
    local_dir: Path | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> LocalStorageBackend | S3CompatibleStorageBackend:
    """Return the configured resume upload storage backend, reusing pooled S3 clients."""
    if settings.STORAGE_BACKEND == "s3":
        if transport is not None:
            return S3CompatibleStorageBackend(
                bucket=settings.S3_BUCKET_NAME or "",
                access_key_id=settings.S3_ACCESS_KEY_ID or "",
                secret_access_key=settings.S3_SECRET_ACCESS_KEY or "",
                region=settings.S3_REGION,
                endpoint_url=settings.S3_ENDPOINT_URL,
                prefix=settings.S3_PREFIX,
                force_path_style=settings.S3_FORCE_PATH_STYLE,
                transport=transport,
            )
        config_key = (
            (settings.S3_BUCKET_NAME or "").strip(),
            (settings.S3_ACCESS_KEY_ID or "").strip(),
            (settings.S3_SECRET_ACCESS_KEY or "").strip(),
            (settings.S3_REGION or "us-east-1").strip(),
            (settings.S3_ENDPOINT_URL or "").strip().rstrip("/") or None,
            (settings.S3_PREFIX or "").strip().strip("/"),
            bool(settings.S3_FORCE_PATH_STYLE),
        )
        with _s3_backend_lock:
            cached = _s3_backend_cache.get(config_key)
            if cached is not None and not cached.is_closed and not cached._close_pending:
                return cached
            backend = S3CompatibleStorageBackend(
                bucket=config_key[0],
                access_key_id=config_key[1],
                secret_access_key=config_key[2],
                region=config_key[3],
                endpoint_url=config_key[4],
                prefix=config_key[5],
                force_path_style=config_key[6],
            )
            _s3_backend_cache[config_key] = backend
            return backend
    return LocalStorageBackend(local_dir or DEFAULT_UPLOAD_DIR)


def close_storage_backends() -> None:
    """Close and clear all cached S3 storage backends."""
    with _s3_backend_lock:
        backends = list(_s3_backend_cache.values())
        _s3_backend_cache.clear()
    for backend in backends:
        backend.close()
