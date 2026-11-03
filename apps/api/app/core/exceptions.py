"""Centralized exception definitions and standard error response envelopes.

Enforces a unified error contract across all endpoints and prevents stack trace
leakage in production environments.
"""

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import Settings
from app.core.logging import REQUEST_ID_CTX

logger = logging.getLogger("app.core.exceptions")


class APIException(Exception):
    """Base application exception returning structured error envelopes."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class BadRequestError(APIException):
    """Client bad request error."""

    def __init__(
        self, message: str = "Bad request", code: str = "BAD_REQUEST", details: Any = None
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details,
        )


class ActivationError(APIException):
    """Generic error raised for all license activation validation failures (anti-enumeration)."""

    def __init__(
        self,
        message: str = "Invalid activation credentials or license is ineligible for activation.",
        details: Any = None,
    ) -> None:
        super().__init__(
            code="INVALID_ACTIVATION_CREDENTIALS",
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details,
        )


class NotFoundError(APIException):
    """Resource not found error."""

    def __init__(
        self, message: str = "Requested resource was not found", details: Any = None
    ) -> None:
        super().__init__(
            code="NOT_FOUND",
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            details=details,
        )


class UnauthorizedError(APIException):
    """Authentication required or credentials invalid."""

    def __init__(self, message: str = "Authentication required", details: Any = None) -> None:
        super().__init__(
            code="UNAUTHORIZED",
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            details=details,
        )


class ForbiddenError(APIException):
    """Authenticated user lacks permission to access this resource."""

    def __init__(
        self, message: str = "Access forbidden", code: str = "FORBIDDEN", details: Any = None
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )


class ConflictError(APIException):
    """Resource conflict (e.g. duplicate key, already redeemed license)."""

    def __init__(self, message: str, code: str = "CONFLICT", details: Any = None) -> None:
        super().__init__(
            code=code,
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            details=details,
        )


class ValidationError(APIException):
    """Semantic validation failure."""

    def __init__(self, message: str = "Validation failed", details: Any = None) -> None:
        super().__init__(
            code="VALIDATION_ERROR",
            message=message,
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            details=details,
        )


class RateLimitExceededError(APIException):
    """Rate limit exceeded."""

    def __init__(
        self,
        message: str = "Rate limit exceeded. Please try again later.",
        retry_after_seconds: float = 60.0,
        details: Any = None,
    ) -> None:
        super().__init__(
            code="RATE_LIMIT_EXCEEDED",
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details=details or {"retry_after_seconds": retry_after_seconds},
        )


class AccountLockedError(APIException):
    """Account temporarily locked due to repeated failed login attempts."""

    def __init__(
        self,
        message: str = "Account is temporarily locked due to multiple failed login attempts. Please try again later.",
        retry_after_seconds: float = 900.0,
        details: Any = None,
    ) -> None:
        super().__init__(
            code="ACCOUNT_LOCKED",
            message=message,
            status_code=status.HTTP_423_LOCKED,
            details=details or {"retry_after_seconds": retry_after_seconds},
        )


def build_error_envelope(code: str, message: str, details: Any = None) -> dict[str, Any]:
    """Generates the standard API error response envelope."""
    envelope: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": REQUEST_ID_CTX.get(),
        }
    }
    return envelope


def register_exception_handlers(app: FastAPI, settings: Settings) -> None:
    """Registers standard exception handlers on the FastAPI application."""

    @app.exception_handler(APIException)
    async def api_exception_handler(_request: Request, exc: APIException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Standardize Pydantic validation errors
        formatted_errors = []
        for err in exc.errors():
            loc = " -> ".join(str(item) for item in err.get("loc", []))
            formatted_errors.append(
                {
                    "field": loc,
                    "message": err.get("msg", "Invalid value"),
                    "type": err.get("type", "value_error"),
                }
            )

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=build_error_envelope(
                code="VALIDATION_ERROR",
                message="Request validation failed. Please check your parameters.",
                details=formatted_errors,
            ),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        code = "HTTP_ERROR"
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            code = "NOT_FOUND"
        elif exc.status_code == status.HTTP_401_UNAUTHORIZED:
            code = "UNAUTHORIZED"
        elif exc.status_code == status.HTTP_403_FORBIDDEN:
            code = "FORBIDDEN"

        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(
                code=code,
                message=str(exc.detail),
                details=None,
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        req_id = REQUEST_ID_CTX.get()
        logger.error(
            f"Unhandled exception during request: {exc}",
            exc_info=True,
            extra={"request_id": req_id},
        )

        if settings.is_production:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content=build_error_envelope(
                    code="INTERNAL_SERVER_ERROR",
                    message="An unexpected internal server error occurred.",
                    details=None,
                ),
            )

        # In non-production, provide the exception string for debugging
        # without leaking internal paths
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=build_error_envelope(
                code="INTERNAL_SERVER_ERROR",
                message=f"Internal Server Error: {str(exc)}",
                details=str(exc),
            ),
        )
