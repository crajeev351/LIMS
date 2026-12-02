"""Service layer for Laboratory Test Catalogue Activation, Base Pricing, and Dynamic Contract Engine."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.billing.models_config import HsnSacMaster
from app.modules.billing.tax_schemas import TaxCalculationLineInput, TaxCalculationRequest
from app.modules.billing.tax_service import TaxEngineService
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
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.formulas.parser import extract_variables
from app.modules.users.models import LaboratorySection


class LabTestService:
    """Business operations for laboratory test activation, base pricing, and customer rate calculation."""

    @classmethod
    async def _get_formula_overrides_map(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> dict[str, uuid.UUID]:
        stmt = select(LaboratoryOperationalSettings.custom_settings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
        custom_settings = (await db.execute(stmt)).scalar_one_or_none() or {}
        raw_map = (
            custom_settings.get("test_formula_overrides", {})
            if isinstance(custom_settings, dict)
            else {}
        )
        parsed: dict[str, uuid.UUID] = {}
        if isinstance(raw_map, dict):
            for k, v in raw_map.items():
                if v:
                    try:
                        parsed[str(k)] = uuid.UUID(str(v))
                    except (ValueError, TypeError):
                        continue
        return parsed

    @classmethod
    async def _resolve_formula_metadata_map(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        items: list[LaboratoryEnabledTest],
    ) -> dict[uuid.UUID, dict[str, object]]:
        """Resolves effective formula details and dynamic input parameters for enabled tests."""
        overrides = await cls._get_formula_overrides_map(db, tenant_id)
        formula_ids: set[uuid.UUID] = set()
        effective_by_item: dict[uuid.UUID, uuid.UUID] = {}
        for item in items:
            eff_fid = overrides.get(str(item.master_test_id)) or (
                item.master_test.formula_id if item.master_test else None
            )
            if eff_fid:
                effective_by_item[item.id] = eff_fid
                formula_ids.add(eff_fid)

        if not formula_ids:
            return {}

        f_rows = (
            (
                await db.execute(
                    select(CalculationFormula).where(CalculationFormula.id.in_(list(formula_ids)))
                )
            )
            .scalars()
            .all()
        )
        f_by_id = {f.id: f for f in f_rows}

        fv_rows = (
            (
                await db.execute(
                    select(FormulaVersion)
                    .where(FormulaVersion.formula_id.in_(list(formula_ids)))
                    .order_by(FormulaVersion.version_number.desc())
                )
            )
            .scalars()
            .all()
        )
        fv_by_formula: dict[uuid.UUID, FormulaVersion] = {}
        for fv in fv_rows:
            parent_f = f_by_id.get(fv.formula_id)
            if fv.formula_id not in fv_by_formula:
                fv_by_formula[fv.formula_id] = fv
            elif parent_f and parent_f.current_version_id == fv.id:
                fv_by_formula[fv.formula_id] = fv

        result: dict[uuid.UUID, dict[str, object]] = {}
        for item_id, fid in effective_by_item.items():
            f_obj = f_by_id.get(fid)
            if not f_obj:
                continue
            fv_obj = fv_by_formula.get(fid)
            params: list[dict[str, object]] = []
            if fv_obj:
                declared = fv_obj.input_parameters or []
                seen_vars: set[str] = set()
                for p in declared:
                    if not isinstance(p, dict):
                        continue
                    vname = str(p.get("name") or p.get("parameter_id") or p.get("id") or "").strip()
                    if vname:
                        seen_vars.add(vname)
                        params.append(
                            {
                                "id": vname,
                                "name": str(p.get("label") or p.get("description") or vname),
                                "unit": p.get("unit_symbol") or p.get("unit") or "",
                                "required": bool(p.get("required", True)),
                            }
                        )
                try:
                    ast_vars = extract_variables(fv_obj.expression)
                except Exception:
                    ast_vars = []
                for vname in ast_vars:
                    if vname not in seen_vars:
                        params.append(
                            {
                                "id": vname,
                                "name": vname.replace("_", " ").title(),
                                "unit": "",
                                "required": True,
                            }
                        )
            result[item_id] = {
                "formula_id": f_obj.id,
                "formula_code": f_obj.code,
                "formula_name": f_obj.name,
                "formula_expression": fv_obj.expression if fv_obj else None,
                "formula_parameters": params,
            }
        return result

    @staticmethod
    def _to_enabled_response(
        item: LaboratoryEnabledTest,
        formula_meta: dict[str, object] | None = None,
    ) -> LaboratoryEnabledTestResponse:
        """Transforms LaboratoryEnabledTest to LaboratoryEnabledTestResponse."""
        master_code = item.master_test.code if item.master_test else None
        master_name = item.master_test.name if item.master_test else None
        discipline = item.master_test.discipline if item.master_test else None
        meta = formula_meta or {}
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
            tax_configuration_id=item.tax_configuration_id,
            hsn_sac_id=item.hsn_sac_id,
            is_accredited=item.is_accredited,
            turnaround_days=item.turnaround_days,
            is_enabled=item.is_enabled,
            formula_id=meta.get("formula_id")
            or (item.master_test.formula_id if item.master_test else None),  # type: ignore[arg-type]
            formula_code=meta.get("formula_code"),  # type: ignore[arg-type]
            formula_name=meta.get("formula_name"),  # type: ignore[arg-type]
            formula_expression=meta.get("formula_expression"),  # type: ignore[arg-type]
            formula_parameters=meta.get("formula_parameters") or [],  # type: ignore[arg-type]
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
        await set_tenant_context(db, tenant_id)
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

        resolved_sac_code = payload.sac_code.strip()
        if payload.tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.tax_configuration_id
            )
        if payload.hsn_sac_id is not None:
            hsn_row = await db.scalar(
                select(HsnSacMaster).where(
                    HsnSacMaster.id == payload.hsn_sac_id,
                    or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)),
                )
            )
            if not hsn_row:
                raise NotFoundError(f"HSN/SAC record '{payload.hsn_sac_id}' was not found.")
            resolved_sac_code = hsn_row.code

        # 4. Create enabled test record
        enabled_test = LaboratoryEnabledTest(
            tenant_id=tenant_id,
            laboratory_id=laboratory_id,
            master_test_id=payload.master_test_id,
            custom_formula_id=None,  # Spec decision 12: strictly NULL in Module 3
            section_id=payload.section_id,
            standard_price=payload.standard_price,
            minimum_price=payload.minimum_price,
            sac_code=resolved_sac_code,
            gst_rate_percent=payload.gst_rate_percent,
            tax_configuration_id=payload.tax_configuration_id,
            hsn_sac_id=payload.hsn_sac_id,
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
        f_meta = await cls._resolve_formula_metadata_map(db, tenant_id, [item])
        return cls._to_enabled_response(item, f_meta.get(item.id))

    @classmethod
    async def assign_formula_to_enabled_test(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        enabled_test_id: uuid.UUID,
        formula_id: uuid.UUID | None,
        sync_active_drafts: bool = True,
    ) -> LaboratoryEnabledTestResponse:
        """Links or switches the calculation formula for a lab test and syncs unlocked datasheets."""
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

        active_fv: FormulaVersion | None = None
        if formula_id is not None:
            f_stmt = select(CalculationFormula).where(
                CalculationFormula.id == formula_id,
                or_(
                    CalculationFormula.tenant_id.is_(None),
                    CalculationFormula.tenant_id == tenant_id,
                ),
            )
            formula = (await db.execute(f_stmt)).scalar_one_or_none()
            if not formula:
                raise NotFoundError(f"Calculation formula '{formula_id}' was not found.")

            if formula.current_version_id:
                active_fv = (
                    await db.execute(
                        select(FormulaVersion).where(
                            FormulaVersion.id == formula.current_version_id
                        )
                    )
                ).scalar_one_or_none()
            if active_fv is None:
                active_fv = (
                    (
                        await db.execute(
                            select(FormulaVersion)
                            .where(FormulaVersion.formula_id == formula.id)
                            .order_by(FormulaVersion.version_number.desc())
                        )
                    )
                    .scalars()
                    .first()
                )

        # If MasterTest belongs to this tenant, update directly cleanly
        if item.master_test and item.master_test.tenant_id == tenant_id:
            item.master_test.formula_id = formula_id

        # Always persist tenant-level override cleanly in LaboratoryOperationalSettings.custom_settings
        # (preserves Module 3 constraint chk_custom_formula_prohibited keeping custom_formula_id NULL)
        settings_stmt = select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
        settings_obj = (await db.execute(settings_stmt)).scalar_one_or_none()
        if settings_obj:
            custom_map = dict(settings_obj.custom_settings or {})
            overrides = dict(custom_map.get("test_formula_overrides") or {})
            if formula_id is not None:
                overrides[str(item.master_test_id)] = str(formula_id)
            else:
                overrides.pop(str(item.master_test_id), None)
            custom_map["test_formula_overrides"] = overrides
            settings_obj.custom_settings = custom_map

        # Sync unlocked / unsubmitted draft test records so technician datasheets pick up new parameters
        if sync_active_drafts:
            from app.modules.scheduling.models import TestRecord
            from app.modules.testing_execution.models import DatasheetRecord

            tr_rows = (
                (
                    await db.execute(
                        select(TestRecord).where(
                            TestRecord.tenant_id == tenant_id,
                            TestRecord.lab_test_id == item.id,
                            TestRecord.status.in_(
                                ["CREATED", "SCHEDULED", "ASSIGNED", "IN_PROGRESS"]
                            ),
                        )
                    )
                )
                .scalars()
                .all()
            )
            tr_ids = [tr.id for tr in tr_rows]
            locked_tr_ids: set[uuid.UUID] = set()
            if tr_ids:
                ds_rows = (
                    await db.execute(
                        select(
                            DatasheetRecord.test_record_id,
                            DatasheetRecord.is_locked,
                            DatasheetRecord.status,
                        ).where(
                            DatasheetRecord.tenant_id == tenant_id,
                            DatasheetRecord.test_record_id.in_(tr_ids),
                        )
                    )
                ).all()
                for ds_tr_id, is_locked, ds_status in ds_rows:
                    if is_locked or ds_status in ("SUBMITTED", "APPROVED"):
                        locked_tr_ids.add(ds_tr_id)
            for tr in tr_rows:
                if tr.id not in locked_tr_ids:
                    tr.pinned_formula_id = formula_id
                    tr.pinned_formula_version = active_fv.version_number if active_fv else None

        await db.flush()
        f_meta = await cls._resolve_formula_metadata_map(db, tenant_id, [item])
        return cls._to_enabled_response(item, f_meta.get(item.id))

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
        f_meta_map = await cls._resolve_formula_metadata_map(db, tenant_id, list(items))
        return LaboratoryEnabledTestListResponse(
            items=[cls._to_enabled_response(it, f_meta_map.get(it.id)) for it in items],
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
        await set_tenant_context(db, tenant_id)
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
        if payload.tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.tax_configuration_id
            )
            item.tax_configuration_id = payload.tax_configuration_id
        if payload.hsn_sac_id is not None:
            hsn_row = await db.scalar(
                select(HsnSacMaster).where(
                    HsnSacMaster.id == payload.hsn_sac_id,
                    or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)),
                )
            )
            if not hsn_row:
                raise NotFoundError(f"HSN/SAC record '{payload.hsn_sac_id}' was not found.")
            item.hsn_sac_id = hsn_row.id
            item.sac_code = hsn_row.code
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
        await set_tenant_context(db, tenant_id)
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

        # 3. Compute financial breakdown via unified Module 9 TaxEngine when linked
        subtotal = round(unit_rate * Decimal(payload.quantity), 2)
        resolved_sac = enabled_test.sac_code
        if enabled_test.tax_configuration_id is not None or enabled_test.hsn_sac_id is not None:
            tax_calc = await TaxEngineService.calculate_tax(
                db,
                tenant_id,
                TaxCalculationRequest(
                    customer_id=payload.customer_id,
                    as_of_date=exec_date,
                    override_supply_category="INTRA_STATE" if payload.customer_id is None else None,
                    lines=[
                        TaxCalculationLineInput(
                            taxable_value=subtotal,
                            tax_configuration_id=enabled_test.tax_configuration_id,
                            hsn_sac_id=enabled_test.hsn_sac_id,
                        )
                    ],
                ),
            )
            line_res = tax_calc.lines[0]
            resolved_sac = line_res.hsn_sac_code or resolved_sac
            gst_percent = line_res.total_tax_rate_percent
            gst_amount = tax_calc.total_tax_amount
            total_price = tax_calc.grand_total
        else:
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
            sac_code=resolved_sac,
            gst_rate_percent=gst_percent,
            gst_amount=gst_amount,
            total_price=total_price,
            is_accredited=enabled_test.is_accredited,
            turnaround_days=enabled_test.turnaround_days,
        )
