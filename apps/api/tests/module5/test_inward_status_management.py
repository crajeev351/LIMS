"""Part 5.5 Inward & Sample Status Management Tests.

Verifies:
1. Inward consignment state machine transitions (RECEIVED -> UNDER_REVIEW -> ON_HOLD -> ACCEPTED).
2. Append-only status transition audit trail (InwardStatusHistory).
3. Invalid state transition enforcement and terminal state immutability.
4. Downstream lock protection against cancellation/rejection.
5. Sample operational status lifecycle decoupling (AVAILABLE_FOR_TESTING -> IN_TESTING -> TESTED_RETAINED -> CONSUMED_DISPOSED).
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.customers.schemas import CustomerCreateRequest
from app.modules.customers.service import CustomerService
from app.modules.inward.schemas import (
    InwardEntryCreateRequest,
    InwardItemCreate,
    InwardRequestedTestCreate,
    SampleCreate,
)
from app.modules.inward.service import InwardService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides an isolated AsyncSession bound to a NullPool engine per test function."""
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
    )
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    await engine.dispose()


async def setup_status_fixture(
    session: AsyncSession, suffix: str
) -> tuple[Laboratory, Tenant, User, uuid.UUID, uuid.UUID]:
    """Provisions lab, tenant, user, customer, and enabled test catalogue entries."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type_obj = LaboratoryType(
            code=f"TYPE_STS_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type Status {suffix}",
        )
        session.add(lab_type_obj)
        await session.flush()
        lab_type_id = lab_type_obj.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Status Facility {s}",
        legal_name=f"Status Facility {s} Ltd",
        contact_number="+919876543210",
        official_email=f"status_lab_{s}@limstest.local",
        address_line1="123 Testing Avenue",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    email_val = f"tech_{s}@limstest.local"
    user = User(
        email=email_val,
        normalized_email=email_val.lower().strip(),
        password_hash="argon2id$hashed_secure_password_123",
        is_active=True,
    )
    session.add(user)
    await session.commit()

    # Create enabled test in catalogue
    await set_tenant_context(session, tenant.id)
    master_test = (
        await session.execute(text("SELECT id FROM master_tests LIMIT 1"))
    ).scalar_one_or_none()
    if not master_test:
        mt = MasterTest(
            code=f"MT-STS-{s[:6].upper()}",
            name="Tensile Strength of Reinforcement Steel",
            turnaround_time_days=5,
            is_active=True,
        )
        session.add(mt)
        await session.flush()
        master_test_id = mt.id
    else:
        master_test_id = master_test

    enabled_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=master_test_id,
        standard_price=Decimal("1800.00"),
        is_enabled=True,
    )
    session.add(enabled_test)
    await session.commit()
    await set_tenant_context(session, tenant.id)

    cust_resp = await CustomerService.create_customer(
        db=session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name=f"Afcons Infrastructure {s}",
            customer_type="COMPANY",
            category="TIER_1_CORPORATE",
            city="Mumbai",
            mobile="+919820011223",
        ),
        actor_id=user.id,
    )

    return lab, tenant, user, cust_resp.id, enabled_test.id


# =========================================================================
# 1. State Machine Transitions & Audit History
# =========================================================================
@pytest.mark.asyncio
async def test_inward_valid_status_transitions_and_history(db_session: AsyncSession) -> None:
    """Verifies sequential state transitions and append-only status history logging."""
    _, tenant, user, cust_id, enabled_test_id = await setup_status_fixture(db_session, "VALID_STS")

    # 1. Create Inward Entry (starts at RECEIVED)
    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            status="RECEIVED",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="TMT Steel Bars Fe 500D",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )
    assert created.status == "RECEIVED"

    # 2. Transition RECEIVED -> UNDER_REVIEW
    t1 = await InwardService.transition_inward_status(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        new_status="UNDER_REVIEW",
        reason="Technician reviewing test feasibility and sample physical condition.",
        actor_id=user.id,
    )
    assert t1.status == "UNDER_REVIEW"

    # 3. Transition UNDER_REVIEW -> ON_HOLD
    t2 = await InwardService.transition_inward_status(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        new_status="ON_HOLD",
        reason="Awaiting customer clarification on mill test certificates.",
        actor_id=user.id,
    )
    assert t2.status == "ON_HOLD"

    # 4. Transition ON_HOLD -> UNDER_REVIEW
    t3 = await InwardService.transition_inward_status(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        new_status="UNDER_REVIEW",
        reason="MTC received and verified from site engineer.",
        actor_id=user.id,
    )
    assert t3.status == "UNDER_REVIEW"

    # 5. Transition UNDER_REVIEW -> ACCEPTED
    t4 = await InwardService.transition_inward_status(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        new_status="ACCEPTED",
        reason="Sample verified, parameters confirmed, and forwarded for testing schedule.",
        actor_id=user.id,
    )
    assert t4.status == "ACCEPTED"

    # 6. Verify Complete Status History Audit Trail
    history = await InwardService.get_inward_status_history(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
    )
    assert len(history) == 5

    assert history[0].previous_status == "NONE"
    assert history[0].new_status == "RECEIVED"

    assert history[1].previous_status == "RECEIVED"
    assert history[1].new_status == "UNDER_REVIEW"

    assert history[2].previous_status == "UNDER_REVIEW"
    assert history[2].new_status == "ON_HOLD"

    assert history[3].previous_status == "ON_HOLD"
    assert history[3].new_status == "UNDER_REVIEW"

    assert history[4].previous_status == "UNDER_REVIEW"
    assert history[4].new_status == "ACCEPTED"


# =========================================================================
# 2. Invalid Transition & Terminal State Enforcement
# =========================================================================
@pytest.mark.asyncio
async def test_inward_invalid_status_transition_rejected(db_session: AsyncSession) -> None:
    """Verifies that invalid state jumps and transitions out of terminal states are blocked."""
    _, tenant, user, cust_id, enabled_test_id = await setup_status_fixture(
        db_session, "INVALID_STS"
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            status="RECEIVED",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Aggregate 10mm",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )

    # 1. Attempt invalid transition RECEIVED -> DRAFT (cannot move backward to draft)
    with pytest.raises(ValueError) as exc1:
        await InwardService.transition_inward_status(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            new_status="DRAFT",
            actor_id=user.id,
        )
    assert "Invalid inward status transition" in str(exc1.value)

    # 2. Transition RECEIVED -> CANCELLED (Terminal state)
    cancelled = await InwardService.transition_inward_status(
        db=db_session,
        tenant_id=tenant.id,
        inward_id=created.id,
        new_status="CANCELLED",
        reason="Consignment cancelled at reception per customer verbal request.",
        actor_id=user.id,
    )
    assert cancelled.status == "CANCELLED"

    # 3. Attempt transition out of CANCELLED (terminal) -> MUST BE REJECTED
    with pytest.raises(ValueError) as exc2:
        await InwardService.transition_inward_status(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            new_status="RECEIVED",
            actor_id=user.id,
        )
    assert "Invalid inward status transition" in str(exc2.value)


# =========================================================================
# 3. Downstream Lock Protection
# =========================================================================
@pytest.mark.asyncio
async def test_inward_downstream_lock_blocks_cancellation(db_session: AsyncSession) -> None:
    """Verifies that when downstream job cards or reports exist, inward entry cannot be cancelled or rejected."""
    _, tenant, user, cust_id, enabled_test_id = await setup_status_fixture(
        db_session, "DOWNSTREAM_LOCK"
    )

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            status="RECEIVED",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Fly Ash Class F",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )

    # Simulate downstream lock (e.g. worksheet / testing scheduled)
    await set_tenant_context(db_session, tenant.id)
    entry_db = (
        await db_session.execute(
            text("SELECT id FROM inward_entries WHERE id = :id"),
            {"id": created.id},
        )
    ).scalar_one()
    await db_session.execute(
        text("UPDATE inward_entries SET is_downstream_locked = true WHERE id = :id"),
        {"id": entry_db},
    )
    await db_session.commit()
    await set_tenant_context(db_session, tenant.id)

    # Attempting to cancel downstream locked entry must fail
    with pytest.raises(ValueError) as exc:
        await InwardService.transition_inward_status(
            db=db_session,
            tenant_id=tenant.id,
            inward_id=created.id,
            new_status="CANCELLED",
            actor_id=user.id,
        )
    assert "locked by downstream testing activities" in str(exc.value)


# =========================================================================
# 4. Decoupled Sample Operational Status
# =========================================================================
@pytest.mark.asyncio
async def test_sample_operational_status_decoupling_and_transitions(
    db_session: AsyncSession,
) -> None:
    """Verifies that physical sample custody moves through operational states independently of inward consignment status."""
    _, tenant, user, cust_id, enabled_test_id = await setup_status_fixture(db_session, "OP_STS")

    created = await InwardService.create_inward_entry(
        db=db_session,
        tenant_id=tenant.id,
        req=InwardEntryCreateRequest(
            customer_id=cust_id,
            delivery_mode="HAND_DELIVERY",
            status="RECEIVED",
            items=[
                InwardItemCreate(
                    item_index=1,
                    sample_name="Structural Core Cylinder",
                    samples=[
                        SampleCreate(
                            sample_sub_index=1,
                            requested_tests=[
                                InwardRequestedTestCreate(lab_test_id=enabled_test_id)
                            ],
                        )
                    ],
                )
            ],
        ),
        actor_id=user.id,
    )

    sample_id = created.items[0].samples[0].id
    assert created.items[0].samples[0].operational_status == "AVAILABLE_FOR_TESTING"

    # 1. Transition AVAILABLE_FOR_TESTING -> IN_TESTING
    op1 = await InwardService.transition_sample_operational_status(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        new_status="IN_TESTING",
        reason="Transferred to mechanical test laboratory bench 3.",
        actor_id=user.id,
    )
    assert op1.operational_status == "IN_TESTING"

    # 2. Transition IN_TESTING -> TESTED_RETAINED
    op2 = await InwardService.transition_sample_operational_status(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        new_status="TESTED_RETAINED",
        reason="Testing completed; placed in retention storage room 2 for 30 days.",
        actor_id=user.id,
    )
    assert op2.operational_status == "TESTED_RETAINED"

    # 3. Transition TESTED_RETAINED -> CONSUMED_DISPOSED (Terminal)
    op3 = await InwardService.transition_sample_operational_status(
        db=db_session,
        tenant_id=tenant.id,
        sample_id=sample_id,
        new_status="CONSUMED_DISPOSED",
        reason="Retention period lapsed. Disposed via hazardous/solid waste contractor.",
        actor_id=user.id,
    )
    assert op3.operational_status == "CONSUMED_DISPOSED"

    # 4. Attempt transition out of CONSUMED_DISPOSED (terminal) -> MUST BE REJECTED
    with pytest.raises(ValueError) as exc:
        await InwardService.transition_sample_operational_status(
            db=db_session,
            tenant_id=tenant.id,
            sample_id=sample_id,
            new_status="AVAILABLE_FOR_TESTING",
            actor_id=user.id,
        )
    assert "Invalid sample operational status transition" in str(exc.value)

    # 5. Verify parent InwardEntry status remained untouched and decoupled
    inward_current = await InwardService.get_inward_entry(db_session, tenant.id, created.id)
    assert inward_current.status == "RECEIVED"
