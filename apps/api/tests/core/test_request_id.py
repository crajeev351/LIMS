"""Tests for Request ID / Correlation ID generation and header propagation."""

import uuid

from fastapi.testclient import TestClient

from app.main import create_app


def test_request_id_generated_when_missing() -> None:
    """Verifies a fresh UUID4 is generated when no X-Request-ID header is provided."""
    app = create_app()
    client = TestClient(app)

    response = client.get("/health/live")
    assert response.status_code == 200

    assert "X-Request-ID" in response.headers
    assert "X-Correlation-ID" in response.headers

    req_id = response.headers["X-Request-ID"]
    corr_id = response.headers["X-Correlation-ID"]
    assert req_id == corr_id

    # Verify generated ID is valid UUID
    parsed = uuid.UUID(req_id)
    assert parsed.version == 4


def test_request_id_preserved_when_provided() -> None:
    """Verifies incoming X-Request-ID is preserved across the response lifecycle."""
    app = create_app()
    client = TestClient(app)

    custom_id = "req-custom-client-trace-98765"
    response = client.get("/health/live", headers={"X-Request-ID": custom_id})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == custom_id
    assert response.headers["X-Correlation-ID"] == custom_id
