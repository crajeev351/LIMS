import os
import sys
from pathlib import Path

# Ensure apps/api is discoverable in PYTHONPATH
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

# Set test environment flags
os.environ["ENVIRONMENT"] = "development"
os.environ["DEBUG"] = "true"
os.environ["JWT_SECRET_KEY"] = "acceptance_jwt_secret_for_tests_minimum_32_bytes_long"
os.environ["LICENSE_KEY_PEPPER"] = "acceptance_pepper_for_tests_minimum_32_bytes_long"
os.environ["TOTP_ENCRYPTION_KEY"] = "acceptance_totp_key_32_bytes_long_exact!!"


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "scenario(num): Tag test with Module 1 Acceptance Scenario number (1-20)",
    )
