"""Unit and integration tests for record_audit_log helper and automatic sensitive data redaction."""

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.audit import record_audit_log
from app.core.config import get_settings
from app.core.logging import REQUEST_ID_CTX
from app.modules.common.enums import ActorType


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated AsyncSession with NullPool engine for audit helper testing."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_record_audit_log_persists_clean_record(db_session: AsyncSession) -> None:
    """Verifies that record_audit_log correctly populates and flushes an AuditLog database entity."""
    actor_id = uuid.uuid4()
    target_id = uuid.uuid4()
    req_id = "req_audit_test_12345"

    entry = await record_audit_log(
        session=db_session,
        actor_type=ActorType.PLATFORM_ADMIN,
        actor_id=actor_id,
        action="LABORATORY_SUSPENDED",
        entity_type="Laboratory",
        entity_id=target_id,
        request_id=req_id,
        ip_address="10.0.0.1",
        user_agent="Mozilla/5.0 TestBrowser",
        before_state={"status": "ACTIVE", "seat_count": 10},
        after_state={"status": "SUSPENDED", "seat_count": 10},
    )

    assert entry.id is not None
    assert entry.actor_type == "PLATFORM_ADMIN"
    assert entry.actor_id == actor_id
    assert entry.action == "LABORATORY_SUSPENDED"
    assert entry.entity_type == "Laboratory"
    assert entry.entity_id == str(target_id)
    assert entry.correlation_id == req_id
    assert entry.ip_address == "10.0.0.1"
    assert entry.details == {
        "before": {"status": "ACTIVE", "seat_count": 10},
        "after": {"status": "SUSPENDED", "seat_count": 10},
    }


@pytest.mark.asyncio
async def test_record_audit_log_automatic_sensitive_redaction(db_session: AsyncSession) -> None:
    """Proves that passwords, tokens, full license keys, and OTPs are automatically redacted in audit details."""
    target_id = uuid.uuid4()

    sensitive_before = {
        "user_email": "admin@imperiumofficial.in",
        "password": "MySuperSecretPassword123!",
        "auth_token": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.dummy.sig",
    }
    sensitive_after = {
        "user_email": "admin@imperiumofficial.in",
        "license_key": "1234 5678 9012 3456",
        "otp_code": "987654",
        "nested": {
            "api_key": "mock_sample_key_for_testing_12345",  # gitleaks:allow
            "safe_field": "public_data",
        },
    }

    entry = await record_audit_log(
        session=db_session,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
        action="CREDENTIAL_ROTATION",
        entity_type="User",
        entity_id=target_id,
        before_state=sensitive_before,
        after_state=sensitive_after,
    )

    details = entry.details
    assert details is not None

    # Before state redaction
    assert details["before"]["password"] == "[REDACTED]"
    assert details["before"]["auth_token"] == "[REDACTED]"
    assert details["before"]["user_email"] == "admin@imperiumofficial.in"

    # After state redaction
    assert details["after"]["license_key"] == "[REDACTED]"
    assert details["after"]["otp_code"] == "[REDACTED]"
    assert details["after"]["nested"]["api_key"] == "[REDACTED]"
    assert details["after"]["nested"]["safe_field"] == "public_data"


@pytest.mark.asyncio
async def test_record_audit_log_inherits_contextvar_request_id(db_session: AsyncSession) -> None:
    """Verifies that record_audit_log automatically inherits correlation ID from ContextVar."""
    REQUEST_ID_CTX.set("contextvar-trace-999")
    entry = await record_audit_log(
        session=db_session,
        actor_type=ActorType.PLATFORM_ADMIN,
        action="VIEW_REPORTS",
        entity_type="Report",
        entity_id="rep_1",
    )
    assert entry.correlation_id == "contextvar-trace-999"
