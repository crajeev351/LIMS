"""Module 5 Tests: Customer Portal Onboarding, Single-Use Link Security, JWT Audience & Isolation."""

import hashlib
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request as StarletteRequest

from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security.jwt import (
    AUDIENCE_CUSTOMER,
    AUDIENCE_LAB,
    AUDIENCE_SUPER_ADMIN,
    get_jwt_service,
)
from app.core.security.password import PasswordService
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.common.enums import CustomerPortalAccountStatus
from app.modules.common.unified_auth_schemas import UnifiedLoginRequest
from app.modules.common.unified_auth_service import UnifiedAuthService
from app.modules.customers.models import (
    CustomerPortalAccount,
    CustomerPortalInvitation,
    CustomerPortalSession,
)
from app.modules.customers.portal_schemas import (
    AcceptCustomerInviteRequest,
    CustomerPortalInviteRequest,
)
from app.modules.customers.portal_service import (
    CustomerPortalService,
    get_current_customer_context,
)
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.models import InwardEntry, InwardItem
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.notifications.email_service import EmailService
from app.modules.users.models import User


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides an isolated SQLAlchemy async session per test."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
        await session.rollback()


class _SpyEmailService(EmailService):
    """Uses real Jinja2 template rendering while capturing outbound email payloads locally."""

    def __init__(self) -> None:
        super().__init__()
        self.sent_messages: list[dict[str, str]] = []

    def send_smtp_email(
        self,
        recipient_email: str,
        subject: str,
        html_content: str,
        text_content: str | None = None,
    ) -> str:
        self.sent_messages.append(
            {
                "recipient": recipient_email,
                "subject": subject,
                "html": html_content,
                "text": text_content or "",
            }
        )
        return f"spy-msg-{uuid.uuid4().hex[:8]}"


async def _create_portal_test_tenant(
    session: AsyncSession,
    suffix: str,
) -> tuple[Laboratory, Tenant, User]:
    """Provisions an isolated Lab, Tenant, and Staff User for customer portal tests."""
    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"CIVIL_{s}",
            name=f"Civil & Material Lab {s}",
            is_active=True,
        )
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Imperium Test Lab {s}",
        legal_name=f"Imperium Test Lab {s} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@imperiumlims.local",
        address_line1="101 Calibration Park",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-portal-{s.lower()}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    admin_email = f"admin_{s}@imperiumlims.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash="argon2id$hashed_admin_placeholder",
        is_active=True,
    )
    session.add(admin_user)
    await session.commit()
    return lab, tenant, admin_user


def _make_customer_request(
    name: str,
    email: str,
    gstin: str | None = None,
    mobile: str | None = None,
) -> CustomerCreateRequest:
    unique_mobile = mobile or f"+91982{uuid.uuid4().int % 10000000:07d}"
    return CustomerCreateRequest(
        name=name,
        customer_type="COMPANY",
        category="CONTRACTOR",
        payment_term_code="NET_30",
        credit_limit=Decimal("100000.00"),
        gstin=gstin,
        email=email,
        mobile=unique_mobile,
        city="Pune",
        state="Maharashtra",
        postal_code="411001",
    )


def _extract_token(activation_url: str) -> str:
    parsed = urlparse(activation_url)
    params = parse_qs(parsed.query)
    tokens = params.get("token")
    assert tokens and len(tokens) == 1
    return tokens[0]


def _dummy_request() -> StarletteRequest:
    return StarletteRequest({"type": "http", "headers": [], "client": ("127.0.0.1", 12345)})


@pytest.mark.asyncio
async def test_customer_portal_invite_and_single_use_password_setup(
    db_session: AsyncSession,
) -> None:
    """Verifies invite dispatch renders setup links (zero temp password), hashes tokens, and enforces single-use redemption."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "INVITE")
    await set_tenant_context(db_session, tenant.id)

    customer = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Vertex Infra Pvt Ltd", "portal.client@vertexinfra.local"),
        actor_id=admin_user.id,
    )

    # Before inviting: Customer directory status must be NOT_INVITED
    before_list = await CustomerService.list_customers(db=db_session, tenant_id=tenant.id)
    assert len(before_list.items) == 1
    assert before_list.items[0].portal_access_status == "NOT_INVITED"
    assert before_list.items[0].portal_account_email is None

    spy_email = _SpyEmailService()
    svc = CustomerPortalService(email_service=spy_email)
    invite_resp = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(
            email="Portal.Client@VertexInfra.local",
            contact_name="Ananya Rao",
            personal_message="Please set up your portal password.",
            expires_in_hours=48,
        ),
    )

    assert invite_resp.email_sent is True
    assert invite_resp.status == "PENDING"
    assert "/customer/activate?token=" in invite_resp.activation_url
    raw_token = _extract_token(invite_resp.activation_url)

    # Verify rendered email contains setup link and NO generated password
    assert len(spy_email.sent_messages) == 1
    sent_html = spy_email.sent_messages[0]["html"]
    sent_text = spy_email.sent_messages[0]["text"]
    assert invite_resp.activation_url in sent_html
    assert raw_token in sent_text
    assert "Create" in sent_html or "Set Your" in sent_html

    # Raw token must NEVER be stored directly in database; SHA-256 hash only
    await set_tenant_context(db_session, tenant.id)
    inv_row = (
        await db_session.execute(
            select(CustomerPortalInvitation).where(
                CustomerPortalInvitation.id == invite_resp.invitation_id
            )
        )
    ).scalar_one()
    expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    assert inv_row.token_hash == expected_hash

    # Customer directory list now shows INVITED status and normalized email
    invited_list = await CustomerService.list_customers(db=db_session, tenant_id=tenant.id)
    assert invited_list.items[0].portal_access_status == "INVITED"
    assert invited_list.items[0].portal_account_email == "portal.client@vertexinfra.local"

    # Public inspection works before redemption
    inspected = await CustomerPortalService.inspect_invitation(db=db_session, token=raw_token)
    assert inspected.email == "portal.client@vertexinfra.local"
    assert inspected.customer_name == "Vertex Infra Pvt Ltd"
    assert inspected.customer_code == customer.customer_code
    assert inspected.laboratory_name == lab.name

    # Weak password must be rejected
    with pytest.raises(BadRequestError):
        await svc.accept_invitation(
            db=db_session,
            payload=AcceptCustomerInviteRequest(
                token=raw_token,
                password="weakpassword1",
            ),
        )

    # Strong password activates portal login with Argon2id hash and returns AUDIENCE_CUSTOMER token
    token_resp = await svc.accept_invitation(
        db=db_session,
        payload=AcceptCustomerInviteRequest(
            token=raw_token,
            contact_name="Ananya Rao",
            password="VertexClient#2026!",
        ),
    )
    assert token_resp.portal == "customer"
    assert token_resp.user.customer_id == customer.id
    assert token_resp.user.email == "portal.client@vertexinfra.local"

    await set_tenant_context(db_session, tenant.id)
    acc_row = (
        await db_session.execute(
            select(CustomerPortalAccount).where(
                CustomerPortalAccount.id == invite_resp.portal_account_id
            )
        )
    ).scalar_one()
    assert acc_row.status == CustomerPortalAccountStatus.ACTIVE.value
    assert acc_row.is_active is True
    assert acc_row.password_hash.startswith("$argon2id$")
    assert PasswordService().verify("VertexClient#2026!", acc_row.password_hash) is True

    # Replay attempt on the same setup link must fail (single-use)
    with pytest.raises(ConflictError):
        await CustomerPortalService.inspect_invitation(db=db_session, token=raw_token)

    with pytest.raises(ConflictError):
        await svc.accept_invitation(
            db=db_session,
            payload=AcceptCustomerInviteRequest(
                token=raw_token,
                password="AnotherPassword#2026!",
            ),
        )


@pytest.mark.asyncio
async def test_resending_portal_invite_revokes_prior_links_and_enforces_expiry(
    db_session: AsyncSession,
) -> None:
    """Verifies resending invalidates stale pending tokens and expired links cannot be redeemed."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "RESEND")
    await set_tenant_context(db_session, tenant.id)

    customer = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Delta Structures", "delta@structures.local"),
        actor_id=admin_user.id,
    )

    svc = CustomerPortalService(email_service=_SpyEmailService())
    inv1 = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="delta@structures.local"),
    )
    token1 = _extract_token(inv1.activation_url)

    inv2 = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="delta@structures.local"),
    )
    token2 = _extract_token(inv2.activation_url)

    # Prior pending token must be REVOKED immediately
    with pytest.raises(ConflictError):
        await CustomerPortalService.inspect_invitation(db=db_session, token=token1)

    # Backdate second link expiration to force expiry rejection
    await set_super_admin_context(db_session, True)
    await db_session.execute(
        update(CustomerPortalInvitation)
        .where(CustomerPortalInvitation.id == inv2.invitation_id)
        .values(expires_at=datetime.now(UTC) - timedelta(hours=1))
    )
    await db_session.commit()

    with pytest.raises(BadRequestError):
        await svc.accept_invitation(
            db=db_session,
            payload=AcceptCustomerInviteRequest(token=token2, password="DeltaClient#2026!"),
        )


@pytest.mark.asyncio
async def test_customer_jwt_audience_isolation_and_guard(db_session: AsyncSession) -> None:
    """Ensures customer JWTs fail Lab/SuperAdmin audience checks and Lab JWTs cannot enter customer portal."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "JWTISO")
    await set_tenant_context(db_session, tenant.id)

    customer = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Horizon Roads", "horizon@roads.local"),
        actor_id=admin_user.id,
    )

    svc = CustomerPortalService(email_service=_SpyEmailService())
    inv = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="horizon@roads.local"),
    )
    token_resp = await svc.accept_invitation(
        db=db_session,
        payload=AcceptCustomerInviteRequest(
            token=_extract_token(inv.activation_url),
            password="HorizonClient#2026!",
        ),
    )

    jwt_service = get_jwt_service()
    decoded = jwt_service.decode_access_token(
        token_resp.access_token, expected_audience=AUDIENCE_CUSTOMER
    )
    assert decoded["user_type"] == "CUSTOMER_USER"
    assert decoded["cid"] == str(customer.id)

    with pytest.raises(ValueError):
        jwt_service.decode_access_token(token_resp.access_token, expected_audience=AUDIENCE_LAB)

    with pytest.raises(ValueError):
        jwt_service.decode_access_token(
            token_resp.access_token, expected_audience=AUDIENCE_SUPER_ADMIN
        )

    # Customer context guard accepts genuine customer JWT and rejects lab JWT
    ctx = await get_current_customer_context(
        request=_dummy_request(),
        authorization=f"Bearer {token_resp.access_token}",
        db=db_session,
    )
    assert ctx.customer_id == customer.id
    assert ctx.tenant_id == tenant.id

    lab_jwt = jwt_service.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        role="LAB_ADMIN",
        user_type="LAB_USER",
        tenant_id=tenant.id,
        laboratory_id=lab.id,
    )
    with pytest.raises(UnauthorizedError):
        await get_current_customer_context(
            request=_dummy_request(),
            authorization=f"Bearer {lab_jwt}",
            db=db_session,
        )


@pytest.mark.asyncio
async def test_unified_auth_and_customer_lifecycle_suspend_reactivate_revoke(
    db_session: AsyncSession,
) -> None:
    """Verifies UnifiedAuthService routes customer credentials to portal='customer' and lifecycle blocks suspended/revoked logins."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "LIFECYCLE")
    await set_tenant_context(db_session, tenant.id)

    customer = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Summit Builders", "summit@builders.local"),
        actor_id=admin_user.id,
    )

    svc = CustomerPortalService(email_service=_SpyEmailService())
    inv = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="summit@builders.local"),
    )
    tokens = await svc.accept_invitation(
        db=db_session,
        payload=AcceptCustomerInviteRequest(
            token=_extract_token(inv.activation_url),
            password="SummitPortal#2026!",
        ),
    )

    # Unified Login resolves customer credentials to portal="customer"
    unified_res = await UnifiedAuthService().login(
        db=db_session,
        payload=UnifiedLoginRequest(
            email="summit@builders.local",
            password="SummitPortal#2026!",
        ),
        client_ip="127.0.0.1",
        user_agent="pytest",
    )
    assert unified_res.portal == "customer"
    assert unified_res.access_token

    # Suspend access -> revokes active refresh sessions and blocks logins
    await CustomerPortalService.update_portal_status(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        target_status="SUSPENDED",
        reason="Account review",
    )

    sess_rows = (
        (
            await db_session.execute(
                select(CustomerPortalSession).where(
                    CustomerPortalSession.portal_account_id == inv.portal_account_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sess_rows) >= 1
    assert all(s.is_revoked for s in sess_rows)

    with pytest.raises(UnauthorizedError):
        await svc.refresh_token(db=db_session, refresh_token=tokens.refresh_token)

    with pytest.raises(ForbiddenError):
        await svc.login(
            db=db_session,
            email="summit@builders.local",
            password="SummitPortal#2026!",
        )

    # Reactivate -> login works again
    await CustomerPortalService.update_portal_status(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        target_status="ACTIVE",
        reason="Cleared",
    )
    logged_in = await svc.login(
        db=db_session,
        email="summit@builders.local",
        password="SummitPortal#2026!",
    )
    assert logged_in.portal == "customer"

    # Revoke -> permanently blocks login until reinvited
    await CustomerPortalService.update_portal_status(
        db=db_session,
        tenant_id=tenant.id,
        customer_id=customer.id,
        actor_user_id=admin_user.id,
        target_status="REVOKED",
        reason="Contract terminated",
    )
    with pytest.raises(ForbiddenError):
        await svc.login(
            db=db_session,
            email="summit@builders.local",
            password="SummitPortal#2026!",
        )


@pytest.mark.asyncio
async def test_customer_portal_overview_is_strictly_customer_isolated(
    db_session: AsyncSession,
) -> None:
    """Verifies client overview tracker exposes only consignments/samples owned by the signed-in customer."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "ISOLATION")
    await set_tenant_context(db_session, tenant.id)

    cust_a = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Alpha Concrete Co", "alpha@concrete.local"),
        actor_id=admin_user.id,
    )
    cust_b = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=_make_customer_request("Beta Asphalt Co", "beta@asphalt.local"),
        actor_id=admin_user.id,
    )

    svc = CustomerPortalService(email_service=_SpyEmailService())
    inv_a = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=cust_a.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="alpha@concrete.local"),
    )
    tok_a = await svc.accept_invitation(
        db=db_session,
        payload=AcceptCustomerInviteRequest(
            token=_extract_token(inv_a.activation_url),
            password="AlphaPortal#2026!",
        ),
    )

    inv_b = await svc.send_customer_portal_invite(
        db=db_session,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        customer_id=cust_b.id,
        actor_user_id=admin_user.id,
        payload=CustomerPortalInviteRequest(email="beta@asphalt.local"),
    )
    tok_b = await svc.accept_invitation(
        db=db_session,
        payload=AcceptCustomerInviteRequest(
            token=_extract_token(inv_b.activation_url),
            password="BetaPortal#2026!",
        ),
    )

    # Create a real InwardEntry solely belonging to Customer A
    await set_tenant_context(db_session, tenant.id)
    entry_a = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-PORTAL-{uuid.uuid4().hex[:6].upper()}",
        customer_id=cust_a.id,
        received_date=datetime.now(UTC),
        received_by_id=admin_user.id,
        delivery_mode="HAND_DELIVERY",
        seal_intact=True,
        status="RECEIVED",
        total_items_count=1,
        total_samples_count=1,
        is_downstream_locked=False,
    )
    db_session.add(entry_a)
    await db_session.flush()
    db_session.add(
        InwardItem(
            tenant_id=tenant.id,
            inward_entry_id=entry_a.id,
            item_index=1,
            sample_name="M30 Concrete Cube",
            quantity=Decimal("1.000"),
        )
    )
    await db_session.commit()

    ctx_a = await get_current_customer_context(
        request=_dummy_request(),
        authorization=f"Bearer {tok_a.access_token}",
        db=db_session,
    )
    ctx_b = await get_current_customer_context(
        request=_dummy_request(),
        authorization=f"Bearer {tok_b.access_token}",
        db=db_session,
    )

    overview_a = await CustomerPortalService.get_customer_overview(db=db_session, ctx=ctx_a)
    overview_b = await CustomerPortalService.get_customer_overview(db=db_session, ctx=ctx_b)

    assert overview_a.metrics.total_consignments == 1
    assert overview_a.consignments[0].inward_number == entry_a.inward_number
    assert overview_a.consignments[0].materials_summary == "M30 Concrete Cube"

    assert overview_b.metrics.total_consignments == 0
    assert overview_b.consignments == []


@pytest.mark.asyncio
async def test_send_invite_fails_cleanly_for_missing_customer(db_session: AsyncSession) -> None:
    """Verifies inviting an unknown customer ID raises NotFoundError."""
    lab, tenant, admin_user = await _create_portal_test_tenant(db_session, "MISSING")
    svc = CustomerPortalService(email_service=_SpyEmailService())
    with pytest.raises(NotFoundError):
        await svc.send_customer_portal_invite(
            db=db_session,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            customer_id=uuid.uuid4(),
            actor_user_id=admin_user.id,
            payload=CustomerPortalInviteRequest(email="ghost@client.local"),
        )
