"""Storage upload security policies and byte-level content verification.

Enforces:
- File byte size constraints (max size reject, 0-byte reject).
- Strict extension and inspected MIME allow-lists.
- Deterministic magic byte inspection (NEVER trusting client filenames or headers).
- Randomized object key generation (user filenames never become storage keys).
- Strict tenant prefix isolation (tenants/<tenant_id>/...).
"""

import logging
import re
import uuid
from pathlib import PurePosixPath

try:
    import magic
except ImportError:
    magic = None  # type: ignore[assignment]

from app.infrastructure.storage.exceptions import (
    StorageFileTooLargeError,
    StorageInvalidFileTypeError,
    StorageSecurityViolationError,
)

logger = logging.getLogger("app.infrastructure.storage.policy")

# Standard laboratory document allow-list
EXTENSION_MIME_MAP: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".csv": {"text/csv", "text/plain"},
    ".txt": {"text/plain"},
    ".html": {"text/html", "text/plain"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
        "application/octet-stream",
    },
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
}

ALLOWED_EXTENSIONS: set[str] = set(EXTENSION_MIME_MAP.keys())
ALLOWED_MIME_TYPES: set[str] = {mime for mimes in EXTENSION_MIME_MAP.values() for mime in mimes}

ALLOWED_CATEGORIES: set[str] = {
    "reports",
    "signatures",
    "attachments",
    "instruments",
    "exports",
    "samples",
    "diagnostics",
    "temp",
    "receipts",
    "customers",
    "inward",
}

# Binary magic number signatures
MAGIC_SIGNATURES: list[tuple[bytes, str]] = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"PK\x03\x04", "application/zip"),  # DOCX and XLSX are ZIP containers
]

# Disallowed dangerous binary headers
DANGEROUS_SIGNATURES: list[tuple[bytes, str]] = [
    (b"MZ", "Windows Executable (PE)"),
    (b"\x7fELF", "Linux ELF Executable"),
    (b"\xca\xfe\xba\xbe", "Mach-O / Java Class"),
    (b"#!", "Shell Script"),
    (b"<?php", "PHP Script"),
]

TENANT_ID_REGEX = re.compile(r"^[a-zA-Z0-9_\-]+$")


def inspect_file_bytes(data: bytes) -> str:
    """Inspects raw leading file bytes to determine actual MIME type.

    Never trusts client Content-Type headers or file extensions.
    """
    if not data:
        raise StorageInvalidFileTypeError("Uploaded file is empty (0 bytes)")

    # 1. Reject known dangerous binaries immediately
    for sig, desc in DANGEROUS_SIGNATURES:
        if data.startswith(sig):
            raise StorageInvalidFileTypeError(f"Dangerous file signature detected: {desc}")

    # 2. Check deterministic magic signatures
    for sig, mime in MAGIC_SIGNATURES:
        if data.startswith(sig):
            return mime

    # 3. If python-magic is functional, run libmagic detection
    if magic is not None:
        try:
            detected_mime = magic.from_buffer(data[:4096], mime=True)
            if detected_mime:
                return detected_mime
        except Exception as exc:
            logger.debug("libmagic inspection failed, falling back to heuristics: %s", exc)

    # 4. Text / CSV heuristic check: UTF-8 / ASCII valid without null bytes
    sample = data[:4096]
    if b"\x00" not in sample:
        try:
            sample.decode("utf-8")
            return "text/plain"
        except UnicodeDecodeError:
            pass

    return "application/octet-stream"


def sanitize_filename(filename: str) -> str:
    """Sanitizes user-supplied filename for metadata/display only."""
    cleaned = re.sub(r"[^a-zA-Z0-9_.\- ]", "_", filename).strip()
    return cleaned[:128] if cleaned else "document"


def extract_extension(filename: str) -> str:
    """Extracts and lowercases the extension from a filename."""
    path = PurePosixPath(filename)
    return path.suffix.lower()


def validate_upload_policy(
    data: bytes,
    filename: str,
    max_file_size_bytes: int = 25 * 1024 * 1024,
) -> tuple[str, str]:
    """Validates file byte size, extension allow-list, and inspected MIME type.

    Returns:
        tuple[str, str]: (normalized_extension, verified_mime_type)

    Raises:
        StorageFileTooLargeError: If payload exceeds max size.
        StorageInvalidFileTypeError: If extension or inspected MIME is disallowed or spoofed.
    """
    # 1. Enforce size limits
    file_size = len(data)
    if file_size == 0:
        raise StorageInvalidFileTypeError("File payload is empty (0 bytes)")
    if file_size > max_file_size_bytes:
        raise StorageFileTooLargeError(
            f"File size {file_size} bytes exceeds maximum allowed threshold of "
            f"{max_file_size_bytes} bytes"
        )

    # 2. Enforce extension allow-list
    ext = extract_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise StorageInvalidFileTypeError(
            f"File extension '{ext}' is not permitted. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )

    # 3. Inspect raw bytes for true MIME
    verified_mime = inspect_file_bytes(data)

    # 4. Cross-verify extension with inspected MIME
    allowed_mimes_for_ext = EXTENSION_MIME_MAP[ext]
    if verified_mime not in allowed_mimes_for_ext:
        # Special case: DOCX/XLSX are ZIP archives under the hood
        if ext in {".docx", ".xlsx"} and verified_mime == "application/zip":
            # Valid ZIP-based Office Open XML container
            pass
        elif ext == ".csv" and verified_mime in {"text/plain", "text/csv"}:
            pass
        else:
            raise StorageInvalidFileTypeError(
                f"MIME mismatch or spoofing detected: file extension '{ext}' does not match "
                f"inspected byte format '{verified_mime}'"
            )

    return ext, verified_mime


def generate_tenant_object_key(
    tenant_id: str,
    category: str,
    extension: str,
) -> str:
    """Generates a secure, randomized S3 object key with strict tenant isolation.

    Format: tenants/<tenant_id>/<category>/<uuid4_hex><extension>
    User filenames are NEVER used as storage keys to prevent path traversal
    and overwrite vulnerabilities.
    """
    if not tenant_id or not TENANT_ID_REGEX.match(tenant_id):
        raise StorageSecurityViolationError(f"Invalid tenant_id format: '{tenant_id}'")

    if category not in ALLOWED_CATEGORIES:
        raise StorageSecurityViolationError(f"Invalid storage category: '{category}'")

    clean_ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
    if clean_ext not in ALLOWED_EXTENSIONS:
        raise StorageInvalidFileTypeError(f"Disallowed extension: '{clean_ext}'")

    random_id = uuid.uuid4().hex
    return f"tenants/{tenant_id}/{category}/{random_id}{clean_ext}"


def validate_tenant_key_access(tenant_id: str, object_key: str) -> None:
    """Verifies that an object key strictly belongs to the specified tenant prefix.

    Prevents path traversal ('..'), absolute paths, and cross-tenant access.
    """
    if not tenant_id or not TENANT_ID_REGEX.match(tenant_id):
        raise StorageSecurityViolationError("Invalid tenant identifier")

    if not object_key or ".." in object_key or object_key.startswith("/"):
        raise StorageSecurityViolationError("Storage key contains invalid or traversal characters")

    expected_prefix = f"tenants/{tenant_id}/"
    if not object_key.startswith(expected_prefix):
        raise StorageSecurityViolationError(
            f"Cross-tenant storage violation: key '{object_key}' does not belong "
            f"to tenant '{tenant_id}'"
        )
