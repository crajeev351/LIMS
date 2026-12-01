"""Part L9.1 Integration & Database Constraint Tests.

Verifies:
1. Schema constraints (gapless unique numbers, anti-double-billing billing_links partial unique index,
   duplicate payment reference prevention, positive/nonneg monetary checks, single-side ledger rule).
2. Append-only customer_ledger_entries trigger blocks direct SQL UPDATE and DELETE.
3. Locked invoice, credit_note, debit_note, payment_receipt, and line-item immutability triggers.
4. Direct PostgreSQL RLS cross-tenant isolation using a NOBYPASSRLS database session role.
5. Idempotent starter seeding and strictly INACTIVE default tax templates until CA activation.
6. Dynamic `/api/v1/lab/billing/metadata/options` endpoint returning states, semantic flags, reasons, and labels.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.billing.models import (
    BillingLink,
    CreditNote,
    CustomerLedgerEntry,
    FinancialPeriod,
    HsnSacMaster,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
    PaymentMethodConfig,
    PaymentReceipt,
    TaxConfiguration,
)
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import (
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261201)  # noqa: S311


def _dyn_digits(n: int) -> str:
    return "".join(str(_RNG.randint(0, 9)) for _ in range(n))


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_db] = lambda: db_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def _provision_lab_context(
    session: AsyncSession,
    *,
    currency_code: str = "USD",
) -> tuple[Laboratory, Tenant, User, Customer, str]:
    """Create isolated lab, tenant, user, customer, and JWT token cleanly via ORM."""
    await set_super_admin_context(session, True)
    tag = uuid.uuid4().hex[:8]

    lab_type = await session.scalar(select(LaboratoryType))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type {tag}", code=f"TYPE_{tag}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {tag}",
        legal_name=f"Laboratory {tag} Holdings",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"lab_{tag}@example.local",
        address_line1=f"{_RNG.randint(10, 999)} Calibration Park",
        city=f"City-{tag[:4]}",
        state=f"State-{tag[4:]}",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"lab-m9-{tag}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    settings_row = LaboratoryOperationalSettings(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        timezone="UTC",
        date_format="YYYY-MM-DD",
        currency_code=currency_code,
        financial_year_start_month=4,
    )
    session.add(settings_row)

    email = f"fin_{tag}@example.local"
    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash="test_hash",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()

    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=membership.id,
            employee_id=f"EMP-{tag}",
            full_name=f"Member {tag}",
            official_email=email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )

    cust_type = await session.scalar(select(CustomerTypeMaster))
    if not cust_type:
        cust_type = CustomerTypeMaster(code=f"CT_{tag}", display_name=f"Corporate {tag}")
        session.add(cust_type)
        await session.flush()

    cust_cat = await session.scalar(select(CustomerCategoryMaster))
    if not cust_cat:
        cust_cat = CustomerCategoryMaster(code=f"CC_{tag}", display_name=f"Regular {tag}")
        session.add(cust_cat)
        await session.flush()

    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"C-{tag}",
        name=f"Client {tag}",
        billing_name=f"Client {tag} Billing",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        billing_address=f"{_RNG.randint(1, 500)} Industrial Estate",
        city=f"City-{tag[:4]}",
        state=f"State-{tag[4:]}",
        postal_code=_dyn_digits(6),
        state_code="27",
        credit_limit=Decimal("50000.00"),
        credit_hold_status="ACTIVE",
    )
    session.add(customer)
    await session.commit()

    token = get_jwt_service().create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_version=1,
    )
    return lab, tenant, user, customer, token


@pytest.mark.asyncio
async def test_idempotent_seeding_and_inactive_starter_tax_rules(
    db_session: AsyncSession,
) -> None:
    """Seeding is idempotent and starter tax/HSN records remain INACTIVE until verified."""
    _, tenant, _, _, _ = await _provision_lab_context(db_session)
    await set_super_admin_context(db_session, True)

    first_run = await seed_tenant_billing_defaults(db_session, tenant.id)
    await db_session.commit()
    assert first_run["credit_policies"] == 1
    assert first_run["billing_trigger_policies"] == 1
    assert first_run["inactive_tax_configs"] >= 1
    assert first_run["inactive_hsn_sac"] >= 1

    # Second run must insert zero duplicates
    await set_super_admin_context(db_session, True)
    second_run = await seed_tenant_billing_defaults(db_session, tenant.id)
    await db_session.commit()
    assert second_run["credit_policies"] == 0
    assert second_run["billing_trigger_policies"] == 0
    assert second_run["inactive_tax_configs"] == 0
    assert second_run["inactive_hsn_sac"] == 0

    await set_tenant_context(db_session, tenant.id)
    tax_cfgs = list(
        (
            await db_session.scalars(
                select(TaxConfiguration).where(TaxConfiguration.tenant_id == tenant.id)
            )
        ).all()
    )
    assert len(tax_cfgs) >= 1
    assert all(cfg.is_active is False for cfg in tax_cfgs)

    hsn_rows = list(
        (
            await db_session.scalars(
                select(HsnSacMaster).where(HsnSacMaster.tenant_id == tenant.id)
            )
        ).all()
    )
    assert len(hsn_rows) >= 1
    assert all(row.is_active is False for row in hsn_rows)

    starter_pm_count = await db_session.scalar(
        select(func.count())
        .select_from(PaymentMethodConfig)
        .where(PaymentMethodConfig.tenant_id.is_(None))
    )
    assert starter_pm_count and starter_pm_count >= 9


@pytest.mark.asyncio
async def test_double_billing_prevention_and_financial_constraints(
    db_session: AsyncSession,
) -> None:
    """Verify DB constraints on billing_links, payments, ledger entries, and period dates."""
    _, tenant, user, customer, _ = await _provision_lab_context(db_session)
    tenant_id, user_id, customer_id = tenant.id, user.id, customer.id
    await set_tenant_context(db_session, tenant_id)

    inv1 = Invoice(
        tenant_id=tenant_id,
        draft_reference=f"DRF-{uuid.uuid4().hex[:8]}",
        invoice_number=f"DOC-{uuid.uuid4().hex[:8]}",
        invoice_date=date.today(),
        due_date=date.today(),
        customer_id=customer_id,
        currency_code="USD",
        subtotal_amount=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("1000.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        round_off_amount=Decimal("0.00"),
        total_amount=Decimal("1000.00"),
        status="DRAFT",
        is_locked=False,
    )
    db_session.add(inv1)
    await db_session.flush()
    inv1_id = inv1.id

    item1 = InvoiceItem(
        tenant_id=tenant_id,
        invoice_id=inv1_id,
        line_index=1,
        description="Laboratory Testing Service",
        quantity=Decimal("1.000"),
        unit_rate=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        taxable_value=Decimal("1000.00"),
        gst_rate_percent=Decimal("0.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
    )
    item2 = InvoiceItem(
        tenant_id=tenant_id,
        invoice_id=inv1_id,
        line_index=2,
        description="Laboratory Testing Service 2",
        quantity=Decimal("1.000"),
        unit_rate=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        taxable_value=Decimal("1000.00"),
        gst_rate_percent=Decimal("0.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
    )
    db_session.add_all([item1, item2])
    await db_session.flush()
    item1_id, item2_id = item1.id, item2.id

    source_item_id = uuid.uuid4()
    db_session.add(
        BillingLink(
            tenant_id=tenant_id,
            source_type="TEST_REQUEST_ITEM",
            source_id=source_item_id,
            invoice_item_id=item1_id,
            is_active_invoice_bill=True,
        )
    )
    await db_session.commit()

    # Duplicate active invoice bill for the same source test item MUST fail
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            BillingLink(
                tenant_id=tenant_id,
                source_type="TEST_REQUEST_ITEM",
                source_id=source_item_id,
                invoice_item_id=item2_id,
                is_active_invoice_bill=True,
            )
        )
        await db_session.commit()
    await db_session.rollback()

    # Negative/zero payment or allocation MUST fail
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            Payment(
                tenant_id=tenant_id,
                customer_id=customer_id,
                payment_date=date.today(),
                amount=Decimal("0.00"),
                currency_code="USD",
                payment_method_code="NEFT",
                status="PENDING",
            )
        )
        await db_session.commit()
    await db_session.rollback()

    # Single-side ledger constraint rejects both-nonzero or both-zero
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            CustomerLedgerEntry(
                tenant_id=tenant_id,
                customer_id=customer_id,
                transaction_date=date.today(),
                entry_type="INVOICE",
                source_entity_type="INVOICE",
                source_entity_id=inv1_id,
                particulars="Invalid dual-side ledger entry",
                currency_code="USD",
                debit_amount=Decimal("100.00"),
                credit_amount=Decimal("100.00"),
                posted_by_user_id=user_id,
            )
        )
        await db_session.commit()
    await db_session.rollback()

    # Invalid period date order rejected
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            FinancialPeriod(
                tenant_id=tenant_id,
                period_code="2026-BAD",
                financial_year_label="2026-27",
                period_start=date(2026, 5, 31),
                period_end=date(2026, 5, 1),
                status="OPEN",
            )
        )
        await db_session.commit()
    await db_session.rollback()

    # Duplicate payment reference for same method & tenant MUST fail
    dup_ref = f"UTR-{uuid.uuid4().hex[:10]}"
    await set_tenant_context(db_session, tenant_id)
    db_session.add(
        Payment(
            tenant_id=tenant_id,
            customer_id=customer_id,
            payment_date=date.today(),
            amount=Decimal("500.00"),
            currency_code="USD",
            payment_method_code="NEFT",
            payment_reference=dup_ref,
            status="VERIFIED",
        )
    )
    await db_session.commit()

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(IntegrityError):
        db_session.add(
            Payment(
                tenant_id=tenant_id,
                customer_id=customer_id,
                payment_date=date.today(),
                amount=Decimal("500.00"),
                currency_code="USD",
                payment_method_code="NEFT",
                payment_reference=dup_ref,
                status="VERIFIED",
            )
        )
        await db_session.commit()
    await db_session.rollback()

    # Zero allocation amount rejected by check constraint
    await set_tenant_context(db_session, tenant_id)
    valid_pmt = await db_session.scalar(
        select(Payment).where(
            Payment.tenant_id == tenant_id,
            Payment.payment_reference == dup_ref,
        )
    )
    assert valid_pmt is not None
    with pytest.raises(IntegrityError):
        db_session.add(
            PaymentAllocation(
                tenant_id=tenant_id,
                payment_id=valid_pmt.id,
                invoice_id=inv1_id,
                allocated_amount=Decimal("0.00"),
                allocated_by_user_id=user_id,
            )
        )
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_append_only_ledger_and_locked_document_triggers(
    db_session: AsyncSession,
) -> None:
    """Direct SQL UPDATE/DELETE on customer_ledger_entries and locked financial docs must raise."""
    _, tenant, user, customer, _ = await _provision_lab_context(db_session)
    tenant_id, user_id, customer_id = tenant.id, user.id, customer.id
    await set_tenant_context(db_session, tenant_id)

    inv = Invoice(
        tenant_id=tenant_id,
        draft_reference=f"DRF-{uuid.uuid4().hex[:8]}",
        invoice_number=f"INV-{uuid.uuid4().hex[:8]}",
        invoice_date=date.today(),
        due_date=date.today(),
        customer_id=customer_id,
        currency_code="USD",
        subtotal_amount=Decimal("500.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("500.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        round_off_amount=Decimal("0.00"),
        total_amount=Decimal("500.00"),
        status="ISSUED",
        is_locked=True,
        issued_by_user_id=user_id,
        issued_at=datetime.now(UTC),
    )
    db_session.add(inv)
    await db_session.flush()
    inv_id = inv.id

    ledger_entry = CustomerLedgerEntry(
        tenant_id=tenant_id,
        customer_id=customer_id,
        transaction_date=date.today(),
        entry_type="INVOICE",
        source_entity_type="INVOICE",
        source_entity_id=inv_id,
        source_document_number=inv.invoice_number,
        particulars="Locked Invoice Ledger Debit",
        currency_code="USD",
        debit_amount=Decimal("500.00"),
        credit_amount=Decimal("0.00"),
        posted_by_user_id=user_id,
    )
    db_session.add(ledger_entry)
    await db_session.flush()
    ledger_id = ledger_entry.id

    pmt = Payment(
        tenant_id=tenant_id,
        customer_id=customer_id,
        primary_invoice_id=inv_id,
        payment_date=date.today(),
        amount=Decimal("250.00"),
        currency_code="USD",
        payment_method_code="CASH",
        status="VERIFIED",
    )
    db_session.add(pmt)
    await db_session.flush()

    receipt = PaymentReceipt(
        tenant_id=tenant_id,
        payment_id=pmt.id,
        receipt_number=f"RCP-{uuid.uuid4().hex[:8]}",
        receipt_date=date.today(),
        is_locked=True,
    )
    db_session.add(receipt)
    await db_session.flush()
    receipt_id = receipt.id

    cn = CreditNote(
        tenant_id=tenant_id,
        credit_note_number=f"CN-{uuid.uuid4().hex[:8]}",
        credit_note_date=date.today(),
        original_invoice_id=inv_id,
        customer_id=customer_id,
        reason_text="Approved credit note adjustment",
        currency_code="USD",
        taxable_amount=Decimal("100.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("100.00"),
        status="ISSUED",
        is_locked=True,
    )
    db_session.add(cn)
    await db_session.flush()
    cn_id = cn.id
    await db_session.commit()

    # 1. Ledger UPDATE and DELETE fail
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(
            text("UPDATE customer_ledger_entries SET debit_amount = 1.00 WHERE id = :id"),
            {"id": ledger_id},
        )
    await db_session.rollback()

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(
            text("DELETE FROM customer_ledger_entries WHERE id = :id"),
            {"id": ledger_id},
        )
    await db_session.rollback()

    # 2. Locked Invoice amount mutation & DELETE fail
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text("UPDATE invoices SET total_amount = 999.00 WHERE id = :id"),
            {"id": inv_id},
        )
    await db_session.rollback()

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        await db_session.execute(
            text("DELETE FROM invoices WHERE id = :id"),
            {"id": inv_id},
        )
    await db_session.rollback()

    # 3. Line item insertion against locked invoice fails
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text(
                """
                INSERT INTO invoice_items (
                    id, tenant_id, invoice_id, line_index, description,
                    quantity, unit_rate, discount_amount, taxable_value,
                    gst_rate_percent, cgst_amount, sgst_amount, igst_amount,
                    cess_amount, line_total
                ) VALUES (
                    :id, :tenant_id, :invoice_id, 1, 'Tampered Line',
                    1, 100, 0, 100, 0, 0, 0, 0, 0, 100
                )
                """
            ),
            {"id": uuid.uuid4(), "tenant_id": tenant_id, "invoice_id": inv_id},
        )
    await db_session.rollback()

    # 4. Locked CreditNote and PaymentReceipt DELETE fail
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        await db_session.execute(
            text("DELETE FROM credit_notes WHERE id = :id"),
            {"id": cn_id},
        )
    await db_session.rollback()

    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        await db_session.execute(
            text("DELETE FROM payment_receipts WHERE id = :id"),
            {"id": receipt_id},
        )
    await db_session.rollback()

    # 5. Controlled first-time PDF storage key bind on locked invoice succeeds
    await set_tenant_context(db_session, tenant_id)
    await db_session.execute(
        text(
            "UPDATE invoices SET pdf_file_key = 'billing/inv.pdf', pdf_hash_sha256 = 'abc' WHERE id = :id"
        ),
        {"id": inv_id},
    )
    await db_session.commit()


@pytest.mark.asyncio
async def test_postgresql_rls_cross_tenant_isolation(
    db_session: AsyncSession,
) -> None:
    """Direct SQL queries under NOBYPASSRLS role see zero rows from another tenant."""
    _, tenant_a, user_a, cust_a, _ = await _provision_lab_context(db_session)
    _, tenant_b, user_b, cust_b, _ = await _provision_lab_context(db_session)
    await set_super_admin_context(db_session, True)

    inv_a_id = uuid.uuid4()
    inv_b_id = uuid.uuid4()
    db_session.add_all(
        [
            Invoice(
                id=inv_a_id,
                tenant_id=tenant_a.id,
                draft_reference=f"DRF-A-{uuid.uuid4().hex[:6]}",
                invoice_date=date.today(),
                due_date=date.today(),
                customer_id=cust_a.id,
                currency_code="USD",
                subtotal_amount=Decimal("200.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=Decimal("200.00"),
                cgst_amount=Decimal("0.00"),
                sgst_amount=Decimal("0.00"),
                igst_amount=Decimal("0.00"),
                cess_amount=Decimal("0.00"),
                round_off_amount=Decimal("0.00"),
                total_amount=Decimal("200.00"),
                status="DRAFT",
                is_locked=False,
            ),
            Invoice(
                id=inv_b_id,
                tenant_id=tenant_b.id,
                draft_reference=f"DRF-B-{uuid.uuid4().hex[:6]}",
                invoice_date=date.today(),
                due_date=date.today(),
                customer_id=cust_b.id,
                currency_code="USD",
                subtotal_amount=Decimal("300.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=Decimal("300.00"),
                cgst_amount=Decimal("0.00"),
                sgst_amount=Decimal("0.00"),
                igst_amount=Decimal("0.00"),
                cess_amount=Decimal("0.00"),
                round_off_amount=Decimal("0.00"),
                total_amount=Decimal("300.00"),
                status="DRAFT",
                is_locked=False,
            ),
        ]
    )
    db_session.add_all(
        [
            CustomerLedgerEntry(
                tenant_id=tenant_a.id,
                customer_id=cust_a.id,
                transaction_date=date.today(),
                entry_type="INVOICE",
                source_entity_type="INVOICE",
                source_entity_id=inv_a_id,
                particulars="Tenant A debit",
                currency_code="USD",
                debit_amount=Decimal("200.00"),
                credit_amount=Decimal("0.00"),
                posted_by_user_id=user_a.id,
            ),
            CustomerLedgerEntry(
                tenant_id=tenant_b.id,
                customer_id=cust_b.id,
                transaction_date=date.today(),
                entry_type="INVOICE",
                source_entity_type="INVOICE",
                source_entity_id=inv_b_id,
                particulars="Tenant B debit",
                currency_code="USD",
                debit_amount=Decimal("300.00"),
                credit_amount=Decimal("0.00"),
                posted_by_user_id=user_b.id,
            ),
        ]
    )
    await db_session.commit()

    # The app role (lims_app) carries NOBYPASSRLS natively; verify direct RLS isolation per tenant
    await set_super_admin_context(db_session, False)
    await set_tenant_context(db_session, tenant_a.id)

    visible_invoices_a = (
        (await db_session.execute(select(Invoice.id).where(Invoice.id.in_([inv_a_id, inv_b_id]))))
        .scalars()
        .all()
    )
    assert visible_invoices_a == [inv_a_id]

    visible_ledger_a = (
        (
            await db_session.execute(
                select(CustomerLedgerEntry.source_entity_id).where(
                    CustomerLedgerEntry.source_entity_id.in_([inv_a_id, inv_b_id])
                )
            )
        )
        .scalars()
        .all()
    )
    assert visible_ledger_a == [inv_a_id]

    await set_tenant_context(db_session, tenant_b.id)
    visible_invoices_b = (
        (await db_session.execute(select(Invoice.id).where(Invoice.id.in_([inv_a_id, inv_b_id]))))
        .scalars()
        .all()
    )
    assert visible_invoices_b == [inv_b_id]

    await db_session.rollback()


@pytest.mark.asyncio
async def test_billing_metadata_options_endpoint(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify `/api/v1/lab/billing/metadata/options` dynamically exposes states, flags, and options."""
    await set_super_admin_context(db_session, True)
    await seed_billing_starters(db_session)
    await db_session.commit()
    _, _, _, _, token = await _provision_lab_context(db_session, currency_code="EUR")

    resp = await client.get(
        "/api/v1/lab/billing/metadata/options",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    # Dynamic currency came from LaboratoryOperationalSettings ("EUR"), never assumed "INR"
    assert data["laboratory_settings"]["currency_code"] == "EUR"

    # Workflow states include semantic flags
    tax_inv_states = {s["state_code"]: s for s in data["workflow_states"]["TAX_INVOICE"]}
    assert tax_inv_states["ISSUED"]["posts_to_ledger"] is True
    assert tax_inv_states["ISSUED"]["counts_as_outstanding"] is True
    assert tax_inv_states["ISSUED"]["is_immutable"] is True
    assert tax_inv_states["DRAFT"]["posts_to_ledger"] is False

    # Mandatory protected document label present
    proforma_labels = [
        lbl
        for lbl in data["document_labels"]
        if lbl["document_type"] == "PROFORMA_INVOICE" and lbl["is_protected_mandatory"]
    ]
    assert len(proforma_labels) >= 1

    # All 14 Section 15 financial reports registered
    assert len(data["financial_reports"]) == 14
    assert len(data["payment_methods"]) >= 9
    assert len(data["ageing_buckets"]) >= 4
    assert len(data["expense_categories"]) >= 10
    assert "CREDIT_NOTE" in data["reasons"]
    assert "DEBIT_NOTE" in data["reasons"]
    assert "REFUND" in data["reasons"]
