"""Quick verification script to test demo logins through the application service layer."""

import asyncio

from app.core.config import get_settings
from app.infrastructure.db.engine import close_engine, get_session_factory
from app.modules.laboratories.auth_schemas import LabLoginRequest
from app.modules.laboratories.auth_service import LabAuthService
from app.modules.super_admin.auth import SuperAdminAuthService

SUPER_ADMIN_EMAIL = "admin@imperium.internal"
SUPER_ADMIN_PASSWORD = "Admin@Imperium2026!"

LAB_ADMIN_EMAIL = "labadmin@apexlabs.com"
LAB_ADMIN_PASSWORD = "LabAdmin@2026!"


async def verify():
    settings = get_settings()
    factory = get_session_factory()

    print("--- 1. Testing Super Admin Login & MFA ---")
    async with factory() as session:
        sa_service = SuperAdminAuthService(settings=settings)
        login_res = await sa_service.login(
            db=session,
            email=SUPER_ADMIN_EMAIL,
            password=SUPER_ADMIN_PASSWORD,
            client_ip="127.0.0.1",
        )
        print(
            "Super Admin Step 1 Login Success:",
            {
                "mfa_required": login_res.mfa_required,
                "mfa_enrolled": login_res.mfa_enrolled,
                "has_token": bool(login_res.mfa_token),
            },
        )

        # Test Step 2 with dev OTP 123456
        auth_res = await sa_service.verify_mfa(
            db=session,
            mfa_token=login_res.mfa_token,
            code="123456",
            client_ip="127.0.0.1",
        )
        print(
            "Super Admin Step 2 MFA Success:",
            {
                "token_type": auth_res.token_type,
                "admin_email": auth_res.admin.email,
                "admin_name": auth_res.admin.full_name,
                "role": auth_res.admin.role,
            },
        )

    print("\n--- 2. Testing Laboratory Admin Direct Login ---")
    async with factory() as session:
        lab_service = LabAuthService(settings=settings)
        lab_res = await lab_service.login(
            db=session,
            payload=LabLoginRequest(
                email=LAB_ADMIN_EMAIL,
                password=LAB_ADMIN_PASSWORD,
            ),
            client_ip="127.0.0.1",
        )
        print(
            "Lab Admin Login Success:",
            {
                "access_token_present": bool(lab_res.access_token),
                "refresh_token_present": bool(lab_res.refresh_token),
                "user_name": lab_res.user.full_name,
                "role": lab_res.user.role,
                "laboratory_status": lab_res.laboratory_status,
                "subscription_status": lab_res.subscription_status,
            },
        )

    await close_engine()
    print("\nALL DEMO LOGINS VERIFIED AND WORKING 100%!")


if __name__ == "__main__":
    asyncio.run(verify())
