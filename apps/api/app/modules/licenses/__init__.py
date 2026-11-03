"""License management domain models, cryptographic utilities, and verification services."""

from app.modules.licenses.crypto import (
    compute_license_key_hash,
    format_license_key,
    generate_16_digit_license_key,
    normalize_license_key,
    verify_license_key_hash,
)
from app.modules.licenses.models import (
    ActivationAttempt,
    EmailLog,
    LicenseKey,
    OtpChallenge,
    RefreshSession,
)
from app.modules.licenses.otp_service import OtpService, generate_otp_code, get_otp_service
from app.modules.licenses.service import LicenseService, get_license_service, mask_license_key

__all__ = [
    "ActivationAttempt",
    "EmailLog",
    "LicenseKey",
    "LicenseService",
    "OtpChallenge",
    "OtpService",
    "RefreshSession",
    "compute_license_key_hash",
    "format_license_key",
    "generate_16_digit_license_key",
    "generate_otp_code",
    "get_license_service",
    "get_otp_service",
    "mask_license_key",
    "normalize_license_key",
    "verify_license_key_hash",
]
