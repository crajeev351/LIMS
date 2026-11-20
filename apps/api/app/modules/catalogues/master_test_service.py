"""Service layer for Central Master Test Catalogue Management."""

import uuid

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

        # Apply ordering and pagination
        stmt = stmt.order_by(MasterTest.discipline.asc(), MasterTest.code.asc())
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
        from app.modules.catalogues.models import LaboratoryEnabledTest

        enabled_stmt = select(LaboratoryEnabledTest).where(
            LaboratoryEnabledTest.master_test_id == test_id
        )
        enabled = (await db.execute(enabled_stmt)).first()
        if enabled:
            raise ConflictError(
                "Cannot delete master test because it is currently enabled in one or more laboratory catalogues. Deactivate it instead."
            )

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

        await db.delete(test)
        await db.flush()
