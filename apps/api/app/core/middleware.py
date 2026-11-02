"""ASGI HTTP Middleware for Request/Correlation ID propagation and structured access logging."""

import logging
import time

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.logging import REQUEST_ID_CTX, generate_request_id

access_logger = logging.getLogger("app.access")


class RequestCorrelationMiddleware(BaseHTTPMiddleware):
    """Intercepts requests to propagate or generate correlation IDs across the request lifecycle."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Check incoming headers for an existing correlation ID
        incoming_id = request.headers.get("X-Request-ID") or request.headers.get("X-Correlation-ID")
        request_id = incoming_id.strip() if incoming_id else generate_request_id()

        # Set context variable for logging and exception handlers
        token = REQUEST_ID_CTX.set(request_id)
        start_time = time.perf_counter()

        client_ip = request.client.host if request.client else "unknown"

        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # Attach correlation ID to response headers
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Correlation-ID"] = request_id

            # Emit structured access log
            http_version = request.scope.get("http_version", "1.1")
            access_logger.info(
                f"{request.method} {request.url.path} HTTP/{http_version} "
                f"-> {response.status_code} ({duration_ms}ms)",
                extra={
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "client_ip": client_ip,
                },
            )
            return response
        except Exception:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            access_logger.error(
                f"{request.method} {request.url.path} -> FAILED ({duration_ms}ms)",
                extra={
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "duration_ms": duration_ms,
                    "client_ip": client_ip,
                },
            )
            raise
        finally:
            REQUEST_ID_CTX.reset(token)
