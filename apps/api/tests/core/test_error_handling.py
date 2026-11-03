"""Tests for centralized exception handling and unified error response envelopes."""

from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.exceptions import APIException, NotFoundError
from app.main import create_app


def test_custom_api_exception_envelope() -> None:
    """Verifies that APIException returns the standard error response envelope."""
    test_router = APIRouter()

    @test_router.get("/test/custom-error")
    async def trigger_error() -> None:
        raise APIException(
            code="LICENSE_EXPIRED",
            message="The specified license key has expired",
            status_code=400,
            details={"license_id": "123-abc"},
        )

    app = create_app()
    app.include_router(test_router)
    client = TestClient(app)

    response = client.get("/test/custom-error")
    assert response.status_code == 400

    data = response.json()
    assert "error" in data
    error = data["error"]
    assert error["code"] == "LICENSE_EXPIRED"
    assert error["message"] == "The specified license key has expired"
    assert error["details"] == {"license_id": "123-abc"}
    assert "request_id" in error
    assert error["request_id"] != ""


def test_not_found_exception_envelope() -> None:
    """Verifies that NotFoundError returns standard 404 envelope."""
    test_router = APIRouter()

    @test_router.get("/test/not-found")
    async def trigger_not_found() -> None:
        raise NotFoundError(message="Laboratory record was not found")

    app = create_app()
    app.include_router(test_router)
    client = TestClient(app)

    response = client.get("/test/not-found")
    assert response.status_code == 404

    data = response.json()
    assert data["error"]["code"] == "NOT_FOUND"
    assert data["error"]["message"] == "Laboratory record was not found"


def test_validation_error_envelope() -> None:
    """Verifies that Pydantic request validation failures use the exact same error envelope."""
    test_router = APIRouter()

    class SamplePayload(BaseModel):
        pin_code: int
        email: str

    @test_router.post("/test/validation")
    async def validate_endpoint(_payload: SamplePayload) -> dict[str, str]:
        return {"status": "ok"}

    app = create_app()
    app.include_router(test_router)
    client = TestClient(app)

    # Send invalid type for pin_code (string instead of int) and missing email
    response = client.post("/test/validation", json={"pin_code": "not-an-int"})
    assert response.status_code == 422

    data = response.json()
    assert "error" in data
    error = data["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "Request validation failed" in error["message"]
    assert isinstance(error["details"], list)
    assert len(error["details"]) > 0


def test_unhandled_exception_does_not_leak_in_production() -> None:
    """Verifies that unhandled exceptions in production return generic error without stack traces."""
    from tests.conftest import get_valid_production_settings

    test_router = APIRouter()

    @test_router.get("/test/crash")
    async def crash_endpoint() -> None:
        raise RuntimeError("Secret DB password failed at /internal/lib/db.py line 42")

    # App in production mode
    prod_settings = get_valid_production_settings()
    app = create_app(prod_settings)
    app.include_router(test_router)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/test/crash")
    assert response.status_code == 500

    data = response.json()
    assert "error" in data
    error = data["error"]
    assert error["code"] == "INTERNAL_SERVER_ERROR"
    assert error["message"] == "An unexpected internal server error occurred."
    assert error["details"] is None

    # Crucial security invariant: raw exception message must NOT be in the body
    assert "Secret DB password" not in response.text
    assert "line 42" not in response.text
