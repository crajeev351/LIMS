"""Dynamic Demo Data Seeder (`pnpm seed:demo`) for Module 9.

Driven by CLI arguments + configurable PRNG + live ORM/services + NumberingService.
NEVER embeds literal spec customer names, GSTINs, phone numbers, or rupee figures.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import uuid
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.infrastructure.db.engine import close_engine, get_session_factory  # noqa: E402
from app.infrastructure.db.rls import set_super_admin_context  # noqa: E402
from app.modules.billing.seed_service import (  # noqa: E402
    seed_billing_starters,
    seed_tenant_billing_defaults,
)
from app.modules.configuration.numbering_service import NumberingService  # noqa: E402
from app.modules.customers.models import (  # noqa: E402
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
)
from app.modules.laboratories.models import Laboratory, Tenant  # noqa: E402


async def run_demo_seed(
    *,
    customers_per_lab: int,
    locale: str,
    seed_value: int,
    max_labs: int,
    tenant_slug: str | None,
) -> None:
    """Dynamically populate demo billing configuration and sample customers across active labs."""
    rng = random.Random(seed_value)  # noqa: S311

    factory = get_session_factory()
    async with factory() as db:
        await set_super_admin_context(db, True)
        starter_counts = await seed_billing_starters(db)

        stmt = (
            select(Tenant, Laboratory)
            .join(Laboratory, Tenant.laboratory_id == Laboratory.id)
            .where(Tenant.is_active.is_(True))
            .order_by(Tenant.created_at.desc())
        )
        if tenant_slug:
            stmt = stmt.where(Tenant.slug == tenant_slug)
        elif max_labs > 0:
            stmt = stmt.limit(max_labs)

        rows = list((await db.execute(stmt)).all())
        if not rows:
            print("[seed:demo] No laboratories found in DB; run onboarding/lab seed first.")
            await db.commit()
            return

        for tenant, lab in rows:
            tenant_counts = await seed_tenant_billing_defaults(
                db,
                tenant.id,
                include_inactive_tax_samples=True,
            )

            cust_type = await db.scalar(
                select(CustomerTypeMaster).where(
                    (CustomerTypeMaster.tenant_id.is_(None))
                    | (CustomerTypeMaster.tenant_id == tenant.id)
                )
            )
            cust_cat = await db.scalar(
                select(CustomerCategoryMaster).where(
                    (CustomerCategoryMaster.tenant_id.is_(None))
                    | (CustomerCategoryMaster.tenant_id == tenant.id)
                )
            )
            if not cust_type or not cust_cat:
                print(
                    f"[seed:demo] Tenant {tenant.id}: skipped customer generation (missing master types)."
                )
                continue

            created_customers = 0
            for _ in range(customers_per_lab):
                tag = uuid.uuid4().hex[:6].upper()
                company_name = f"Demo Client {tag} ({locale})"
                allocated = await NumberingService.allocate_next_number(
                    db=db,
                    tenant_id=tenant.id,
                    entity_type="CUSTOMER",
                )
                cust_code = allocated.formatted_number
                customer = Customer(
                    tenant_id=tenant.id,
                    customer_code=cust_code,
                    name=company_name,
                    billing_name=company_name,
                    customer_type_id=cust_type.id,
                    category_id=cust_cat.id,
                    billing_address=f"{rng.randint(10, 999)} Sector {rng.randint(1, 50)}",
                    city=lab.city,
                    state=lab.state,
                    postal_code="".join(str(rng.randint(0, 9)) for _ in range(6)),
                    credit_limit=Decimal(str(rng.randrange(25000, 250001, 5000))),
                    credit_hold_status="ACTIVE",
                )
                db.add(customer)
                created_customers += 1

            print(
                f"[seed:demo] Lab '{lab.name}' ({tenant.id}): "
                f"defaults={json.dumps(tenant_counts)}, demo_customers_created={created_customers}"
            )

        await db.commit()
        print(f"[seed:demo] Starter metadata synced: {json.dumps(starter_counts)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Dynamic Module 9 Demo Seeder")
    parser.add_argument("--customers", type=int, default=2, help="Demo customers to add per lab")
    parser.add_argument("--max-labs", type=int, default=5, help="Max active labs to seed (0=all)")
    parser.add_argument(
        "--tenant-slug", type=str, default=None, help="Seed only matching tenant slug"
    )
    parser.add_argument("--locale", type=str, default="en_IN", help="Locale tag")
    parser.add_argument("--seed", type=int, default=20261201, help="Deterministic PRNG seed")
    args = parser.parse_args()

    async def _runner() -> None:
        try:
            await run_demo_seed(
                customers_per_lab=args.customers,
                locale=args.locale,
                seed_value=args.seed,
                max_labs=args.max_labs,
                tenant_slug=args.tenant_slug,
            )
        finally:
            await close_engine()

    asyncio.run(_runner())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
