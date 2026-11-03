"""Canonical Email Normalization and Validation Utility.

Enforces standardized email canonicalization across all authentication,
onboarding, contact, and audit contexts.
"""

import re

# RFC 5322 compliant practical email pattern
EMAIL_REGEX = re.compile(
    r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$",
    re.IGNORECASE,
)


def normalize_email(email: str) -> str:
    """Normalizes and strictly validates an email address.

    Operations:
    1. Trims leading and trailing whitespace.
    2. Converts full email (local part and domain) to lowercase.
    3. Validates email structure (exactly one '@', valid characters, non-empty labels, top-level domain).

    Args:
        email: The raw email string to normalize.

    Returns:
        Canonical lower-cased and trimmed email address string.

    Raises:
        ValueError: If email is empty, malformed, or invalid.
    """
    if not isinstance(email, str):
        raise ValueError("Email must be a string.")

    cleaned = email.strip()
    if not cleaned:
        raise ValueError("Email address cannot be empty.")

    if "@" not in cleaned:
        raise ValueError(f"Invalid email '{cleaned}': missing '@' symbol.")

    parts = cleaned.split("@")
    if len(parts) != 2:
        raise ValueError(f"Invalid email '{cleaned}': contains multiple '@' symbols.")

    local_part, domain = parts[0].strip(), parts[1].strip()

    if not local_part:
        raise ValueError(f"Invalid email '{cleaned}': missing local part.")
    if not domain:
        raise ValueError(f"Invalid email '{cleaned}': missing domain part.")

    if " " in local_part or " " in domain:
        raise ValueError(f"Invalid email '{cleaned}': contains whitespace.")

    if not EMAIL_REGEX.match(f"{local_part}@{domain}"):
        raise ValueError(f"Invalid email format: '{cleaned}'.")

    return f"{local_part.lower()}@{domain.lower()}"


def is_valid_email(email: str) -> bool:
    """Returns True if the email is valid according to canonical normalization, False otherwise."""
    try:
        normalize_email(email)
        return True
    except (ValueError, TypeError):
        return False
