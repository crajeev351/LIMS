"""Part L9.2 Integration & Unit Tests — Tax/GST Configuration Engine, GSTIN Validator & Rounding.

Verifies:
1. TaxConfiguration inactive-by-default block, CA/professional activation, immutable active versioning,
   effective-date lookup (historical v1 vs new v2), and immutable ConfigurationAuditLog history.
2. All GST/tax supply categories via factory-created rules: INTRA_STATE (CGST+SGST), INTER_STATE (IGST),
   CESS component, EXEMPT, NIL_RATED, EXPORT, SEZ, and REVERSE_CHARGE.
3. Configurable RoundingRule modes (LINE_LEVEL vs INVOICE_LEVEL with round-off line emission).
4. Dynamic GSTIN Mod-36 checksum & state code validation + encrypted customer GSTIN state fallback.
5. Module 4 LaboratoryEnabledTest -> Module 9 TaxEngine single-source-of-truth unification.
6. Permission segregation (Accountant cannot edit/activate tax configs) and cross-tenant isolation.
7. EInvoiceAdapter / MockEInvoiceAdapter contract.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.einvoice_adapter import MockEInvoiceAdapter
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.billing.tax_schemas import EInvoiceIrnRequest
from app.modules.billing.tax_service import compute_mod36_check_digit
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261202)  # noqa: S311


def _dyn_digits(n: int) -> str:
    return "".join(str(_RNG.randint(0, 9)) for _ in range(n))


def _dyn_letters(n: int) -> str:
    return "".join(_RNG.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(n))


def _build_valid_test_gstin(state_code: str = "27") -> str:
    """Dynamically construct a syntactically & checksum-valid GSTIN without literal fixtures."""
    pan = f"{_dyn_letters(5)}{_dyn_digits(4)}{_dyn_letters(1)}"
    prefix14 = f"{state_code}{pan}{_RNG.choice('123456789ABCDEFGH')}Z"
    return f"{prefix14}{compute_mod36_check_digit(prefix14)}"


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
    role = Role(
        tenant_id=tenant_id,
        name=role_code,
        code=f"{role_code}_{uuid.uuid4().hex[:6]}",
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


async def _provision_tax_lab(
    session: AsyncSession,
    *,
    lab_state_code: str = "27",
) -> dict[str, object]:
    """Provision lab + tenant + admin/accounts_mgr + accountant + intra/inter customers."""
    await set_super_admin_context(session, True)
    await seed_billing_starters(session)
    tag = uuid.uuid4().hex[:8]

    lab_type = await session.scalar(select(LaboratoryType))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type {tag}", code=f"TYPE_{tag}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Tax Lab {tag}",
        legal_name=f"Tax Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"taxlab_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Precision Way",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code=lab_state_code,
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"taxlab-{tag}", is_active=True)
    session.add(tenant)
    await session.flush()

    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            timezone="UTC",
            date_format="YYYY-MM-DD",
            currency_code="INR",
            financial_year_start_month=4,
        )
    )
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=True)

    # User 1: Accounts Manager / Lab Admin with Billing:configure & MasterData/Settings perms
    mgr_email = f"mgr_{tag}@example.local"
    mgr_user = User(
        email=mgr_email,
        normalized_email=mgr_email,
        password_hash="hash",
        is_active=True,
    )
    session.add(mgr_user)
    await session.flush()

    mgr_membership = UserTenantMembership(
        user_id=mgr_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(mgr_membership)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=mgr_membership.id,
            employee_id=f"MGR-{tag}",
            full_name=f"Manager {tag}",
            official_email=mgr_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant.id,
        membership_id=mgr_membership.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
            (PermissionModule.SETTINGS.value, PermissionAction.CONFIGURE.value),
        ],
    )

    # User 2: Accountant (can view & calculate tax, CANNOT create/edit/activate tax configs)
    acct_email = f"acct_{tag}@example.local"
    acct_user = User(
        email=acct_email,
        normalized_email=acct_email,
        password_hash="hash",
        is_active=True,
    )
    session.add(acct_user)
    await session.flush()

    acct_membership = UserTenantMembership(
        user_id=acct_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(acct_membership)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=acct_membership.id,
            employee_id=f"ACCT-{tag}",
            full_name=f"Accountant {tag}",
            official_email=acct_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant.id,
        membership_id=acct_membership.id,
        role_code="ACCOUNTANT",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        ],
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

    intra_cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CI-{tag}",
        name=f"Intra Customer {tag}",
        billing_name=f"Intra Customer {tag}",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        state_code=lab_state_code,
        credit_limit=Decimal("100000.00"),
    )
    # Inter-state customer deliberately relies on encrypted_gstin state prefix fallback (state_code=None)
    inter_gstin = _build_valid_test_gstin("29")
    inter_cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CE-{tag}",
        name=f"Inter Customer {tag}",
        billing_name=f"Inter Customer {tag}",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        state_code=None,
        encrypted_gstin=CustomerCrypto.encrypt_field(inter_gstin),
        credit_limit=Decimal("100000.00"),
    )
    session.add_all([intra_cust, inter_cust])
    await session.commit()

    jwt_svc = get_jwt_service()
    mgr_token = jwt_svc.create_access_token(
        subject=str(mgr_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=mgr_membership.id,
        permission_version=1,
    )
    acct_token = jwt_svc.create_access_token(
        subject=str(acct_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=acct_membership.id,
        permission_version=1,
    )
    return {
        "lab": lab,
        "tenant": tenant,
        "mgr_token": mgr_token,
        "acct_token": acct_token,
        "intra_cust": intra_cust,
        "inter_cust": inter_cust,
        "inter_gstin": inter_gstin,
    }


@pytest.mark.asyncio
async def test_tax_lifecycle_versioning_history_and_all_supply_categories(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Test inactive default enforcement, CA activation, immutable active rules, versioning, and all supply categories."""
    ctx = await _provision_tax_lab(db_session, lab_state_code="27")
    mgr_headers = {"Authorization": f"Bearer {ctx['mgr_token']}"}
    intra_cust: Customer = ctx["intra_cust"]  # type: ignore[assignment]
    inter_cust: Customer = ctx["inter_cust"]  # type: ignore[assignment]

    # 1. Starter sample tax configuration MUST be inactive and rejected in live calculation
    cfg_list_resp = await client.get("/api/v1/lab/billing/tax/configurations", headers=mgr_headers)
    assert cfg_list_resp.status_code == 200
    starter_cfgs = cfg_list_resp.json()
    assert len(starter_cfgs) >= 1
    assert all(c["is_active"] is False for c in starter_cfgs)

    inactive_calc = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(intra_cust.id),
            "lines": [{"taxable_value": "1000.00", "tax_configuration_id": starter_cfgs[0]["id"]}],
        },
    )
    assert inactive_calc.status_code == 422

    # 2. Create factory-built tax configuration dynamically (all supply types + CESS)
    dynamic_code = f"TESTING_GST_{uuid.uuid4().hex[:6].upper()}"
    today = date.today()
    past_start = today - timedelta(days=30)

    create_resp = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": dynamic_code,
            "name": "Configured Testing Tax Regime",
            "tax_regime": "GST",
            "effective_from": past_start.isoformat(),
            "components": [
                {"component_code": "CGST", "component_name": "Central Tax", "display_order": 1},
                {"component_code": "SGST", "component_name": "State Tax", "display_order": 2},
                {"component_code": "IGST", "component_name": "Integrated Tax", "display_order": 3},
                {
                    "component_code": "CESS",
                    "component_name": "Compensation Cess",
                    "display_order": 4,
                },
            ],
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "place_of_supply_mode": "SAME_STATE_AS_LAB",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "6.00"},
                        {"component_code": "SGST", "rate_percent": "6.00"},
                        {"component_code": "CESS", "rate_percent": "1.00"},
                    ],
                },
                {
                    "supply_category": "INTER_STATE",
                    "place_of_supply_mode": "DIFFERENT_STATE_FROM_LAB",
                    "component_rates": [
                        {"component_code": "IGST", "rate_percent": "12.00"},
                        {"component_code": "CESS", "rate_percent": "1.00"},
                    ],
                },
                {"supply_category": "EXEMPT", "place_of_supply_mode": "ANY", "component_rates": []},
                {
                    "supply_category": "NIL_RATED",
                    "place_of_supply_mode": "ANY",
                    "component_rates": [],
                },
                {
                    "supply_category": "EXPORT",
                    "place_of_supply_mode": "OUTSIDE_INDIA",
                    "component_rates": [],
                },
                {
                    "supply_category": "SEZ",
                    "place_of_supply_mode": "ANY",
                    "component_rates": [{"component_code": "IGST", "rate_percent": "0.00"}],
                },
                {
                    "supply_category": "REVERSE_CHARGE",
                    "place_of_supply_mode": "ANY",
                    "component_rates": [{"component_code": "IGST", "rate_percent": "12.00"}],
                    "is_reverse_charge": True,
                },
            ],
        },
    )
    assert create_resp.status_code == 201
    v1_cfg = create_resp.json()
    assert v1_cfg["is_active"] is False

    # 3. Validate & Activate v1 cleanly
    act_resp = await client.post(
        f"/api/v1/lab/billing/tax/configurations/{v1_cfg['id']}/activate",
        headers=mgr_headers,
        json={
            "validated_by_professional_name": "CA Verification Officer",
            "activate_rules": True,
            "change_reason": "Reviewed and approved for test billing",
        },
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["is_active"] is True
    assert act_resp.json()["validated_at"] is not None

    # Active config cannot be silently overwritten in place
    overwrite_resp = await client.patch(
        f"/api/v1/lab/billing/tax/configurations/{v1_cfg['id']}",
        headers=mgr_headers,
        json={"name": "Silent Tamper"},
    )
    assert overwrite_resp.status_code == 409

    # 4. Calculate INTRA_STATE (CGST + SGST + CESS)
    intra_calc = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(intra_cust.id),
            "as_of_date": today.isoformat(),
            "lines": [{"taxable_value": "1000.00", "tax_configuration_id": v1_cfg["id"]}],
        },
    )
    assert intra_calc.status_code == 200
    d_intra = intra_calc.json()
    assert d_intra["supply_category"] == "INTRA_STATE"
    assert Decimal(d_intra["cgst_amount"]) == Decimal("60.00")
    assert Decimal(d_intra["sgst_amount"]) == Decimal("60.00")
    assert Decimal(d_intra["igst_amount"]) == Decimal("0.00")
    assert Decimal(d_intra["cess_amount"]) == Decimal("10.00")
    assert Decimal(d_intra["total_tax_amount"]) == Decimal("130.00")
    assert Decimal(d_intra["grand_total"]) == Decimal("1130.00")

    # 5. Calculate INTER_STATE via encrypted customer GSTIN fallback state prefix ("29" != "27")
    inter_calc = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(inter_cust.id),
            "as_of_date": today.isoformat(),
            "lines": [{"taxable_value": "1000.00", "tax_configuration_id": v1_cfg["id"]}],
        },
    )
    assert inter_calc.status_code == 200
    d_inter = inter_calc.json()
    assert d_inter["place_of_supply_state_code"] == "29"
    assert d_inter["supply_category"] == "INTER_STATE"
    assert Decimal(d_inter["cgst_amount"]) == Decimal("0.00")
    assert Decimal(d_inter["sgst_amount"]) == Decimal("0.00")
    assert Decimal(d_inter["igst_amount"]) == Decimal("120.00")
    assert Decimal(d_inter["cess_amount"]) == Decimal("10.00")
    assert Decimal(d_inter["grand_total"]) == Decimal("1130.00")

    # 6. Check EXEMPT, NIL_RATED, EXPORT, SEZ, REVERSE_CHARGE
    for cat, expected_tax, expected_rcm in (
        ("EXEMPT", Decimal("0.00"), False),
        ("NIL_RATED", Decimal("0.00"), False),
        ("EXPORT", Decimal("0.00"), False),
        ("SEZ", Decimal("0.00"), False),
        ("REVERSE_CHARGE", Decimal("60.00"), True),
    ):
        r = await client.post(
            "/api/v1/lab/billing/tax/calculate",
            headers=mgr_headers,
            json={
                "customer_id": str(intra_cust.id),
                "override_supply_category": cat,
                "is_reverse_charge": expected_rcm,
                "lines": [{"taxable_value": "500.00", "tax_configuration_id": v1_cfg["id"]}],
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["supply_category"] == cat
        assert body["is_reverse_charge"] is expected_rcm
        assert Decimal(body["total_tax_amount"]) == expected_tax

    # 7. Clone effective-dated v2 cleanly without breaking v1 history
    future_start = today + timedelta(days=1)
    clone_resp = await client.post(
        f"/api/v1/lab/billing/tax/configurations/{v1_cfg['id']}/versions",
        headers=mgr_headers,
        json={
            "effective_from": future_start.isoformat(),
            "close_previous_effective_to": True,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "place_of_supply_mode": "SAME_STATE_AS_LAB",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "2.50"},
                        {"component_code": "SGST", "rate_percent": "2.50"},
                    ],
                }
            ],
            "change_reason": "Upcoming rate revision",
        },
    )
    assert clone_resp.status_code == 201
    v2_cfg = clone_resp.json()
    assert v2_cfg["version"] == 2

    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{v2_cfg['id']}/activate",
        headers=mgr_headers,
        json={"validated_by_professional_name": "CA Advisor", "activate_rules": True},
    )

    # Past date using v1 still resolves v1 rate (12%+1%) even after v2 activated!
    v1_past = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(intra_cust.id),
            "as_of_date": today.isoformat(),
            "lines": [{"taxable_value": "100.00", "tax_configuration_id": v1_cfg["id"]}],
        },
    )
    assert Decimal(v1_past.json()["total_tax_amount"]) == Decimal("13.00")

    # Future date using v2 applies revised 5% rate
    v2_future = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(intra_cust.id),
            "as_of_date": future_start.isoformat(),
            "lines": [{"taxable_value": "100.00", "tax_configuration_id": v2_cfg["id"]}],
        },
    )
    assert Decimal(v2_future.json()["total_tax_amount"]) == Decimal("5.00")

    # Audit log history recorded cleanly
    hist_resp = await client.get(
        f"/api/v1/lab/billing/tax/configurations/{v1_cfg['id']}/history",
        headers=mgr_headers,
    )
    assert hist_resp.status_code == 200
    actions = {h["action"] for h in hist_resp.json()}
    assert "CREATE" in actions and "ACTIVATE" in actions


@pytest.mark.asyncio
async def test_rounding_modes_and_gstin_checksum_validation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify line vs invoice rounding with round_off_amount and Mod-36 GSTIN checks."""
    ctx = await _provision_tax_lab(db_session, lab_state_code="27")
    mgr_headers = {"Authorization": f"Bearer {ctx['mgr_token']}"}
    intra_cust: Customer = ctx["intra_cust"]  # type: ignore[assignment]

    # 1. GSTIN valid & invalid checks
    valid_gstin = _build_valid_test_gstin("27")
    ok_resp = await client.post(
        "/api/v1/lab/billing/tax/validate-gstin",
        headers=mgr_headers,
        json={"gstin": valid_gstin},
    )
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["is_valid"] is True
    assert ok_data["state_code"] == "27"
    assert ok_data["state_name"] == "Maharashtra"
    assert ok_data["pan_extracted"] == valid_gstin[2:12]

    # Corrupt checksum digit
    bad_char = "A" if valid_gstin[-1] != "A" else "B"
    bad_gstin = f"{valid_gstin[:-1]}{bad_char}"
    bad_resp = await client.post(
        "/api/v1/lab/billing/tax/validate-gstin",
        headers=mgr_headers,
        json={"gstin": bad_gstin},
    )
    assert bad_resp.status_code == 200
    assert bad_resp.json()["is_valid"] is False
    assert any("checksum" in err.lower() for err in bad_resp.json()["errors"])

    # Invalid state prefix
    bad_state = f"99{valid_gstin[2:14]}{compute_mod36_check_digit(f'99{valid_gstin[2:14]}')}"
    bad_state_resp = await client.post(
        "/api/v1/lab/billing/tax/validate-gstin",
        headers=mgr_headers,
        json={"gstin": bad_state},
    )
    assert bad_state_resp.json()["is_valid"] is False

    # 2. Custom integer invoice-level rounding rule vs line-level rounding
    rr_resp = await client.put(
        "/api/v1/lab/billing/tax/rounding-rules",
        headers=mgr_headers,
        json={
            "code": "WHOLE_RUPEE_HALF_UP",
            "rounding_scope": "INVOICE_LEVEL",
            "rounding_mode": "HALF_UP",
            "decimal_places": 0,
            "emit_round_off_line": True,
            "is_default": False,
        },
    )
    assert rr_resp.status_code == 200

    cfg_resp = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"RND_{uuid.uuid4().hex[:6].upper()}",
            "name": "Rounding Precision Regime",
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "2.50"},
                        {"component_code": "SGST", "rate_percent": "2.50"},
                    ],
                }
            ],
        },
    )
    cfg_id = cfg_resp.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{cfg_id}/activate",
        headers=mgr_headers,
        json={"validated_by_professional_name": "CA Tax Reviewer", "activate_rules": True},
    )

    # Line: 33.33 -> 2.5% CGST = 0.83325 -> raw sum 33.33+0.83+0.83 = 34.99 -> whole round = 35 (+0.01)
    calc_whole = await client.post(
        "/api/v1/lab/billing/tax/calculate",
        headers=mgr_headers,
        json={
            "customer_id": str(intra_cust.id),
            "rounding_rule_code": "WHOLE_RUPEE_HALF_UP",
            "lines": [{"taxable_value": "33.33", "tax_configuration_id": cfg_id}],
        },
    )
    assert calc_whole.status_code == 200
    w = calc_whole.json()
    assert Decimal(w["grand_total"]) == Decimal("35")
    assert Decimal(w["round_off_amount"]) == Decimal("0.01")


@pytest.mark.asyncio
async def test_m4_enabled_test_tax_unification_permissions_isolation_and_einvoice_stub(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify M4 calculate-quote uses M9 TaxEngine, Accountant RBAC block, RLS tenant isolation, and IRN stub."""
    ctx_a = await _provision_tax_lab(db_session, lab_state_code="27")
    ctx_b = await _provision_tax_lab(db_session, lab_state_code="29")

    mgr_a_headers = {"Authorization": f"Bearer {ctx_a['mgr_token']}"}
    acct_a_headers = {"Authorization": f"Bearer {ctx_a['acct_token']}"}
    mgr_b_headers = {"Authorization": f"Bearer {ctx_b['mgr_token']}"}

    tenant_a: Tenant = ctx_a["tenant"]  # type: ignore[assignment]
    inter_cust_a: Customer = ctx_a["inter_cust"]  # type: ignore[assignment]

    # 1. Accountant CANNOT create or activate tax configurations (`403 Forbidden`)
    acct_create = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=acct_a_headers,
        json={"code": "FORBIDDEN_TAX", "name": "Unauthorized"},
    )
    assert acct_create.status_code == 403

    # 2. Manager A creates & activates TaxConfig + HSN/SAC code
    hsn_code = f"SAC{uuid.uuid4().hex[:4].upper()}"
    tax_cfg_resp = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_a_headers,
        json={
            "code": f"M4_UNIFIED_{uuid.uuid4().hex[:5].upper()}",
            "name": "M4 Linked GST Regime",
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "6.00"},
                        {"component_code": "SGST", "rate_percent": "6.00"},
                    ],
                },
                {
                    "supply_category": "INTER_STATE",
                    "component_rates": [{"component_code": "IGST", "rate_percent": "12.00"}],
                },
            ],
        },
    )
    assert tax_cfg_resp.status_code == 201
    cfg_a_id = tax_cfg_resp.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{cfg_a_id}/activate",
        headers=mgr_a_headers,
        json={"validated_by_professional_name": "CA Signoff", "activate_rules": True},
    )

    hsn_resp = await client.post(
        "/api/v1/lab/billing/tax/hsn-sac",
        headers=mgr_a_headers,
        json={
            "code": hsn_code,
            "code_type": "SAC",
            "description": "Dynamic Test Classification",
            "default_tax_configuration_id": cfg_a_id,
            "is_active": True,
        },
    )
    assert hsn_resp.status_code == 201
    hsn_a_id = hsn_resp.json()["id"]

    # 3. Tenant B cannot view or use Tenant A's TaxConfiguration (`404 NotFound`)
    cross_get = await client.get(
        f"/api/v1/lab/billing/tax/configurations/{cfg_a_id}",
        headers=mgr_b_headers,
    )
    assert cross_get.status_code == 404

    # 4. Link MasterTest in M4 `laboratory-tests` using `tax_configuration_id` + `hsn_sac_id`
    await set_super_admin_context(db_session, True)
    mt = MasterTest(
        code=f"MT-{uuid.uuid4().hex[:6].upper()}",
        name="Compressive Strength Verification Test",
        discipline="PHYSICAL",
        is_active=True,
    )
    db_session.add(mt)
    await db_session.commit()

    enable_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=mgr_a_headers,
        json={
            "master_test_id": str(mt.id),
            "standard_price": "1000.00",
            "minimum_price": "800.00",
            "tax_configuration_id": cfg_a_id,
            "hsn_sac_id": hsn_a_id,
        },
    )
    assert enable_resp.status_code == 201, enable_resp.text
    assert enable_resp.json()["sac_code"] == hsn_code
    assert enable_resp.json()["tax_configuration_id"] == cfg_a_id

    # M4 quote calculation dynamically applies M9 12% IGST + dynamic SAC from HsnSacMaster!
    quote_resp = await client.post(
        "/api/v1/lab/catalogue/calculate-quote",
        headers=mgr_a_headers,
        json={
            "master_test_id": str(mt.id),
            "customer_id": str(inter_cust_a.id),
            "quantity": 2,
        },
    )
    assert quote_resp.status_code == 200
    q = quote_resp.json()
    assert q["sac_code"] == hsn_code
    assert Decimal(q["gst_rate_percent"]) == Decimal("12.00")
    assert Decimal(q["subtotal"]) == Decimal("2000.00")
    assert Decimal(q["gst_amount"]) == Decimal("240.00")
    assert Decimal(q["total_price"]) == Decimal("2240.00")

    # 5. MockEInvoiceAdapter generates deterministic IRN & cancels cleanly without network calls
    adapter = MockEInvoiceAdapter()
    irn_res = await adapter.generate_irn(
        tenant_id=tenant_a.id,
        payload=EInvoiceIrnRequest(
            invoice_id=uuid.uuid4(),
            invoice_number="DOC-TEST-01",
            invoice_date=date.today(),
            supplier_state_code="27",
            recipient_gstin=str(ctx_a["inter_gstin"]),
            total_taxable_value=Decimal("2000.00"),
            total_invoice_value=Decimal("2240.00"),
        ),
    )
    assert irn_res.status == "MOCK_REGISTERED"
    assert len(irn_res.irn) == 64
    cancel_res = await adapter.cancel_irn(
        tenant_id=tenant_a.id, irn=irn_res.irn, reason="Test void"
    )
    assert cancel_res["status"] == "MOCK_CANCELLED"
