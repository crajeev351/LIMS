"""S3-compatible storage service implementation.

Handles:
- boto3 S3 client lifecycle management (MinIO in dev, AWS S3 / Cloudflare R2 in prod).
- Automatic private bucket bootstrapping in dev/staging.
- Tenant-isolated file uploads with magic byte verification and malware scanning.
- Server-authorized downloads and short-lived pre-signed URLs.
- Health / readiness connectivity checks.
"""

import hashlib
import logging
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings, get_settings
from app.infrastructure.storage.exceptions import (
    StorageError,
    StorageFileNotFoundError,
    StorageMalwareDetectedError,
)
from app.infrastructure.storage.policy import (
    generate_tenant_object_key,
    sanitize_filename,
    validate_tenant_key_access,
    validate_upload_policy,
)
from app.infrastructure.storage.scanner import (
    MalwareScannerInterface,
    get_malware_scanner,
)

logger = logging.getLogger("app.infrastructure.storage.service")


@dataclass(frozen=True)
class FileMetadata:
    """Metadata describing a stored object."""

    object_key: str
    bucket: str
    size_bytes: int
    content_type: str
    sha256: str
    original_filename: str


class S3StorageService:
    """S3-compatible storage abstraction with strict tenant isolation and security policies."""

    def __init__(
        self,
        settings: Settings | None = None,
        s3_client: BaseClient | None = None,
        malware_scanner: MalwareScannerInterface | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.bucket_name = self.settings.s3_bucket_name
        self.scanner = malware_scanner or get_malware_scanner(self.settings)

        if s3_client is not None:
            self._client = s3_client
        else:
            self._client = self._create_boto3_client()

    def _create_boto3_client(self) -> BaseClient:
        """Instantiates a hardened boto3 S3 client with standard retry and SigV4 policies."""
        config = Config(
            signature_version="s3v4",
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},  # Path-style addressing required for MinIO
        )

        client_kwargs: dict[str, Any] = {
            "service_name": "s3",
            "region_name": self.settings.s3_region_name,
            "aws_access_key_id": self.settings.s3_access_key_id,
            "aws_secret_access_key": self.settings.s3_secret_access_key.get_secret_value(),
            "use_ssl": self.settings.s3_use_ssl,
            "config": config,
        }

        # If endpoint_url is configured (e.g. MinIO), pass it explicitly
        if self.settings.s3_endpoint_url:
            client_kwargs["endpoint_url"] = self.settings.s3_endpoint_url

        return boto3.client(**client_kwargs)

    @property
    def client(self) -> BaseClient:
        """Returns the underlying boto3 client."""
        return self._client

    def ensure_bucket_exists(self, bucket_name: str | None = None) -> bool:
        """Ensures the private storage bucket exists, creating it in dev/staging if absent.

        Enforces:
        - ACL='private'
        - S3 Block Public Access configuration (BlockPublicAcls, IgnorePublicAcls, etc.)
        """
        target_bucket = bucket_name or self.bucket_name
        try:
            self._client.head_bucket(Bucket=target_bucket)
            return True
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in {"404", "NoSuchBucket"}:
                logger.info(
                    "Storage bucket '%s' not found. Bootstrapping private bucket...",
                    target_bucket,
                )
                try:
                    create_kwargs: dict[str, Any] = {
                        "Bucket": target_bucket,
                        "ACL": "private",
                    }
                    if self.settings.s3_region_name != "us-east-1":
                        create_kwargs["CreateBucketConfiguration"] = {
                            "LocationConstraint": self.settings.s3_region_name
                        }

                    self._client.create_bucket(**create_kwargs)

                    # Enforce S3 Public Access Block
                    try:
                        self._client.put_public_access_block(
                            Bucket=target_bucket,
                            PublicAccessBlockConfiguration={
                                "BlockPublicAcls": True,
                                "IgnorePublicAcls": True,
                                "BlockPublicPolicy": True,
                                "RestrictPublicBuckets": True,
                            },
                        )
                    except ClientError as block_err:
                        # MinIO or local emulators might not implement PutPublicAccessBlock
                        logger.debug(
                            "PutPublicAccessBlock not supported by backend emulator: %s",
                            block_err,
                        )

                    logger.info(
                        "Storage bucket '%s' created successfully as private.", target_bucket
                    )
                    return True
                except Exception as create_exc:
                    logger.error(
                        "Failed to auto-create storage bucket '%s': %s",
                        target_bucket,
                        create_exc,
                    )
                    raise StorageError(
                        f"Unable to initialize storage bucket '{target_bucket}'"
                    ) from create_exc

            logger.error("Bucket existence check failed for '%s': %s", target_bucket, exc)
            raise StorageError(f"Storage backend head_bucket failed: {exc}") from exc

    async def upload_file(
        self,
        data: bytes,
        tenant_id: str,
        category: str,
        filename: str,
        content_type: str | None = None,
        scan_malware: bool = True,
    ) -> FileMetadata:
        """Uploads a file under a strictly tenant-isolated random key after policy verification.

        Steps:
        1. Validates byte size, extension allow-list, and inspected MIME type (magic bytes).
        2. Executes pluggable malware scan (ClamAV or DevStub).
        3. Generates secure random key: tenants/<tenant_id>/<category>/<uuid4><ext>.
        4. Uploads to S3 with server-side encryption (AES256) and metadata.
        """
        # 1. Enforce upload policies
        ext, verified_mime = validate_upload_policy(
            data=data,
            filename=filename,
            max_file_size_bytes=self.settings.s3_max_file_size_bytes,
        )

        # 2. Malware scan
        if scan_malware:
            scan_result = await self.scanner.scan_bytes(data, filename=filename)
            if not scan_result.is_clean:
                raise StorageMalwareDetectedError(
                    f"Malware signature detected: {scan_result.virus_name}"
                )

        # 3. Compute checksum & generate random tenant key
        sha256_hash = hashlib.sha256(data).hexdigest()
        sanitized_name = sanitize_filename(filename)
        object_key = generate_tenant_object_key(
            tenant_id=tenant_id,
            category=category,
            extension=ext,
        )

        # 4. Upload with Server-Side Encryption
        put_kwargs: dict[str, Any] = {
            "Bucket": self.bucket_name,
            "Key": object_key,
            "Body": data,
            "ContentType": verified_mime,
            "Metadata": {
                "tenant-id": tenant_id,
                "original-filename": sanitized_name,
                "sha256": sha256_hash,
            },
        }

        # Apply standard server-side encryption with graceful fallback for dev MinIO without KMS
        try:
            put_kwargs_sse = dict(put_kwargs)
            put_kwargs_sse["ServerSideEncryption"] = "AES256"
            self._client.put_object(**put_kwargs_sse)
        except ClientError as exc:
            if "NotImplemented" in str(exc):
                try:
                    self._client.put_object(**put_kwargs)
                except ClientError as inner_exc:
                    logger.error(
                        "Failed to upload object '%s' to bucket '%s': %s",
                        object_key,
                        self.bucket_name,
                        inner_exc,
                    )
                    raise StorageError(
                        "Failed to store file in object storage backend"
                    ) from inner_exc
            else:
                logger.error(
                    "Failed to upload object '%s' to bucket '%s': %s",
                    object_key,
                    self.bucket_name,
                    exc,
                )
                raise StorageError("Failed to store file in object storage backend") from exc

        return FileMetadata(
            object_key=object_key,
            bucket=self.bucket_name,
            size_bytes=len(data),
            content_type=verified_mime,
            sha256=sha256_hash,
            original_filename=sanitized_name,
        )

    def download_file(self, tenant_id: str, object_key: str) -> tuple[bytes, FileMetadata]:
        """Downloads a stored file while strictly verifying tenant ownership.

        Raises:
            StorageSecurityViolationError: If object_key does not belong to tenant_id.
            StorageFileNotFoundError: If the object does not exist in storage.
        """
        validate_tenant_key_access(tenant_id=tenant_id, object_key=object_key)

        try:
            response = self._client.get_object(Bucket=self.bucket_name, Key=object_key)
            payload = response["Body"].read()
            metadata = response.get("Metadata", {})
            content_type = response.get("ContentType", "application/octet-stream")
            content_len = response.get("ContentLength", len(payload))

            file_meta = FileMetadata(
                object_key=object_key,
                bucket=self.bucket_name,
                size_bytes=content_len,
                content_type=content_type,
                sha256=metadata.get("sha256", hashlib.sha256(payload).hexdigest()),
                original_filename=metadata.get("original-filename", "document"),
            )
            return payload, file_meta

        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404"}:
                raise StorageFileNotFoundError(f"Object '{object_key}' was not found") from exc
            logger.error("Download failed for key '%s': %s", object_key, exc)
            raise StorageError(f"Failed to retrieve object from storage: {exc}") from exc

    def delete_file(self, tenant_id: str, object_key: str) -> bool:
        """Deletes a stored file after verifying tenant ownership."""
        validate_tenant_key_access(tenant_id=tenant_id, object_key=object_key)

        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=object_key)
            return True
        except ClientError as exc:
            logger.error("Delete failed for key '%s': %s", object_key, exc)
            raise StorageError("Failed to delete object from storage") from exc

    def generate_presigned_download_url(
        self,
        tenant_id: str,
        object_key: str,
        expires_in: int | None = None,
    ) -> str:
        """Generates a short-lived pre-signed URL for authorized client downloads.

        Enforces:
        - Strict tenant isolation (key must start with tenants/<tenant_id>/).
        - Maximum expiration cap of 3600 seconds (defaulting to configured setting, e.g. 900s).
        - No public report URLs are ever emitted.
        """
        validate_tenant_key_access(tenant_id=tenant_id, object_key=object_key)

        ttl = expires_in or self.settings.s3_presigned_url_expire_seconds
        ttl = min(max(ttl, 60), 3600)  # Bound between 1 minute and 1 hour

        try:
            url: str = self._client.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": self.bucket_name,
                    "Key": object_key,
                },
                ExpiresIn=ttl,
            )
            return url
        except ClientError as exc:
            logger.error("Failed to generate presigned download URL for '%s': %s", object_key, exc)
            raise StorageError("Failed to generate presigned download URL") from exc

    def generate_presigned_upload_url(
        self,
        tenant_id: str,
        category: str,
        extension: str,
        expires_in: int | None = None,
    ) -> dict[str, Any]:
        """Generates a short-lived pre-signed PUT URL for direct client-to-S3 uploads."""
        object_key = generate_tenant_object_key(
            tenant_id=tenant_id,
            category=category,
            extension=extension,
        )

        ttl = expires_in or self.settings.s3_presigned_url_expire_seconds
        ttl = min(max(ttl, 60), 3600)

        try:
            url: str = self._client.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self.bucket_name,
                    "Key": object_key,
                },
                ExpiresIn=ttl,
            )
            return {
                "upload_url": url,
                "object_key": object_key,
                "expires_in": ttl,
            }
        except ClientError as exc:
            logger.error("Failed to generate presigned upload URL for '%s': %s", object_key, exc)
            raise StorageError("Failed to generate presigned upload URL") from exc

    def check_health(self) -> bool:
        """Readiness check validating that the S3 storage backend and bucket are reachable."""
        try:
            self._client.head_bucket(Bucket=self.bucket_name)
            return True
        except Exception as exc:
            logger.warning(
                "Storage readiness probe failed for bucket '%s': %s", self.bucket_name, exc
            )
            return False


# Singleton service instance
_storage_service: S3StorageService | None = None


def get_storage_service() -> S3StorageService:
    """Returns or initializes the singleton S3StorageService."""
    global _storage_service
    if _storage_service is None:
        _storage_service = S3StorageService()
    return _storage_service
