"""Core Security Building Blocks.

Exports centralized cryptography, JWT lifecycle management, password hashing,
TOTP multi-factor authentication, and symmetric authenticated encryption utilities.
"""

from app.core.security.encryption import AesGcmEncryption
from app.core.security.jwt import (
    ALLOWED_AUDIENCES,
    AUDIENCE_LAB,
    AUDIENCE_SUPER_ADMIN,
    CompromisedSessionError,
    JwtService,
    TokenReuseDetectedError,
    get_jwt_service,
)
from app.core.security.manager import SecurityManager, get_security_manager
from app.core.security.password import (
    PasswordService,
    PasswordValidationResult,
    get_password_service,
    validate_password_strength,
)
from app.core.security.totp import TotpHelper, get_totp_helper

__all__ = [
    "ALLOWED_AUDIENCES",
    "AUDIENCE_LAB",
    "AUDIENCE_SUPER_ADMIN",
    "AesGcmEncryption",
    "CompromisedSessionError",
    "JwtService",
    "PasswordService",
    "PasswordValidationResult",
    "SecurityManager",
    "TokenReuseDetectedError",
    "TotpHelper",
    "get_jwt_service",
    "get_password_service",
    "get_security_manager",
    "get_totp_helper",
    "validate_password_strength",
]
