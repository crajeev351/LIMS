"""Service layer for Central Master Test Catalogue Management."""

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.catalogues.master_test_schemas import (
    CreateMasterTestRequest,
    MasterTestListResponse,
    MasterTestResponse,
    UpdateMasterTestRequest,
)
from app.modules.catalogues.models import MasterTest, MeasurementUnit, TestMethod, TestStandard
from app.modules.configuration.audit_service import ConfigurationAuditService


class MasterTestService:
    """Business operations for the Central Master Test Catalogue."""

    @staticmethod
    def _to_response(test: MasterTest) -> MasterTestResponse:
        """Converts a MasterTest model instance to MasterTestResponse with linked denormalized fields."""
        return MasterTestResponse(
            id=test.id,
            tenant_id=test.tenant_id,
            code=test.code,
            name=test.name,
            discipline=test.discipline,
            sub_discipline=test.sub_discipline,
            department=test.department,
            default_section_id=test.default_section_id,
            standard_id=test.standard_id,
            standard_code=test.standard.code if test.standard else None,
            standard_name=test.standard.name if test.standard else None,
            method_id=test.method_id,
            method_code=test.method.code if test.method else None,
            formula_id=test.formula_id,
            formula_code=test.formula.code if getattr(test, "formula", None) else None,
            formula_name=test.formula.name if getattr(test, "formula", None) else None,
            default_unit_id=test.default_unit_id,
            default_unit_symbol=test.default_unit.symbol if test.default_unit else None,
            turnaround_time_hours=test.turnaround_time_hours,
            default_turnaround_days=max(1, test.turnaround_time_hours // 24)
            if test.turnaround_time_hours
            else 7,
            default_standard_code=test.standard.code if getattr(test, "standard", None) else None,
            sample_retention_days=test.sample_retention_days,
            minimum_sample_quantity=test.minimum_sample_quantity,
            description=test.description,
            is_active=test.is_active,
            version=getattr(test, "version", 1),
            datasheet_template_id=getattr(test, "datasheet_template_id", None),
            report_template_id=getattr(test, "report_template_id", None),
            created_at=test.created_at,
            updated_at=test.updated_at,
        )

    @classmethod
    async def list_master_tests(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        discipline: str | None = None,
        sub_discipline: str | None = None,
        search: str | None = None,
        is_active: bool | None = True,
        page: int = 1,
        page_size: int = 50,
    ) -> MasterTestListResponse:
        """Lists catalogue tests with optional discipline, sub-discipline, search, and activity filters."""
        stmt = select(MasterTest).options(
            selectinload(MasterTest.standard),
            selectinload(MasterTest.method),
            selectinload(MasterTest.default_unit),
            selectinload(MasterTest.formula),
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    MasterTest.tenant_id.is_(None),
                    MasterTest.tenant_id == tenant_id,
                )
            )

        if discipline:
            stmt = stmt.where(MasterTest.discipline == discipline.upper().strip())

        if sub_discipline:
            stmt = stmt.where(MasterTest.sub_discipline.ilike(f"%{sub_discipline.strip()}%"))

        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    MasterTest.code.ilike(pattern),
                    MasterTest.name.ilike(pattern),
                )
            )

        if is_active is not None:
            stmt = stmt.where(MasterTest.is_active.is_(is_active))

        # Count total matches
        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total_count = (await db.execute(count_stmt)).scalar_one()

        # Apply ordering and pagination (newest first so newly registered tests appear on page 1)
        stmt = stmt.order_by(
            MasterTest.created_at.desc(),
            MasterTest.discipline.asc(),
            MasterTest.code.asc(),
        )
        offset = (page - 1) * page_size
        stmt = stmt.offset(offset).limit(page_size)

        rows = (await db.execute(stmt)).scalars().all()
        items = [cls._to_response(test) for test in rows]

        total_pages = (total_count + page_size - 1) // page_size if page_size else 1
        return MasterTestListResponse(
            tests=items,
            items=items,
            total=total_count,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    @classmethod
    async def get_master_test(
        cls,
        db: AsyncSession,
        test_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> MasterTestResponse:
        """Retrieves a single master test by ID with referenced foreign entity labels."""
        stmt = (
            select(MasterTest)
            .options(
                selectinload(MasterTest.standard),
                selectinload(MasterTest.method),
                selectinload(MasterTest.default_unit),
                selectinload(MasterTest.formula),
            )
            .where(MasterTest.id == test_id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    MasterTest.tenant_id.is_(None),
                    MasterTest.tenant_id == tenant_id,
                )
            )

        test = (await db.execute(stmt)).scalar_one_or_none()
        if not test:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        return cls._to_response(test)

    @classmethod
    async def create_master_test(
        cls,
        db: AsyncSession,
        payload: CreateMasterTestRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> MasterTestResponse:
        """Registers a new master test catalogue entry.

        If tenant_id is None, registers as platform master catalogue test (Super Admin).
        If tenant_id is provided, registers as tenant-specific custom test.
        """
        code = payload.code.strip()

        # Check code uniqueness within visibility scope
        dup_stmt = select(MasterTest).where(MasterTest.code == code)
        if tenant_id is None:
            dup_stmt = dup_stmt.where(MasterTest.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(MasterTest.tenant_id == tenant_id)

        existing = (await db.execute(dup_stmt)).scalar_one_or_none()
        if existing:
            raise ConflictError(f"A test with code '{code}' already exists in this scope.")

        # Validate standard_id if provided
        if payload.standard_id:
            std_stmt = select(TestStandard).where(TestStandard.id == payload.standard_id)
            if tenant_id is not None:
                std_stmt = std_stmt.where(
                    or_(
                        TestStandard.tenant_id.is_(None),
                        TestStandard.tenant_id == tenant_id,
                    )
                )
            standard = (await db.execute(std_stmt)).scalar_one_or_none()
            if not standard:
                raise NotFoundError(f"Test standard with ID '{payload.standard_id}' not found.")

        # Validate method_id if provided
        if payload.method_id:
            m_stmt = select(TestMethod).where(TestMethod.id == payload.method_id)
            if payload.standard_id:
                m_stmt = m_stmt.where(TestMethod.standard_id == payload.standard_id)
            method = (await db.execute(m_stmt)).scalar_one_or_none()
            if not method:
                raise NotFoundError(
                    f"Test method with ID '{payload.method_id}' not found or does not belong to specified standard."
                )

        # Validate default_unit_id if provided
        if payload.default_unit_id:
            u_stmt = select(MeasurementUnit).where(MeasurementUnit.id == payload.default_unit_id)
            if tenant_id is not None:
                u_stmt = u_stmt.where(
                    or_(
                        MeasurementUnit.tenant_id.is_(None),
                        MeasurementUnit.tenant_id == tenant_id,
                    )
                )
            unit = (await db.execute(u_stmt)).scalar_one_or_none()
            if not unit:
                raise NotFoundError(
                    f"Measurement unit with ID '{payload.default_unit_id}' not found."
                )

        # Determine turnaround hours
        turnaround_hours = payload.turnaround_time_hours
        if payload.default_turnaround_days:
            turnaround_hours = payload.default_turnaround_days * 24

        discipline_str = (
            payload.discipline.value
            if hasattr(payload.discipline, "value")
            else str(payload.discipline)
        )
        if discipline_str == "CIVIL_CONSTRUCTION":
            discipline_str = "CIVIL"
        elif discipline_str == "NON_DESTRUCTIVE":
            discipline_str = "NDT"

        # Validate formula_id if provided
        if payload.formula_id:
            from app.modules.formulas.models import CalculationFormula

            f_stmt = select(CalculationFormula).where(CalculationFormula.id == payload.formula_id)
            if tenant_id is not None:
                f_stmt = f_stmt.where(
                    or_(
                        CalculationFormula.tenant_id.is_(None),
                        CalculationFormula.tenant_id == tenant_id,
                    )
                )
            formula_obj = (await db.execute(f_stmt)).scalar_one_or_none()
            if not formula_obj:
                raise NotFoundError(
                    f"Calculation formula with ID '{payload.formula_id}' not found."
                )

        test = MasterTest(
            tenant_id=tenant_id,
            code=code,
            name=payload.name.strip(),
            discipline=discipline_str,
            sub_discipline=payload.sub_discipline.strip() if payload.sub_discipline else None,
            department=payload.department.strip() if payload.department else None,
            default_section_id=payload.default_section_id,
            standard_id=payload.standard_id,
            method_id=payload.method_id,
            formula_id=payload.formula_id,
            default_unit_id=payload.default_unit_id,
            turnaround_time_hours=turnaround_hours,
            sample_retention_days=payload.sample_retention_days,
            minimum_sample_quantity=payload.minimum_sample_quantity.strip()
            if payload.minimum_sample_quantity
            else None,
            description=payload.description.strip() if payload.description else None,
            is_active=True,
        )

        db.add(test)
        await db.flush()

        if test.formula_id:
            from app.modules.testing_execution.datasheet_service import DatasheetService

            await DatasheetService.ensure_template_for_master_test(
                db, test, formula_id=test.formula_id
            )

        if tenant_id is None and getattr(payload, "assign_to_all_labs", True):
            await cls.sync_master_tests_to_labs(db, master_test_ids=[test.id])

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="MASTER_TEST",
            entity_id=test.id,
            action="CREATE",
            after_state={
                "code": test.code,
                "name": test.name,
                "discipline": test.discipline,
                "version": test.version,
                "is_active": test.is_active,
            },
        )

        # Reload with relationships
        return await cls.get_master_test(db, test.id, tenant_id=tenant_id)

    @classmethod
    async def update_master_test(
        cls,
        db: AsyncSession,
        test_id: uuid.UUID,
        payload: UpdateMasterTestRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> MasterTestResponse:
        """Updates an existing master test catalogue entry."""
        stmt = select(MasterTest).where(MasterTest.id == test_id)
        test = (await db.execute(stmt)).scalar_one_or_none()
        if not test:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        before_state = {
            "name": test.name,
            "discipline": test.discipline,
            "sub_discipline": test.sub_discipline,
            "turnaround_time_hours": test.turnaround_time_hours,
            "version": test.version,
            "is_active": test.is_active,
        }

        # If tenant caller is attempting to modify platform-level master test
        if tenant_id is not None and test.tenant_id is None:
            raise ForbiddenError(
                "Platform master tests can only be modified by Super Administrators."
            )

        # If tenant caller is attempting to modify another tenant's test
        if tenant_id is not None and test.tenant_id != tenant_id:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        # Validate standard_id if changed or explicit in payload
        if "standard_id" in payload.model_fields_set:
            if payload.standard_id is not None:
                std_stmt = select(TestStandard).where(TestStandard.id == payload.standard_id)
                if tenant_id is not None:
                    std_stmt = std_stmt.where(
                        or_(
                            TestStandard.tenant_id.is_(None),
                            TestStandard.tenant_id == tenant_id,
                        )
                    )
                standard = (await db.execute(std_stmt)).scalar_one_or_none()
                if not standard:
                    raise NotFoundError(f"Test standard with ID '{payload.standard_id}' not found.")
                test.standard_id = payload.standard_id
            else:
                test.standard_id = None
        elif payload.default_standard_code:
            std_stmt = select(TestStandard).where(
                TestStandard.code == payload.default_standard_code.strip()
            )
            if tenant_id is not None:
                std_stmt = std_stmt.where(
                    or_(
                        TestStandard.tenant_id.is_(None),
                        TestStandard.tenant_id == tenant_id,
                    )
                )
            standard = (await db.execute(std_stmt)).scalar_one_or_none()
            if standard:
                test.standard_id = standard.id

        # Validate method_id if changed
        if "method_id" in payload.model_fields_set:
            if payload.method_id is not None:
                m_stmt = select(TestMethod).where(TestMethod.id == payload.method_id)
                target_standard_id = test.standard_id
                if target_standard_id:
                    m_stmt = m_stmt.where(TestMethod.standard_id == target_standard_id)
                method = (await db.execute(m_stmt)).scalar_one_or_none()
                if not method:
                    raise ValidationError("Test method does not belong to the selected standard.")
                test.method_id = payload.method_id
            else:
                test.method_id = None

        # Validate default_unit_id if changed
        if "default_unit_id" in payload.model_fields_set:
            if payload.default_unit_id is not None:
                u_stmt = select(MeasurementUnit).where(
                    MeasurementUnit.id == payload.default_unit_id
                )
                if tenant_id is not None:
                    u_stmt = u_stmt.where(
                        or_(
                            MeasurementUnit.tenant_id.is_(None),
                            MeasurementUnit.tenant_id == tenant_id,
                        )
                    )
                unit = (await db.execute(u_stmt)).scalar_one_or_none()
                if not unit:
                    raise NotFoundError(
                        f"Measurement unit with ID '{payload.default_unit_id}' not found."
                    )
                test.default_unit_id = payload.default_unit_id
            else:
                test.default_unit_id = None

        # Validate formula_id if provided or unlinked
        if "formula_id" in payload.model_fields_set:
            if payload.formula_id is not None:
                from app.modules.formulas.models import CalculationFormula

                f_stmt = select(CalculationFormula).where(
                    CalculationFormula.id == payload.formula_id
                )
                if tenant_id is not None:
                    f_stmt = f_stmt.where(
                        or_(
                            CalculationFormula.tenant_id.is_(None),
                            CalculationFormula.tenant_id == tenant_id,
                        )
                    )
                formula_obj = (await db.execute(f_stmt)).scalar_one_or_none()
                if not formula_obj:
                    raise NotFoundError(
                        f"Calculation formula with ID '{payload.formula_id}' not found."
                    )
                test.formula_id = payload.formula_id
            else:
                test.formula_id = None

        if payload.code is not None and payload.code.strip().upper() != test.code:
            code_clean = payload.code.strip().upper()
            chk = select(MasterTest).where(
                MasterTest.code == code_clean,
                MasterTest.id != test.id,
            )
            if tenant_id is not None:
                chk = chk.where(
                    or_(MasterTest.tenant_id.is_(None), MasterTest.tenant_id == tenant_id)
                )
            if (await db.execute(chk)).scalar_one_or_none():
                raise ConflictError(f"A master test with code '{code_clean}' already exists.")
            test.code = code_clean

        if payload.name is not None:
            test.name = payload.name.strip()
        if payload.discipline is not None:
            test.discipline = (
                payload.discipline.value
                if hasattr(payload.discipline, "value")
                else str(payload.discipline)
            )
        if "sub_discipline" in payload.model_fields_set:
            test.sub_discipline = payload.sub_discipline.strip() if payload.sub_discipline else None
        if "department" in payload.model_fields_set:
            test.department = payload.department.strip() if payload.department else None
        if "default_section_id" in payload.model_fields_set:
            test.default_section_id = payload.default_section_id
        if payload.default_turnaround_days is not None:
            test.turnaround_time_hours = payload.default_turnaround_days * 24
        elif payload.turnaround_time_hours is not None:
            test.turnaround_time_hours = payload.turnaround_time_hours
        if payload.sample_retention_days is not None:
            test.sample_retention_days = payload.sample_retention_days
        if "minimum_sample_quantity" in payload.model_fields_set:
            test.minimum_sample_quantity = (
                payload.minimum_sample_quantity.strip() if payload.minimum_sample_quantity else None
            )
        if "description" in payload.model_fields_set:
            test.description = payload.description.strip() if payload.description else None
        if payload.is_active is not None:
            test.is_active = payload.is_active

        test.version = (test.version or 1) + 1
        await db.flush()

        if "formula_id" in payload.model_fields_set:
            if test.formula_id is not None:
                from app.modules.testing_execution.datasheet_service import DatasheetService

                await DatasheetService.ensure_template_for_master_test(
                    db, test, formula_id=test.formula_id
                )
            else:
                await cls._unlink_auto_datasheet_template(db, test)
            await cls._sync_unlocked_test_records_for_master_test(db, test)

        if tenant_id is None:
            is_active_changed = test.is_active != before_state["is_active"]
            tat_changed = test.turnaround_time_hours != before_state["turnaround_time_hours"]
            if is_active_changed or tat_changed:
                await cls._propagate_master_test_to_labs(
                    db,
                    test,
                    sync_is_active=is_active_changed,
                    sync_tat=tat_changed,
                )
            if test.is_active and getattr(payload, "assign_to_all_labs", False):
                await cls.sync_master_tests_to_labs(db, master_test_ids=[test.id])

        after_state = {
            "name": test.name,
            "discipline": test.discipline,
            "sub_discipline": test.sub_discipline,
            "version": test.version,
            "is_active": test.is_active,
        }

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="MASTER_TEST",
            entity_id=test.id,
            action="UPDATE",
            before_state=before_state,
            after_state=after_state,
        )

        return await cls.get_master_test(db, test.id, tenant_id=tenant_id)

    @classmethod
    async def delete_master_test(
        cls,
        db: AsyncSession,
        test_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes a master test blueprint from the catalogue.

        Enforces that enabled tenant tests cannot be deleted without first disabling or unlinking.
        """
        stmt = select(MasterTest).where(MasterTest.id == test_id)
        test = (await db.execute(stmt)).scalar_one_or_none()
        if not test:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        if tenant_id is not None and test.tenant_id is None:
            raise ForbiddenError(
                "Platform master tests can only be deleted by Super Administrators."
            )
        if tenant_id is not None and test.tenant_id != tenant_id:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        # Check if enabled in any laboratory
        from sqlalchemy import delete as sa_delete
        from sqlalchemy import text as sa_text

        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.catalogues.models import LaboratoryEnabledTest

        if tenant_id is None:
            await set_super_admin_context(db, True)

        enabled_stmt = select(LaboratoryEnabledTest.id).where(
            LaboratoryEnabledTest.master_test_id == test_id
        )
        enabled_ids = list((await db.execute(enabled_stmt)).scalars().all())
        if enabled_ids:
            if tenant_id is not None:
                raise ConflictError(
                    "Cannot delete master test because it is currently enabled in one or more laboratory catalogues. Deactivate it instead."
                )
            # Super Admin delete: allow real-time removal of auto-synced lab rows ONLY when
            # no laboratory transaction, record, snapshot, pricing rule, or policy references them.
            fk_checks = (
                sa_text(
                    "SELECT 1 FROM inward_requested_tests WHERE lab_test_id = ANY(:ids) LIMIT 1"
                ),
                sa_text(
                    "SELECT 1 FROM service_pricing_snapshots WHERE lab_test_id = ANY(:ids) LIMIT 1"
                ),
                sa_text(
                    "SELECT 1 FROM test_pricing_rules WHERE laboratory_enabled_test_id = ANY(:ids) LIMIT 1"
                ),
                sa_text("SELECT 1 FROM test_records WHERE lab_test_id = ANY(:ids) LIMIT 1"),
                sa_text("SELECT 1 FROM test_request_items WHERE lab_test_id = ANY(:ids) LIMIT 1"),
                sa_text("SELECT 1 FROM validation_policies WHERE lab_test_id = ANY(:ids) LIMIT 1"),
            )
            for check_stmt in fk_checks:
                ref_exists = (await db.execute(check_stmt, {"ids": enabled_ids})).first()
                if ref_exists:
                    raise ConflictError(
                        "Cannot delete master test because it is referenced by existing laboratory records or pricing rules. Deactivate it instead."
                    )
            await db.execute(
                sa_delete(LaboratoryEnabledTest).where(LaboratoryEnabledTest.id.in_(enabled_ids))
            )
            await db.flush()

        before_state = {
            "code": test.code,
            "name": test.name,
            "discipline": test.discipline,
        }

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="MASTER_TEST",
            entity_id=test.id,
            action="DELETE",
            before_state=before_state,
            after_state=None,
        )

        await cls._detach_auto_datasheet_templates_before_delete(db, test)
        await db.delete(test)
        await db.flush()

    @classmethod
    async def _propagate_master_test_to_labs(
        cls,
        db: AsyncSession,
        master_test: MasterTest,
        *,
        sync_is_active: bool = False,
        sync_tat: bool = False,
    ) -> int:
        """Propagates platform MasterTest active/TAT edits in real time across all labs."""
        from sqlalchemy import update as sa_update

        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.catalogues.models import LaboratoryEnabledTest

        values: dict[str, Any] = {}
        if sync_is_active:
            values["is_enabled"] = master_test.is_active
        if sync_tat:
            values["turnaround_days"] = max(1, int((master_test.turnaround_time_hours or 24) // 24))
        if not values:
            return 0

        await set_super_admin_context(db, True)
        res = await db.execute(
            sa_update(LaboratoryEnabledTest)
            .where(LaboratoryEnabledTest.master_test_id == master_test.id)
            .values(**values)
        )
        await db.flush()
        return int(res.rowcount or 0)

    @classmethod
    async def _unlink_auto_datasheet_template(
        cls,
        db: AsyncSession,
        master_test: MasterTest,
    ) -> None:
        """Detaches an auto-generated DatasheetTemplate when a MasterTest formula is removed."""
        if not master_test.datasheet_template_id:
            return
        from app.modules.configuration.models import DatasheetTemplate

        tmpl = (
            await db.execute(
                select(DatasheetTemplate).where(
                    DatasheetTemplate.id == master_test.datasheet_template_id
                )
            )
        ).scalar_one_or_none()
        if tmpl and (tmpl.code or "").startswith("AUTO_DS_"):
            master_test.datasheet_template_id = None
            await db.flush()

    @classmethod
    async def _detach_auto_datasheet_templates_before_delete(
        cls,
        db: AsyncSession,
        master_test: MasterTest,
    ) -> None:
        """Clears foreign keys to auto-generated DatasheetTemplates before deleting a MasterTest."""
        from app.modules.configuration.models import DatasheetTemplate

        master_test.datasheet_template_id = None
        await db.flush()
        templates = (
            (
                await db.execute(
                    select(DatasheetTemplate).where(
                        DatasheetTemplate.master_test_id == master_test.id
                    )
                )
            )
            .scalars()
            .all()
        )
        for tmpl in templates:
            tmpl.master_test_id = None
        if templates:
            await db.flush()

    @classmethod
    async def _sync_unlocked_test_records_for_master_test(
        cls,
        db: AsyncSession,
        master_test: MasterTest,
    ) -> None:
        """Syncs formula/datasheet pins onto active unlocked TestRecords for a MasterTest."""
        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.catalogues.models import LaboratoryEnabledTest
        from app.modules.configuration.models import DatasheetTemplate
        from app.modules.formulas.models import CalculationFormula, FormulaVersion
        from app.modules.scheduling.models import TestRecord
        from app.modules.testing_execution.models import DatasheetRecord

        if master_test.tenant_id is None:
            await set_super_admin_context(db, True)

        lab_test_ids = list(
            (
                await db.execute(
                    select(LaboratoryEnabledTest.id).where(
                        LaboratoryEnabledTest.master_test_id == master_test.id,
                        LaboratoryEnabledTest.custom_formula_id.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not lab_test_ids:
            return

        formula_version: int | None = None
        if master_test.formula_id is not None:
            formula = (
                await db.execute(
                    select(CalculationFormula).where(
                        CalculationFormula.id == master_test.formula_id
                    )
                )
            ).scalar_one_or_none()
            if formula is not None and formula.current_version_id is not None:
                formula_version = (
                    await db.execute(
                        select(FormulaVersion.version_number).where(
                            FormulaVersion.id == formula.current_version_id
                        )
                    )
                ).scalar_one_or_none() or 1
            elif formula is not None:
                formula_version = 1

        template_version: int | None = None
        if master_test.datasheet_template_id is not None:
            tmpl = (
                await db.execute(
                    select(DatasheetTemplate).where(
                        DatasheetTemplate.id == master_test.datasheet_template_id
                    )
                )
            ).scalar_one_or_none()
            if tmpl is not None:
                template_version = tmpl.version or 1

        records = (
            (
                await db.execute(
                    select(TestRecord).where(
                        TestRecord.lab_test_id.in_(lab_test_ids),
                        TestRecord.status.notin_(["COMPLETED", "CANCELLED"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not records:
            return

        record_ids = [r.id for r in records]
        datasheets = (
            (
                await db.execute(
                    select(DatasheetRecord).where(DatasheetRecord.test_record_id.in_(record_ids))
                )
            )
            .scalars()
            .all()
        )
        ds_by_tr = {ds.test_record_id: ds for ds in datasheets}

        std_obs_ids = set(
            (
                await db.execute(
                    select(DatasheetTemplate.id).where(DatasheetTemplate.code == "STD_OBS_001")
                )
            )
            .scalars()
            .all()
        )
        auto_ds_ids = set(
            (
                await db.execute(
                    select(DatasheetTemplate.id).where(DatasheetTemplate.code.like("AUTO_DS_%"))
                )
            )
            .scalars()
            .all()
        )

        for rec in records:
            ds = ds_by_tr.get(rec.id)
            if ds is not None and ds.is_locked:
                continue
            rec.pinned_formula_id = master_test.formula_id
            rec.pinned_formula_version = formula_version
            if master_test.datasheet_template_id is not None and (
                rec.pinned_datasheet_template_id is None
                or rec.pinned_datasheet_template_id in std_obs_ids
                or rec.pinned_datasheet_template_id in auto_ds_ids
            ):
                rec.pinned_datasheet_template_id = master_test.datasheet_template_id
                rec.pinned_datasheet_template_version = template_version
                if ds is not None and (
                    ds.template_id in std_obs_ids or ds.template_id in auto_ds_ids
                ):
                    ds.template_id = master_test.datasheet_template_id
                    ds.template_version = template_version or 1
        await db.flush()

    @staticmethod
    def _match_section_for_master_test(
        master_test: MasterTest,
        sections: list[Any],
    ) -> uuid.UUID | None:
        """Selects the best-matching LaboratorySection for a MasterTest discipline/department."""
        if not sections:
            return None

        discipline = (master_test.discipline or "").upper()
        department = (master_test.department or "").upper()
        sub_discipline = (master_test.sub_discipline or "").upper()
        combined = f"{discipline} {department} {sub_discipline}"

        keyword_groups = [
            (
                ["CIVIL", "BUILDING", "CONCRETE", "BRICK", "CEMENT", "AGGREGATE"],
                ["CIVIL", "BUILDING", "CONCRETE", "STRUCTURAL", "CEMENT", "BRICK"],
            ),
            (["SOIL", "GEOTECH"], ["SOIL", "GEOTECH", "CIVIL", "BUILDING"]),
            (
                ["CHEMICAL", "WATER", "EFFLUENT", "ENV", "BOD", "COD", "TDS", "PH"],
                ["CHEMICAL", "CHEM", "WATER", "ENV"],
            ),
            (
                ["MECHANICAL", "STEEL", "TMT", "METAL"],
                ["MECHANICAL", "MECH", "CIVIL", "STRUCTURAL", "METAL"],
            ),
            (["NDT", "NON_DESTRUCTIVE"], ["NDT", "CIVIL", "BUILDING"]),
        ]

        for sec in sections:
            sec_haystack = f"{sec.code or ''} {sec.name or ''}".upper()
            if discipline and (discipline in sec_haystack):
                return sec.id
            if department and department in sec_haystack:
                return sec.id

        for test_keys, sec_keys in keyword_groups:
            if any(k in combined for k in test_keys):
                for sec in sections:
                    sec_haystack = f"{sec.code or ''} {sec.name or ''}".upper()
                    if any(sk in sec_haystack for sk in sec_keys):
                        return sec.id

        return sections[0].id

    @staticmethod
    def _is_curated_platform_master_test(test: MasterTest) -> bool:
        """Excludes ephemeral automated test records from platform-wide lab sync."""
        import re

        code = test.code or ""
        if code.startswith(("MT-REG-", "MT-SEC-", "MT-SYNC-", "TST_CMP_", "IMT-", "MT_", "TEST_")):
            return False
        if code.endswith("_") or re.match(r"^T\d{5,}$", code):
            return False
        if re.search(r"[-_][0-9a-fA-F]{6,}$", code):
            return False
        return True

    @staticmethod
    def _is_non_ephemeral_laboratory(lab: Any) -> bool:
        """Excludes automated test laboratories created by test suites."""
        import re

        email = (lab.official_email or "").lower()
        name = lab.name or ""
        if email.endswith(("@facility.local", "@example.com", "@example.org", ".invalid")):
            return False
        if re.search(r" [0-9a-fA-F]{6,}$", name):
            return False
        return True

    @classmethod
    async def sync_master_tests_to_labs(
        cls,
        db: AsyncSession,
        master_test_ids: list[uuid.UUID] | None = None,
        tenant_ids: list[uuid.UUID] | None = None,
    ) -> dict[str, int]:
        """Distributes active platform MasterTests to active laboratories without overwriting custom rows."""
        from decimal import Decimal

        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.catalogues.models import LaboratoryEnabledTest
        from app.modules.common.enums import LaboratoryStatus
        from app.modules.laboratories.models import Laboratory, Tenant
        from app.modules.users.models import LaboratorySection

        # Ensure cross-tenant visibility when invoked from Super Admin endpoints
        if tenant_ids is None:
            await set_super_admin_context(db, True)

        mt_stmt = select(MasterTest).where(
            MasterTest.tenant_id.is_(None),
            MasterTest.is_active.is_(True),
        )
        if master_test_ids is not None:
            mt_stmt = mt_stmt.where(MasterTest.id.in_(master_test_ids))
        candidate_tests = list((await db.execute(mt_stmt)).scalars().all())
        master_tests = (
            [mt for mt in candidate_tests if cls._is_curated_platform_master_test(mt)]
            if master_test_ids is None
            else candidate_tests
        )

        if not master_tests:
            return {
                "master_tests_synced": 0,
                "laboratories_updated": 0,
                "enabled_tests_created": 0,
            }

        lab_stmt = (
            select(Tenant, Laboratory)
            .join(Laboratory, Laboratory.id == Tenant.laboratory_id)
            .where(
                Tenant.is_active.is_(True),
                Laboratory.status == LaboratoryStatus.ACTIVE.value,
            )
        )
        if tenant_ids is not None:
            lab_stmt = lab_stmt.where(Tenant.id.in_(tenant_ids))
        lab_rows = list((await db.execute(lab_stmt)).all())
        if tenant_ids is None:
            lab_rows = [
                (tenant, lab) for tenant, lab in lab_rows if cls._is_non_ephemeral_laboratory(lab)
            ]

        if not lab_rows:
            return {
                "master_tests_synced": len(master_tests),
                "laboratories_updated": 0,
                "enabled_tests_created": 0,
            }

        target_tenant_ids = [tenant.id for tenant, _ in lab_rows]
        sections_rows = list(
            (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.tenant_id.in_(target_tenant_ids),
                        LaboratorySection.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        sections_by_tenant: dict[uuid.UUID, list[LaboratorySection]] = {}
        for sec in sections_rows:
            sections_by_tenant.setdefault(sec.tenant_id, []).append(sec)

        existing_rows = list(
            (
                await db.execute(
                    select(LaboratoryEnabledTest).where(
                        LaboratoryEnabledTest.tenant_id.in_(target_tenant_ids),
                        LaboratoryEnabledTest.master_test_id.in_([mt.id for mt in master_tests]),
                    )
                )
            )
            .scalars()
            .all()
        )
        existing_map = {(row.tenant_id, row.master_test_id): row for row in existing_rows}

        labs_updated: set[uuid.UUID] = set()
        created_count = 0

        for tenant, lab in lab_rows:
            sections = sections_by_tenant.get(tenant.id, [])
            for mt in master_tests:
                matched_section_id = cls._match_section_for_master_test(mt, sections)
                existing = existing_map.get((tenant.id, mt.id))
                if existing is not None:
                    if existing.section_id is None and matched_section_id is not None:
                        existing.section_id = matched_section_id
                    continue
                db.add(
                    LaboratoryEnabledTest(
                        tenant_id=tenant.id,
                        laboratory_id=lab.id,
                        master_test_id=mt.id,
                        custom_formula_id=None,
                        section_id=matched_section_id,
                        standard_price=Decimal("1000.00"),
                        minimum_price=Decimal("0.00"),
                        sac_code="998346",
                        gst_rate_percent=Decimal("18.00"),
                        is_accredited=True,
                        turnaround_days=max(1, int((mt.turnaround_time_hours or 24) // 24)),
                        is_enabled=True,
                    )
                )
                created_count += 1
                labs_updated.add(lab.id)

        await db.flush()
        return {
            "master_tests_synced": len(master_tests),
            "laboratories_updated": len(labs_updated),
            "enabled_tests_created": created_count,
        }
