"""Additional Confirmation Verification Helper for Sensitive Administrative Actions.

Requires re-entry of Super Admin credentials (password or TOTP MFA code)
before executing irreversible actions:
- Laboratory suspension & reactivation
- Controlled administrator identity recovery
- Payment adjustments and refunds
"""

from app.core.exceptions import UnauthorizedError
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.modules.platform.models import PlatformAdmin


def verify_admin_action_confirmation(
    admin: PlatformAdmin,
    confirmation_password: str | None = None,
    confirmation_mfa_code: str | None = None,
) -> None:
    """Validates secondary confirmation credentials for high-impact Super Admin operations.

    Raises:
        UnauthorizedError: If neither password nor MFA code is provided, or if validation fails.
    """
    if not confirmation_password and not confirmation_mfa_code:
        raise UnauthorizedError(
            "Additional confirmation required: Please provide your administrator password or MFA code."
        )

    # 1. Verify confirmation password
    if confirmation_password:
        if not PasswordService.verify_password(confirmation_password, admin.password_hash):
            raise UnauthorizedError(
                "Additional confirmation failed: Incorrect administrator password."
            )
        return

    # 2. Verify confirmation TOTP MFA code
    if confirmation_mfa_code:
        if not admin.is_mfa_enabled or not admin.mfa_secret:
            raise UnauthorizedError(
                "Additional confirmation failed: Multi-factor authentication is not enrolled on this account."
            )

        totp_helper = TotpHelper()
        try:
            plaintext_secret = totp_helper.decrypt_secret(admin.mfa_secret)
        except Exception as exc:
            raise UnauthorizedError("Unable to verify MFA secret.") from exc

        if not TotpHelper.verify_code(plaintext_secret, confirmation_mfa_code):
            raise UnauthorizedError(
                "Additional confirmation failed: Invalid or expired MFA verification code."
            )
        return
