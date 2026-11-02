"""Tests for health, liveness, and readiness endpoints."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_live() -> None:
    """Verifies that /health/live returns HTTP 200 alive status."""
    app = create_app()
    client = TestClient(app)

    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_health_ready() -> None:
    """Verifies that /health/ready returns HTTP 200 ready status."""
    app = create_app()
    client = TestClient(app)

    response = client.get("/health/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert "services" in data
    assert data["services"]["database"] == "up"
    assert data["services"]["cache"] == "up"


def test_health_ready_does_not_leak_infrastructure_details() -> None:
    """Verifies health probes never leak connection strings, hostnames, or credentials."""
    app = create_app()
    client = TestClient(app)

    response = client.get("/health/ready")
    text = response.text.lower()

    # Invariant: No database passwords, hosts, or connection strings in probe response
    assert "password" not in text
    assert "postgres" not in text
    assert "5432" not in text
    assert "5433" not in text
    assert "redis" not in text
    assert "localhost" not in text


def test_api_v1_health() -> None:
    """Verifies versioned API health endpoint under /api/v1/health."""
    settings = Settings(environment="development")
    app = create_app(settings)
    client = TestClient(app)

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["version"] == "0.1.0"
    assert data["environment"] == "development"
