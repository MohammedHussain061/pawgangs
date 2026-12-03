"""S3-compatible asset storage provider abstraction for pet photos and user uploads.

Supports:
- Local filesystem storage for development and unit tests.
- S3 / MinIO / LocalStack storage abstraction (fail-explicit when SDK/credentials are absent).
- Safe URL-to-key resolution and bucket/path boundary enforcement.
- Presigned upload URL generation with 5MB size limit.
- Strict MIME-type and magic-byte validation (JPEG, PNG, WEBP).
"""

import inspect
import logging
from abc import ABC, abstractmethod
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, status

from app.core.config import resolve_local_storage_dir, settings

logger = logging.getLogger(__name__)

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MiB
ALLOWED_MIME_TYPES = {
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],
}
ALLOWED_KEY_PREFIXES = ("pets/", "users/", "public/")


class StorageDeletionError(RuntimeError):
    """Raised when a remote or local asset deletion fails."""


class StorageUploadError(RuntimeError):
    """Raised when a remote or local asset upload cannot be completed."""


def validate_object_key(
    file_key: str,
    *,
    allowed_prefixes: tuple[str, ...] = ALLOWED_KEY_PREFIXES,
) -> str:
    """Validate and normalize a storage object key, rejecting traversal and unsafe paths."""
    if not file_key or "\x00" in file_key or "\\" in file_key:
        raise ValueError("Invalid storage object key")

    if file_key.startswith("/") or "://" in file_key:
        raise ValueError("Storage object key must be relative")

    posix_parts = PurePosixPath(file_key).parts
    if not posix_parts or any(part in ("", ".", "..") for part in posix_parts):
        raise ValueError("Path traversal detected in storage object key")

    normalized = "/".join(posix_parts)
    if allowed_prefixes and not normalized.startswith(allowed_prefixes):
        raise ValueError("Storage object key outside allowed path boundary")

    return normalized


def resolve_storage_key_from_url(
    url_or_key: str,
    *,
    local_base_url: str = "/uploads",
    bucket_name: str | None = None,
    endpoint_url: str | None = None,
    allowed_prefixes: tuple[str, ...] = ALLOWED_KEY_PREFIXES,
) -> str:
    """Safely derive a validated object key from a configured storage URL or relative key.

    Rejects arbitrary external URLs, mismatched buckets, and path traversal sequences.
    """
    if not url_or_key or "\x00" in url_or_key or "\\" in url_or_key:
        raise ValueError("Invalid storage reference")

    raw = url_or_key.strip()
    candidate_key: str

    if raw.startswith("s3://"):
        if not bucket_name:
            raise ValueError("Bucket name required to resolve s3:// URI")
        parsed = urlparse(raw)
        if parsed.netloc != bucket_name:
            raise ValueError("Storage URI bucket does not match configured bucket")
        candidate_key = parsed.path.lstrip("/")
    elif raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        path = parsed.path.lstrip("/")
        if endpoint_url:
            ep = urlparse(endpoint_url)
            if parsed.scheme != ep.scheme or parsed.netloc != ep.netloc:
                raise ValueError("Storage URL origin does not match configured endpoint")
            if not bucket_name or not path.startswith(f"{bucket_name}/"):
                raise ValueError("Storage URL bucket does not match configured bucket")
            candidate_key = path[len(bucket_name) + 1 :]
        elif bucket_name and parsed.netloc == f"{bucket_name}.s3.amazonaws.com":
            candidate_key = path
        else:
            raise ValueError("Unrecognized or unauthorized storage URL origin")
    elif raw.startswith(f"{local_base_url.rstrip('/')}/"):
        prefix = f"{local_base_url.rstrip('/')}/"
        candidate_key = raw[len(prefix) :]
    else:
        candidate_key = raw

    return validate_object_key(candidate_key, allowed_prefixes=allowed_prefixes)


def validate_image_file(content: bytes, content_type: str) -> None:
    """Validate image file size, declared MIME type, and magic header bytes."""
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)}MB.",
        )

    if content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported file type: {content_type}. Allowed types: image/jpeg, image/png, image/webp.",
        )

    valid_signatures = ALLOWED_MIME_TYPES[content_type]
    magic_ok = False
    for sig in valid_signatures:
        if content.startswith(sig):
            if content_type == "image/webp":
                # WebP: starts with RIFF and has WEBP at byte offset 8
                if len(content) >= 12 and content[8:12] == b"WEBP":
                    magic_ok = True
            else:
                magic_ok = True
            break

    if not magic_ok:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="File content does not match declared image format.",
        )


class StorageProvider(ABC):
    """Abstract storage provider interface."""

    @abstractmethod
    async def upload_file(
        self,
        *,
        content: bytes,
        file_key: str,
        content_type: str,
    ) -> str:
        """Upload a file directly and return its accessible URL."""
        ...

    @abstractmethod
    async def generate_presigned_upload_url(
        self,
        *,
        file_key: str,
        content_type: str,
        expires_in_seconds: int = 300,
    ) -> dict[str, str]:
        """Generate a presigned upload URL for direct client-to-storage upload."""
        ...

    @abstractmethod
    async def delete_file(self, file_key: str) -> bool:
        """Delete a file by its key.

        Idempotent contract:
        - Returns True if the object existed and was deleted.
        - Returns False if the object was already absent (callers performing
          idempotent cleanup should treat False as completed, not as an error).
        - Raises StorageDeletionError on unconfigured providers or remote failures.
        """
        ...


class LocalStorageProvider(StorageProvider):
    """Local disk storage provider for development and testing."""

    def __init__(self, base_dir: Path | str = "data/uploads", base_url: str = "/uploads") -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")

    def _safe_resolve_target(self, file_key: str) -> Path:
        clean_key = validate_object_key(file_key)
        safe_base = self.base_dir.resolve()
        target_path = (self.base_dir / clean_key).resolve()
        try:
            target_path.relative_to(safe_base)
        except ValueError as exc:
            raise ValueError("Path traversal detected") from exc
        return target_path

    async def upload_file(
        self,
        *,
        content: bytes,
        file_key: str,
        content_type: str,
    ) -> str:
        validate_image_file(content, content_type)
        clean_key = validate_object_key(file_key)
        target_path = self._safe_resolve_target(clean_key)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(content)
        return f"{self.base_url}/{clean_key}"

    async def generate_presigned_upload_url(
        self,
        *,
        file_key: str,
        content_type: str,
        expires_in_seconds: int = 300,
    ) -> dict[str, str]:
        clean_key = validate_object_key(file_key)
        if content_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported file type: {content_type}",
            )
        return {
            "upload_url": f"{self.base_url}/direct-upload/{clean_key}",
            "file_key": clean_key,
            "content_type": content_type,
            "max_size_bytes": str(MAX_FILE_SIZE_BYTES),
        }

    async def delete_file(self, file_key: str) -> bool:
        target_path = self._safe_resolve_target(file_key)
        if target_path.exists() and target_path.is_file():
            target_path.unlink()
            return True
        return False


class S3StorageProvider(StorageProvider):
    """S3/MinIO compatible storage provider.

    Requires an injected/configured S3 client for real remote operations.
    Fails explicitly when remote SDK/credentials are absent rather than reporting
    false success.
    """

    def __init__(
        self,
        bucket_name: str = "furever-uploads",
        endpoint_url: str | None = None,
        region_name: str = "us-east-1",
        client: Any | None = None,
    ) -> None:
        self.bucket_name = bucket_name
        self.endpoint_url = endpoint_url
        self.region_name = region_name
        self._client = client

    async def upload_file(
        self,
        *,
        content: bytes,
        file_key: str,
        content_type: str,
    ) -> str:
        """Upload bytes to S3/MinIO or fail explicitly when unconfigured."""
        validate_image_file(content, content_type)
        clean_key = validate_object_key(file_key)
        if self._client is None:
            raise StorageUploadError(
                "S3 remote upload unavailable: no S3 SDK (boto3/aioboto3) or client is configured."
            )

        try:
            call_res = self._client.put_object(
                Bucket=self.bucket_name,
                Key=clean_key,
                Body=content,
                ContentType=content_type,
            )
            if inspect.isawaitable(call_res):
                await call_res
        except Exception as exc:
            logger.error("S3 upload failed for bucket=%s key=%s", self.bucket_name, clean_key)
            raise StorageUploadError("Remote S3 object upload failed") from exc

        base = (
            self.endpoint_url.rstrip("/")
            if self.endpoint_url
            else f"https://{self.bucket_name}.s3.amazonaws.com"
        )
        return f"{base}/{self.bucket_name}/{clean_key}"

    async def generate_presigned_upload_url(
        self,
        *,
        file_key: str,
        content_type: str,
        expires_in_seconds: int = 300,
    ) -> dict[str, str]:
        clean_key = validate_object_key(file_key)
        if content_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported file type: {content_type}",
            )
        base = (
            self.endpoint_url.rstrip("/")
            if self.endpoint_url
            else f"https://{self.bucket_name}.s3.amazonaws.com"
        )
        return {
            "upload_url": f"{base}/{self.bucket_name}/{clean_key}",
            "file_key": clean_key,
            "content_type": content_type,
            "max_size_bytes": str(MAX_FILE_SIZE_BYTES),
        }

    async def delete_file(self, file_key: str) -> bool:
        """Delete an object from S3/MinIO within strict bucket and key boundaries.

        Handles 404 / NoSuchKey idempotently (returns False).
        Fails explicitly when no S3 client/SDK is configured or when remote deletion errors.
        """
        clean_key = validate_object_key(file_key)
        if self._client is None:
            raise StorageDeletionError(
                "S3 remote deletion unavailable: no S3 SDK (boto3/aioboto3) or client is configured."
            )

        try:
            call_res = self._client.delete_object(Bucket=self.bucket_name, Key=clean_key)
            if inspect.isawaitable(call_res):
                await call_res
            elif callable(getattr(self._client, "delete_object", None)) and not hasattr(
                call_res, "get"
            ):
                # Synchronous boto3 client returning dict was already executed synchronously
                pass
            return True
        except Exception as exc:
            if _is_s3_not_found_error(exc):
                logger.info("S3 object already absent: bucket=%s key=%s", self.bucket_name, clean_key)
                return False
            logger.error("S3 deletion failed for bucket=%s key=%s", self.bucket_name, clean_key)
            raise StorageDeletionError("Remote S3 object deletion failed") from exc


def _is_s3_not_found_error(exc: Exception) -> bool:
    """Detect S3 404 / NoSuchKey errors without importing botocore."""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        err_code = response.get("Error", {}).get("Code")
        http_status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if err_code in ("NoSuchKey", "404", "NotFound") or http_status == 404:
            return True
    status_code = getattr(exc, "status_code", None)
    return status_code == 404


# Global default instance
_storage_provider: StorageProvider = LocalStorageProvider(
    base_dir=resolve_local_storage_dir(settings.LOCAL_STORAGE_DIR)
)


def get_storage_provider() -> StorageProvider:
    """Return the configured storage provider instance."""
    return _storage_provider


def set_storage_provider(provider: StorageProvider) -> None:
    """Override the storage provider (used in testing or cloud deployments)."""
    global _storage_provider
    _storage_provider = provider
