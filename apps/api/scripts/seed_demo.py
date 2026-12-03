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
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context  # noqa: E402
from app.modules.billing.expense_schemas import (  # noqa: E402
    ExpenseCreateRequest,
    VendorCreateRequest,
)
from app.modules.billing.expense_service import ExpenseAndVendorService  # noqa: E402
from app.modules.billing.invoice_schemas import (  # noqa: E402
    InvoiceCreateDraftRequest,
    InvoiceLineInput,
)
from app.modules.billing.invoice_service import InvoiceService  # noqa: E402
from app.modules.billing.models_config import (  # noqa: E402
    ExpenseCategory,
    HsnSacMaster,
    PaymentMethodConfig,
    TaxConfiguration,
)
from app.modules.billing.payment_schemas import (  # noqa: E402
    PaymentAllocationInput,
    PaymentCreateRequest,
)
from app.modules.billing.payment_service import PaymentService  # noqa: E402
from app.modules.billing.quote_proforma_schemas import (  # noqa: E402
    FinancialDocumentLineInput,
    ProformaCreateRequest,
    QuotationCreateRequest,
)
from app.modules.billing.quote_proforma_service import (  # noqa: E402
    ProformaInvoiceService,
    QuotationService,
)
from app.modules.billing.seed_service import (  # noqa: E402
    ensure_billing_notification_templates,
    seed_billing_starters,
    seed_tenant_billing_defaults,
)
from app.modules.billing.tax_schemas import TaxConfigurationValidateActivateRequest  # noqa: E402
from app.modules.billing.tax_service import TaxEngineService  # noqa: E402
from app.modules.configuration.models import LaboratoryOperationalSettings  # noqa: E402
from app.modules.configuration.numbering_service import NumberingService  # noqa: E402
from app.modules.customers.crypto import CustomerCrypto  # noqa: E402
from app.modules.customers.models import (  # noqa: E402
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
)
from app.modules.laboratories.models import Laboratory, Tenant  # noqa: E402
from app.modules.users.models import UserTenantMembership  # noqa: E402


async def run_demo_seed(
    *,
    customers_per_lab: int,
    locale: str,
    seed_value: int,
    max_labs: int,
    tenant_slug: str | None,
    with_billing: bool = True,
) -> None:
    """Dynamically populate demo billing configuration and sample commercial data across active labs."""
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
            await set_tenant_context(db, tenant.id)
            tenant_counts = await seed_tenant_billing_defaults(
                db,
                tenant.id,
                include_inactive_tax_samples=True,
            )
            await ensure_billing_notification_templates(db, tenant_id=tenant.id)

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

            created_customers: list[Customer] = []
            for _ in range(customers_per_lab):
                tag = uuid.uuid4().hex[:6].upper()
                company_name = f"Demo Client {tag} ({locale})"
                allocated = await NumberingService.allocate_next_number(
                    db=db,
                    tenant_id=tenant.id,
                    entity_type="CUSTOMER",
                )
                cust_code = allocated.formatted_number
                demo_email = f"billing-{tag.lower()}@demo.invalid"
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
                    state_code=lab.state_code,
                    postal_code="".join(str(rng.randint(0, 9)) for _ in range(6)),
                    encrypted_email=CustomerCrypto.encrypt_field(demo_email),
                    credit_limit=Decimal(str(rng.randrange(25000, 250001, 5000))),
                    credit_hold_status="ACTIVE",
                )
                db.add(customer)
                await db.flush()
                created_customers.append(customer)

            billing_summary: dict[str, int] = {
                "quotations": 0,
                "proformas": 0,
                "invoices": 0,
                "payments": 0,
                "vendors": 0,
                "expenses": 0,
            }
            if with_billing and created_customers:
                actor_users = list(
                    (
                        await db.scalars(
                            select(UserTenantMembership.user_id)
                            .where(
                                UserTenantMembership.tenant_id == tenant.id,
                                UserTenantMembership.status == "ACTIVE",
                            )
                            .limit(2)
                        )
                    ).all()
                )
                actor_user_id = actor_users[0] if actor_users else None
                verifier_user_id = actor_users[1] if len(actor_users) > 1 else actor_user_id
                op_settings = await db.scalar(
                    select(LaboratoryOperationalSettings).where(
                        LaboratoryOperationalSettings.tenant_id == tenant.id
                    )
                )
                if actor_user_id and op_settings and lab.state_code:
                    tax_cfg = await db.scalar(
                        select(TaxConfiguration)
                        .where(
                            TaxConfiguration.tenant_id == tenant.id,
                            TaxConfiguration.is_active.is_(True),
                        )
                        .limit(1)
                    )
                    if not tax_cfg:
                        inactive_tax = await db.scalar(
                            select(TaxConfiguration)
                            .where(TaxConfiguration.tenant_id == tenant.id)
                            .limit(1)
                        )
                        if inactive_tax:
                            tax_cfg = await TaxEngineService.validate_and_activate_tax_configuration(
                                db,
                                tenant.id,
                                actor_user_id,
                                inactive_tax.id,
                                TaxConfigurationValidateActivateRequest(
                                    validated_by_professional_name="Demo Seeder CA Review",
                                    activate_rules=True,
                                    change_reason="Activated starter tax profile for demo showcase",
                                ),
                            )

                    hsn_row = await db.scalar(
                        select(HsnSacMaster)
                        .where(
                            (HsnSacMaster.tenant_id == tenant.id)
                            | (HsnSacMaster.tenant_id.is_(None)),
                            HsnSacMaster.is_active.is_(True),
                        )
                        .limit(1)
                    )
                    payment_method = await db.scalar(
                        select(PaymentMethodConfig)
                        .where(
                            (PaymentMethodConfig.tenant_id == tenant.id)
                            | (PaymentMethodConfig.tenant_id.is_(None)),
                            PaymentMethodConfig.is_active.is_(True),
                        )
                        .limit(1)
                    )
                    expense_cat = await db.scalar(
                        select(ExpenseCategory)
                        .where(
                            (ExpenseCategory.tenant_id == tenant.id)
                            | (ExpenseCategory.tenant_id.is_(None)),
                            ExpenseCategory.is_active.is_(True),
                        )
                        .limit(1)
                    )

                    if tax_cfg:
                        c_primary = created_customers[0]
                        c_secondary = created_customers[-1]
                        hsn_code = hsn_row.code if hsn_row else None
                        rate_a = Decimal(str(rng.randrange(1200, 4800, 100)))
                        rate_b = Decimal(str(rng.randrange(900, 3600, 100)))
                        svc_label_a = f"Demo Material Test {uuid.uuid4().hex[:4].upper()}"
                        svc_label_b = f"Demo Chemical Assay {uuid.uuid4().hex[:4].upper()}"

                        quote, _ = await QuotationService.create_quotation(
                            db,
                            tenant.id,
                            actor_user_id,
                            QuotationCreateRequest(
                                customer_id=c_primary.id,
                                place_of_supply_state_code=lab.state_code,
                                lines=[
                                    FinancialDocumentLineInput(
                                        description=svc_label_a,
                                        hsn_sac_code=hsn_code,
                                        quantity=Decimal(str(rng.randint(1, 3))),
                                        unit_rate=rate_a,
                                        tax_configuration_id=tax_cfg.id,
                                    )
                                ],
                            ),
                        )
                        await QuotationService.transition_quotation(
                            db, tenant.id, quote.id, actor_user_id, "SENT"
                        )
                        await QuotationService.transition_quotation(
                            db, tenant.id, quote.id, actor_user_id, "ACCEPTED"
                        )
                        billing_summary["quotations"] += 1

                        await ProformaInvoiceService.create_proforma(
                            db,
                            tenant.id,
                            actor_user_id,
                            ProformaCreateRequest(
                                customer_id=c_primary.id,
                                quotation_id=quote.id,
                                place_of_supply_state_code=lab.state_code,
                                lines=[
                                    FinancialDocumentLineInput(
                                        description=svc_label_a,
                                        hsn_sac_code=hsn_code,
                                        quantity=Decimal("1.000"),
                                        unit_rate=rate_a,
                                        tax_configuration_id=tax_cfg.id,
                                    )
                                ],
                            ),
                        )
                        billing_summary["proformas"] += 1

                        draft1 = await InvoiceService.create_draft_invoice(
                            db,
                            tenant.id,
                            actor_user_id,
                            InvoiceCreateDraftRequest(
                                customer_id=c_primary.id,
                                place_of_supply_state_code=lab.state_code,
                                idempotency_key=f"demo-inv1-{uuid.uuid4().hex[:8]}",
                                lines=[
                                    InvoiceLineInput(
                                        description=svc_label_a,
                                        hsn_sac_code=hsn_code,
                                        quantity=Decimal("1.000"),
                                        unit_rate=rate_a,
                                        tax_configuration_id=tax_cfg.id,
                                    )
                                ],
                            ),
                        )
                        inv1 = await InvoiceService.issue_invoice(
                            db,
                            tenant.id,
                            draft1.id,
                            actor_user_id,
                            idempotency_key=f"demo-issue1-{uuid.uuid4().hex[:8]}",
                        )
                        billing_summary["invoices"] += 1

                        draft2 = await InvoiceService.create_draft_invoice(
                            db,
                            tenant.id,
                            actor_user_id,
                            InvoiceCreateDraftRequest(
                                customer_id=c_secondary.id,
                                place_of_supply_state_code=lab.state_code,
                                idempotency_key=f"demo-inv2-{uuid.uuid4().hex[:8]}",
                                lines=[
                                    InvoiceLineInput(
                                        description=svc_label_b,
                                        hsn_sac_code=hsn_code,
                                        quantity=Decimal(str(rng.randint(1, 2))),
                                        unit_rate=rate_b,
                                        tax_configuration_id=tax_cfg.id,
                                    )
                                ],
                            ),
                        )
                        await InvoiceService.issue_invoice(
                            db,
                            tenant.id,
                            draft2.id,
                            actor_user_id,
                            idempotency_key=f"demo-issue2-{uuid.uuid4().hex[:8]}",
                        )
                        billing_summary["invoices"] += 1

                        if payment_method:
                            pay = await PaymentService.record_payment(
                                db,
                                tenant.id,
                                actor_user_id,
                                PaymentCreateRequest(
                                    customer_id=c_primary.id,
                                    primary_invoice_id=inv1.id,
                                    amount=inv1.total_amount,
                                    payment_method_code=payment_method.code,
                                    payment_reference=f"DEMOREF-{uuid.uuid4().hex[:8].upper()}",
                                    idempotency_key=f"demo-pay-{uuid.uuid4().hex[:8]}",
                                ),
                            )
                            alloc = [
                                PaymentAllocationInput(
                                    invoice_id=inv1.id,
                                    allocated_amount=inv1.total_amount,
                                )
                            ]
                            if pay.status == "PENDING" and verifier_user_id:
                                if verifier_user_id != actor_user_id:
                                    await PaymentService.verify_payment(
                                        db,
                                        tenant.id,
                                        pay.id,
                                        verifier_user_id,
                                        "VERIFIED",
                                        allocations=alloc,
                                    )
                            elif float(pay.unallocated_amount) > 0:
                                await PaymentService.allocate_payment(
                                    db,
                                    tenant.id,
                                    pay.id,
                                    actor_user_id,
                                    allocations=alloc,
                                )
                            billing_summary["payments"] += 1

                            vendor = await ExpenseAndVendorService.create_vendor(
                                db,
                                tenant.id,
                                actor_user_id,
                                VendorCreateRequest(
                                    name=f"Demo Supplier {uuid.uuid4().hex[:5].upper()}",
                                    address=f"{rng.randint(1, 99)} Industrial Estate",
                                ),
                            )
                            billing_summary["vendors"] += 1
                            if expense_cat:
                                await ExpenseAndVendorService.create_expense(
                                    db,
                                    tenant.id,
                                    actor_user_id,
                                    ExpenseCreateRequest(
                                        vendor_id=vendor.id,
                                        expense_category_id=expense_cat.id,
                                        description=f"Demo lab consumables {uuid.uuid4().hex[:4].upper()}",
                                        amount=Decimal(str(rng.randrange(300, 1500, 50))),
                                        tax_amount=Decimal("0.00"),
                                        payment_method_code=payment_method.code,
                                        submit=False,
                                    ),
                                )
                                billing_summary["expenses"] += 1

            await set_super_admin_context(db, True)
            print(
                f"[seed:demo] Lab '{lab.name}' ({tenant.id}): "
                f"defaults={json.dumps(tenant_counts)}, demo_customers_created={len(created_customers)}, "
                f"billing={json.dumps(billing_summary)}"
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
    parser.add_argument(
        "--no-billing",
        action="store_true",
        help="Skip creating sample quotation, proforma, invoices, payment, and expense",
    )
    args = parser.parse_args()

    async def _runner() -> None:
        try:
            await run_demo_seed(
                customers_per_lab=args.customers,
                locale=args.locale,
                seed_value=args.seed,
                max_labs=args.max_labs,
                tenant_slug=args.tenant_slug,
                with_billing=not args.no_billing,
            )
        finally:
            await close_engine()

    asyncio.run(_runner())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
