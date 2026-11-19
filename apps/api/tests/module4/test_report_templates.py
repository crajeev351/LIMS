"""Tests for Module 4 Part 4.10 - Report & Document Configuration.

Verifies:
1. Anti-tampering mandatory quality field invariant (ULR, Job Card, Sample ID, Test Date, Signatory).
2. Omission of any mandatory quality field raises ValueError.
3. Header and footer configuration (branding, NABL emblem, QR code verification).
4. Forking platform master templates into tenant-scoped custom templates.
5. Revision versioning (v1 -> v2) for report templates.
6. Platform master template protection from tenant mutation.
7. Append-only configuration audit log recording.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.modules.catalogues.report_template_schemas import (
    CORE_MANDATORY_QUALITY_FIELDS,
    CreateReportTemplateRequest,
    CreateReportTemplateVersionRequest,
    FooterConfigSchema,
    HeaderConfigSchema,
    LayoutType,
    UpdateReportTemplateRequest,
    normalize_and_validate_quality_fields,
)
from app.modules.catalogues.report_template_service import ReportTemplateService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User, UserTenantMembership


async def set_super_admin_context(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', false)"))


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, false)"),
        {"tenant_id": str(tenant_id)},
    )


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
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


@pytest_asyncio.fixture
async def setup_report_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"RPT_TYPE_{suffix}",
        name=f"Report Testing Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Accredited Reporting Lab {suffix}",
        legal_name=f"Accredited Reporting Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"reports_{suffix}@lab.test",
        address_line1="600 Certification Highway",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-rpt-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"techmanager_{suffix}@lab.test",
        normalized_email=f"techmanager_{suffix}@lab.test",
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    membership = UserTenantMembership(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        user_id=user.id,
        status="ACTIVE",
    )
    db_session.add(membership)
    await db_session.flush()

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    return {
        "lab": lab,
        "tenant_id": tenant_id,
        "user": user,
    }


@pytest.mark.asyncio
async def test_anti_tamper_mandatory_quality_fields_invariant():
    """Enforces ISO 17025 anti-tampering invariant: core quality fields cannot be omitted."""
    # 1. Valid list containing all 5 mandatory fields passes
    valid_fields = [
        "ulr_number",
        "job_card_no",
        "sample_id",
        "test_date",
        "authorized_signatory",
        "customer_name",
    ]
    normalized = normalize_and_validate_quality_fields(valid_fields)
    for core in CORE_MANDATORY_QUALITY_FIELDS:
        assert core in normalized

    # 2. Missing ULR raises ValueError
    missing_ulr = ["job_card_no", "sample_id", "test_date", "authorized_signatory"]
    with pytest.raises(
        ValueError,
        match="Mandatory quality field invariant violated: missing required fields:.*ULR",
    ):
        normalize_and_validate_quality_fields(missing_ulr)

    # 3. Missing Authorized Signatory raises ValueError
    missing_signatory = ["ULR", "JOB_CARD_NO", "SAMPLE_ID", "TEST_DATE"]
    with pytest.raises(
        ValueError,
        match="Mandatory quality field invariant violated: missing required fields:.*AUTHORIZED_SIGNATORY",
    ):
        normalize_and_validate_quality_fields(missing_signatory)


@pytest.mark.asyncio
async def test_report_template_creation_and_branding(db_session: AsyncSession, setup_report_env):
    """Verifies report template creation with header branding and QR verification config."""
    env = setup_report_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    code = f"RPT_CIVIL_{uuid.uuid4().hex[:6]}"
    header = HeaderConfigSchema(
        show_logo=True,
        logo_position="LEFT",
        show_nabl_logo=True,
        nabl_logo_position="RIGHT",
        lab_name="Accredited Testing Facility",
        contact_details="Tel: +91 9876543210 | info@lab.test",
    )
    footer = FooterConfigSchema(
        show_qr_code=True,
        qr_code_position="LEFT",
        show_signatures=True,
    )

    req = CreateReportTemplateRequest(
        code=code,
        name="Civil Standard Test Certificate",
        layout_type=LayoutType.STANDARD_PORTRAIT,
        header_config=header,
        footer_config=footer,
        mandatory_quality_fields=list(CORE_MANDATORY_QUALITY_FIELDS),
    )

    template = await ReportTemplateService.create_template(db_session, req, tenant_id=tenant_id)
    assert template.id is not None
    assert template.code == code
    assert template.version == 1
    assert template.header_config["show_nabl_logo"] is True
    assert template.footer_config["show_qr_code"] is True

    # Verify audit log was recorded
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "REPORT_TEMPLATE",
        ConfigurationAuditLog.entity_id == template.id,
        ConfigurationAuditLog.action == "CREATE",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_fork_master_template_and_version_bumping(db_session: AsyncSession, setup_report_env):
    """Verifies forking platform master template and version revision (v1 -> v2)."""
    env = setup_report_env
    tenant_id = env["tenant_id"]

    # 1. Super admin creates platform master template (tenant_id = None)
    await set_super_admin_context(db_session)
    master_code = f"PLAT_RPT_{uuid.uuid4().hex[:6]}"
    master = await ReportTemplateService.create_template(
        db_session,
        CreateReportTemplateRequest(
            code=master_code,
            name="Platform Standard Certificate Blueprint",
            layout_type=LayoutType.STANDARD_PORTRAIT,
            header_config=HeaderConfigSchema(show_logo=True),
            footer_config=FooterConfigSchema(show_qr_code=True),
            mandatory_quality_fields=list(CORE_MANDATORY_QUALITY_FIELDS),
        ),
        tenant_id=None,
    )

    # 2. Tenant lab forks platform master template
    await set_tenant_context(db_session, tenant_id)
    forked = await ReportTemplateService.fork_master_template(
        db_session,
        master.id,
        tenant_id=tenant_id,
        new_code=f"LAB_FORK_{uuid.uuid4().hex[:4]}",
    )
    assert forked.tenant_id == tenant_id
    assert forked.version == 1
    assert "(Customized)" in forked.name

    # 3. Create new version (v2) of the forked template
    v2 = await ReportTemplateService.create_new_version(
        db_session,
        forked.id,
        CreateReportTemplateVersionRequest(
            name=f"{forked.name} Revision 2",
            layout_type=LayoutType.DETAILED_TABULAR,
        ),
        tenant_id=tenant_id,
    )
    assert v2.version == 2
    assert v2.code == forked.code
    assert v2.layout_type == "DETAILED_TABULAR"


@pytest.mark.asyncio
async def test_platform_master_template_immutability(db_session: AsyncSession, setup_report_env):
    """Verifies that platform master templates cannot be modified or deleted by tenant laboratories."""
    env = setup_report_env
    tenant_id = env["tenant_id"]

    # Create platform template as Super Admin
    await set_super_admin_context(db_session)
    platform_code = f"PLAT_IMMUT_{uuid.uuid4().hex[:6]}"
    platform_tpl = await ReportTemplateService.create_template(
        db_session,
        CreateReportTemplateRequest(
            code=platform_code,
            name="Immutable Master Report",
            layout_type=LayoutType.STANDARD_PORTRAIT,
            header_config=HeaderConfigSchema(),
            footer_config=FooterConfigSchema(),
            mandatory_quality_fields=list(CORE_MANDATORY_QUALITY_FIELDS),
        ),
        tenant_id=None,
    )

    # Switch to tenant context
    await set_tenant_context(db_session, tenant_id)

    # Tenant lab attempting to update platform master template gets ForbiddenError
    with pytest.raises(
        ForbiddenError, match="Platform master templates cannot be modified by laboratory tenants"
    ):
        await ReportTemplateService.update_template(
            db_session,
            platform_tpl.id,
            UpdateReportTemplateRequest(name="Illegitimate Modification"),
            tenant_id=tenant_id,
        )

    # Tenant lab attempting to delete platform master template gets ForbiddenError
    with pytest.raises(ForbiddenError, match="cannot delete platform master templates"):
        await ReportTemplateService.delete_template(
            db_session,
            platform_tpl.id,
            tenant_id=tenant_id,
        )
