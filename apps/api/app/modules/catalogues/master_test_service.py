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
            default_section_id=test.default_section_id,
            standard_id=test.standard_id,
            standard_code=test.standard.code if test.standard else None,
            standard_name=test.standard.name if test.standard else None,
            method_id=test.method_id,
            method_code=test.method.code if test.method else None,
            formula_id=test.formula_id,
            default_unit_id=test.default_unit_id,
            default_unit_symbol=test.default_unit.symbol if test.default_unit else None,
            turnaround_time_hours=test.turnaround_time_hours,
            sample_retention_days=test.sample_retention_days,
            minimum_sample_quantity=test.minimum_sample_quantity,
            description=test.description,
            is_active=test.is_active,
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

        return MasterTestListResponse(
            tests=items,
            total=total_count,
            page=page,
            page_size=page_size,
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

        test = MasterTest(
            tenant_id=tenant_id,
            code=code,
            name=payload.name.strip(),
            discipline=payload.discipline.value,
            sub_discipline=payload.sub_discipline.strip() if payload.sub_discipline else None,
            default_section_id=payload.default_section_id,
            standard_id=payload.standard_id,
            method_id=payload.method_id,
            formula_id=payload.formula_id,
            default_unit_id=payload.default_unit_id,
            turnaround_time_hours=payload.turnaround_time_hours,
            sample_retention_days=payload.sample_retention_days,
            minimum_sample_quantity=payload.minimum_sample_quantity.strip()
            if payload.minimum_sample_quantity
            else None,
            description=payload.description.strip() if payload.description else None,
            is_active=True,
        )

        db.add(test)
        await db.flush()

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

        # If tenant caller is attempting to modify platform-level master test
        if tenant_id is not None and test.tenant_id is None:
            raise ForbiddenError(
                "Platform master tests can only be modified by Super Administrators."
            )

        # If tenant caller is attempting to modify another tenant's test
        if tenant_id is not None and test.tenant_id != tenant_id:
            raise NotFoundError(f"Master test with ID '{test_id}' not found.")

        # Validate standard_id if changed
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

        # Validate method_id if changed
        if payload.method_id is not None:
            m_stmt = select(TestMethod).where(TestMethod.id == payload.method_id)
            target_standard_id = payload.standard_id or test.standard_id
            if target_standard_id:
                m_stmt = m_stmt.where(TestMethod.standard_id == target_standard_id)
            method = (await db.execute(m_stmt)).scalar_one_or_none()
            if not method:
                raise ValidationError("Test method does not belong to the selected standard.")
            test.method_id = payload.method_id

        # Validate default_unit_id if changed
        if payload.default_unit_id is not None:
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
            test.default_unit_id = payload.default_unit_id

        if payload.name is not None:
            test.name = payload.name.strip()
        if payload.discipline is not None:
            test.discipline = payload.discipline.value
        if payload.sub_discipline is not None:
            test.sub_discipline = payload.sub_discipline.strip() if payload.sub_discipline else None
        if payload.default_section_id is not None:
            test.default_section_id = payload.default_section_id
        if payload.formula_id is not None:
            test.formula_id = payload.formula_id
        if payload.turnaround_time_hours is not None:
            test.turnaround_time_hours = payload.turnaround_time_hours
        if payload.sample_retention_days is not None:
            test.sample_retention_days = payload.sample_retention_days
        if payload.minimum_sample_quantity is not None:
            test.minimum_sample_quantity = (
                payload.minimum_sample_quantity.strip() if payload.minimum_sample_quantity else None
            )
        if payload.description is not None:
            test.description = payload.description.strip() if payload.description else None
        if payload.is_active is not None:
            test.is_active = payload.is_active

        await db.flush()
        return await cls.get_master_test(db, test.id, tenant_id=tenant_id)
