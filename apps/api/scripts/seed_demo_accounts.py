"""Seed script for Demo & Test Accounts.

Creates:
1. Baseline lookup data (Roles, Lab Types, Duration Options, Plans)
2. Super Admin Account:
   - Email: admin@imperium.internal
   - Password: Admin@Imperium2026!
   - Full Name: Alexander Wright (Platform Super Admin)
   - MFA: Enabled with pre-enrolled secret (Dev OTP: 123456 or 000000)
3. Laboratory Tenant (Active):
   - Name: Apex Diagnostic Central Laboratory
   - Lab Code: APEX-PATH-01
   - City: Mumbai, State: Maharashtra
   - Subscription: ACTIVE (Clinical Enterprise, 12 Months)
4. Laboratory Admin Account:
   - Email: labadmin@apexlabs.com
   - Password: LabAdmin@2026!
   - Full Name: Dr. Sarah Jenkins
   - Role: LAB_ADMIN
   - MFA: Disabled (direct email/password login)
"""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import normalize_email
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import close_engine, get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import LaboratoryStatus, SubscriptionStatus
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)
from scripts.seed import (
    seed_duration_options,
    seed_laboratory_types,
    seed_platform_roles,
    seed_subscription_plans,
)

SUPER_ADMIN_EMAIL = "crajeev351@gmail.com"
SUPER_ADMIN_PASSWORD = "Admin@Imperium2026!"
SUPER_ADMIN_NAME = "Rajeev Chouhan"

LAB_ADMIN_EMAIL = "labadmin@apexlabs.com"
LAB_ADMIN_PASSWORD = "LabAdmin@2026!"


async def seed_super_admin(session: AsyncSession) -> PlatformAdmin:
    """Creates or updates the default demo Super Admin account."""
    canonical_email = normalize_email(SUPER_ADMIN_EMAIL)
    role_res = await session.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN"))
    role = role_res.scalar_one_or_none()
    if not role:
        role = PlatformRole(
            name="SUPER_ADMIN",
            description="Company super administrator",
            permissions=["*"],
            is_system=True,
        )
        session.add(role)
        await session.flush()

    res = await session.execute(select(PlatformAdmin).where(PlatformAdmin.email == canonical_email))
    admin = res.scalar_one_or_none()

    totp_helper = TotpHelper(get_settings())
    # Generate a fixed or fresh TOTP secret encrypted at rest
    raw_secret = "JBSWY3DPEHPK3PXP"  # Standard test Base32 secret
    encrypted_secret = totp_helper.encrypt_secret(raw_secret)
    pw_hash = PasswordService.hash_password(SUPER_ADMIN_PASSWORD)

    if not admin:
        admin = PlatformAdmin(
            role_id=role.id,
            full_name=SUPER_ADMIN_NAME,
            email=canonical_email,
            password_hash=pw_hash,
            mfa_secret=encrypted_secret,
            is_mfa_enabled=True,
            is_active=True,
        )
        session.add(admin)
        print(f"[Seed] Created Super Admin: {canonical_email}")
    else:
        admin.password_hash = pw_hash
        admin.mfa_secret = encrypted_secret
        admin.is_mfa_enabled = True
        admin.is_active = True
        admin.role_id = role.id
        print(f"[Seed] Updated Super Admin: {canonical_email}")

    await session.flush()
    return admin


async def seed_demo_laboratory(session: AsyncSession) -> tuple[Laboratory, LabUser]:
    """Creates or updates a fully operational demo Laboratory and Lab Admin."""
    canonical_email = normalize_email(LAB_ADMIN_EMAIL)

    # 1. Laboratory Type
    cat_res = await session.execute(
        select(LaboratoryType).where(LaboratoryType.code == "CHEMICAL_TESTING")
    )
    lab_type = cat_res.scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code="CHEMICAL_TESTING",
            name="Chemical & Clinical Testing",
            description="Clinical pathology, biochemistry, and diagnostics.",
        )
        session.add(lab_type)
        await session.flush()

    # 2. Check if Laboratory already exists
    lab_res = await session.execute(
        select(Laboratory).where(Laboratory.official_email == canonical_email)
    )
    lab = lab_res.scalar_one_or_none()

    if not lab:
        lab = Laboratory(
            lab_type_id=lab_type.id,
            name="Apex Diagnostic Central Laboratory",
            legal_name="Apex Healthcare Diagnostics Pvt Ltd",
            gst_number="27AAPCA1234M1Z5",
            pan_number="AAPCA1234M",
            contact_number="+91 98765 43210",
            official_email=canonical_email,
            website="https://apexdiagnostics.in",
            address_line1="Suite 401, MedTech BioTower, Central Avenue",
            address_line2="Bandra Kurla Complex",
            city="Mumbai",
            state="Maharashtra",
            pincode="400051",
            country="India",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)
        await session.flush()
        print(f"[Seed] Created Laboratory: {lab.name}")
    else:
        lab.status = LaboratoryStatus.ACTIVE.value
        await session.flush()

    # 3. Tenant
    tenant_res = await session.execute(select(Tenant).where(Tenant.laboratory_id == lab.id))
    tenant = tenant_res.scalar_one_or_none()
    if not tenant:
        tenant = Tenant(
            laboratory_id=lab.id,
            slug="apex-diagnostics",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()
        print(f"[Seed] Created Tenant: {tenant.slug}")
    else:
        tenant.is_active = True
        await session.flush()

    # 4. Lab Admin User
    user_res = await session.execute(
        select(LabUser).where(LabUser.normalized_email == canonical_email)
    )
    user = user_res.scalar_one_or_none()
    pw_hash = PasswordService.hash_password(LAB_ADMIN_PASSWORD)

    if not user:
        user = LabUser(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name="Dr. Sarah Jenkins",
            email=canonical_email,
            normalized_email=canonical_email,
            password_hash=pw_hash,
            mobile_number="+91 98765 43210",
            designation="Laboratory Director & Chief Pathologist",
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(user)
        print(f"[Seed] Created Lab Admin: {canonical_email}")
    else:
        user.password_hash = pw_hash
        user.is_active = True
        user.tenant_id = tenant.id
        user.laboratory_id = lab.id
        user.is_mfa_enabled = False
        print(f"[Seed] Updated Lab Admin: {canonical_email}")

    await session.flush()

    # 5. Lab Contact
    contact_res = await session.execute(
        select(LabContact).where(LabContact.laboratory_id == lab.id)
    )
    contact = contact_res.scalars().first()
    if not contact:
        contact = LabContact(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            full_name="Dr. Sarah Jenkins",
            designation="Director",
            email=canonical_email,
            phone="+91 98765 43210",
            is_primary=True,
        )
        session.add(contact)
        await session.flush()

    # 6. Active Subscription
    plan_res = await session.execute(
        select(SubscriptionPlan).where(SubscriptionPlan.code == "ENTERPRISE")
    )
    plan = plan_res.scalars().first()

    dur_res = await session.execute(
        select(SubscriptionDurationOption).where(SubscriptionDurationOption.months == 12)
    )
    duration = dur_res.scalars().first()

    if plan and duration:
        sub_res = await session.execute(
            select(Subscription).where(Subscription.laboratory_id == lab.id)
        )
        sub = sub_res.scalars().first()
        now = datetime.now(UTC)
        end = now + timedelta(days=365)
        deadline = now + timedelta(days=14)
        if not sub:
            sub = Subscription(
                laboratory_id=lab.id,
                tenant_id=tenant.id,
                plan_id=plan.id,
                duration_option_id=duration.id,
                status=SubscriptionStatus.ACTIVE.value,
                start_date=now,
                end_date=end,
                activation_deadline=deadline,
            )
            session.add(sub)
            print("[Seed] Created Active Subscription for Apex Diagnostics")
        else:
            sub.status = SubscriptionStatus.ACTIVE.value
            sub.start_date = now
            sub.end_date = end
            sub.plan_id = plan.id
            sub.duration_option_id = duration.id

    await session.flush()
    return lab, user


async def run_seed() -> None:
    """Executes the complete demo accounts seeder."""
    setup_logging(level="INFO")
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            # Enable Super Admin context for RLS bypass during system seeding
            await set_super_admin_context(session, True)

            print(">> Seeding baseline platform lookup tables...")
            await seed_platform_roles(session)
            await seed_laboratory_types(session)
            await seed_duration_options(session)
            await seed_subscription_plans(session)

            print(">> Seeding Super Admin demo account...")
            await seed_super_admin(session)

            print(">> Seeding Laboratory and Lab Admin demo account...")
            await seed_demo_laboratory(session)

        print("\n=======================================================")
        print("DEMO TEST ACCOUNTS SEEDED SUCCESSFULLY!")
        print("=======================================================")
        print("1. Super Admin Portal:")
        print("   URL:      http://localhost:3000/super-admin/login")
        print(f"   Email:    {SUPER_ADMIN_EMAIL}")
        print(f"   Password: {SUPER_ADMIN_PASSWORD}")
        print("   MFA OTP:  123456 (or 000000 in dev mode)")
        print("\n2. Laboratory Portal:")
        print("   URL:      http://localhost:3000/lab/login")
        print(f"   Email:    {LAB_ADMIN_EMAIL}")
        print(f"   Password: {LAB_ADMIN_PASSWORD}")
        print("=======================================================\n")

    await close_engine()


if __name__ == "__main__":
    asyncio.run(run_seed())
