"""Service layer for Laboratory Test Catalogue Activation, Base Pricing, and Dynamic Contract Engine."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.catalogues.lab_test_schemas import (
    CreatePricingRuleRequest,
    EnableMasterTestRequest,
    LaboratoryEnabledTestListResponse,
    LaboratoryEnabledTestResponse,
    PriceQuoteCalculationRequest,
    PriceQuoteCalculationResponse,
    TestPricingRuleResponse,
    UpdateEnabledTestRequest,
    UpdatePricingRuleRequest,
)
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest, TestPricingRule
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.users.models import LaboratorySection


class LabTestService:
    """Business operations for laboratory test activation, base pricing, and customer rate calculation."""

    @staticmethod
    def _to_enabled_response(item: LaboratoryEnabledTest) -> LaboratoryEnabledTestResponse:
        """Transforms LaboratoryEnabledTest to LaboratoryEnabledTestResponse."""
        master_code = item.master_test.code if item.master_test else None
        master_name = item.master_test.name if item.master_test else None
        discipline = item.master_test.discipline if item.master_test else None
        return LaboratoryEnabledTestResponse(
            id=item.id,
            tenant_id=item.tenant_id,
            laboratory_id=item.laboratory_id,
            master_test_id=item.master_test_id,
            master_test_code=master_code,
            master_test_name=master_name,
            discipline=discipline,
            section_id=item.section_id,
            standard_price=item.standard_price,
            minimum_price=item.minimum_price,
            sac_code=item.sac_code,
            gst_rate_percent=item.gst_rate_percent,
            is_accredited=item.is_accredited,
            turnaround_days=item.turnaround_days,
            is_enabled=item.is_enabled,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    @staticmethod
    def _to_rule_response(rule: TestPricingRule) -> TestPricingRuleResponse:
        """Transforms TestPricingRule to TestPricingRuleResponse."""
        return TestPricingRuleResponse(
            id=rule.id,
            tenant_id=rule.tenant_id,
            laboratory_enabled_test_id=rule.laboratory_enabled_test_id,
            customer_id=rule.customer_id,
            rate=rule.rate,
            effective_from=rule.effective_from,
            effective_to=rule.effective_to,
            is_active=rule.is_active,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )

    @classmethod
    async def enable_master_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        payload: EnableMasterTestRequest,
    ) -> LaboratoryEnabledTestResponse:
        """Activates a canonical master test for a laboratory facility with base pricing."""
        # 1. Verify master test exists and is accessible
        mt_stmt = select(MasterTest).where(
            MasterTest.id == payload.master_test_id,
            or_(MasterTest.tenant_id.is_(None), MasterTest.tenant_id == tenant_id),
            MasterTest.is_active.is_(True),
        )
        master_test = (await db.execute(mt_stmt)).scalar_one_or_none()
        if not master_test:
            raise NotFoundError(
                f"Master test with ID '{payload.master_test_id}' was not found in the catalogue."
            )

        # 2. Verify section if provided
        if payload.section_id is not None:
            sec_stmt = select(LaboratorySection).where(
                LaboratorySection.id == payload.section_id,
                LaboratorySection.tenant_id == tenant_id,
                LaboratorySection.is_active.is_(True),
            )
            section = (await db.execute(sec_stmt)).scalar_one_or_none()
            if not section:
                raise NotFoundError(
                    f"Laboratory section with ID '{payload.section_id}' was not found."
                )

        # 3. Prevent duplicate activation
        dup_stmt = select(LaboratoryEnabledTest).where(
            LaboratoryEnabledTest.tenant_id == tenant_id,
            LaboratoryEnabledTest.master_test_id == payload.master_test_id,
        )
        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(
                f"Master test '{master_test.code}' is already activated for this laboratory."
            )

        # 4. Create enabled test record
        enabled_test = LaboratoryEnabledTest(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            master_test_id=payload.master_test_id,
            custom_formula_id=None,  # Spec decision 12: strictly NULL in Module 3
            section_id=payload.section_id,
            standard_price=payload.standard_price,
            minimum_price=payload.minimum_price,
            sac_code=payload.sac_code.strip(),
            gst_rate_percent=payload.gst_rate_percent,
            is_accredited=payload.is_accredited,
            turnaround_days=payload.turnaround_days,
            is_enabled=payload.is_enabled,
        )
        db.add(enabled_test)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="LABORATORY_ENABLED_TEST",
            entity_id=enabled_test.id,
            action="CREATE",
            after_state={
                "master_test_id": str(enabled_test.master_test_id),
                "standard_price": str(enabled_test.standard_price),
                "is_enabled": enabled_test.is_enabled,
            },
        )

        # Re-fetch with relationship
        return await cls.get_enabled_test(db, tenant_id, enabled_test.id)

    @classmethod
    async def get_enabled_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
    ) -> LaboratoryEnabledTestResponse:
        """Retrieves a single activated laboratory test item."""
        stmt = (
            select(LaboratoryEnabledTest)
            .options(selectinload(LaboratoryEnabledTest.master_test))
            .where(
                LaboratoryEnabledTest.id == enabled_test_id,
                LaboratoryEnabledTest.tenant_id == tenant_id,
            )
        )
        item = (await db.execute(stmt)).scalar_one_or_none()
        if not item:
            raise NotFoundError(f"Enabled test with ID '{enabled_test_id}' was not found.")
        return cls._to_enabled_response(item)

    @classmethod
    async def list_enabled_tests(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        section_id: uuid.UUID | None = None,
        is_enabled: bool | None = True,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> LaboratoryEnabledTestListResponse:
        """Lists activated laboratory tests with optional search and section filtering."""
        query = (
            select(LaboratoryEnabledTest)
            .options(selectinload(LaboratoryEnabledTest.master_test))
            .join(MasterTest, MasterTest.id == LaboratoryEnabledTest.master_test_id)
            .where(
                LaboratoryEnabledTest.tenant_id == tenant_id,
                LaboratoryEnabledTest.laboratory_id == laboratory_id,
            )
        )

        if section_id is not None:
            query = query.where(LaboratoryEnabledTest.section_id == section_id)

        if is_enabled is not None:
            query = query.where(LaboratoryEnabledTest.is_enabled == is_enabled)

        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                or_(
                    MasterTest.code.ilike(term),
                    MasterTest.name.ilike(term),
                )
            )

        # Count total matching
        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        # Sort and paginate
        query = query.order_by(MasterTest.code.asc())
        query = query.offset((page - 1) * page_size).limit(page_size)

        items = (await db.execute(query)).scalars().all()
        return LaboratoryEnabledTestListResponse(
            items=[cls._to_enabled_response(it) for it in items],
            total=total,
        )

    @classmethod
    async def update_enabled_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
        payload: UpdateEnabledTestRequest,
    ) -> LaboratoryEnabledTestResponse:
        """Modifies pricing, section mapping, turnaround time, or accreditation parameters."""
        stmt = (
            select(LaboratoryEnabledTest)
            .options(selectinload(LaboratoryEnabledTest.master_test))
            .where(
                LaboratoryEnabledTest.id == enabled_test_id,
                LaboratoryEnabledTest.tenant_id == tenant_id,
            )
        )
        item = (await db.execute(stmt)).scalar_one_or_none()
        if not item:
            raise NotFoundError(f"Enabled test with ID '{enabled_test_id}' was not found.")

        if payload.section_id is not None:
            sec_stmt = select(LaboratorySection).where(
                LaboratorySection.id == payload.section_id,
                LaboratorySection.tenant_id == tenant_id,
            )
            if not (await db.execute(sec_stmt)).scalar_one_or_none():
                raise NotFoundError(
                    f"Laboratory section with ID '{payload.section_id}' was not found."
                )
            item.section_id = payload.section_id

        # Price floor validation
        effective_standard = (
            payload.standard_price if payload.standard_price is not None else item.standard_price
        )
        effective_minimum = (
            payload.minimum_price if payload.minimum_price is not None else item.minimum_price
        )
        if effective_standard < effective_minimum:
            raise ValidationError(
                f"Standard base price ({effective_standard}) cannot be lower than "
                f"the minimum floor price ({effective_minimum})."
            )

        if payload.standard_price is not None:
            item.standard_price = payload.standard_price
        if payload.minimum_price is not None:
            item.minimum_price = payload.minimum_price
        if payload.sac_code is not None:
            item.sac_code = payload.sac_code.strip()
        if payload.gst_rate_percent is not None:
            item.gst_rate_percent = payload.gst_rate_percent
        if payload.is_accredited is not None:
            item.is_accredited = payload.is_accredited
        if payload.turnaround_days is not None:
            item.turnaround_days = payload.turnaround_days
        if payload.is_enabled is not None:
            item.is_enabled = payload.is_enabled

        await db.flush()
        return cls._to_enabled_response(item)

    @classmethod
    async def disable_enabled_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
    ) -> LaboratoryEnabledTestResponse:
        """Deactivates a laboratory enabled test (retaining historical pricing and test logs)."""
        stmt = (
            select(LaboratoryEnabledTest)
            .options(selectinload(LaboratoryEnabledTest.master_test))
            .where(
                LaboratoryEnabledTest.id == enabled_test_id,
                LaboratoryEnabledTest.tenant_id == tenant_id,
            )
        )
        item = (await db.execute(stmt)).scalar_one_or_none()
        if not item:
            raise NotFoundError(f"Enabled test with ID '{enabled_test_id}' was not found.")

        item.is_enabled = False
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="LABORATORY_ENABLED_TEST",
            entity_id=item.id,
            action="UPDATE",
            before_state={"is_enabled": True},
            after_state={"is_enabled": False},
        )

        return cls._to_enabled_response(item)

    # --------------------------------------------------------------------------
    # Contractual Pricing Rules Management
    # --------------------------------------------------------------------------

    @classmethod
    async def create_pricing_rule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
        payload: CreatePricingRuleRequest,
    ) -> TestPricingRuleResponse:
        """Configures a contractual or customer-specific test pricing override."""
        stmt = select(LaboratoryEnabledTest).where(
            LaboratoryEnabledTest.id == enabled_test_id,
            LaboratoryEnabledTest.tenant_id == tenant_id,
        )
        enabled_test = (await db.execute(stmt)).scalar_one_or_none()
        if not enabled_test:
            raise NotFoundError(f"Enabled test with ID '{enabled_test_id}' was not found.")

        # Floor price check invariant
        if payload.rate < enabled_test.minimum_price:
            raise ValidationError(
                f"Contractual rate ({payload.rate}) cannot be below the test "
                f"minimum floor price ({enabled_test.minimum_price})."
            )

        rule = TestPricingRule(
            tenant_id=tenant_id,
            laboratory_enabled_test_id=enabled_test_id,
            customer_id=payload.customer_id,
            rate=payload.rate,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            is_active=payload.is_active,
        )
        db.add(rule)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING",
            entity_id=rule.id,
            action="CREATE",
            after_state={
                "enabled_test_id": str(enabled_test_id),
                "customer_id": str(payload.customer_id) if payload.customer_id else None,
                "rate": str(payload.rate),
            },
        )

        return cls._to_rule_response(rule)

    @classmethod
    async def list_pricing_rules(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
    ) -> list[TestPricingRuleResponse]:
        """Lists all contractual pricing overrides for a specific enabled test."""
        # Verify ownership
        enabled_stmt = select(LaboratoryEnabledTest.id).where(
            LaboratoryEnabledTest.id == enabled_test_id,
            LaboratoryEnabledTest.tenant_id == tenant_id,
        )
        if not (await db.execute(enabled_stmt)).scalar_one_or_none():
            raise NotFoundError(f"Enabled test with ID '{enabled_test_id}' was not found.")

        rules_stmt = (
            select(TestPricingRule)
            .where(
                TestPricingRule.laboratory_enabled_test_id == enabled_test_id,
                TestPricingRule.tenant_id == tenant_id,
            )
            .order_by(TestPricingRule.effective_from.desc())
        )
        rules = (await db.execute(rules_stmt)).scalars().all()
        return [cls._to_rule_response(r) for r in rules]

    @classmethod
    async def update_pricing_rule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        rule_id: uuid.UUID,
        payload: UpdatePricingRuleRequest,
    ) -> TestPricingRuleResponse:
        """Modifies a contractual pricing rule."""
        stmt = (
            select(TestPricingRule)
            .options(selectinload(TestPricingRule.enabled_test))
            .where(
                TestPricingRule.id == rule_id,
                TestPricingRule.tenant_id == tenant_id,
            )
        )
        rule = (await db.execute(stmt)).scalar_one_or_none()
        if not rule:
            raise NotFoundError(f"Pricing rule with ID '{rule_id}' was not found.")

        if payload.rate is not None:
            if payload.rate < rule.enabled_test.minimum_price:
                raise ValidationError(
                    f"Contractual rate ({payload.rate}) cannot be below the test "
                    f"minimum floor price ({rule.enabled_test.minimum_price})."
                )
            rule.rate = payload.rate

        if payload.effective_from is not None:
            rule.effective_from = payload.effective_from
        if payload.effective_to is not None:
            rule.effective_to = payload.effective_to
        if payload.is_active is not None:
            rule.is_active = payload.is_active

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING",
            entity_id=rule.id,
            action="UPDATE",
            after_state={
                "rate": str(rule.rate),
                "is_active": rule.is_active,
            },
        )

        return cls._to_rule_response(rule)

    @classmethod
    async def delete_pricing_rule(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        rule_id: uuid.UUID,
    ) -> None:
        """Deletes a contractual pricing rule."""
        stmt = select(TestPricingRule).where(
            TestPricingRule.id == rule_id,
            TestPricingRule.tenant_id == tenant_id,
        )
        rule = (await db.execute(stmt)).scalar_one_or_none()
        if not rule:
            raise NotFoundError(f"Pricing rule with ID '{rule_id}' was not found.")

        await db.delete(rule)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="PRICING",
            entity_id=rule_id,
            action="DELETE",
            after_state={"rule_id": str(rule_id)},
        )

    # --------------------------------------------------------------------------
    # Dynamic Price Resolution & Quotation Engine
    # --------------------------------------------------------------------------

    @classmethod
    async def calculate_price_quote(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        payload: PriceQuoteCalculationRequest,
    ) -> PriceQuoteCalculationResponse:
        """Resolves contractual rates, computes subtotal, SAC, and GST breakdown for a quote."""
        # 1. Lookup enabled test in laboratory
        stmt = (
            select(LaboratoryEnabledTest)
            .options(selectinload(LaboratoryEnabledTest.master_test))
            .where(
                LaboratoryEnabledTest.tenant_id == tenant_id,
                LaboratoryEnabledTest.laboratory_id == laboratory_id,
                LaboratoryEnabledTest.master_test_id == payload.master_test_id,
                LaboratoryEnabledTest.is_enabled.is_(True),
            )
        )
        enabled_test = (await db.execute(stmt)).scalar_one_or_none()
        if not enabled_test:
            raise NotFoundError(
                f"Master test '{payload.master_test_id}' is not activated or available in this facility."
            )

        exec_date = payload.execution_date or date.today()

        # 2. Lookup customer-specific contractual pricing rule
        unit_rate = enabled_test.standard_price
        pricing_source = "STANDARD_RATE"

        if payload.customer_id is not None:
            rule_stmt = (
                select(TestPricingRule)
                .where(
                    TestPricingRule.laboratory_enabled_test_id == enabled_test.id,
                    TestPricingRule.tenant_id == tenant_id,
                    TestPricingRule.customer_id == payload.customer_id,
                    TestPricingRule.is_active.is_(True),
                    TestPricingRule.effective_from <= exec_date,
                    or_(
                        TestPricingRule.effective_to.is_(None),
                        TestPricingRule.effective_to >= exec_date,
                    ),
                )
                .order_by(TestPricingRule.effective_from.desc(), TestPricingRule.created_at.desc())
            )
            rule = (await db.execute(rule_stmt)).scalar_one_or_none()
            if rule:
                unit_rate = rule.rate
                pricing_source = "CONTRACT_RATE"

        # 3. Compute financial breakdown
        subtotal = round(unit_rate * Decimal(payload.quantity), 2)
        gst_percent = enabled_test.gst_rate_percent
        gst_amount = round(subtotal * (gst_percent / Decimal(100)), 2)
        total_price = subtotal + gst_amount

        return PriceQuoteCalculationResponse(
            master_test_id=enabled_test.master_test_id,
            master_test_code=enabled_test.master_test.code,
            master_test_name=enabled_test.master_test.name,
            customer_id=payload.customer_id,
            pricing_source=pricing_source,
            unit_rate=unit_rate,
            quantity=payload.quantity,
            subtotal=subtotal,
            sac_code=enabled_test.sac_code,
            gst_rate_percent=gst_percent,
            gst_amount=gst_amount,
            total_price=total_price,
            is_accredited=enabled_test.is_accredited,
            turnaround_days=enabled_test.turnaround_days,
        )
