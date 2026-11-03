"""Unit and integration tests for Level L0.9 S3-compatible storage subsystem.

Tests coverage:
1. Upload and download round trip through the service layer.
2. Rejection of oversized files.
3. Rejection of empty (0-byte) files.
4. Rejection of disallowed extensions (.exe, .sh, etc.).
5. Rejection of spoofed MIME types and headers (e.g. PE binary disguised as PDF).
6. Strict tenant isolation: key prefixes, path traversal rejection, cross-tenant access rejection.
7. Pre-signed URLs generation, parameterization, and expiration bounds.
8. Pluggable malware scanner hook (EICAR detection and clean file acceptance).
9. Bucket auto-creation with private ACL and public access block enforcement.
"""

import io
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.core.config import Settings
from app.infrastructure.storage.exceptions import (
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StorageInvalidFileTypeError,
    StorageMalwareDetectedError,
    StorageSecurityViolationError,
)
from app.infrastructure.storage.policy import (
    generate_tenant_object_key,
    inspect_file_bytes,
    validate_tenant_key_access,
    validate_upload_policy,
)
from app.infrastructure.storage.scanner import (
    EICAR_SIGNATURE,
    DevStubScanner,
    ScanResult,
)
from app.infrastructure.storage.service import S3StorageService


class InMemoryS3Client:
    """High-fidelity in-memory S3 client for deterministic testing."""

    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.objects: dict[str, dict[str, Any]] = {}
        self.public_access_blocks: dict[str, dict[str, Any]] = {}

    def head_bucket(self, Bucket: str) -> dict[str, Any]:
        if Bucket not in self.buckets:
            raise ClientError(
                {"Error": {"Code": "404", "Message": "Not Found"}},
                "HeadBucket",
            )
        return {}

    def create_bucket(self, **kwargs: Any) -> dict[str, Any]:
        bucket = kwargs["Bucket"]
        self.buckets.add(bucket)
        return {}

    def put_public_access_block(self, **kwargs: Any) -> dict[str, Any]:
        bucket = kwargs["Bucket"]
        self.public_access_blocks[bucket] = kwargs.get("PublicAccessBlockConfiguration", {})
        return {}

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        if bucket not in self.buckets:
            raise ClientError(
                {
                    "Error": {
                        "Code": "NoSuchBucket",
                        "Message": "The specified bucket does not exist",
                    }
                },
                "PutObject",
            )
        body = kwargs["Body"]
        if isinstance(body, str):
            body = body.encode("utf-8")
        elif hasattr(body, "read"):
            body = body.read()

        storage_key = f"{bucket}/{key}"
        self.objects[storage_key] = {
            "Body": body,
            "ContentType": kwargs.get("ContentType", "application/octet-stream"),
            "Metadata": kwargs.get("Metadata", {}),
            "ServerSideEncryption": kwargs.get("ServerSideEncryption"),
        }
        return {"ETag": '"d41d8cd98f00b204e9800998ecf8427e"'}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        storage_key = f"{Bucket}/{Key}"
        if storage_key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "The specified key does not exist."}},
                "GetObject",
            )
        obj = self.objects[storage_key]
        return {
            "Body": io.BytesIO(obj["Body"]),
            "ContentType": obj["ContentType"],
            "Metadata": obj["Metadata"],
            "ContentLength": len(obj["Body"]),
        }

    def delete_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        storage_key = f"{Bucket}/{Key}"
        self.objects.pop(storage_key, None)
        return {}

    def generate_presigned_url(
        self,
        ClientMethod: str,
        Params: dict[str, Any],
        ExpiresIn: int = 900,
    ) -> str:
        bucket = Params.get("Bucket", "lims-documents")
        key = Params.get("Key", "")
        return f"https://s3.local/{bucket}/{key}?X-Amz-Expires={ExpiresIn}&X-Amz-Signature=mock_sig"


@pytest.fixture
def mock_s3_client() -> InMemoryS3Client:
    client = InMemoryS3Client()
    client.create_bucket(Bucket="lims-test-bucket")
    return client


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        environment="development",
        s3_bucket_name="lims-test-bucket",
        s3_max_file_size_bytes=1024 * 1024,  # 1 MB for testing
        s3_presigned_url_expire_seconds=600,
    )


@pytest.fixture
def storage_service(test_settings: Settings, mock_s3_client: InMemoryS3Client) -> S3StorageService:
    return S3StorageService(
        settings=test_settings,
        s3_client=mock_s3_client,  # type: ignore[arg-type]
        malware_scanner=DevStubScanner(),
    )


# Sample valid file payloads
VALID_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\nxref\n0 1\n0000000000 65535 f\ntrailer\n<< /Size 1 >>\nstartxref\n99\n%%EOF"
VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
VALID_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xdb"
VALID_CSV = b"patient_id,sample_code,result\nP101,S202,NEGATIVE\nP102,S203,POSITIVE\n"
VALID_TXT = b"Laboratory Diagnostic Observations and Clinical Notes\n"


# =============================================================================
# 1. Upload & Download Round Trip Tests
# =============================================================================


@pytest.mark.asyncio
async def test_upload_and_download_round_trip(storage_service: S3StorageService) -> None:
    """Verifies complete upload, metadata verification, and download roundtrip."""
    tenant_id = "tenant_alpha"
    category = "reports"
    filename = "Clinical_Chemistry_Report.pdf"

    # Upload
    meta = await storage_service.upload_file(
        data=VALID_PDF,
        tenant_id=tenant_id,
        category=category,
        filename=filename,
    )

    assert meta.bucket == "lims-test-bucket"
    assert meta.content_type == "application/pdf"
    assert meta.size_bytes == len(VALID_PDF)
    assert meta.original_filename == "Clinical_Chemistry_Report.pdf"
    assert meta.object_key.startswith(f"tenants/{tenant_id}/{category}/")
    assert meta.object_key.endswith(".pdf")

    # Download
    payload, downloaded_meta = storage_service.download_file(
        tenant_id=tenant_id,
        object_key=meta.object_key,
    )

    assert payload == VALID_PDF
    assert downloaded_meta.sha256 == meta.sha256
    assert downloaded_meta.content_type == "application/pdf"


@pytest.mark.asyncio
async def test_download_nonexistent_file_raises_404(storage_service: S3StorageService) -> None:
    """Verifies that requesting an absent file key raises StorageFileNotFoundError."""
    tenant_id = "tenant_alpha"
    missing_key = "tenants/tenant_alpha/reports/00000000000000000000000000000000.pdf"

    with pytest.raises(StorageFileNotFoundError) as exc_info:
        storage_service.download_file(tenant_id=tenant_id, object_key=missing_key)
    assert "was not found" in str(exc_info.value)


# =============================================================================
# 2. Upload Policy & File Size Tests
# =============================================================================


@pytest.mark.asyncio
async def test_rejects_oversized_file(storage_service: S3StorageService) -> None:
    """Verifies that files exceeding s3_max_file_size_bytes are strictly rejected."""
    tenant_id = "tenant_alpha"
    # test_settings max size is 1 MB
    oversized_data = b"%PDF-" + (b"A" * (1024 * 1024 + 100))

    with pytest.raises(StorageFileTooLargeError) as exc_info:
        await storage_service.upload_file(
            data=oversized_data,
            tenant_id=tenant_id,
            category="reports",
            filename="large_scan.pdf",
        )
    assert "exceeds maximum allowed threshold" in str(exc_info.value)


def test_rejects_zero_byte_empty_file() -> None:
    """Verifies that 0-byte files are rejected."""
    with pytest.raises(StorageInvalidFileTypeError) as exc_info:
        validate_upload_policy(data=b"", filename="empty.pdf")
    assert "empty (0 bytes)" in str(exc_info.value)


def test_rejects_disallowed_extensions() -> None:
    """Verifies that non-allowlisted extensions are rejected."""
    disallowed_filenames = [
        "virus.exe",
        "script.sh",
        "shell.php",
        "exploit.py",
        "malware.bat",
        "archive.tar.gz",
    ]
    for fname in disallowed_filenames:
        with pytest.raises(StorageInvalidFileTypeError) as exc_info:
            validate_upload_policy(data=VALID_PDF, filename=fname)
        assert "not permitted" in str(exc_info.value)


# =============================================================================
# 3. MIME Spoofing & Magic Byte Verification Tests
# =============================================================================


def test_rejects_windows_executable_disguised_as_pdf() -> None:
    """Verifies that a PE binary disguised as .pdf is detected by magic bytes and rejected."""
    fake_pdf = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00"  # PE signature
    with pytest.raises(StorageInvalidFileTypeError) as exc_info:
        validate_upload_policy(data=fake_pdf, filename="innocent_report.pdf")
    assert "Dangerous file signature detected" in str(exc_info.value)


def test_rejects_linux_elf_disguised_as_png() -> None:
    """Verifies that an ELF binary disguised as .png is rejected."""
    fake_png = b"\x7fELF\x02\x01\x01\x00"
    with pytest.raises(StorageInvalidFileTypeError) as exc_info:
        validate_upload_policy(data=fake_png, filename="sample_image.png")
    assert "Dangerous file signature detected" in str(exc_info.value)


def test_rejects_php_script_disguised_as_csv() -> None:
    """Verifies that a PHP script disguised as .csv is rejected."""
    fake_csv = b"<?php system($_GET['cmd']); ?>"
    with pytest.raises(StorageInvalidFileTypeError) as exc_info:
        validate_upload_policy(data=fake_csv, filename="data.csv")
    assert "Dangerous file signature detected" in str(exc_info.value)


def test_rejects_mismatched_extension_and_content() -> None:
    """Verifies that valid JPEG bytes named as .pdf are rejected for MIME mismatch."""
    with pytest.raises(StorageInvalidFileTypeError) as exc_info:
        validate_upload_policy(data=VALID_JPEG, filename="report.pdf")
    assert "MIME mismatch or spoofing detected" in str(exc_info.value)


def test_inspect_file_bytes_supported_formats() -> None:
    """Verifies magic byte detection for legitimate laboratory file types."""
    assert inspect_file_bytes(VALID_PDF) == "application/pdf"
    assert inspect_file_bytes(VALID_PNG) == "image/png"
    assert inspect_file_bytes(VALID_JPEG) == "image/jpeg"
    assert inspect_file_bytes(VALID_CSV) == "text/plain"
    assert inspect_file_bytes(VALID_TXT) == "text/plain"


# =============================================================================
# 4. Tenant Isolation & Key Prefix Tests
# =============================================================================


def test_generate_tenant_object_key_structure() -> None:
    """Verifies random key generation under the strict tenants/<tenant_id>/<category>/ layout."""
    tenant_id = "tenant_laboratory_99"
    category = "reports"
    ext = ".pdf"

    key = generate_tenant_object_key(tenant_id, category, ext)
    assert key.startswith(f"tenants/{tenant_id}/{category}/")
    assert key.endswith(".pdf")

    # Second key must be randomized and distinct
    key2 = generate_tenant_object_key(tenant_id, category, ext)
    assert key != key2


def test_validate_tenant_key_access_allows_own_tenant() -> None:
    """Verifies that a tenant can access its own keys."""
    tenant_id = "tenant_123"
    valid_key = "tenants/tenant_123/reports/abcdef1234567890.pdf"
    # Should complete without exception
    validate_tenant_key_access(tenant_id=tenant_id, object_key=valid_key)


def test_validate_tenant_key_access_rejects_cross_tenant() -> None:
    """Verifies that tenant_123 cannot access tenant_456 objects."""
    tenant_id = "tenant_123"
    alien_key = "tenants/tenant_456/reports/secret_report.pdf"

    with pytest.raises(StorageSecurityViolationError) as exc_info:
        validate_tenant_key_access(tenant_id=tenant_id, object_key=alien_key)
    assert "Cross-tenant storage violation" in str(exc_info.value)


def test_validate_tenant_key_access_rejects_traversal() -> None:
    """Verifies that directory traversal sequences ('..') are strictly rejected."""
    tenant_id = "tenant_123"
    traversal_keys = [
        "tenants/tenant_123/../../etc/passwd",
        "tenants/tenant_123/reports/../../../app/core/config.py",
        "/tenants/tenant_123/reports/file.pdf",
    ]
    for bad_key in traversal_keys:
        with pytest.raises(StorageSecurityViolationError) as exc_info:
            validate_tenant_key_access(tenant_id=tenant_id, object_key=bad_key)
        assert "invalid or traversal" in str(exc_info.value) or "Cross-tenant" in str(
            exc_info.value
        )


@pytest.mark.asyncio
async def test_cross_tenant_download_blocked(storage_service: S3StorageService) -> None:
    """Verifies that Tenant B cannot download Tenant A's uploaded file."""
    # Tenant A uploads
    meta_a = await storage_service.upload_file(
        data=VALID_PDF,
        tenant_id="tenant_a",
        category="reports",
        filename="report_a.pdf",
    )

    # Tenant B attempts to download Tenant A's key
    with pytest.raises(StorageSecurityViolationError) as exc_info:
        storage_service.download_file(
            tenant_id="tenant_b",
            object_key=meta_a.object_key,
        )
    assert "Cross-tenant storage violation" in str(exc_info.value)


# =============================================================================
# 5. Pre-Signed URLs & Expiration Tests
# =============================================================================


def test_generate_presigned_download_url(storage_service: S3StorageService) -> None:
    """Verifies pre-signed download URL generation and query parameter expiration."""
    tenant_id = "tenant_alpha"
    key = "tenants/tenant_alpha/reports/file123.pdf"

    url = storage_service.generate_presigned_download_url(
        tenant_id=tenant_id,
        object_key=key,
        expires_in=600,
    )

    assert "https://s3.local/lims-test-bucket/" in url
    assert "X-Amz-Expires=600" in url
    assert "X-Amz-Signature=" in url


def test_generate_presigned_download_url_rejects_cross_tenant(
    storage_service: S3StorageService,
) -> None:
    """Verifies that generating a presigned URL for another tenant's key is rejected."""
    tenant_id = "tenant_attacker"
    victim_key = "tenants/tenant_victim/reports/financials.pdf"

    with pytest.raises(StorageSecurityViolationError):
        storage_service.generate_presigned_download_url(
            tenant_id=tenant_id,
            object_key=victim_key,
        )


def test_generate_presigned_upload_url(storage_service: S3StorageService) -> None:
    """Verifies direct client-to-S3 presigned upload URL generation."""
    tenant_id = "tenant_alpha"
    res = storage_service.generate_presigned_upload_url(
        tenant_id=tenant_id,
        category="attachments",
        extension=".png",
        expires_in=300,
    )

    assert "upload_url" in res
    assert "object_key" in res
    assert res["expires_in"] == 300
    assert res["object_key"].startswith("tenants/tenant_alpha/attachments/")
    assert res["object_key"].endswith(".png")


# =============================================================================
# 6. Pluggable Malware Scanner Tests
# =============================================================================


@pytest.mark.asyncio
async def test_malware_scanner_eicar_rejection(storage_service: S3StorageService) -> None:
    """Verifies that file containing standard EICAR test signature is blocked."""
    # Embedded EICAR in a text file
    infected_payload = VALID_TXT + b"\n" + EICAR_SIGNATURE

    with pytest.raises(StorageMalwareDetectedError) as exc_info:
        await storage_service.upload_file(
            data=infected_payload,
            tenant_id="tenant_alpha",
            category="attachments",
            filename="infected_sample.txt",
        )
    assert "Malware signature detected: EICAR-Test-Signature" in str(exc_info.value)


@pytest.mark.asyncio
async def test_dev_stub_scanner_clean_file() -> None:
    """Verifies that DevStubScanner marks non-EICAR files as clean."""
    scanner = DevStubScanner()
    res: ScanResult = await scanner.scan_bytes(VALID_PDF, filename="clean.pdf")
    assert res.is_clean is True
    assert res.virus_name is None
    assert res.scanner_engine == "dev-stub-scanner"


# =============================================================================
# 7. Bucket Bootstrapping & Readiness Check Tests
# =============================================================================


def test_ensure_bucket_exists_creates_private_bucket() -> None:
    """Verifies that ensure_bucket_exists creates missing bucket with private ACL."""
    client = InMemoryS3Client()
    service = S3StorageService(
        settings=Settings(environment="development", s3_bucket_name="new-private-bucket"),
        s3_client=client,  # type: ignore[arg-type]
    )

    assert "new-private-bucket" not in client.buckets
    created = service.ensure_bucket_exists()
    assert created is True
    assert "new-private-bucket" in client.buckets
    assert client.public_access_blocks["new-private-bucket"]["BlockPublicAcls"] is True


def test_storage_check_health(storage_service: S3StorageService) -> None:
    """Verifies storage readiness healthcheck probe."""
    assert storage_service.check_health() is True

    # Check non-existent bucket
    bad_service = S3StorageService(
        settings=Settings(environment="development", s3_bucket_name="non-existent-bucket"),
        s3_client=InMemoryS3Client(),  # type: ignore[arg-type]
    )
    assert bad_service.check_health() is False


# =============================================================================
# 8. Deletion & Cleanup Tests
# =============================================================================


@pytest.mark.asyncio
async def test_delete_file_tenant_isolated(storage_service: S3StorageService) -> None:
    """Verifies file deletion respects tenant isolation."""
    tenant_id = "tenant_alpha"
    meta = await storage_service.upload_file(
        data=VALID_PDF,
        tenant_id=tenant_id,
        category="reports",
        filename="to_delete.pdf",
    )

    # Alien tenant attempts to delete
    with pytest.raises(StorageSecurityViolationError):
        storage_service.delete_file(tenant_id="tenant_attacker", object_key=meta.object_key)

    # Rightful tenant deletes
    deleted = storage_service.delete_file(tenant_id=tenant_id, object_key=meta.object_key)
    assert deleted is True

    # File should no longer exist
    with pytest.raises(StorageFileNotFoundError):
        storage_service.download_file(tenant_id=tenant_id, object_key=meta.object_key)
