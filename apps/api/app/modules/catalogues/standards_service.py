"""Service layer for Test Standards, Methods Repository, and Revision History."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.catalogues.models import TestMethod, TestStandard
from app.modules.catalogues.standards_schemas import (
    CreateMethodRequest,
    CreateStandardRequest,
    MethodResponse,
    StandardResponse,
    StandardWithMethodsResponse,
    UpdateMethodRequest,
    UpdateStandardRequest,
)
from app.modules.configuration.audit_service import ConfigurationAuditService


class StandardsService:
    """Business operations for accredited standards and approved testing methods."""

    # --------------------------------------------------------------------------
    # Standards
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_standards(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        organization: str | None = None,
        status: str | None = None,
        search: str | None = None,
        include_inactive: bool = False,
    ) -> list[StandardResponse]:
        """Lists test standards accessible to the caller with method counts."""
        # Query standards with aggregated count of methods
        stmt = (
            select(
                TestStandard,
                func.count(TestMethod.id).label("methods_count"),
            )
            .outerjoin(TestMethod, TestMethod.standard_id == TestStandard.id)
            .group_by(TestStandard.id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestStandard.tenant_id.is_(None),
                    TestStandard.tenant_id == tenant_id,
                )
            )

        if organization:
            stmt = stmt.where(TestStandard.organization == organization.upper().strip())

        if status:
            stmt = stmt.where(TestStandard.status == status.upper().strip())

        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    TestStandard.code.ilike(pattern),
                    TestStandard.name.ilike(pattern),
                )
            )

        if not include_inactive:
            stmt = stmt.where(TestStandard.is_active.is_(True))

        stmt = stmt.order_by(TestStandard.organization.asc(), TestStandard.code.asc())
        rows = (await db.execute(stmt)).all()

        results = []
        for std, count in rows:
            resp = StandardResponse.model_validate(std)
            resp.methods_count = count
            results.append(resp)
        return results

    @staticmethod
    async def get_standard(
        db: AsyncSession,
        standard_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> StandardWithMethodsResponse:
        """Retrieves a standard by ID with all associated testing methods."""
        stmt = (
            select(TestStandard)
            .options(selectinload(TestStandard.methods))
            .where(TestStandard.id == standard_id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestStandard.tenant_id.is_(None),
                    TestStandard.tenant_id == tenant_id,
                )
            )

        standard = (await db.execute(stmt)).scalars().first()
        if not standard:
            raise NotFoundError(f"Test standard with ID '{standard_id}' not found.")

        methods_resp = [
            MethodResponse(
                id=m.id,
                tenant_id=m.tenant_id,
                standard_id=m.standard_id,
                standard_code=standard.code,
                code=m.code,
                name=m.name,
                description=m.description,
                apparatus_required=m.apparatus_required,
                sample_preparation=m.sample_preparation,
                is_active=m.is_active,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
            for m in standard.methods
            if m.is_active
        ]

        resp = StandardWithMethodsResponse.model_validate(standard)
        resp.methods_count = len(methods_resp)
        resp.methods = methods_resp
        return resp

    @staticmethod
    async def create_standard(
        db: AsyncSession,
        payload: CreateStandardRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> TestStandard:
        """Creates a testing standard, checking code uniqueness and supersession validity."""
        # Uniqueness check within scope
        stmt = select(TestStandard).where(TestStandard.code == payload.code)
        if tenant_id is not None:
            stmt = stmt.where(TestStandard.tenant_id == tenant_id)
        else:
            stmt = stmt.where(TestStandard.tenant_id.is_(None))

        existing = (await db.execute(stmt)).scalars().first()
        if existing:
            raise ConflictError(
                f"Test standard with code '{payload.code}' already exists in this scope."
            )

        # Superseded by validation
        if payload.superseded_by_id:
            parent = (
                (
                    await db.execute(
                        select(TestStandard).where(TestStandard.id == payload.superseded_by_id)
                    )
                )
                .scalars()
                .first()
            )
            if not parent:
                raise NotFoundError(
                    f"Superseding standard with ID '{payload.superseded_by_id}' not found."
                )

        standard = TestStandard(
            tenant_id=tenant_id,
            code=payload.code,
            name=payload.name,
            organization=payload.organization.upper().strip(),
            year=payload.year,
            status=payload.status.value,
            effective_date=payload.effective_date,
            superseded_by_id=payload.superseded_by_id,
            description=payload.description,
            is_active=True,
        )
        db.add(standard)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_STANDARD",
            entity_id=standard.id,
            action="CREATE",
            tenant_id=tenant_id,
            after_state={
                "code": standard.code,
                "name": standard.name,
                "organization": standard.organization,
            },
            change_reason="Test standard created",
        )
        return standard

    @classmethod
    async def update_standard(
        cls,
        db: AsyncSession,
        standard_id: uuid.UUID,
        payload: UpdateStandardRequest,
        tenant_id: uuid.UUID | None = None,
        is_super_admin: bool = False,
    ) -> TestStandard:
        """Updates standard metadata, preventing circular supersession references."""
        stmt = select(TestStandard).where(TestStandard.id == standard_id)
        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestStandard.tenant_id.is_(None),
                    TestStandard.tenant_id == tenant_id,
                )
            )

        standard = (await db.execute(stmt)).scalars().first()
        if not standard:
            raise NotFoundError(f"Test standard with ID '{standard_id}' not found.")

        # Platform master standard check
        if standard.tenant_id is None and not is_super_admin:
            raise ConflictError("Platform master standards can only be modified by Super Admin.")

        before = {
            "name": standard.name,
            "status": standard.status,
            "is_active": standard.is_active,
        }

        if payload.superseded_by_id:
            if payload.superseded_by_id == standard_id:
                raise ValidationError("A standard cannot supersede itself.")
            parent = (
                (
                    await db.execute(
                        select(TestStandard).where(TestStandard.id == payload.superseded_by_id)
                    )
                )
                .scalars()
                .first()
            )
            if not parent:
                raise NotFoundError(
                    f"Superseding standard with ID '{payload.superseded_by_id}' not found."
                )
            standard.superseded_by_id = payload.superseded_by_id

        if payload.code is not None and payload.code.strip() != standard.code:
            code_clean = payload.code.strip()
            chk = select(TestStandard).where(
                TestStandard.code == code_clean,
                TestStandard.id != standard.id,
            )
            if tenant_id is not None:
                chk = chk.where(
                    or_(TestStandard.tenant_id.is_(None), TestStandard.tenant_id == tenant_id)
                )
            if (await db.execute(chk)).scalars().first():
                raise ConflictError(f"Standard with code '{code_clean}' already exists.")
            standard.code = code_clean

        if payload.name is not None:
            standard.name = payload.name
        if payload.organization is not None:
            standard.organization = payload.organization.upper().strip()
        if payload.year is not None:
            standard.year = payload.year
        if payload.status is not None:
            standard.status = payload.status.value
        if payload.effective_date is not None:
            standard.effective_date = payload.effective_date
        if payload.description is not None:
            standard.description = payload.description
        if payload.is_active is not None:
            standard.is_active = payload.is_active

        await db.flush()
        after = {
            "name": standard.name,
            "status": standard.status,
            "is_active": standard.is_active,
        }
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_STANDARD",
            entity_id=standard.id,
            action="UPDATE",
            tenant_id=tenant_id,
            before_state=before,
            after_state=after,
            change_reason="Test standard updated",
        )
        return standard

    # --------------------------------------------------------------------------
    # Methods
    # --------------------------------------------------------------------------
    @staticmethod
    async def list_methods_for_standard(
        db: AsyncSession,
        standard_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
        include_inactive: bool = False,
    ) -> list[MethodResponse]:
        """Lists approved testing methods under a specific standard."""
        stmt = (
            select(TestMethod, TestStandard.code.label("standard_code"))
            .join(TestStandard, TestStandard.id == TestMethod.standard_id)
            .where(TestMethod.standard_id == standard_id)
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestMethod.tenant_id.is_(None),
                    TestMethod.tenant_id == tenant_id,
                )
            )

        if not include_inactive:
            stmt = stmt.where(TestMethod.is_active.is_(True))

        stmt = stmt.order_by(TestMethod.code.asc())
        rows = (await db.execute(stmt)).all()

        return [
            MethodResponse(
                id=m.id,
                tenant_id=m.tenant_id,
                standard_id=m.standard_id,
                standard_code=std_code,
                code=m.code,
                name=m.name,
                description=m.description,
                apparatus_required=m.apparatus_required,
                sample_preparation=m.sample_preparation,
                is_active=m.is_active,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
            for m, std_code in rows
        ]

    @staticmethod
    async def list_all_methods(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        search: str | None = None,
        include_inactive: bool = False,
    ) -> list[MethodResponse]:
        """Lists testing methods across all standards."""
        stmt = select(TestMethod, TestStandard.code.label("standard_code")).join(
            TestStandard, TestStandard.id == TestMethod.standard_id
        )

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestMethod.tenant_id.is_(None),
                    TestMethod.tenant_id == tenant_id,
                )
            )

        if search:
            s = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    TestMethod.code.ilike(s),
                    TestMethod.name.ilike(s),
                    TestStandard.code.ilike(s),
                )
            )

        if not include_inactive:
            stmt = stmt.where(TestMethod.is_active.is_(True))

        stmt = stmt.order_by(TestStandard.code.asc(), TestMethod.code.asc())
        rows = (await db.execute(stmt)).all()

        return [
            MethodResponse(
                id=m.id,
                tenant_id=m.tenant_id,
                standard_id=m.standard_id,
                standard_code=std_code,
                code=m.code,
                name=m.name,
                description=m.description,
                apparatus_required=m.apparatus_required,
                sample_preparation=m.sample_preparation,
                is_active=m.is_active,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
            for m, std_code in rows
        ]

    @staticmethod
    async def create_method(
        db: AsyncSession,
        payload: CreateMethodRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> MethodResponse:
        """Registers a testing procedure/method under an accredited standard."""
        # Check standard exists
        std = (
            (await db.execute(select(TestStandard).where(TestStandard.id == payload.standard_id)))
            .scalars()
            .first()
        )
        if not std:
            raise NotFoundError(f"Parent standard with ID '{payload.standard_id}' not found.")

        # Check method code uniqueness
        stmt = select(TestMethod).where(
            TestMethod.standard_id == payload.standard_id,
            TestMethod.code == payload.code,
        )
        if tenant_id is not None:
            stmt = stmt.where(TestMethod.tenant_id == tenant_id)
        else:
            stmt = stmt.where(TestMethod.tenant_id.is_(None))

        existing = (await db.execute(stmt)).scalars().first()
        if existing:
            raise ConflictError(
                f"Testing method with code '{payload.code}' already exists under this standard."
            )

        method = TestMethod(
            tenant_id=tenant_id,
            standard_id=payload.standard_id,
            code=payload.code,
            name=payload.name,
            description=payload.description,
            apparatus_required=payload.apparatus_required,
            sample_preparation=payload.sample_preparation,
            is_active=True,
        )
        db.add(method)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_METHOD",
            entity_id=method.id,
            action="CREATE",
            tenant_id=tenant_id,
            after_state={
                "code": method.code,
                "name": method.name,
                "standard_id": str(method.standard_id),
            },
            change_reason="Test method created",
        )

        return MethodResponse(
            id=method.id,
            tenant_id=method.tenant_id,
            standard_id=method.standard_id,
            standard_code=std.code,
            code=method.code,
            name=method.name,
            description=method.description,
            apparatus_required=method.apparatus_required,
            sample_preparation=method.sample_preparation,
            is_active=method.is_active,
            created_at=method.created_at,
            updated_at=method.updated_at,
        )

    @staticmethod
    async def update_method(
        db: AsyncSession,
        method_id: uuid.UUID,
        payload: UpdateMethodRequest,
        tenant_id: uuid.UUID | None = None,
        is_super_admin: bool = False,
    ) -> MethodResponse:
        """Updates method details."""
        stmt = (
            select(TestMethod, TestStandard.code.label("standard_code"))
            .join(TestStandard, TestStandard.id == TestMethod.standard_id)
            .where(TestMethod.id == method_id)
        )
        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    TestMethod.tenant_id.is_(None),
                    TestMethod.tenant_id == tenant_id,
                )
            )

        row = (await db.execute(stmt)).first()
        if not row:
            raise NotFoundError(f"Testing method with ID '{method_id}' not found.")

        method, std_code = row

        if method.tenant_id is None and not is_super_admin:
            raise ConflictError("Platform master test methods can only be modified by Super Admin.")

        before = {
            "name": method.name,
            "is_active": method.is_active,
        }

        if payload.code is not None and payload.code.strip() != method.code:
            code_clean = payload.code.strip()
            chk = select(TestMethod).where(
                TestMethod.standard_id == method.standard_id,
                TestMethod.code == code_clean,
                TestMethod.id != method.id,
            )
            if tenant_id is not None:
                chk = chk.where(TestMethod.tenant_id == tenant_id)
            else:
                chk = chk.where(TestMethod.tenant_id.is_(None))
            if (await db.execute(chk)).scalars().first():
                raise ConflictError(
                    f"Testing method with code '{code_clean}' already exists under this standard."
                )
            method.code = code_clean

        if payload.name is not None:
            method.name = payload.name
        if payload.description is not None:
            method.description = payload.description
        if payload.apparatus_required is not None:
            method.apparatus_required = payload.apparatus_required
        if payload.sample_preparation is not None:
            method.sample_preparation = payload.sample_preparation
        if payload.is_active is not None:
            method.is_active = payload.is_active

        await db.flush()
        after = {
            "name": method.name,
            "is_active": method.is_active,
        }
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_METHOD",
            entity_id=method.id,
            action="UPDATE",
            tenant_id=tenant_id,
            before_state=before,
            after_state=after,
            change_reason="Test method updated",
        )

        return MethodResponse(
            id=method.id,
            tenant_id=method.tenant_id,
            standard_id=method.standard_id,
            standard_code=std_code,
            code=method.code,
            name=method.name,
            description=method.description,
            apparatus_required=method.apparatus_required,
            sample_preparation=method.sample_preparation,
            is_active=method.is_active,
            created_at=method.created_at,
            updated_at=method.updated_at,
        )

    @staticmethod
    async def delete_standard(
        db: AsyncSession,
        standard_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
        is_super_admin: bool = False,
    ) -> None:
        """Deletes a testing standard if not referenced by active master tests."""
        stmt = select(TestStandard).where(TestStandard.id == standard_id)
        if tenant_id is not None:
            stmt = stmt.where(TestStandard.tenant_id == tenant_id)
        std = (await db.execute(stmt)).scalar_one_or_none()
        if not std:
            raise NotFoundError(f"Test standard with ID '{standard_id}' not found.")

        if std.tenant_id is None and not is_super_admin:
            raise ConflictError("Platform master standards can only be deleted by Super Admin.")

        # Check if any master tests reference this standard
        from app.modules.catalogues.models import MasterTest

        mt_stmt = select(MasterTest).where(MasterTest.standard_id == standard_id)
        mt = (await db.execute(mt_stmt)).first()
        if mt:
            raise ConflictError(
                "Cannot delete standard because it is referenced by master test blueprints. Unlink or reassign those tests first."
            )

        # Delete or cascade methods under this standard
        methods_stmt = select(TestMethod).where(TestMethod.standard_id == standard_id)
        methods = (await db.execute(methods_stmt)).scalars().all()
        for m in methods:
            m_mt_stmt = select(MasterTest).where(MasterTest.method_id == m.id)
            if (await db.execute(m_mt_stmt)).first():
                raise ConflictError(
                    f"Cannot delete standard because method '{m.code}' is referenced by master test blueprints."
                )
            await db.delete(m)

        before = {"code": std.code, "name": std.name, "organization": std.organization}
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_STANDARD",
            entity_id=std.id,
            action="DELETE",
            tenant_id=tenant_id,
            before_state=before,
            after_state=None,
        )

        await db.delete(std)
        await db.flush()

    @staticmethod
    async def delete_method(
        db: AsyncSession,
        method_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
        is_super_admin: bool = False,
    ) -> None:
        """Deletes an approved testing method procedure."""
        stmt = select(TestMethod).where(TestMethod.id == method_id)
        if tenant_id is not None:
            stmt = stmt.where(TestMethod.tenant_id == tenant_id)
        method = (await db.execute(stmt)).scalar_one_or_none()
        if not method:
            raise NotFoundError(f"Testing method with ID '{method_id}' not found.")

        if method.tenant_id is None and not is_super_admin:
            raise ConflictError("Platform master methods can only be deleted by Super Admin.")

        # Check if referenced by any master test
        from app.modules.catalogues.models import MasterTest

        mt_stmt = select(MasterTest).where(MasterTest.method_id == method_id)
        if (await db.execute(mt_stmt)).first():
            raise ConflictError(
                "Cannot delete method because it is referenced by one or more master tests."
            )

        before = {"code": method.code, "name": method.name}
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="TEST_METHOD",
            entity_id=method.id,
            action="DELETE",
            tenant_id=tenant_id,
            before_state=before,
            after_state=None,
        )

        await db.delete(method)
        await db.flush()
