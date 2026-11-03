"""S3-compatible storage infrastructure package."""

from app.infrastructure.storage.exceptions import (
    StorageError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StorageInvalidFileTypeError,
    StorageMalwareDetectedError,
    StorageSecurityViolationError,
)
from app.infrastructure.storage.policy import (
    ALLOWED_CATEGORIES,
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    generate_tenant_object_key,
    inspect_file_bytes,
    validate_tenant_key_access,
    validate_upload_policy,
)
from app.infrastructure.storage.scanner import (
    ClamAVScanner,
    DevStubScanner,
    MalwareScannerInterface,
    ScanResult,
    get_malware_scanner,
)
from app.infrastructure.storage.service import (
    FileMetadata,
    S3StorageService,
    get_storage_service,
)

__all__ = [
    "ALLOWED_CATEGORIES",
    "ALLOWED_EXTENSIONS",
    "ALLOWED_MIME_TYPES",
    "ClamAVScanner",
    "DevStubScanner",
    "FileMetadata",
    "MalwareScannerInterface",
    "S3StorageService",
    "ScanResult",
    "StorageError",
    "StorageFileNotFoundError",
    "StorageFileTooLargeError",
    "StorageInvalidFileTypeError",
    "StorageMalwareDetectedError",
    "StorageSecurityViolationError",
    "generate_tenant_object_key",
    "get_malware_scanner",
    "get_storage_service",
    "inspect_file_bytes",
    "validate_tenant_key_access",
    "validate_upload_policy",
]
