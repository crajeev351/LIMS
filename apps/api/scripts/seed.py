"""Database seeding script for Module 1 baseline configuration.

Seeds:
- Initial Platform Roles (SUPER_ADMIN, SUPPORT_ADMIN)
- Laboratory Categories (Building Materials, Soil, Water, Chemical, Metal, NDT, Environmental, Other)
- Subscription Duration Options (1, 3, 6, 12, 24 months, Custom)
- Subscription Plans (Starter, Professional, Enterprise)
"""

import asyncio
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import setup_logging
from app.infrastructure.db.engine import close_engine, get_session_factory
from app.modules.laboratories.models import LaboratoryType
from app.modules.platform.models import PlatformRole
from app.modules.subscriptions.models import SubscriptionDurationOption, SubscriptionPlan

# ------------------------------------------------------------------------------
# Baseline Seed Data Definitions
# ------------------------------------------------------------------------------
SEED_PLATFORM_ROLES = [
    {
        "name": "SUPER_ADMIN",
        "description": "Company super administrator with unrestricted SaaS platform governance.",
        "permissions": ["*"],
        "is_system": True,
    },
    {
        "name": "SUPPORT_ADMIN",
        "description": "Operational support personnel with diagnostic and read-only assistance privileges.",
        "permissions": [
            "lab:read",
            "license:read",
            "subscription:read",
            "audit:read",
            "email:read",
        ],
        "is_system": True,
    },
]

SEED_LAB_TYPES = [
    {
        "code": "BUILDING_MATERIALS",
        "name": "Building Materials Testing",
        "description": "Testing of cement, aggregate, concrete, bricks, tiles, and construction materials.",
    },
    {
        "code": "SOIL_TESTING",
        "name": "Soil Testing",
        "description": "Geotechnical, compaction, shear strength, and foundation bearing capacity analysis.",
    },
    {
        "code": "WATER_TESTING",
        "name": "Water Testing",
        "description": "Potable, industrial effluent, and wastewater chemical and microbiological analysis.",
    },
    {
        "code": "CHEMICAL_TESTING",
        "name": "Chemical Testing",
        "description": "Assay, titration, spectrometry, and wet chemical composition analysis.",
    },
    {
        "code": "METAL_TESTING",
        "name": "Metal Testing",
        "description": "Tensile, hardness, metallography, chemical composition, and corrosion testing.",
    },
    {
        "code": "NDT",
        "name": "Non-Destructive Testing (NDT)",
        "description": "Ultrasonic, radiographic, magnetic particle, and liquid penetrant inspection.",
    },
    {
        "code": "ENVIRONMENTAL_TESTING",
        "name": "Environmental Testing",
        "description": "Ambient air quality, fugitive emissions, stack monitoring, and noise level surveys.",
    },
    {
        "code": "OTHER",
        "name": "Other Testing Domain",
        "description": "Specialized, hybrid, or emerging testing laboratory domains.",
    },
]

SEED_DURATION_OPTIONS = [
    {
        "code": "MONTH_1",
        "name": "1 Month",
        "months": 1,
        "discount_percentage": Decimal("0.00"),
        "sort_order": 1,
    },
    {
        "code": "MONTH_3",
        "name": "3 Months (Quarterly)",
        "months": 3,
        "discount_percentage": Decimal("5.00"),
        "sort_order": 2,
    },
    {
        "code": "MONTH_6",
        "name": "6 Months (Semi-Annual)",
        "months": 6,
        "discount_percentage": Decimal("10.00"),
        "sort_order": 3,
    },
    {
        "code": "MONTH_12",
        "name": "12 Months (Annual)",
        "months": 12,
        "discount_percentage": Decimal("15.00"),
        "sort_order": 4,
    },
    {
        "code": "MONTH_24",
        "name": "24 Months (Biennial)",
        "months": 24,
        "discount_percentage": Decimal("25.00"),
        "sort_order": 5,
    },
    {
        "code": "CUSTOM",
        "name": "Custom Duration",
        "months": None,
        "discount_percentage": Decimal("0.00"),
        "sort_order": 6,
    },
]

SEED_PLANS = [
    {
        "code": "STARTER",
        "name": "Starter Lab Tier",
        "description": "Ideal for independent testing clinics with up to 5 user seats and standard reporting.",
        "base_price_monthly": Decimal("4999.00"),
        "features": ["lab:core", "reports:standard", "users:5"],
    },
    {
        "code": "PROFESSIONAL",
        "name": "Professional Lab Tier",
        "description": "Comprehensive laboratory suite with advanced workflows, audit logs, and up to 20 seats.",
        "base_price_monthly": Decimal("9999.00"),
        "features": ["lab:core", "reports:advanced", "audit:full", "users:20", "api:access"],
    },
    {
        "code": "ENTERPRISE",
        "name": "Enterprise Multi-Facility Tier",
        "description": "High-volume testing operations with unlimited seats, custom reports, and priority workers.",
        "base_price_monthly": Decimal("19999.00"),
        "features": [
            "lab:core",
            "reports:custom",
            "audit:full",
            "users:unlimited",
            "api:access",
            "priority_queue:true",
        ],
    },
]


async def seed_platform_roles(session: AsyncSession) -> int:
    """Idempotently seeds baseline platform roles."""
    created_count = 0
    for role_data in SEED_PLATFORM_ROLES:
        result = await session.execute(
            select(PlatformRole).where(PlatformRole.name == role_data["name"])
        )
        if not result.scalar_one_or_none():
            session.add(PlatformRole(**role_data))
            created_count += 1
    return created_count


async def seed_laboratory_types(session: AsyncSession) -> int:
    """Idempotently seeds baseline laboratory categories."""
    created_count = 0
    for lab_type in SEED_LAB_TYPES:
        result = await session.execute(
            select(LaboratoryType).where(LaboratoryType.code == lab_type["code"])
        )
        if not result.scalar_one_or_none():
            session.add(LaboratoryType(**lab_type))
            created_count += 1
    return created_count


async def seed_duration_options(session: AsyncSession) -> int:
    """Idempotently seeds configurable subscription duration commitments."""
    created_count = 0
    for opt in SEED_DURATION_OPTIONS:
        result = await session.execute(
            select(SubscriptionDurationOption).where(SubscriptionDurationOption.code == opt["code"])
        )
        if not result.scalar_one_or_none():
            session.add(SubscriptionDurationOption(**opt))
            created_count += 1
    return created_count


async def seed_subscription_plans(session: AsyncSession) -> int:
    """Idempotently seeds subscription plans."""
    created_count = 0
    for plan in SEED_PLANS:
        result = await session.execute(
            select(SubscriptionPlan).where(SubscriptionPlan.code == plan["code"])
        )
        if not result.scalar_one_or_none():
            session.add(SubscriptionPlan(**plan))
            created_count += 1
    return created_count


async def run_seed() -> None:
    """Executes all seed routines inside an isolated database transaction."""
    setup_logging(level="INFO")
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            # Enable Super Admin context for platform seeding
            await session.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
            roles_seeded = await seed_platform_roles(session)
            types_seeded = await seed_laboratory_types(session)
            durations_seeded = await seed_duration_options(session)
            plans_seeded = await seed_subscription_plans(session)

        print(
            f">> [Seed Complete] Roles: {roles_seeded}, Lab Types: {types_seeded}, "
            f"Duration Options: {durations_seeded}, Plans: {plans_seeded}"
        )

    await close_engine()


if __name__ == "__main__":
    asyncio.run(run_seed())
