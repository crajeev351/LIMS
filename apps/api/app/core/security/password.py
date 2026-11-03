"""Argon2id Password Hashing and Server-Side Password Policy Validator.

Implements OWASP-recommended Argon2id key derivation parameters with configurable
time/memory costs, rehash detection, and comprehensive password strength validation.
"""

import re
from dataclasses import dataclass, field
from typing import Final

import argon2
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings, get_settings

# Blacklist of common trivial passwords to prevent weak credential creation
COMMON_WEAK_PASSWORDS: Final[set[str]] = {
    "password123!",
    "admin123456!",
    "welcome1234!",
    "qwerty12345!",
    "p@ssw0rd1234!",
    "imperium123!",
    "laboratory123!",
    "changeme123!",
    "secret12345!",
    "letmein12345!",
}

# Regex components for password complexity validation
UPPERCASE_REGEX: Final[re.Pattern[str]] = re.compile(r"[A-Z]")
LOWERCASE_REGEX: Final[re.Pattern[str]] = re.compile(r"[a-z]")
DIGIT_REGEX: Final[re.Pattern[str]] = re.compile(r"\d")
SYMBOL_REGEX: Final[re.Pattern[str]] = re.compile(r"[!@#$%^&*()_+\-=\[\]{}|;:,.<>?/~`\"'\\]")


@dataclass(frozen=True)
class PasswordValidationResult:
    """Structured result of password strength evaluation."""

    is_valid: bool
    errors: list[str] = field(default_factory=list)


def validate_password_strength(password: str) -> PasswordValidationResult:
    """Evaluates password strength against the mandatory platform security policy.

    Rules:
    - Minimum 12 characters, Maximum 128 characters.
    - At least one uppercase letter (A-Z).
    - At least one lowercase letter (a-z).
    - At least one numeric digit (0-9).
    - At least one special symbol.
    - No leading or trailing whitespace.
    - Not present in the common trivial passwords blacklist.

    Args:
        password: The plain text password to validate.

    Returns:
        PasswordValidationResult containing validity flag and detailed error messages.
    """
    errors: list[str] = []

    if not isinstance(password, str):
        return PasswordValidationResult(is_valid=False, errors=["Password must be a string."])

    if password != password.strip():
        errors.append("Password cannot contain leading or trailing whitespace.")

    if len(password) < 12:
        errors.append("Password must be at least 12 characters long.")

    if len(password) > 128:
        errors.append("Password cannot exceed 128 characters.")

    if not UPPERCASE_REGEX.search(password):
        errors.append("Password must contain at least one uppercase letter.")

    if not LOWERCASE_REGEX.search(password):
        errors.append("Password must contain at least one lowercase letter.")

    if not DIGIT_REGEX.search(password):
        errors.append("Password must contain at least one digit.")

    if not SYMBOL_REGEX.search(password):
        errors.append("Password must contain at least one special symbol.")

    if password.strip().lower() in COMMON_WEAK_PASSWORDS:
        errors.append(
            "Password is too common or easily guessable; please choose a stronger passphrase."
        )

    return PasswordValidationResult(is_valid=len(errors) == 0, errors=errors)


class PasswordService:
    """Argon2id password hashing and verification service with rehash detection."""

    def __init__(
        self,
        time_cost: int | None = None,
        memory_cost: int | None = None,
        parallelism: int | None = None,
        hash_len: int | None = None,
        salt_len: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        app_settings = settings or get_settings()

        self.time_cost = time_cost or app_settings.argon2_time_cost
        self.memory_cost = memory_cost or app_settings.argon2_memory_cost
        self.parallelism = parallelism or app_settings.argon2_parallelism
        self.hash_len = hash_len or app_settings.argon2_hash_len
        self.salt_len = salt_len or app_settings.argon2_salt_len

        self._hasher = PasswordHasher(
            time_cost=self.time_cost,
            memory_cost=self.memory_cost,
            parallelism=self.parallelism,
            hash_len=self.hash_len,
            salt_len=self.salt_len,
            type=argon2.Type.ID,
        )

    def hash(self, plain_password: str) -> str:
        """Computes an Argon2id password hash with automatic CSPRNG salt generation."""
        if not plain_password:
            raise ValueError("Password cannot be empty.")
        return self._hasher.hash(plain_password)

    def verify(self, plain_password: str, hashed_password: str) -> bool:
        """Verifies a plain password against an Argon2id hash in constant time."""
        if not plain_password or not hashed_password:
            return False
        try:
            return self._hasher.verify(hashed_password, plain_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def check_needs_rehash(self, hashed_password: str) -> bool:
        """Checks if a hash was generated with older or different Argon2id parameters."""
        try:
            return self._hasher.check_needs_rehash(hashed_password)
        except (InvalidHashError, VerificationError):
            return True

    needs_rehash = check_needs_rehash

    @classmethod
    def hash_password(cls, plain_password: str) -> str:
        """Convenience class method hashing a password with the singleton PasswordService."""
        return get_password_service().hash(plain_password)

    @classmethod
    def verify_password(cls, plain_password: str, hashed_password: str) -> bool:
        """Convenience class method verifying a password in constant time."""
        return get_password_service().verify(plain_password, hashed_password)

    @classmethod
    def rehash_needed(cls, hashed_password: str) -> bool:
        """Convenience class method checking if rehash is needed."""
        return get_password_service().check_needs_rehash(hashed_password)

    @classmethod
    def dummy_verify(cls) -> None:
        """Constant-time dummy verification against invalid credentials to prevent timing side channels."""
        dummy_hash = (
            "$argon2id$v=19$m=65536,t=3,p=4$dHVtbXlzYWx0MTIzNA$11111111111111111111111111111111"
        )
        try:
            get_password_service().verify("dummy_password_input_1234", dummy_hash)
        except Exception:  # noqa: S110
            pass


_password_service: PasswordService | None = None


def get_password_service(settings: Settings | None = None) -> PasswordService:
    """Returns the singleton PasswordService instance."""
    global _password_service
    if _password_service is None or settings is not None:
        _password_service = PasswordService(settings=settings)
    return _password_service
