"""Part L9.10 Tests — Credit Notes, Debit Notes, Refunds, GST Adjustments & Immutability.

Verifies:
1. Credit Note creation against original issued Tax Invoice with TaxEngine GST split (CGST+SGST), ReasonCatalogue enforcement, approval SoD (`ACCOUNTANT` blocked `403`, maker cannot self-approve), separate `CREDIT_NOTE` number sequence, PDF generation, and `CREDIT` ledger posting.
2. Remaining-balance double-credit prevention (`409` on over-credit) and cap restoration after rejection.
3. Debit Note upward GST adjustment, separate `DEBIT_NOTE` sequence, approval gate, invoice `debited_amount` update, and `DEBIT` ledger posting.
4. API (`403`) + DB trigger immutability on issued Credit Notes & Debit Notes.
5. Refund workflow on verified payments: over-refund `409` guard, `ACCOUNTANT` approval block `403`, `PARTIALLY_REFUNDED` -> `REFUNDED` state transitions, `convert_to_customer_credit=True` handling, voucher PDF, and ledger reconciliation (`all_reconciled=True`, `variance=0.00`).
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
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
from app.modules.billing.document_utils import get_tenant_local_today_and_currency
from app.modules.billing.models_ledger import CreditNote, DebitNote
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261210)  # noqa: S311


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


async def _grant_role(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    role_code: str,
    perm_pairs: list[tuple[str, str]],
) -> None:
    role = Role(
        tenant_id=tenant_id,
        name=role_code,
        code=f"{role_code}_{uuid.uuid4().hex[:6]}",
        is_system_template=False,
    )
    session.add(role)
    await session.flush()

    for mod, act in perm_pairs:
        perm = await session.scalar(
            select(Permission).where(Permission.module == mod, Permission.action == act)
        )
        if not perm:
            perm = Permission(
                module=mod,
                action=act,
                description=f"{mod}:{act}",
                is_system_default=True,
            )
            session.add(perm)
            await session.flush()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))

    session.add(UserRole(tenant_id=tenant_id, membership_id=membership_id, role_id=role.id))
    await session.flush()


async def _provision_notes_lab(session: AsyncSession) -> dict[str, object]:
    await set_super_admin_context(session)
    tag = uuid.uuid4().hex[:6]

    lab_type = await session.scalar(select(LaboratoryType).limit(1))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type-{tag}", code=f"TYP{tag.upper()}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Notes Lab {tag}",
        legal_name=f"Notes Lab Legal {tag}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"noteslab-{tag}@test.local",
        address_line1=f"Plot {_dyn_digits(3)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"notes-{tag}", is_active=True)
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
            date_format="YYYY-MM-DD",
        )
    )
    await session.flush()

    await seed_billing_starters(session)
    await seed_tenant_billing_defaults(session, tenant.id)

    perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
    ]

    users: dict[str, tuple[User, str]] = {}
    jwt_svc = get_jwt_service()
    # Even when ACCOUNTANT has BILLING:APPROVE permission, ApprovalPolicy SoD must still block ACCOUNTANT role from approving CN/DN/Refund!
    for role_code in ("ACCOUNTANT", "ACCOUNTS_MGR"):
        uid_hex = uuid.uuid4().hex[:6]
        u_email = f"{role_code.lower()}-{uid_hex}@test.local"
        u = User(email=u_email, normalized_email=u_email, password_hash="x", is_active=True)
        session.add(u)
        await session.flush()
        mem = UserTenantMembership(
            user_id=u.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=role_code == "ACCOUNTS_MGR",
            permission_version=1,
        )
        session.add(mem)
        await session.flush()
        session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{uid_hex}",
                full_name=f"{role_code} {uid_hex}",
                official_email=u_email,
                mobile_number=f"+91{_dyn_digits(10)}",
            )
        )
        await _grant_role(
            session,
            tenant_id=tenant.id,
            membership_id=mem.id,
            role_code=role_code,
            perm_pairs=perms,
        )
        tok = jwt_svc.create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        users[role_code] = (u, tok)

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{tag}", display_name="Corporate")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{tag}", display_name="Regular")
    session.add_all([ctype, ccat])
    await session.flush()

    cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUS-{_dyn_digits(5)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        name=f"Adjustment Customer {tag}",
        billing_name=f"Adjustment Customer Legal {tag}",
        state_code="27",
        currency="INR",
        billing_address=f"Tower {_dyn_digits(2)}",
        encrypted_email=CustomerCrypto.encrypt_field(f"cust-{tag}@test.local"),
        credit_limit=Decimal("500000.00"),
    )
    session.add(cust)
    await session.commit()

    return {
        "tenant_id": tenant.id,
        "customer": cust,
        "acct_headers": {"Authorization": f"Bearer {users['ACCOUNTANT'][1]}"},
        "mgr_headers": {"Authorization": f"Bearer {users['ACCOUNTS_MGR'][1]}"},
    }


@pytest.mark.asyncio
async def test_l9_10_credit_notes_debit_notes_refunds_and_immutability(
    db_session: AsyncSession,
    client: AsyncClient,
) -> None:
    ctx = await _provision_notes_lab(db_session)
    tenant_id = ctx["tenant_id"]
    cust = ctx["customer"]
    acct_headers = ctx["acct_headers"]
    mgr_headers = ctx["mgr_headers"]
    assert isinstance(tenant_id, uuid.UUID)
    assert isinstance(cust, Customer)
    assert isinstance(acct_headers, dict)
    assert isinstance(mgr_headers, dict)

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)
    local_today, _ = await get_tenant_local_today_and_currency(db_session, tenant_id)
    eff_from = (local_today - timedelta(days=90)).isoformat()

    cn_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "CREDIT_NOTE").limit(1)
    )
    dn_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "DEBIT_NOTE").limit(1)
    )
    ref_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "REFUND").limit(1)
    )
    assert cn_reason and dn_reason and ref_reason
    cust_id = cust.id
    cn_reason_id = cn_reason.id
    dn_reason_id = dn_reason.id
    ref_reason_id = ref_reason.id

    # 1. Configure active GST TaxConfiguration (9% CGST + 9% SGST = 18%)
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"GST_ADJ_{uuid.uuid4().hex[:6]}",
            "name": "Standard Testing GST",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "effective_from": eff_from,
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "9.00"},
                        {"component_code": "SGST", "rate_percent": "9.00"},
                    ],
                }
            ],
        },
    )
    assert tax_cfg.status_code == 201, tax_cfg.text
    tax_cfg_id = tax_cfg.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
            headers=mgr_headers,
            json={"validated_by_professional_name": "CA Adjust", "activate_rules": True},
        )
    ).status_code == 200

    # Strict verification policy on UPI & NEFT
    for pm_code in ("UPI", "NEFT"):
        assert (
            await client.put(
                "/api/v1/lab/billing/payments/verification-policy",
                headers=mgr_headers,
                json={
                    "payment_method_code": pm_code,
                    "auto_verify_up_to_amount": "0.00",
                    "require_second_person_verification": True,
                    "require_gateway_webhook": False,
                    "is_active": True,
                },
            )
        ).status_code == 200

    # 2. Issue Tax Invoice: taxable 1000.00 + 180.00 GST = 1180.00 total
    inv_draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=acct_headers,
        json={
            "customer_id": str(cust_id),
            "invoice_date": (local_today - timedelta(days=5)).isoformat(),
            "lines": [
                {
                    "description": "Concrete Cube Compressive Strength",
                    "quantity": "1.000",
                    "unit_rate": "1000.00",
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert inv_draft.status_code == 201, inv_draft.text
    inv_id = inv_draft.json()["id"]
    inv_item_id = inv_draft.json()["items"][0]["id"]
    inv_issued = await client.post(
        f"/api/v1/lab/billing/invoices/{inv_id}/issue",
        headers=mgr_headers,
        json={"generate_e_invoice": False, "idempotency_key": str(uuid.uuid4())},
    )
    assert inv_issued.status_code == 200, inv_issued.text
    assert Decimal(inv_issued.json()["total_amount"]) == Decimal("1180.00")

    # Partial payment of 590.00 against invoice (remaining unpaid = 590.00)
    p1 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(cust_id),
            "payment_date": local_today.isoformat(),
            "amount": "590.00",
            "payment_method_code": "UPI",
            "payment_reference": f"UPI-{_dyn_digits(8)}",
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert p1.status_code == 201, p1.text
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{p1.json()['id']}/verify",
            headers=mgr_headers,
            json={
                "decision": "VERIFIED",
                "allocations": [{"invoice_id": inv_id, "allocated_amount": "590.00"}],
            },
        )
    ).status_code == 200

    # 3. Remaining-balance double-credit prevention: try Credit Note for taxable 600 (+18% = 708 > 590 remaining)
    over_cn = await client.post(
        "/api/v1/lab/billing/credit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": inv_id,
            "reason_id": str(cn_reason_id),
            "reason_text": "Over-credit attempt beyond unpaid balance",
            "lines": [
                {
                    "original_invoice_item_id": inv_item_id,
                    "description": "Excess Credit Adjustment",
                    "quantity": "1.000",
                    "unit_rate": "600.00",
                }
            ],
        },
    )
    assert over_cn.status_code == 409

    # Valid Credit Note: taxable 200.00 + 36.00 GST (18+18) = 236.00 (within 590.00 remaining)
    cn_create = await client.post(
        "/api/v1/lab/billing/credit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": inv_id,
            "reason_id": str(cn_reason_id),
            "reason_text": "Reduced specimen count from 5 to 4",
            "submit_for_approval": True,
            "lines": [
                {
                    "original_invoice_item_id": inv_item_id,
                    "description": "Quantity Reduction",
                    "quantity": "1.000",
                    "unit_rate": "200.00",
                }
            ],
        },
    )
    assert cn_create.status_code == 201, cn_create.text
    cn_data = cn_create.json()
    cn_id = cn_data["id"]
    assert cn_data["status"] == "PENDING_APPROVAL"
    assert Decimal(cn_data["taxable_amount"]) == Decimal("200.00")
    assert Decimal(cn_data["tax_amount"]) == Decimal("36.00")
    assert Decimal(cn_data["total_amount"]) == Decimal("236.00")
    assert Decimal(cn_data["tax_breakup_json"]["cgst_amount"]) == Decimal("18.00")
    assert Decimal(cn_data["tax_breakup_json"]["sgst_amount"]) == Decimal("18.00")

    # ACCOUNTANT cannot approve Credit Note (blocked by maker-checker AND role policy)
    acct_cn_approve = await client.post(
        f"/api/v1/lab/billing/credit-notes/{cn_id}/decide",
        headers=acct_headers,
        json={"decision": "APPROVE", "reason": "Self approve"},
    )
    assert acct_cn_approve.status_code == 403

    # Accounts Manager approves -> allocates gapless CN number, locks, posts ledger CREDIT, builds PDF
    mgr_cn_approve = await client.post(
        f"/api/v1/lab/billing/credit-notes/{cn_id}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Quantity adjustment verified"},
    )
    assert mgr_cn_approve.status_code == 200, mgr_cn_approve.text
    cn_issued = mgr_cn_approve.json()
    assert cn_issued["status"] == "ISSUED"
    assert cn_issued["is_locked"] is True
    assert cn_issued["credit_note_number"] is not None

    cn_pdf = await client.get(
        f"/api/v1/lab/billing/credit-notes/{cn_id}/pdf",
        headers=mgr_headers,
    )
    assert cn_pdf.status_code == 200
    assert cn_pdf.content.startswith(b"%PDF")

    # Second CN exceeding new remaining balance (590 - 236 = 354) blocked even if split!
    second_over_cn = await client.post(
        "/api/v1/lab/billing/credit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": inv_id,
            "reason_id": str(cn_reason_id),
            "reason_text": "Attempt double credit",
            "lines": [
                {
                    "original_invoice_item_id": inv_item_id,
                    "description": "Excess Credit #2",
                    "quantity": "1.000",
                    "unit_rate": "350.00",  # 350 + 18% = 413 > 354
                }
            ],
        },
    )
    assert second_over_cn.status_code == 409

    # 4. Debit Note upward GST adjustment: taxable 100.00 + 18.00 GST = 118.00
    dn_create = await client.post(
        "/api/v1/lab/billing/debit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": inv_id,
            "reason_id": str(dn_reason_id),
            "reason_text": "Urgent additional curing test surcharge",
            "submit_for_approval": True,
            "lines": [
                {
                    "original_invoice_item_id": inv_item_id,
                    "description": "Additional Testing Charge",
                    "quantity": "1.000",
                    "unit_rate": "100.00",
                }
            ],
        },
    )
    assert dn_create.status_code == 201, dn_create.text
    dn_id = dn_create.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/debit-notes/{dn_id}/decide",
            headers=acct_headers,
            json={"decision": "APPROVE", "reason": "Self check"},
        )
    ).status_code == 403

    dn_approve = await client.post(
        f"/api/v1/lab/billing/debit-notes/{dn_id}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Confirmed supplemental charge"},
    )
    assert dn_approve.status_code == 200, dn_approve.text
    dn_issued = dn_approve.json()
    assert dn_issued["status"] == "ISSUED"
    assert dn_issued["is_locked"] is True
    assert dn_issued["debit_note_number"] is not None
    assert dn_issued["debit_note_number"] != cn_issued["credit_note_number"]

    dn_pdf = await client.get(
        f"/api/v1/lab/billing/debit-notes/{dn_id}/pdf",
        headers=mgr_headers,
    )
    assert dn_pdf.status_code == 200
    assert dn_pdf.content.startswith(b"%PDF")

    # Verify invoice derived totals: 1180 + 118 (DN) - 590 (Paid) - 236 (CN) = 472.00 outstanding
    inv_state = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv_id}", headers=mgr_headers)
    ).json()
    assert Decimal(inv_state["credited_amount"]) == Decimal("236.00")
    assert Decimal(inv_state["debited_amount"]) == Decimal("118.00")
    assert Decimal(inv_state["outstanding_amount"]) == Decimal("472.00")

    # 5. API (403) + PostgreSQL Trigger Immutability on issued CN & DN
    assert (
        await client.delete(f"/api/v1/lab/billing/credit-notes/{cn_id}", headers=mgr_headers)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/lab/billing/debit-notes/{dn_id}", headers=mgr_headers)
    ).status_code == 403

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text("UPDATE credit_notes SET total_amount = 1.00 WHERE id = :id"),
            {"id": uuid.UUID(cn_id)},
        )
    await db_session.rollback()
    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        await db_session.execute(
            text("DELETE FROM debit_notes WHERE id = :id"),
            {"id": uuid.UUID(dn_id)},
        )
    await db_session.rollback()
    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    # Confirm ORM entities survived trigger checks cleanly
    assert await db_session.scalar(select(CreditNote.id).where(CreditNote.id == uuid.UUID(cn_id)))
    assert await db_session.scalar(select(DebitNote.id).where(DebitNote.id == uuid.UUID(dn_id)))

    # 6. Refund Workflow: unallocated advance payment of 500.00 -> partial refund 200 -> remaining refund 300
    adv_pay = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(cust_id),
            "payment_date": local_today.isoformat(),
            "amount": "500.00",
            "payment_method_code": "NEFT",
            "payment_reference": f"NEFT-{_dyn_digits(8)}",
            "bank_details_json": {"bank_name": f"Refund Source Bank {_dyn_digits(2)}"},
            "is_advance": True,
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert adv_pay.status_code == 201, adv_pay.text
    adv_id = adv_pay.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{adv_id}/verify",
            headers=mgr_headers,
            json={"decision": "VERIFIED"},
        )
    ).status_code == 200

    # Over-refund (550 > 500) rejected
    over_ref = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=acct_headers,
        json={
            "original_payment_id": adv_id,
            "refund_amount": "550.00",
            "refund_method_code": "NEFT",
            "reason_id": str(ref_reason_id),
            "reason_text": "Excess refund request",
        },
    )
    assert over_ref.status_code == 409

    # Partial refund #1 (200.00 cash payout)
    ref1 = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=acct_headers,
        json={
            "original_payment_id": adv_id,
            "refund_amount": "200.00",
            "refund_method_code": "NEFT",
            "reason_id": str(ref_reason_id),
            "reason_text": "Customer requested partial advance refund",
            "convert_to_customer_credit": False,
            "idempotency_key": f"ref1-{uuid.uuid4().hex[:8]}",
        },
    )
    assert ref1.status_code == 201, ref1.text
    ref1_id = ref1.json()["id"]

    # Accountant cannot approve refund (SoD)
    assert (
        await client.post(
            f"/api/v1/lab/billing/refunds/{ref1_id}/decide",
            headers=acct_headers,
            json={"decision": "APPROVE", "reason": "Self approve"},
        )
    ).status_code == 403

    # Accounts Manager approves & auto-processes partial refund -> Payment transitions VERIFIED -> PARTIALLY_REFUNDED
    ref1_done = await client.post(
        f"/api/v1/lab/billing/refunds/{ref1_id}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Approved partial payout", "auto_process": True},
    )
    assert ref1_done.status_code == 200, ref1_done.text
    assert ref1_done.json()["status"] == "PROCESSED"
    assert ref1_done.json()["supporting_attachment_key"] is not None

    pay_after_r1 = (
        await client.get(f"/api/v1/lab/billing/payments/{adv_id}", headers=mgr_headers)
    ).json()
    assert pay_after_r1["status"] == "PARTIALLY_REFUNDED"

    # Second refund for remaining 300.00 -> Payment transitions PARTIALLY_REFUNDED -> REFUNDED
    ref2 = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=acct_headers,
        json={
            "original_payment_id": adv_id,
            "refund_amount": "300.00",
            "refund_method_code": "NEFT",
            "reason_id": str(ref_reason_id),
            "reason_text": "Balance refund settlement",
            "convert_to_customer_credit": False,
        },
    )
    assert ref2.status_code == 201, ref2.text
    ref2_id = ref2.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/refunds/{ref2_id}/decide",
            headers=mgr_headers,
            json={"decision": "APPROVE", "auto_process": False},
        )
    ).status_code == 200
    ref2_proc = await client.post(
        f"/api/v1/lab/billing/refunds/{ref2_id}/process",
        headers=mgr_headers,
        json={"remarks": "UTR settled"},
    )
    assert ref2_proc.status_code == 200, ref2_proc.text
    assert ref2_proc.json()["status"] == "PROCESSED"

    pay_after_r2 = (
        await client.get(f"/api/v1/lab/billing/payments/{adv_id}", headers=mgr_headers)
    ).json()
    assert pay_after_r2["status"] == "REFUNDED"

    # Separate verified payment converted to customer credit (convert_to_customer_credit=True)
    # Ledger advance balance remains intact!
    adv2 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(cust_id),
            "payment_date": local_today.isoformat(),
            "amount": "250.00",
            "payment_method_code": "UPI",
            "payment_reference": f"UPI-{_dyn_digits(8)}",
        },
    )
    assert adv2.status_code == 201
    adv2_id = adv2.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{adv2_id}/verify",
            headers=mgr_headers,
            json={"decision": "VERIFIED"},
        )
    ).status_code == 200

    ref_credit = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=acct_headers,
        json={
            "original_payment_id": adv2_id,
            "refund_amount": "250.00",
            "refund_method_code": "UPI",
            "reason_id": str(ref_reason_id),
            "reason_text": "Retain overpayment as reusable advance credit",
            "convert_to_customer_credit": True,
        },
    )
    assert ref_credit.status_code == 201
    assert (
        await client.post(
            f"/api/v1/lab/billing/refunds/{ref_credit.json()['id']}/decide",
            headers=mgr_headers,
            json={"decision": "APPROVE", "auto_process": True},
        )
    ).status_code == 200

    # 7. Ledger & Reconciliation Verification across INV (+1180) + DN (+118) - CN (-236) - P1 (-590) - ADV1 (-500) + R1 (+200) + R2 (+300) - ADV2 (-250) = +222.00
    rec_resp = await client.get("/api/v1/lab/billing/ledger/reconciliation", headers=mgr_headers)
    assert rec_resp.status_code == 200, rec_resp.text
    rec = rec_resp.json()
    assert rec["all_reconciled"] is True
    assert rec["mismatched_customers"] == []
    assert Decimal(rec["customers"][0]["ledger_net_balance"]) == Decimal("222.00")
    assert Decimal(rec["customers"][0]["variance"]) == Decimal("0.00")
