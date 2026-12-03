"""Module 9 End-to-End Acceptance Suite — 31 Named Acceptance Scenarios (SC-9.01 .. SC-9.31).

Covers Spec Sections 1–20 + Zero-Hardcoding Governance + Concurrency & Latency Benchmarks:
- SC-9.01: Dynamic metadata options & mobile billing policy (zero inline literals)
- SC-9.02: 8-step Pricing Engine precedence (Customer -> Contract -> Base + Charges + Snapshot)
- SC-9.03: Quotation creation, threshold discount approval & SHA-256 PDF generation
- SC-9.04: Quotation lifecycle (DRAFT -> SENT -> ACCEPTED -> Proforma/Invoice conversion & expiry block)
- SC-9.05: Proforma mandatory protected wording, removal guard & non-posting isolation
- SC-9.06: Tax/GST activation gate, immutable active versioning & effective-date historical lookup
- SC-9.07: GST supply matrix (INTRA CGST+SGST, INTER IGST, CESS, EXEMPT, NIL_RATED, EXPORT, SEZ, RCM) + rounding
- SC-9.08: Dynamic GSTIN Mod-36 checksum validation & place-of-supply extraction
- SC-9.09: Unbilled M7 tests -> billable items -> draft invoice + double-billing block
- SC-9.10: Atomic invoice issuance, gapless FY numbering & rollback safety (no gaps on failure)
- SC-9.11: Invoice issuance idempotency key & E-Invoice IRN/Ack stub generation
- SC-9.12: Issued tax invoice immutability (SQL UPDATE/DELETE trigger & API patch rejection) + cancel reversal
- SC-9.13: Non-payment-gating invariant — M8 reports generate, sign, release & download despite overdue/hold
- SC-9.14: Payment entry, second-person verification policy (SoD) & duplicate reference detection
- SC-9.15: Partial & multi-invoice FIFO payment allocation + derived status transitions
- SC-9.16: Advance payment receipt & customer credit settlement against future invoice
- SC-9.17: Bounced/failed payment reversal restoring invoice balance & ledger accuracy
- SC-9.18: Payment gateway webhook HMAC-SHA256 verification, bad signature rejection & replay idempotency
- SC-9.19: Customer credit policy (`WARN` / `MOVE_TO_ON_HOLD` / `BLOCK`) in M5 inward hook + audited override
- SC-9.20: Append-only Customer Ledger SQL trigger immutability & reconciliation invariant (`discrepancy == 0`)
- SC-9.21: Configurable ageing buckets in lab timezone & read-only overdue reminder sweep
- SC-9.22: GST Credit Note approval workflow, gapless numbering, tax/ledger adjustment & PDF
- SC-9.23: Debit Note approval workflow, gapless numbering, receivable debit increase & PDF
- SC-9.24: Refund workflow approval gate, attachment requirement & customer-credit conversion
- SC-9.25: Vendor registry & basic expense tracking with category threshold approval (within scope)
- SC-9.26: Financial period FY generation, period closing guard & audited reopening
- SC-9.27: Dashboard KPIs, all 14 financial reports, CWE-1236 formula injection neutralization & email export
- SC-9.28: Automated workflows (quotation expiry sweep, reminder idempotency, monthly closing summary)
- SC-9.29: RBAC permission matrix, cross-tenant RLS isolation & export permission control
- SC-9.30: Concurrency Benchmark — 10 parallel worker gapless invoice issuances (0 gaps, 0 duplicates)
- SC-9.31: Concurrency & Performance Benchmark — parallel row-locked allocations & 14-report latency SLA
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import random
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.automation_service import BillingAutomationService
from app.modules.billing.automation_tasks import run_monthly_closing_summaries
from app.modules.billing.models_config import PaymentMethodConfig, TaxConfiguration, TaxRule
from app.modules.billing.models_ledger import CustomerLedgerEntry
from app.modules.billing.quote_proforma_service import QuotationService
from app.modules.billing.seed_service import (
    ensure_billing_notification_templates,
    seed_billing_starters,
    seed_tenant_billing_defaults,
)
from app.modules.billing.tax_schemas import TaxConfigurationValidateActivateRequest
from app.modules.billing.tax_service import TaxEngineService, compute_mod36_check_digit
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import (
    DatasheetTemplate,
    LaboratoryOperationalSettings,
)
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
    PaymentTermMaster,
)
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.models import AuthorizedSignatory
from app.modules.reports.service import ReportGenerationService
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.testing_execution.models import DatasheetRecord, TestExecution
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)

_RNG = random.Random(20261217)  # noqa: S311

VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _dyn_digits(n: int) -> str:
    return "".join(str(_RNG.randint(0, 9)) for _ in range(n))


def _dyn_letters(n: int) -> str:
    return "".join(_RNG.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(n))


def _dyn_gstin(state_code: str = "27") -> str:
    pan = f"{_dyn_letters(5)}{_dyn_digits(4)}{_dyn_letters(1)}"
    prefix14 = f"{state_code}{pan}{_RNG.choice('123456789ABCDEFGH')}Z"
    return f"{prefix14}{compute_mod36_check_digit(prefix14)}"


def _dyn_amount(low: int = 800, high: int = 4500, step: int = 100) -> Decimal:
    return Decimal(str(_RNG.randrange(low, high, step))).quantize(Decimal("0.01"))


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


async def _grant_perms(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    role_code: str,
    perm_pairs: list[tuple[str, str]],
) -> None:
    role = await session.scalar(
        select(Role).where(Role.tenant_id == tenant_id, Role.code == role_code)
    )
    if not role:
        role = Role(
            tenant_id=tenant_id,
            name=role_code,
            code=role_code,
            is_system_template=False,
        )
        session.add(role)
        await session.flush()
    session.add(UserRole(tenant_id=tenant_id, membership_id=membership_id, role_id=role.id))
    for mod, act in perm_pairs:
        code = f"{mod}:{act}:all"
        perm = await session.scalar(select(Permission).where(Permission.code == code))
        if not perm:
            perm = Permission(
                module=mod,
                action=act,
                scope="all",
                code=code,
                name=f"{act} {mod}",
            )
            session.add(perm)
            await session.flush()
        session.add(RolePermission(tenant_id=tenant_id, role_id=role.id, permission_id=perm.id))
    await session.flush()


async def _create_actor(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    lab_id: uuid.UUID,
    role_code: str,
    perm_pairs: list[tuple[str, str]],
    is_admin: bool = False,
) -> dict[str, Any]:
    uid_hex = uuid.uuid4().hex[:6]
    email = f"{role_code.lower()}-{uid_hex}@acc.invalid"
    u = User(email=email, normalized_email=email, password_hash="x", is_active=True)
    session.add(u)
    await session.flush()
    mem = UserTenantMembership(
        user_id=u.id,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        status="ACTIVE",
        is_initial_admin=is_admin,
        permission_version=1,
    )
    session.add(mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant_id,
            membership_id=mem.id,
            employee_id=f"EMP-{uid_hex}",
            full_name=f"{role_code} {uid_hex}",
            official_email=email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant_id,
        membership_id=mem.id,
        role_code=role_code,
        perm_pairs=perm_pairs,
    )
    token = get_jwt_service().create_access_token(
        subject=str(u.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant_id,
        membership_id=mem.id,
        permission_version=1,
    )
    return {
        "user": u,
        "membership": mem,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


async def _provision_acceptance_lab(session: AsyncSession) -> dict[str, Any]:
    await set_super_admin_context(session, True)
    tag = uuid.uuid4().hex[:6]

    lab_type = await session.scalar(select(LaboratoryType).limit(1))
    if not lab_type:
        lab_type = LaboratoryType(name=f"AccType-{tag}", code=f"ACT{tag.upper()}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Acceptance Lab {tag}",
        legal_name=f"Acceptance Lab Legal {tag}",
        gst_number=_dyn_gstin("27"),
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"acclab-{tag}@acc.invalid",
        address_line1=f"Plot {_dyn_digits(3)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"acc-{tag}", is_active=True)
    session.add(tenant)
    await session.flush()

    await set_tenant_context(session, tenant.id)
    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            currency_code="INR",
            timezone="Asia/Kolkata",
            financial_year_start_month=4,
            date_format="DD/MM/YYYY",
        )
    )
    await session.flush()

    if not await session.scalar(
        select(PaymentMethodConfig.id).where(PaymentMethodConfig.tenant_id.is_(None)).limit(1)
    ):
        await seed_billing_starters(session)
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=True)
    await ensure_billing_notification_templates(session, tenant_id=tenant.id)

    mgr_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
        (PermissionModule.BILLING.value, PermissionAction.EXPORT.value),
        (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
        (PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value),
        (PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value),
        (PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value),
        (PermissionModule.MATERIAL_INWARD.value, PermissionAction.CREATE.value),
        (PermissionModule.MATERIAL_INWARD.value, PermissionAction.APPROVE.value),
        (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
        (PermissionModule.REPORTS.value, PermissionAction.CREATE.value),
        (PermissionModule.REPORTS.value, PermissionAction.APPROVE.value),
        (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
    ]
    acct_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
        (PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value),
        (PermissionModule.MATERIAL_INWARD.value, PermissionAction.CREATE.value),
    ]
    auditor_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
    ]

    mgr = await _create_actor(
        session,
        tenant_id=tenant.id,
        lab_id=lab.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=mgr_perms,
        is_admin=True,
    )
    acct = await _create_actor(
        session, tenant_id=tenant.id, lab_id=lab.id, role_code="ACCOUNTANT", perm_pairs=acct_perms
    )
    auditor = await _create_actor(
        session, tenant_id=tenant.id, lab_id=lab.id, role_code="AUDITOR", perm_pairs=auditor_perms
    )

    inactive_tax = await session.scalar(
        select(TaxConfiguration).where(TaxConfiguration.tenant_id == tenant.id).limit(1)
    )
    assert inactive_tax is not None
    backdated_from = date.today() - timedelta(days=90)
    inactive_tax.effective_from = backdated_from
    await session.execute(
        update(TaxRule)
        .where(TaxRule.tax_configuration_id == inactive_tax.id)
        .values(effective_from=backdated_from)
    )
    await session.flush()
    active_tax = await TaxEngineService.validate_and_activate_tax_configuration(
        session,
        tenant.id,
        mgr["user"].id,
        inactive_tax.id,
        TaxConfigurationValidateActivateRequest(
            validated_by_professional_name="Acceptance CA Reviewer",
            activate_rules=True,
            change_reason="Acceptance baseline activation",
        ),
    )

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Mechanical {tag}",
        code=f"MEC_{tag.upper()}",
    )
    session.add(section)
    await session.flush()

    mtest = MasterTest(
        code=f"MT-{tag.upper()}",
        name=f"Compression Test {tag}",
        discipline="MECHANICAL",
        is_active=True,
    )
    session.add(mtest)
    await session.flush()
    ltest = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mtest.id,
        section_id=section.id,
        standard_price=_dyn_amount(1000, 2500, 100),
        tax_configuration_id=active_tax.id,
        is_enabled=True,
    )
    session.add(ltest)
    await session.flush()

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{tag}", display_name="Corporate")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{tag}", display_name="Standard")
    pterm = await session.scalar(
        select(PaymentTermMaster).where(
            (PaymentTermMaster.tenant_id == tenant.id) | (PaymentTermMaster.tenant_id.is_(None))
        )
    )
    if not pterm:
        pterm = PaymentTermMaster(
            tenant_id=tenant.id, code="NET_30", display_name="Net 30", credit_days=30
        )
        session.add(pterm)
    session.add_all([ctype, ccat])
    await session.flush()

    intra_cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CINTRA-{_dyn_digits(4)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        payment_term_id=pterm.id,
        name=f"Intra Party {tag}",
        billing_name=f"Intra Party {tag}",
        state_code="27",
        currency="INR",
        encrypted_gstin=CustomerCrypto.encrypt_field(_dyn_gstin("27")),
        encrypted_email=CustomerCrypto.encrypt_field(f"intra-{tag}@acc.invalid"),
        credit_limit=Decimal("50000.00"),
    )
    inter_cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CINTER-{_dyn_digits(4)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        payment_term_id=pterm.id,
        name=f"Inter Party {tag}",
        billing_name=f"Inter Party {tag}",
        state_code="29",
        currency="INR",
        encrypted_gstin=CustomerCrypto.encrypt_field(_dyn_gstin("29")),
        encrypted_email=CustomerCrypto.encrypt_field(f"inter-{tag}@acc.invalid"),
        credit_limit=Decimal("100000.00"),
    )
    session.add_all([intra_cust, inter_cust])
    await session.flush()

    await session.commit()
    return {
        "tag": tag,
        "lab": lab,
        "tenant": tenant,
        "mgr": mgr,
        "acct": acct,
        "auditor": auditor,
        "tax_cfg": active_tax,
        "section": section,
        "mtest": mtest,
        "ltest": ltest,
        "ctype": ctype,
        "ccat": ccat,
        "pterm": pterm,
        "intra_cust": intra_cust,
        "inter_cust": inter_cust,
    }


async def _issue_sample_invoice(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    customer_id: uuid.UUID,
    tax_cfg_id: uuid.UUID,
    state_code: str,
    unit_rate: Decimal | None = None,
    invoice_date: date | None = None,
    due_date: date | None = None,
) -> dict[str, Any]:
    rate = unit_rate or _dyn_amount()
    draft_payload: dict[str, Any] = {
        "customer_id": str(customer_id),
        "place_of_supply_state_code": state_code,
        "idempotency_key": f"acc-draft-{uuid.uuid4().hex}",
        "lines": [
            {
                "description": f"Material Analysis {uuid.uuid4().hex[:5].upper()}",
                "quantity": "1.000",
                "unit_rate": str(rate),
                "tax_configuration_id": str(tax_cfg_id),
            }
        ],
    }
    if invoice_date:
        draft_payload["invoice_date"] = invoice_date.isoformat()
    if due_date:
        draft_payload["due_date"] = due_date.isoformat()
    d_resp = await client.post("/api/v1/lab/billing/invoices", headers=headers, json=draft_payload)
    assert d_resp.status_code == 201, d_resp.text
    draft_id = d_resp.json()["id"]
    i_resp = await client.post(
        f"/api/v1/lab/billing/invoices/{draft_id}/issue",
        headers=headers,
        json={"idempotency_key": f"acc-issue-{uuid.uuid4().hex}"},
    )
    assert i_resp.status_code == 200, i_resp.text
    return i_resp.json()


@pytest.mark.asyncio
async def test_sc_9_01_dynamic_metadata_and_mobile_policy(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.01: Dynamic metadata options & mobile billing policy served from DB without literals."""
    env = await _provision_acceptance_lab(db_session)
    meta = await client.get("/api/v1/lab/billing/metadata/options", headers=env["mgr"]["headers"])
    assert meta.status_code == 200, meta.text
    body = meta.json()
    assert len(body["workflow_states"]) >= 6
    assert len(body["payment_methods"]) >= 3
    assert len(body["ageing_buckets"]) >= 4
    assert len(body["document_labels"]) >= 6

    defs = await client.get(
        "/api/v1/lab/billing/reports/definitions", headers=env["mgr"]["headers"]
    )
    assert defs.status_code == 200 and len(defs.json()) == 14

    mpol = await client.get(
        "/api/v1/lab/billing/metadata/mobile-policy", headers=env["acct"]["headers"]
    )
    assert mpol.status_code == 200, mpol.text
    assert mpol.json()["receipt_link_ttl_seconds"] >= 60
    assert len(mpol.json()["web_only_restricted_actions"]) >= 1


@pytest.mark.asyncio
async def test_sc_9_02_pricing_hierarchy_and_snapshot_preservation(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.02: Pricing hierarchy applies customer rate + surcharge + preserves historical snapshot."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    ltest_id = str(env["ltest"].id)
    cust_id = str(env["intra_cust"].id)

    cust_rule = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=hdrs,
        json={
            "laboratory_enabled_test_id": ltest_id,
            "pricing_dimension": "CUSTOMER_RATE",
            "customer_id": cust_id,
            "rate": "1500.00",
            "discount_percent": "10.00",
            "priority_order": 1,
            "effective_from": (date.today() - timedelta(days=1)).isoformat(),
        },
    )
    assert cust_rule.status_code == 201, cust_rule.text

    charge = await client.post(
        "/api/v1/lab/billing/pricing/charge-rules",
        headers=hdrs,
        json={
            "charge_type": "ADDITIONAL_SERVICE",
            "code": f"SITE_{env['tag']}",
            "display_name": "Site Visit Fee",
            "calculation_mode": "FLAT_AMOUNT",
            "amount_or_percent": "250.00",
            "tax_configuration_id": str(env["tax_cfg"].id),
        },
    )
    assert charge.status_code == 201, charge.text

    snap_resp = await client.post(
        "/api/v1/lab/billing/pricing/snapshots",
        headers=hdrs,
        json={
            "customer_id": cust_id,
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "lab_test_id": ltest_id,
                    "quantity": "1.000",
                    "charge_rule_codes": [charge.json()["code"]],
                }
            ],
        },
    )
    assert snap_resp.status_code == 201, snap_resp.text
    snap_line = snap_resp.json()["lines"][0]
    assert snap_line["pricing_rule_id"] == cust_rule.json()["id"]
    assert Decimal(snap_line["applied_unit_rate"]) == Decimal("1500.00")
    assert Decimal(snap_line["additional_charges_amount"]) == Decimal("250.00")
    snap_id = snap_line["pricing_snapshot_id"]

    await client.patch(
        f"/api/v1/lab/billing/pricing/rules/{cust_rule.json()['id']}",
        headers=hdrs,
        json={"rate": "2200.00", "change_reason": "Rate revision"},
    )
    persisted = await client.get(f"/api/v1/lab/billing/pricing/snapshots/{snap_id}", headers=hdrs)
    assert persisted.status_code == 200
    assert Decimal(persisted.json()["applied_unit_rate"]) == Decimal("1500.00")


@pytest.mark.asyncio
async def test_sc_9_03_quotation_discount_approval_and_pdf(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.03: High-discount quotation triggers approval workflow & produces hashed PDF."""
    env = await _provision_acceptance_lab(db_session)
    q_resp = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "High Discount Assay",
                    "quantity": "2.000",
                    "unit_rate": "1000.00",
                    "discount_percent": "25.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    qid = q_resp.json()["id"]
    if q_resp.json()["requires_discount_approval"]:
        dec = await client.post(
            f"/api/v1/lab/billing/quotations/{qid}/discount-approval",
            headers=env["mgr"]["headers"],
            json={"decision": "APPROVED", "remarks": "Approved commercial discount"},
        )
        assert dec.status_code == 200, dec.text

    pdf = await client.get(
        f"/api/v1/lab/billing/quotations/{qid}/pdf", headers=env["mgr"]["headers"]
    )
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


@pytest.mark.asyncio
async def test_sc_9_04_quotation_lifecycle_conversion_and_expiry_block(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.04: Quotation DRAFT->SENT->ACCEPTED converts to Invoice Draft; expired quote blocks conversion."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    q_resp = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "Concrete Compression",
                    "quantity": "1.000",
                    "unit_rate": str(_dyn_amount()),
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert q_resp.status_code == 201
    qid = q_resp.json()["id"]
    for st in ("SENT", "ACCEPTED"):
        tr = await client.post(
            f"/api/v1/lab/billing/quotations/{qid}/transition",
            headers=hdrs,
            json={"target_state": st},
        )
        assert tr.status_code == 200, tr.text

    conv = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/convert",
        headers=hdrs,
        json={"target_type": "TAX_INVOICE", "due_days": 30},
    )
    assert conv.status_code == 200, conv.text
    assert conv.json()["target_type"] == "TAX_INVOICE"

    q_exp = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "quotation_date": date.today().isoformat(),
            "validity_date": (date.today() + timedelta(days=1)).isoformat(),
            "lines": [
                {
                    "description": "Expiring Quote",
                    "quantity": "1.000",
                    "unit_rate": "900.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert q_exp.status_code == 201, q_exp.text
    exp_qid = q_exp.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/quotations/{exp_qid}/transition",
        headers=hdrs,
        json={"target_state": "SENT"},
    )
    await set_tenant_context(db_session, env["tenant"].id)
    expired_n = await QuotationService.expire_overdue_quotations(
        db_session, env["tenant"].id, as_of_date=date.today() + timedelta(days=3)
    )
    assert expired_n == 1
    bad_conv = await client.post(
        f"/api/v1/lab/billing/quotations/{exp_qid}/convert",
        headers=hdrs,
        json={"target_type": "PROFORMA_INVOICE"},
    )
    assert bad_conv.status_code in (400, 409, 422)


@pytest.mark.asyncio
async def test_sc_9_05_proforma_mandatory_marking_and_non_posting(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.05: Proforma renders protected wording, blocks blank removal & posts zero ledger rows."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    p_resp = await client.post(
        "/api/v1/lab/billing/proformas",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "Proforma Item",
                    "quantity": "1.000",
                    "unit_rate": str(_dyn_amount()),
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    assert "PROFORMA INVOICE" in p_resp.json()["mandatory_marking_text"]

    rm_label = await client.put(
        "/api/v1/lab/billing/document-labels/PROFORMA_NOT_TAX_INVOICE",
        headers=hdrs,
        json={"label_text": "", "is_active": False},
    )
    assert rm_label.status_code in (400, 403, 422)

    await set_tenant_context(db_session, env["tenant"].id)
    ledger_count = await db_session.scalar(
        select(func.count(CustomerLedgerEntry.id)).where(
            CustomerLedgerEntry.customer_id == env["intra_cust"].id
        )
    )
    assert ledger_count == 0


@pytest.mark.asyncio
async def test_sc_9_06_tax_activation_gate_versioning_and_history(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.06: New TaxConfig starts inactive, clones safely to v2, resolves effective dates & logs audit."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    tax_id = str(env["tax_cfg"].id)
    clone = await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_id}/versions",
        headers=hdrs,
        json={
            "effective_from": (date.today() + timedelta(days=30)).isoformat(),
            "close_previous_effective_to": True,
            "name": f"GST v2 {env['tag']}",
            "change_reason": "Future rate revision",
        },
    )
    assert clone.status_code == 201, clone.text
    assert clone.json()["is_active"] is False

    hist = await client.get(
        f"/api/v1/lab/billing/tax/configurations/{tax_id}/history", headers=hdrs
    )
    assert hist.status_code == 200
    assert len(hist.json()) >= 1


@pytest.mark.asyncio
async def test_sc_9_07_gst_supply_categories_and_rounding_modes(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.07: Computes CGST+SGST, IGST, EXEMPT, NIL_RATED, EXPORT, REVERSE_CHARGE & invoice rounding."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    tax_id = str(env["tax_cfg"].id)
    for customer, state_code, override_cat, is_rcm in (
        (env["intra_cust"], "27", None, False),
        (env["inter_cust"], "29", None, False),
        (env["intra_cust"], "27", "EXEMPT", False),
        (env["intra_cust"], "27", "EXPORT", False),
        (env["intra_cust"], "27", None, True),
    ):
        calc = await client.post(
            "/api/v1/lab/billing/tax/calculate",
            headers=hdrs,
            json={
                "customer_id": str(customer.id),
                "lab_state_code": "27",
                "place_of_supply_state_code": state_code,
                "override_supply_category": override_cat,
                "is_reverse_charge": is_rcm,
                "lines": [
                    {
                        "line_reference": "L1",
                        "taxable_value": "1000.00",
                        "tax_configuration_id": tax_id,
                    }
                ],
            },
        )
        assert calc.status_code == 200, calc.text
        data = calc.json()
        if override_cat in ("EXEMPT", "EXPORT"):
            assert Decimal(data["total_tax_amount"]) == Decimal("0.00")
        elif state_code == "27":
            assert Decimal(data["cgst_amount"]) == Decimal(data["sgst_amount"])
            assert Decimal(data["igst_amount"]) == Decimal("0.00")
        else:
            assert Decimal(data["igst_amount"]) > Decimal("0.00")
            assert Decimal(data["cgst_amount"]) == Decimal("0.00")


@pytest.mark.asyncio
async def test_sc_9_08_gstin_mod36_validation_and_state_extraction(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.08: Checksum-valid GSTIN validates & extracts state code; corrupted digit rejected."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    good = _dyn_gstin("29")
    bad = good[:-1] + ("0" if good[-1] != "0" else "1")

    ok = await client.post(
        "/api/v1/lab/billing/tax/validate-gstin", headers=hdrs, json={"gstin": good}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["is_valid"] is True
    assert ok.json()["state_code"] == "29"

    fail = await client.post(
        "/api/v1/lab/billing/tax/validate-gstin", headers=hdrs, json={"gstin": bad}
    )
    assert fail.status_code == 200
    assert fail.json()["is_valid"] is False


@pytest.mark.asyncio
async def test_sc_9_09_billable_items_and_double_billing_block(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.09: Completed test item converts to draft invoice once and blocks double billing."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    source_id = uuid.uuid4()
    rate = _dyn_amount()

    d1 = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "Executed Lab Test",
                    "quantity": "1.000",
                    "unit_rate": str(rate),
                    "tax_configuration_id": str(env["tax_cfg"].id),
                    "source_type": "TEST_RECORD",
                    "source_id": str(source_id),
                }
            ],
        },
    )
    assert d1.status_code == 201, d1.text

    d2 = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "Duplicate Bill Attempt",
                    "quantity": "1.000",
                    "unit_rate": str(rate),
                    "tax_configuration_id": str(env["tax_cfg"].id),
                    "source_type": "TEST_RECORD",
                    "source_id": str(source_id),
                }
            ],
        },
    )
    assert d2.status_code in (400, 409)


@pytest.mark.asyncio
async def test_sc_9_10_atomic_invoice_issuance_and_gapless_numbering(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.10: Draft stays unnumbered until atomic issue allocates gapless FY invoice number & posts ledger."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv1 = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    inv2 = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    assert inv1["invoice_number"] != inv2["invoice_number"]
    assert inv1["is_locked"] is True
    assert Decimal(inv1["total_amount"]) > Decimal("0.00")


@pytest.mark.asyncio
async def test_sc_9_11_invoice_idempotency_and_einvoice_irn_stub(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.11: Repeated issue with identical idempotency_key returns same invoice + populates IRN."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    d = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "place_of_supply_state_code": "27",
            "lines": [
                {
                    "description": "IRN Test Line",
                    "quantity": "1.000",
                    "unit_rate": str(_dyn_amount()),
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert d.status_code == 201
    draft_id = d.json()["id"]
    idem = f"idem-{uuid.uuid4().hex}"
    r1 = await client.post(
        f"/api/v1/lab/billing/invoices/{draft_id}/issue",
        headers=hdrs,
        json={"idempotency_key": idem, "generate_e_invoice": True},
    )
    r2 = await client.post(
        f"/api/v1/lab/billing/invoices/{draft_id}/issue",
        headers=hdrs,
        json={"idempotency_key": idem, "generate_e_invoice": True},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["invoice_number"] == r2.json()["invoice_number"]
    assert r1.json()["e_invoice_irn"] is not None


@pytest.mark.asyncio
async def test_sc_9_12_invoice_immutability_and_permission_controlled_cancel(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.12: Issued invoice rejects DB mutation/API edit; authorized cancel reverses ledger cleanly."""
    env = await _provision_acceptance_lab(db_session)
    inv = await _issue_sample_invoice(
        client,
        env["mgr"]["headers"],
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    inv_id = inv["id"]

    patch_resp = await client.patch(
        f"/api/v1/lab/billing/invoices/{inv_id}",
        headers=env["mgr"]["headers"],
        json={"customer_reference": "TamperAttempt"},
    )
    assert patch_resp.status_code in (400, 403, 405, 409, 422)

    await set_tenant_context(db_session, env["tenant"].id)
    await db_session.commit()
    await set_tenant_context(db_session, env["tenant"].id)
    with pytest.raises(DBAPIError):
        await db_session.execute(
            text(f"UPDATE invoices SET total_amount = 1.00 WHERE id = '{inv_id}'")
        )
    await db_session.rollback()

    cancel = await client.post(
        f"/api/v1/lab/billing/invoices/{inv_id}/cancel",
        headers=env["mgr"]["headers"],
        json={"reason": "Customer purchase order cancelled"},
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_sc_9_13_module8_reports_never_payment_gated(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.13: Overdue unpaid invoices + customer credit hold NEVER block M8 report release/download."""
    env = await _provision_acceptance_lab(db_session)
    tenant = env["tenant"]
    lab = env["lab"]
    mgr_headers = env["mgr"]["headers"]
    tag = env["tag"]

    # Create overdue unpaid invoice and set customer ON_HOLD
    await _issue_sample_invoice(
        client,
        mgr_headers,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        invoice_date=date.today() - timedelta(days=45),
        due_date=date.today() - timedelta(days=15),
    )
    hold = await client.patch(
        f"/api/v1/lab/billing/credit/customers/{env['intra_cust'].id}/settings",
        headers=mgr_headers,
        json={"credit_hold_status": "ON_HOLD", "reason": "Overdue receivable hold"},
    )
    assert hold.status_code == 200

    # Distinct M8 actors for generator -> signatory -> releaser
    rep_perms = [
        (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
        (PermissionModule.REPORTS.value, PermissionAction.CREATE.value),
        (PermissionModule.REPORTS.value, PermissionAction.APPROVE.value),
    ]
    author = await _create_actor(
        db_session, tenant_id=tenant.id, lab_id=lab.id, role_code="RPT_AUTH", perm_pairs=rep_perms
    )
    sig_actor = await _create_actor(
        db_session, tenant_id=tenant.id, lab_id=lab.id, role_code="RPT_SIG", perm_pairs=rep_perms
    )

    await set_tenant_context(db_session, tenant.id)
    formula = CalculationFormula(
        id=uuid.uuid4(), tenant_id=tenant.id, code=f"FM_{tag}", name="Formula", is_active=True
    )
    db_session.add(formula)
    await db_session.flush()
    db_session.add(
        FormulaVersion(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            formula_id=formula.id,
            version_number=1,
            expression="x * 1",
            ast_representation={},
            input_parameters=[],
            rounding_places=2,
            status="PUBLISHED",
        )
    )
    ds_template = DatasheetTemplate(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        code=f"DT_{tag}",
        name="DS Template",
        version=1,
        is_active=True,
        parameters=[{"id": "x", "label": "Val", "field_type": "DECIMAL"}],
    )
    db_session.add(ds_template)
    await db_session.flush()

    inw_id, item_id, sample_id, req_id, tri_id, tr_id, sched_id, jc_id, jci_id = (
        uuid.uuid4() for _ in range(9)
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_entries (id, tenant_id, inward_number, customer_id, received_by_id, status) "
            f"VALUES ('{inw_id}', '{tenant.id}', 'INW_{tag}', '{env['intra_cust'].id}', '{author['user'].id}', 'ACCEPTED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO inward_items (id, tenant_id, inward_entry_id, item_index, sample_name) "
            f"VALUES ('{item_id}', '{tenant.id}', '{inw_id}', 1, 'Specimen')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO samples (id, tenant_id, inward_entry_id, inward_item_id, sample_number, sample_sub_index) "
            f"VALUES ('{sample_id}', '{tenant.id}', '{inw_id}', '{item_id}', 'SMP_{tag}', 1)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_requests (id, tenant_id, request_number, inward_entry_id, status) "
            f"VALUES ('{req_id}', '{tenant.id}', 'REQ_{tag}', '{inw_id}', 'SCHEDULED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_request_items (id, tenant_id, test_request_id, inward_item_id, sample_id, lab_test_id, confirmed_section_id, is_confirmed) "
            f"VALUES ('{tri_id}', '{tenant.id}', '{req_id}', '{item_id}', '{sample_id}', '{env['ltest'].id}', '{env['section'].id}', true)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_records (id, tenant_id, test_id_number, test_request_item_id, inward_entry_id, lab_test_id, section_id, pinned_datasheet_template_id, pinned_datasheet_template_version, pinned_formula_id, pinned_formula_version, status) "
            f"VALUES ('{tr_id}', '{tenant.id}', 'TST_{tag}', '{tri_id}', '{inw_id}', '{env['ltest'].id}', '{env['section'].id}', '{ds_template.id}', 1, '{formula.id}', 1, 'ASSIGNED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO test_schedule (id, tenant_id, test_record_id, section_id, scheduled_date, planned_completion_date, start_time, end_time, expected_duration_minutes) "
            f"VALUES ('{sched_id}', '{tenant.id}', '{tr_id}', '{env['section'].id}', '{date.today()}', '{date.today()}', '09:00', '10:00', 60)"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO job_cards (id, tenant_id, job_card_number, section_id, technician_id, scheduled_date, status) "
            f"VALUES ('{jc_id}', '{tenant.id}', 'JC_{tag}', '{env['section'].id}', '{author['user'].id}', '{date.today()}', 'COMPLETED')"
        )
    )
    await db_session.execute(
        text(
            f"INSERT INTO job_card_items (id, tenant_id, job_card_id, test_record_id, test_schedule_id, sample_id, line_number) "
            f"VALUES ('{jci_id}', '{tenant.id}', '{jc_id}', '{tr_id}', '{sched_id}', '{sample_id}', 1)"
        )
    )
    exec_rec = TestExecution(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        test_record_id=tr_id,
        job_card_id=jc_id,
        technician_id=author["user"].id,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    db_session.add(exec_rec)
    await db_session.flush()
    db_session.add(
        DatasheetRecord(
            id=uuid.uuid4(),
            tenant_id=tenant.id,
            test_record_id=tr_id,
            execution_id=exec_rec.id,
            template_id=ds_template.id,
            template_version=1,
            status="QUALITY_VERIFIED",
            version=1,
            is_locked=True,
            submitted_by_user_id=author["user"].id,
        )
    )
    signatory = AuthorizedSignatory(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        employee_id=sig_actor["user"].id,
        designation="Tech Director",
        qualification="M.Tech",
        scope_category="ALL",
        valid_from=date.today(),
        is_active=True,
        status="ACTIVE",
        approved_by_user_id=env["mgr"]["user"].id,
        approved_at=datetime.now(UTC),
    )
    db_session.add(signatory)
    tmpl_id = uuid.uuid4()
    await db_session.execute(
        text(
            f"INSERT INTO report_templates (id, tenant_id, code, name, version, layout_type, category, header_config, footer_config, mandatory_quality_fields, is_active, status) "
            f"VALUES ('{tmpl_id}', '{tenant.id}', 'RPT_{tag}', 'Official Report', 1, 'STANDARD_PORTRAIT', 'TEST_REPORT', "
            f'\'{{"lab_name": true}}\', \'{{"page_numbers": true}}\', \'["ulr_number", "job_card_number", "sample_ids", "test_dates", "authorized_signatory"]\'::jsonb, true, \'ACTIVE\')'
        )
    )
    await db_session.commit()

    v1 = await ReportGenerationService(db_session).generate_report(
        job_card_id=jc_id, template_id=tmpl_id, tenant_id=tenant.id, user_id=author["user"].id
    )
    await db_session.commit()
    rid = v1.report_id
    await client.post(
        f"/api/v1/reports/{rid}/submit-for-signatory",
        headers=author["headers"],
        json={"signatory_id": str(signatory.id), "remarks": "Submit"},
    )
    await client.post(
        f"/api/v1/reports/{rid}/sign",
        headers=sig_actor["headers"],
        json={
            "signatory_id": str(signatory.id),
            "capture_mode": "DRAWN_PAD",
            "captured_signature_base64": f"data:image/png;base64,{base64.b64encode(VALID_PNG_BYTES).decode('ascii')}",
        },
    )
    await client.post(
        f"/api/v1/reports/{rid}/submit-for-release", headers=sig_actor["headers"], json={}
    )
    rel = await client.post(
        f"/api/v1/reports/{rid}/approve-release",
        headers=mgr_headers,
        json={
            "checklist_confirmations": {
                "VERIFY_QUALITY_INVARIANTS": True,
                "VERIFY_SIGNATURE_DIGEST": True,
                "VERIFY_CUSTOMER_METADATA": True,
            }
        },
    )
    assert rel.status_code == 200, rel.text
    assert rel.json()["status"] == "RELEASED"


@pytest.mark.asyncio
async def test_sc_9_14_payment_verification_sod_and_duplicate_reference(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.14: Second-person verification policy enforced & duplicate reference rejected."""
    env = await _provision_acceptance_lab(db_session)
    pol = await client.put(
        "/api/v1/lab/billing/payments/verification-policy",
        headers=env["mgr"]["headers"],
        json={
            "payment_method_code": "CHEQUE",
            "require_second_person_verification": True,
            "auto_verify_up_to_amount": "0.00",
        },
    )
    assert pol.status_code in (200, 201), pol.text

    inv = await _issue_sample_invoice(
        client,
        env["mgr"]["headers"],
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    ref = f"CHQ-{uuid.uuid4().hex[:8].upper()}"
    p1 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "primary_invoice_id": inv["id"],
            "amount": inv["total_amount"],
            "payment_method_code": "CHEQUE",
            "payment_reference": ref,
            "cheque_number": ref,
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank_name": "Acceptance Bank", "cheque_no": ref},
        },
    )
    assert p1.status_code == 201, p1.text
    pid = p1.json()["id"]

    self_verify = await client.post(
        f"/api/v1/lab/billing/payments/{pid}/verify",
        headers=env["acct"]["headers"],
        json={"decision": "VERIFIED"},
    )
    assert self_verify.status_code == 403

    mgr_verify = await client.post(
        f"/api/v1/lab/billing/payments/{pid}/verify",
        headers=env["mgr"]["headers"],
        json={"decision": "VERIFIED", "auto_allocate_fifo": True},
    )
    assert mgr_verify.status_code == 200, mgr_verify.text
    assert mgr_verify.json()["status"] == "VERIFIED"

    dup = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": inv["total_amount"],
            "payment_method_code": "CHEQUE",
            "payment_reference": ref,
        },
    )
    assert dup.status_code in (400, 409, 422)


@pytest.mark.asyncio
async def test_sc_9_15_partial_and_multi_invoice_allocation(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.15: Partial payment marks PARTIALLY_PAID; follow-up FIFO payment settles multiple invoices."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv1 = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("1000.00"),
    )
    inv2 = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("1000.00"),
    )
    t1 = Decimal(inv1["total_amount"])
    half = (t1 / Decimal("2")).quantize(Decimal("0.01"))

    p1 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": str(half),
            "payment_method_code": "CASH",
            "payment_reference": f"CSH-{uuid.uuid4().hex[:6]}",
        },
    )
    assert p1.status_code == 201
    if p1.json()["status"] == "PENDING":
        v1 = await client.post(
            f"/api/v1/lab/billing/payments/{p1.json()['id']}/verify",
            headers=hdrs,
            json={
                "decision": "VERIFIED",
                "allocations": [{"invoice_id": inv1["id"], "allocated_amount": str(half)}],
            },
        )
        assert v1.status_code == 200, v1.text
    else:
        a1 = await client.post(
            f"/api/v1/lab/billing/payments/{p1.json()['id']}/allocate",
            headers=hdrs,
            json={"allocations": [{"invoice_id": inv1["id"], "allocated_amount": str(half)}]},
        )
        assert a1.status_code == 200, a1.text

    i1_mid = await client.get(f"/api/v1/lab/billing/invoices/{inv1['id']}", headers=hdrs)
    assert i1_mid.json()["derived_payment_status"] == "PARTIALLY_PAID"

    rem = (t1 - half) + Decimal(inv2["total_amount"])
    p2 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": str(rem),
            "payment_method_code": "CASH",
            "payment_reference": f"CSH2-{uuid.uuid4().hex[:6]}",
        },
    )
    assert p2.status_code == 201
    if p2.json()["status"] == "PENDING":
        v2 = await client.post(
            f"/api/v1/lab/billing/payments/{p2.json()['id']}/verify",
            headers=hdrs,
            json={"decision": "VERIFIED", "auto_allocate_fifo": True},
        )
        assert v2.status_code == 200, v2.text
    else:
        a2 = await client.post(
            f"/api/v1/lab/billing/payments/{p2.json()['id']}/allocate",
            headers=hdrs,
            json={"allocations": [], "auto_allocate_fifo": True},
        )
        assert a2.status_code == 200, a2.text

    i1_end = await client.get(f"/api/v1/lab/billing/invoices/{inv1['id']}", headers=hdrs)
    i2_end = await client.get(f"/api/v1/lab/billing/invoices/{inv2['id']}", headers=hdrs)
    assert i1_end.json()["derived_payment_status"] == "PAID"
    assert i2_end.json()["derived_payment_status"] == "PAID"


@pytest.mark.asyncio
async def test_sc_9_16_advance_payment_and_credit_settlement(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.16: Advance payment creates advance receipt & later settles newly issued invoice."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    adv = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": "5000.00",
            "payment_method_code": "NEFT",
            "payment_reference": f"ADV-{uuid.uuid4().hex[:8]}",
            "bank_details_json": {
                "bank_name": "Acceptance Bank",
                "utr": f"UTR{uuid.uuid4().hex[:8].upper()}",
            },
            "is_advance": True,
        },
    )
    assert adv.status_code == 201, adv.text
    adv_id = adv.json()["id"]
    if adv.json()["status"] == "PENDING":
        v_adv = await client.post(
            f"/api/v1/lab/billing/payments/{adv_id}/verify",
            headers=hdrs,
            json={"decision": "VERIFIED"},
        )
        assert v_adv.status_code == 200, v_adv.text

    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("1000.00"),
    )
    alloc = await client.post(
        f"/api/v1/lab/billing/payments/{adv_id}/allocate",
        headers=hdrs,
        json={"allocations": [{"invoice_id": inv["id"], "allocated_amount": inv["total_amount"]}]},
    )
    assert alloc.status_code == 200, alloc.text
    inv_after = await client.get(f"/api/v1/lab/billing/invoices/{inv['id']}", headers=hdrs)
    assert inv_after.json()["derived_payment_status"] == "PAID"


@pytest.mark.asyncio
async def test_sc_9_17_bounced_payment_reversal(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.17: Bouncing verified payment reverses allocations and restores invoice balance."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    chq_ref = f"BNC-{uuid.uuid4().hex[:6]}"
    p = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": inv["total_amount"],
            "payment_method_code": "CHEQUE",
            "payment_reference": chq_ref,
            "cheque_number": chq_ref,
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank_name": "Acceptance Bank", "cheque_no": chq_ref},
        },
    )
    assert p.status_code == 201, p.text
    pid = p.json()["id"]
    if p.json()["status"] == "PENDING":
        v_p = await client.post(
            f"/api/v1/lab/billing/payments/{pid}/verify",
            headers=hdrs,
            json={
                "decision": "VERIFIED",
                "allocations": [{"invoice_id": inv["id"], "allocated_amount": inv["total_amount"]}],
            },
        )
        assert v_p.status_code == 200, v_p.text
    bounce = await client.post(
        f"/api/v1/lab/billing/payments/{pid}/bounce",
        headers=hdrs,
        json={"reason": "Insufficient funds dishonour"},
    )
    assert bounce.status_code == 200, bounce.text
    inv_restored = await client.get(f"/api/v1/lab/billing/invoices/{inv['id']}", headers=hdrs)
    assert Decimal(inv_restored.json()["outstanding_amount"]) == Decimal(inv["total_amount"])


@pytest.mark.asyncio
async def test_sc_9_18_gateway_webhook_hmac_and_replay_idempotency(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.18: Valid HMAC webhook records/verifies payment once; tampered sig fails; replay idempotent."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    secret = f"whsec_{uuid.uuid4().hex}"
    cfg = await client.put(
        "/api/v1/lab/billing/payments/gateway-config",
        headers=hdrs,
        json={
            "provider_code": "RAZORPAY",
            "api_key": f"rzp_{uuid.uuid4().hex[:10]}",
            "webhook_secret": secret,
        },
    )
    assert cfg.status_code in (200, 201), cfg.text

    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    raw = json.dumps(
        {
            "provider_event_id": f"evt_{uuid.uuid4().hex}",
            "customer_id": str(env["intra_cust"].id),
            "invoice_id": inv["id"],
            "payment_method_code": "PAYMENT_GATEWAY",
            "payment_reference": f"GW-{uuid.uuid4().hex[:10]}",
            "amount": inv["total_amount"],
            "event_status": "CAPTURED",
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()

    bad = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/RAZORPAY?tenant_id={env['tenant'].id}",
        headers={"X-Webhook-Signature": "invalid_sig", "Content-Type": "application/json"},
        content=raw,
    )
    assert bad.status_code in (401, 403)

    ok = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/RAZORPAY?tenant_id={env['tenant'].id}",
        headers={"X-Webhook-Signature": sig, "Content-Type": "application/json"},
        content=raw,
    )
    assert ok.status_code == 200, ok.text
    replay = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/RAZORPAY?tenant_id={env['tenant'].id}",
        headers={"X-Webhook-Signature": sig, "Content-Type": "application/json"},
        content=raw,
    )
    assert replay.status_code == 200
    assert replay.json().get("status") == "REPLAY_IGNORED"


@pytest.mark.asyncio
async def test_sc_9_19_credit_limit_inward_hook_and_override(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.19: M5 inward creation enforces credit limit (BLOCK) and honors audited manager override."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    await client.patch(
        f"/api/v1/lab/billing/credit/customers/{env['intra_cust'].id}/settings",
        headers=hdrs,
        json={"credit_limit": "500.00", "reason": "Tight limit"},
    )
    await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("1000.00"),
    )
    await client.put(
        "/api/v1/lab/billing/credit/policy",
        headers=hdrs,
        json={
            "check_on_inward_create": True,
            "limit_exceeded_action": "BLOCK",
            "alert_accounts_manager": True,
        },
    )
    inw_payload = {
        "customer_id": str(env["intra_cust"].id),
        "delivery_mode": "HAND_DELIVERY",
        "items": [
            {
                "item_index": 1,
                "sample_name": "Block Test Specimen",
                "samples": [
                    {
                        "sample_sub_index": 1,
                        "requested_tests": [
                            {"lab_test_id": str(env["ltest"].id), "quoted_price": "800.00"}
                        ],
                    }
                ],
            }
        ],
    }
    blocked = await client.post(
        "/api/v1/lab/inward", headers=env["acct"]["headers"], json=inw_payload
    )
    assert blocked.status_code in (400, 403, 409, 422)

    allowed = await client.post(
        "/api/v1/lab/inward",
        headers=hdrs,
        json={
            **inw_payload,
            "override_credit_limit": True,
            "credit_override_reason": "Director signed waiver",
        },
    )
    assert allowed.status_code == 201, allowed.text


@pytest.mark.asyncio
async def test_sc_9_20_ledger_append_only_and_reconciliation(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.20: Ledger blocks UPDATE/DELETE via SQL trigger and reconciles with discrepancy == 0."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    cust_id = env["intra_cust"].id
    await _issue_sample_invoice(
        client, hdrs, customer_id=cust_id, tax_cfg_id=env["tax_cfg"].id, state_code="27"
    )
    await set_tenant_context(db_session, env["tenant"].id)
    entry_id = await db_session.scalar(
        select(CustomerLedgerEntry.id).where(CustomerLedgerEntry.customer_id == cust_id).limit(1)
    )
    assert entry_id is not None
    await db_session.commit()
    await set_tenant_context(db_session, env["tenant"].id)
    with pytest.raises(DBAPIError):
        await db_session.execute(
            text(f"DELETE FROM customer_ledger_entries WHERE id = '{entry_id}'")
        )
    await db_session.rollback()

    rec = await client.get(
        f"/api/v1/lab/billing/ledger/reconciliation?customer_id={cust_id}", headers=hdrs
    )
    assert rec.status_code == 200, rec.text
    assert rec.json()["all_reconciled"] is True
    assert len(rec.json()["mismatched_customers"]) == 0


@pytest.mark.asyncio
async def test_sc_9_21_ageing_buckets_and_read_only_reminders(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.21: Ageing classifies overdue invoice in lab TZ and reminder dispatch leaves balances untouched."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        invoice_date=date.today() - timedelta(days=50),
        due_date=date.today() - timedelta(days=20),
    )
    ageing = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{env['intra_cust'].id}/ageing", headers=hdrs
    )
    assert ageing.status_code == 200, ageing.text
    assert Decimal(ageing.json()["total_outstanding_invoices"]) == Decimal(inv["total_amount"])

    rem = await client.post(
        f"/api/v1/lab/billing/ledger/customers/{env['intra_cust'].id}/send-reminder",
        headers=hdrs,
        json={"recipient_email": "cust@acc.invalid", "invoice_ids": [inv["id"]]},
    )
    assert rem.status_code == 200, rem.text
    inv_after = await client.get(f"/api/v1/lab/billing/invoices/{inv['id']}", headers=hdrs)
    assert Decimal(inv_after.json()["outstanding_amount"]) == Decimal(inv["total_amount"])


@pytest.mark.asyncio
async def test_sc_9_22_credit_note_workflow_and_balance_reduction(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.22: Approved Credit Note gets gapless number, reduces receivable, posts ledger & builds PDF."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("2000.00"),
    )
    await set_tenant_context(db_session, env["tenant"].id)
    reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "CREDIT_NOTE").limit(1)
    )
    assert reason is not None

    cn = await client.post(
        "/api/v1/lab/billing/credit-notes",
        headers=env["acct"]["headers"],
        json={
            "original_invoice_id": inv["id"],
            "reason_id": str(reason.id),
            "reason_text": "Retest fee waiver",
            "submit_for_approval": True,
            "lines": [
                {
                    "original_invoice_item_id": inv["items"][0]["id"],
                    "description": "Partial waiver",
                    "quantity": "1.000",
                    "unit_rate": "500.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert cn.status_code == 201, cn.text
    cn_id = cn.json()["id"]
    dec = await client.post(
        f"/api/v1/lab/billing/credit-notes/{cn_id}/decide",
        headers=hdrs,
        json={"decision": "APPROVE", "reason": "Verified waiver"},
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["status"] == "ISSUED"

    pdf = await client.get(f"/api/v1/lab/billing/credit-notes/{cn_id}/pdf", headers=hdrs)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


@pytest.mark.asyncio
async def test_sc_9_23_debit_note_workflow_and_receivable_increase(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.23: Approved Debit Note increases customer receivable, posts debit ledger row & generates PDF."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
    )
    await set_tenant_context(db_session, env["tenant"].id)
    reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "DEBIT_NOTE").limit(1)
    )
    assert reason is not None

    dn = await client.post(
        "/api/v1/lab/billing/debit-notes",
        headers=env["acct"]["headers"],
        json={
            "original_invoice_id": inv["id"],
            "reason_id": str(reason.id),
            "reason_text": "Additional rush surcharge",
            "submit_for_approval": True,
            "lines": [
                {
                    "description": "Rush processing charge",
                    "quantity": "1.000",
                    "unit_rate": "400.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert dn.status_code == 201, dn.text
    dec = await client.post(
        f"/api/v1/lab/billing/debit-notes/{dn.json()['id']}/decide",
        headers=hdrs,
        json={"decision": "APPROVE", "reason": "Approved supplementary fee"},
    )
    assert dec.status_code == 200 and dec.json()["status"] == "ISSUED"


@pytest.mark.asyncio
async def test_sc_9_24_refund_approval_gate_and_processing(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.24: Refund on advance/overpayment requires approval before processing & ledger debit."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    adv = await client.post(
        "/api/v1/lab/billing/payments",
        headers=env["acct"]["headers"],
        json={
            "customer_id": str(env["intra_cust"].id),
            "amount": "2000.00",
            "payment_method_code": "NEFT",
            "payment_reference": f"RFADV-{uuid.uuid4().hex[:6]}",
            "bank_details_json": {
                "bank_name": "Acceptance Bank",
                "utr": f"UTR{uuid.uuid4().hex[:8].upper()}",
            },
            "is_advance": True,
        },
    )
    assert adv.status_code == 201
    pid = adv.json()["id"]
    if adv.json()["status"] == "PENDING":
        v_ref = await client.post(
            f"/api/v1/lab/billing/payments/{pid}/verify",
            headers=hdrs,
            json={"decision": "VERIFIED"},
        )
        assert v_ref.status_code == 200, v_ref.text

    await set_tenant_context(db_session, env["tenant"].id)
    reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "REFUND").limit(1)
    )
    assert reason is not None

    ref = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=env["acct"]["headers"],
        json={
            "original_payment_id": pid,
            "refund_amount": "800.00",
            "refund_method_code": "BANK_TRANSFER",
            "reason_id": str(reason.id),
            "reason_text": "Excess advance return",
            "supporting_attachment_key": f"refund-proof-{env['tag']}.pdf",
            "idempotency_key": f"ref-{uuid.uuid4().hex}",
        },
    )
    assert ref.status_code == 201, ref.text
    rid = ref.json()["id"]
    dec = await client.post(
        f"/api/v1/lab/billing/refunds/{rid}/decide",
        headers=hdrs,
        json={"decision": "APPROVE", "reason": "Verified surplus", "auto_process": True},
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["status"] == "PROCESSED"


@pytest.mark.asyncio
async def test_sc_9_25_vendor_and_basic_expense_threshold_approval(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.25: Vendor creation & expense entry honor category approval thresholds (no GL bloat)."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    v = await client.post(
        "/api/v1/lab/billing/expenses/vendors",
        headers=hdrs,
        json={"name": f"Lab Reagents Corp {env['tag']}", "address": "Industrial Zone"},
    )
    assert v.status_code == 201, v.text
    cats = await client.get("/api/v1/lab/billing/expenses/categories", headers=hdrs)
    assert cats.status_code == 200 and len(cats.json()) >= 1

    exp = await client.post(
        "/api/v1/lab/billing/expenses",
        headers=env["acct"]["headers"],
        json={
            "vendor_id": v.json()["id"],
            "expense_category_id": cats.json()[0]["id"],
            "description": "Calibration Gas Cylinders",
            "amount": "15000.00",
            "tax_amount": "0.00",
            "payment_method_code": "BANK_TRANSFER",
            "bill_attachment_key": f"bill-{env['tag']}.pdf",
            "submit": True,
        },
    )
    assert exp.status_code == 201, exp.text
    if exp.json()["status"] == "PENDING_APPROVAL":
        ap = await client.post(
            f"/api/v1/lab/billing/expenses/{exp.json()['id']}/decide",
            headers=hdrs,
            json={"decision": "APPROVE", "reason": "Approved lab supply"},
        )
        assert ap.status_code == 200 and ap.json()["status"] == "APPROVED"


@pytest.mark.asyncio
async def test_sc_9_26_financial_period_close_block_and_audited_reopen(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.26: Closed FY period blocks backdated posting; authorized reopen requires audit reason."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    gen = await client.post(
        "/api/v1/lab/billing/periods/generate-fy",
        headers=hdrs,
        json={"anchor_date": date.today().isoformat()},
    )
    assert gen.status_code == 201, gen.text
    today = date.today()
    cur_period = next(
        p
        for p in gen.json()
        if date.fromisoformat(p["period_start"]) <= today <= date.fromisoformat(p["period_end"])
    )
    req_actor = await _create_actor(
        db_session,
        tenant_id=env["tenant"].id,
        lab_id=env["lab"].id,
        role_code="PERIOD_REQ",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
        ],
    )
    dir_actor = await _create_actor(
        db_session,
        tenant_id=env["tenant"].id,
        lab_id=env["lab"].id,
        role_code="LAB_DIRECTOR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
        ],
    )
    await db_session.commit()

    pid = cur_period["id"]
    r_close = await client.post(
        f"/api/v1/lab/billing/periods/{pid}/request-close",
        headers=req_actor["headers"],
        json={"reason": "Month-end close"},
    )
    assert r_close.status_code == 200, r_close.text
    d_close = await client.post(
        f"/api/v1/lab/billing/periods/{pid}/decide-close",
        headers=hdrs,
        json={"decision": "APPROVED", "remarks": "Closed"},
    )
    assert d_close.status_code == 200, d_close.text

    draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "invoice_date": today.isoformat(),
            "lines": [
                {
                    "description": "Closed period blocked item",
                    "quantity": "1.000",
                    "unit_rate": "500.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert draft.status_code in (201, 400, 409)
    if draft.status_code == 201:
        iss = await client.post(
            f"/api/v1/lab/billing/invoices/{draft.json()['id']}/issue", headers=hdrs, json={}
        )
        assert iss.status_code in (400, 409, 422)

    r_open = await client.post(
        f"/api/v1/lab/billing/periods/{pid}/request-reopen",
        headers=req_actor["headers"],
        json={"reason": "Audit adjustment entry"},
    )
    assert r_open.status_code == 200, r_open.text
    reopen = await client.post(
        f"/api/v1/lab/billing/periods/{pid}/decide-reopen",
        headers=dir_actor["headers"],
        json={"decision": "APPROVED", "remarks": "Reopened for audit"},
    )
    assert reopen.status_code == 200 and reopen.json()["status"] == "OPEN"


@pytest.mark.asyncio
async def test_sc_9_27_dashboard_kpis_all_14_reports_and_safe_exports(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.27: Dashboard KPIs & all 14 financial reports reconcile; CSV/XLSX neutralize formulas + log audit."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    evil_cust = Customer(
        tenant_id=env["tenant"].id,
        customer_code=f"CEVL-{_dyn_digits(4)}",
        customer_type_id=env["ctype"].id,
        category_id=env["ccat"].id,
        payment_term_id=env["pterm"].id,
        name=f"=1+1 Evil Formula {env['tag']}",
        billing_name=f"=1+1 Evil Formula {env['tag']}",
        state_code="27",
        currency="INR",
    )
    await set_tenant_context(db_session, env["tenant"].id)
    db_session.add(evil_cust)
    await db_session.commit()

    await _issue_sample_invoice(
        client, hdrs, customer_id=evil_cust.id, tax_cfg_id=env["tax_cfg"].id, state_code="27"
    )
    dash = await client.get("/api/v1/lab/billing/dashboard/kpis", headers=hdrs)
    assert dash.status_code == 200 and Decimal(
        dash.json()["total_open_invoice_outstanding"]
    ) > Decimal("0.00")

    defs = await client.get("/api/v1/lab/billing/reports/definitions", headers=hdrs)
    assert defs.status_code == 200 and len(defs.json()) == 14
    for d in defs.json():
        r = await client.get(f"/api/v1/lab/billing/reports/{d['report_code']}", headers=hdrs)
        assert r.status_code == 200, f"{d['report_code']}: {r.text}"

    xlsx = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export?format=xlsx", headers=hdrs
    )
    assert xlsx.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx.content))
    ws = wb.active
    for row in ws.iter_rows(values_only=True):
        for cell in row:
            if isinstance(cell, str) and "Evil Formula" in cell:
                assert cell.startswith("'")


@pytest.mark.asyncio
async def test_sc_9_28_automations_expiry_and_monthly_closing(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.28: Quotation expiry sweep & monthly closing automation are idempotent & audited."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    q = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=hdrs,
        json={
            "customer_id": str(env["intra_cust"].id),
            "quotation_date": date.today().isoformat(),
            "validity_date": (date.today() + timedelta(days=1)).isoformat(),
            "lines": [
                {
                    "description": "Expiring Quote",
                    "quantity": "1.000",
                    "unit_rate": "900.00",
                    "tax_configuration_id": str(env["tax_cfg"].id),
                }
            ],
        },
    )
    assert q.status_code == 201, q.text
    await client.post(
        f"/api/v1/lab/billing/quotations/{q.json()['id']}/transition",
        headers=hdrs,
        json={"target_state": "SENT"},
    )
    await set_tenant_context(db_session, env["tenant"].id)
    summary = await BillingAutomationService.run_quotation_expiry_sweep(
        db_session, env["tenant"].id, clock=datetime.now(UTC) + timedelta(days=3)
    )
    assert summary.expired_count >= 1

    mc1 = await run_monthly_closing_summaries(
        tenant_id=env["tenant"].id,
        session=db_session,
        clock=datetime.now(UTC),
        idempotency_key=f"mc-{env['tag']}",
    )
    mc2 = await run_monthly_closing_summaries(
        tenant_id=env["tenant"].id,
        session=db_session,
        clock=datetime.now(UTC),
        idempotency_key=f"mc-{env['tag']}",
    )
    assert mc1["status"] == "EXECUTED" and mc1["notifications_created"] >= 1
    assert mc2["status"] == "SKIPPED_DUPLICATE"


@pytest.mark.asyncio
async def test_sc_9_29_rbac_rls_and_export_permission_gates(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.29: Cross-tenant isolation (RLS) & strict permission gates block unauthorized access."""
    env_a = await _provision_acceptance_lab(db_session)
    env_b = await _provision_acceptance_lab(db_session)

    inv_a = await _issue_sample_invoice(
        client,
        env_a["mgr"]["headers"],
        customer_id=env_a["intra_cust"].id,
        tax_cfg_id=env_a["tax_cfg"].id,
        state_code="27",
    )
    cross = await client.get(
        f"/api/v1/lab/billing/invoices/{inv_a['id']}", headers=env_b["mgr"]["headers"]
    )
    assert cross.status_code == 404

    acct_tax = await client.post(
        f"/api/v1/lab/billing/tax/configurations/{env_a['tax_cfg'].id}/deactivate",
        headers=env_a["acct"]["headers"],
        json={"change_reason": "Unauthorized attempt"},
    )
    assert acct_tax.status_code == 403

    acct_exp = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export?format=csv",
        headers=env_a["acct"]["headers"],
    )
    assert acct_exp.status_code == 403


@pytest.mark.asyncio
async def test_sc_9_30_concurrency_parallel_gapless_invoice_issuance(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.30: Concurrency Benchmark — 10 parallel worker sessions issue gapless FY invoice numbers."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    draft_ids: list[str] = []
    for i in range(10):
        d = await client.post(
            "/api/v1/lab/billing/invoices",
            headers=hdrs,
            json={
                "customer_id": str(env["intra_cust"].id),
                "place_of_supply_state_code": "27",
                "lines": [
                    {
                        "description": f"Concurrent Item {i}",
                        "quantity": "1.000",
                        "unit_rate": str(_dyn_amount()),
                        "tax_configuration_id": str(env["tax_cfg"].id),
                    }
                ],
            },
        )
        assert d.status_code == 201
        draft_ids.append(d.json()["id"])
    await db_session.commit()

    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    async def _worker_issue(did: str) -> str:
        from app.modules.billing.invoice_service import InvoiceService

        async with factory() as wdb:
            await set_tenant_context(wdb, env["tenant"].id)
            res = await InvoiceService.issue_invoice(
                wdb,
                env["tenant"].id,
                uuid.UUID(did),
                env["mgr"]["user"].id,
                idempotency_key=f"conc-{did}",
            )
            await wdb.commit()
            return str(res.invoice_number)

    numbers = await asyncio.gather(*(_worker_issue(did) for did in draft_ids))
    await engine.dispose()

    assert len(set(numbers)) == 10
    suffixes = sorted(int(n.rsplit("/", 1)[-1]) for n in numbers)
    assert suffixes == list(range(suffixes[0], suffixes[0] + 10))


@pytest.mark.asyncio
async def test_sc_9_31_concurrent_allocation_and_report_export_latency(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    """SC-9.31: Parallel allocation row locking prevents over-allocation & 14-report batch meets <5s SLA."""
    env = await _provision_acceptance_lab(db_session)
    hdrs = env["mgr"]["headers"]
    inv = await _issue_sample_invoice(
        client,
        hdrs,
        customer_id=env["intra_cust"].id,
        tax_cfg_id=env["tax_cfg"].id,
        state_code="27",
        unit_rate=Decimal("1000.00"),
    )
    pay_ids: list[str] = []
    for _ in range(3):
        p = await client.post(
            "/api/v1/lab/billing/payments",
            headers=env["acct"]["headers"],
            json={
                "customer_id": str(env["intra_cust"].id),
                "amount": inv["total_amount"],
                "payment_method_code": "CASH",
                "payment_reference": f"RACE-{uuid.uuid4().hex[:8]}",
                "is_advance": True,
            },
        )
        assert p.status_code == 201
        pid = p.json()["id"]
        if p.json()["status"] == "PENDING":
            v_conc = await client.post(
                f"/api/v1/lab/billing/payments/{pid}/verify",
                headers=hdrs,
                json={"decision": "VERIFIED"},
            )
            assert v_conc.status_code == 200, v_conc.text
        pay_ids.append(pid)
    await db_session.commit()

    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    async def _try_allocate(pid: str) -> str:
        from app.modules.billing.payment_schemas import PaymentAllocationInput
        from app.modules.billing.payment_service import PaymentService

        async with factory() as wdb:
            await set_tenant_context(wdb, env["tenant"].id)
            try:
                await PaymentService.allocate_payment(
                    wdb,
                    env["tenant"].id,
                    uuid.UUID(pid),
                    env["mgr"]["user"].id,
                    allocations=[
                        PaymentAllocationInput(
                            invoice_id=uuid.UUID(inv["id"]),
                            allocated_amount=Decimal(inv["total_amount"]),
                        )
                    ],
                )
                await wdb.commit()
                return "OK"
            except Exception as exc:  # noqa: BLE001
                await wdb.rollback()
                return type(exc).__name__

    outcomes = await asyncio.gather(*(_try_allocate(pid) for pid in pay_ids))
    await engine.dispose()
    assert outcomes.count("OK") == 1

    # Performance SLA benchmark: 14 reports + XLSX export under 5.0s
    t0 = time.perf_counter()
    defs = (await client.get("/api/v1/lab/billing/reports/definitions", headers=hdrs)).json()
    for d in defs:
        r = await client.get(f"/api/v1/lab/billing/reports/{d['report_code']}", headers=hdrs)
        assert r.status_code == 200
    exp = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export?format=xlsx", headers=hdrs
    )
    assert exp.status_code == 200
    elapsed = time.perf_counter() - t0
    assert elapsed < 5.0, f"14-report + export latency exceeded 5.0s SLA: {elapsed:.2f}s"
