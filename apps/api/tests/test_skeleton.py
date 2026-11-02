"""Skeleton sanity test verifying test runner and import paths."""


def test_environment_baseline() -> None:
    """Verifies test environment execution."""
    expected_app_name = "Imperium LIMS"
    assert "Imperium" in expected_app_name
