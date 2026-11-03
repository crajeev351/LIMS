"""Storage subsystem exceptions.

Provides standardized, typed error structures for storage operations, file validation,
malware detection, and multi-tenant security boundary violations.
"""

from typing import Any

from fastapi import status

from app.core.exceptions import APIException, NotFoundError

HTTP_413_TOO_LARGE = getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413)
HTTP_422_UNPROCESSABLE = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)


class StorageError(APIException):
    """Base exception for all storage subsystem operations."""

    def __init__(
        self,
        message: str = "A storage subsystem error occurred",
        code: str = "STORAGE_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: Any = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=status_code, details=details)


class StorageFileNotFoundError(NotFoundError):
    """Raised when a requested file or object key does not exist."""

    def __init__(
        self,
        message: str = "Requested storage object was not found",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, details=details)


class StorageFileTooLargeError(APIException):
    """Raised when an uploaded file exceeds the maximum permitted byte threshold."""

    def __init__(
        self,
        message: str = "Uploaded file exceeds maximum allowed file size",
        details: Any = None,
    ) -> None:
        super().__init__(
            code="FILE_TOO_LARGE",
            message=message,
            status_code=HTTP_413_TOO_LARGE,
            details=details,
        )


class StorageInvalidFileTypeError(APIException):
    """Raised when a file extension or inspected MIME type fails validation or is spoofed."""

    def __init__(
        self,
        message: str = "File extension or inspected MIME type is unsupported or spoofed",
        details: Any = None,
    ) -> None:
        super().__init__(
            code="INVALID_FILE_TYPE",
            message=message,
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            details=details,
        )


class StorageMalwareDetectedError(APIException):
    """Raised when malware or virus signature is detected in an uploaded payload."""

    def __init__(
        self,
        message: str = "Malware or suspicious payload detected in file",
        details: Any = None,
    ) -> None:
        super().__init__(
            code="MALWARE_DETECTED",
            message=message,
            status_code=HTTP_422_UNPROCESSABLE,
            details=details,
        )


class StorageSecurityViolationError(APIException):
    """Raised when path traversal, cross-tenant key access, or unisolated operation is attempted."""

    def __init__(
        self,
        message: str = "Cross-tenant access or path traversal rejected by storage security policy",
        details: Any = None,
    ) -> None:
        super().__init__(
            code="STORAGE_SECURITY_VIOLATION",
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )
