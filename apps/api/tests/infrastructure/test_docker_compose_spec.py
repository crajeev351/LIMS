"""Automated verification tests for Docker Compose infrastructure configurations."""

from pathlib import Path
from typing import Any

import yaml


def get_repo_root() -> Path:
    """Returns the repository root directory."""
    return Path(__file__).resolve().parents[4]


def load_yaml(file_path: Path) -> dict[str, Any]:
    """Loads and parses a YAML file."""
    assert file_path.exists(), f"File {file_path} does not exist"
    with open(file_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert isinstance(data, dict), f"YAML file {file_path} did not parse to a dictionary"
    return data


def test_dev_compose_configuration() -> None:
    """Verifies that docker-compose.yml satisfies all Module 0 infrastructure requirements."""
    root = get_repo_root()
    compose = load_yaml(root / "docker-compose.yml")

    services = compose.get("services", {})
    required_services = ["postgres", "redis", "minio", "mailpit"]
    for s in required_services:
        assert s in services, f"Required service '{s}' missing from docker-compose.yml"

    # Verify pinned images (no :latest)
    for name, s in services.items():
        image = s.get("image", "")
        assert image, f"Service '{name}' has no image defined"
        assert not image.endswith(":latest"), f"Service '{name}' image '{image}' uses ':latest' tag"
        assert ":" in image, f"Service '{name}' image '{image}' is not pinned with a version"

    # Verify healthchecks on core backing services
    for s_name in required_services:
        svc = services[s_name]
        hc = svc.get("healthcheck")
        assert hc is not None, f"Service '{s_name}' is missing a healthcheck"
        assert "test" in hc, f"Service '{s_name}' healthcheck missing 'test'"
        assert "interval" in hc, f"Service '{s_name}' healthcheck missing 'interval'"
        assert "timeout" in hc, f"Service '{s_name}' healthcheck missing 'timeout'"
        assert "retries" in hc, f"Service '{s_name}' healthcheck missing 'retries'"

    # Verify all published ports bind strictly to 127.0.0.1
    for s_name in required_services:
        svc = services[s_name]
        ports = svc.get("ports", [])
        for p in ports:
            assert isinstance(p, str), f"Port '{p}' in service '{s_name}' is not a string"
            assert p.startswith("127.0.0.1:"), (
                f"Port '{p}' in service '{s_name}' does not bind strictly to 127.0.0.1"
            )

    # Verify named persistent volumes
    volumes = compose.get("volumes", {})
    for vol in ["postgres_data", "redis_data", "minio_data"]:
        assert vol in volumes, f"Named volume '{vol}' missing from docker-compose.yml"

    # Verify internal network exists
    networks = compose.get("networks", {})
    assert "lims_internal" in networks, "Network 'lims_internal' missing from docker-compose.yml"


def test_prod_compose_security_isolation() -> None:
    """Verifies that docker-compose.prod.yml enforces zero external ports and internal net."""
    root = get_repo_root()
    prod_compose = load_yaml(root / "docker-compose.prod.yml")

    services = prod_compose.get("services", {})
    assert "postgres" in services, "postgres missing from prod compose"
    assert "redis" in services, "redis missing from prod compose"
    assert "mailpit" not in services, "Mailpit (dev tool) must not exist in prod compose"

    # SECURITY INVARIANT: Postgres and Redis MUST NOT expose any published ports
    assert "ports" not in services["postgres"], (
        "CRITICAL SECURITY FAILURE: postgres exposes published host ports in prod compose!"
    )
    assert "ports" not in services["redis"], (
        "CRITICAL SECURITY FAILURE: redis exposes published host ports in prod compose!"
    )

    # Verify backend network is internal
    networks = prod_compose.get("networks", {})
    assert "lims_backend_net" in networks, "lims_backend_net missing from prod compose"
    assert networks["lims_backend_net"].get("internal") is True, (
        "CRITICAL SECURITY FAILURE: lims_backend_net must have 'internal: true'"
    )

    # Verify images are pinned
    for name, s in services.items():
        image = s.get("image", "")
        assert image, f"Service '{name}' has no image defined in prod"
        assert not image.endswith(":latest"), f"Service '{name}' uses ':latest' in prod"
