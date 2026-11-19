"""Service layer for Measurement Units Catalogue and Controlled Mathematical Conversions."""

import uuid
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError, ValidationError
from app.modules.catalogues.models import MeasurementUnit
from app.modules.catalogues.units_schemas import (
    ConvertUnitRequest,
    ConvertUnitResponse,
    CreateMeasurementUnitRequest,
    UpdateMeasurementUnitRequest,
)
from app.modules.configuration.audit_service import ConfigurationAuditService


class MeasurementUnitService:
    """Business logic for physical units catalogue and controlled unit conversions."""

    @staticmethod
    async def list_units(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        dimension: str | None = None,
        include_inactive: bool = False,
    ) -> Sequence[MeasurementUnit]:
        """Lists measurement units accessible to the caller (platform master + tenant-owned)."""
        stmt = select(MeasurementUnit)

        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    MeasurementUnit.tenant_id.is_(None),
                    MeasurementUnit.tenant_id == tenant_id,
                )
            )

        if dimension:
            stmt = stmt.where(MeasurementUnit.dimension == dimension.upper().strip())

        if not include_inactive:
            stmt = stmt.where(MeasurementUnit.is_active.is_(True))

        stmt = stmt.order_by(MeasurementUnit.dimension.asc(), MeasurementUnit.name.asc())
        result = await db.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_unit_by_symbol(
        db: AsyncSession,
        symbol: str,
        tenant_id: uuid.UUID | None = None,
    ) -> MeasurementUnit | None:
        """Finds unit by symbol, prioritizing tenant custom unit over system unit."""
        canonical_sym = symbol.strip()

        if tenant_id:
            # Check tenant custom unit first
            stmt_tenant = select(MeasurementUnit).where(
                MeasurementUnit.tenant_id == tenant_id,
                MeasurementUnit.symbol == canonical_sym,
                MeasurementUnit.is_active.is_(True),
            )
            unit_tenant = (await db.execute(stmt_tenant)).scalars().first()
            if unit_tenant:
                return unit_tenant

        # Fallback to system master unit
        stmt_sys = select(MeasurementUnit).where(
            MeasurementUnit.tenant_id.is_(None),
            MeasurementUnit.symbol == canonical_sym,
            MeasurementUnit.is_active.is_(True),
        )
        return (await db.execute(stmt_sys)).scalars().first()

    @staticmethod
    async def get_unit_by_id(
        db: AsyncSession,
        unit_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> MeasurementUnit:
        """Retrieves a measurement unit by primary key ID."""
        stmt = select(MeasurementUnit).where(MeasurementUnit.id == unit_id)
        if tenant_id:
            stmt = stmt.where(
                or_(
                    MeasurementUnit.tenant_id.is_(None),
                    MeasurementUnit.tenant_id == tenant_id,
                )
            )

        unit = (await db.execute(stmt)).scalars().first()
        if not unit:
            raise NotFoundError(f"Measurement unit with ID '{unit_id}' not found.")
        return unit

    @classmethod
    async def create_unit(
        cls,
        db: AsyncSession,
        payload: CreateMeasurementUnitRequest,
        tenant_id: uuid.UUID | None = None,
        is_system: bool = False,
    ) -> MeasurementUnit:
        """Creates a new measurement unit for a tenant or platform master catalogue."""
        existing = await cls.get_unit_by_symbol(db, payload.symbol, tenant_id)
        if existing and (existing.tenant_id == tenant_id):
            raise ConflictError(
                f"Measurement unit with symbol '{payload.symbol}' already exists in this scope."
            )

        unit = MeasurementUnit(
            tenant_id=tenant_id,
            name=payload.name,
            symbol=payload.symbol,
            dimension=payload.dimension.value,
            base_unit_symbol=payload.base_unit_symbol,
            conversion_factor_to_base=payload.conversion_factor_to_base,
            conversion_offset=payload.conversion_offset,
            is_system=is_system,
            is_active=True,
        )
        db.add(unit)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="MEASUREMENT_UNIT",
            entity_id=unit.id,
            action="CREATE",
            tenant_id=tenant_id,
            after_state={"symbol": unit.symbol, "name": unit.name, "dimension": unit.dimension},
            change_reason="Measurement unit created",
        )
        return unit

    @classmethod
    async def update_unit(
        cls,
        db: AsyncSession,
        unit_id: uuid.UUID,
        payload: UpdateMeasurementUnitRequest,
        tenant_id: uuid.UUID | None = None,
        is_super_admin: bool = False,
    ) -> MeasurementUnit:
        """Updates a custom measurement unit. System blueprints cannot be altered by tenants."""
        unit = await cls.get_unit_by_id(db, unit_id, tenant_id)

        if unit.is_system and not is_super_admin:
            raise ConflictError("Platform system measurement units are read-only blueprints.")

        before = {
            "name": unit.name,
            "conversion_factor": str(unit.conversion_factor_to_base),
            "is_active": unit.is_active,
        }

        if payload.name is not None:
            unit.name = payload.name
        if payload.conversion_factor_to_base is not None:
            unit.conversion_factor_to_base = payload.conversion_factor_to_base
        if payload.conversion_offset is not None:
            unit.conversion_offset = payload.conversion_offset
        if payload.is_active is not None:
            unit.is_active = payload.is_active

        await db.flush()
        after = {
            "name": unit.name,
            "conversion_factor": str(unit.conversion_factor_to_base),
            "is_active": unit.is_active,
        }
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="MEASUREMENT_UNIT",
            entity_id=unit.id,
            action="UPDATE",
            tenant_id=tenant_id,
            before_state=before,
            after_state=after,
            change_reason="Measurement unit updated",
        )
        return unit

    @staticmethod
    def calculate_conversion(
        from_unit: MeasurementUnit,
        to_unit: MeasurementUnit,
        value: Decimal,
        confirmed_by_user: bool = False,
    ) -> ConvertUnitResponse:
        """Deterministic mathematical conversion between two units.

        Formula:
        base_val = (value * factor_from) + offset_from
        converted = (base_val - offset_to) / factor_to
        """
        # 1. Dimensional check
        if from_unit.dimension != to_unit.dimension:
            raise ValidationError(
                f"Incompatible dimensions: cannot convert '{from_unit.symbol}' ({from_unit.dimension}) to '{to_unit.symbol}' ({to_unit.dimension})"
            )

        # 2. Identical unit shortcut
        if from_unit.symbol == to_unit.symbol:
            return ConvertUnitResponse(
                from_unit_symbol=from_unit.symbol,
                to_unit_symbol=to_unit.symbol,
                input_value=value,
                converted_value=value,
                dimension=from_unit.dimension,
                formula_used=f"{value} {from_unit.symbol}",
                is_dimensionally_compatible=True,
                requires_user_confirmation=False,
                conversion_factor=Decimal("1.0"),
            )

        # 3. Affine / linear conversion
        f_from = Decimal(str(from_unit.conversion_factor_to_base))
        o_from = Decimal(str(from_unit.conversion_offset))
        f_to = Decimal(str(to_unit.conversion_factor_to_base))
        o_to = Decimal(str(to_unit.conversion_offset))

        if f_to == Decimal("0.0"):
            raise BadRequestError(
                f"Target unit '{to_unit.symbol}' has an invalid zero conversion factor."
            )

        base_value = (value * f_from) + o_from
        converted_raw = (base_value - o_to) / f_to

        # Normalize and quantize
        converted_value = converted_raw.quantize(
            Decimal("0.00000001"), rounding=ROUND_HALF_UP
        ).normalize()
        factor = (f_from / f_to).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP).normalize()

        formula_str = (
            f"(({value} * {f_from}) + {o_from} - {o_to}) / {f_to}"
            if (o_from != Decimal("0") or o_to != Decimal("0"))
            else f"{value} * ({f_from} / {f_to})"
        )

        requires_confirmation = not confirmed_by_user

        return ConvertUnitResponse(
            from_unit_symbol=from_unit.symbol,
            to_unit_symbol=to_unit.symbol,
            input_value=value,
            converted_value=converted_value,
            dimension=from_unit.dimension,
            formula_used=formula_str,
            is_dimensionally_compatible=True,
            requires_user_confirmation=requires_confirmation,
            conversion_factor=factor,
        )

    @classmethod
    async def convert_unit(
        cls,
        db: AsyncSession,
        payload: ConvertUnitRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ConvertUnitResponse:
        """Executes a controlled conversion between two physical measurement units."""
        from_unit = await cls.get_unit_by_symbol(db, payload.from_unit_symbol, tenant_id)
        if not from_unit:
            raise NotFoundError(
                f"Source measurement unit '{payload.from_unit_symbol}' not found in accessible catalogue."
            )

        to_unit = await cls.get_unit_by_symbol(db, payload.to_unit_symbol, tenant_id)
        if not to_unit:
            raise NotFoundError(
                f"Target measurement unit '{payload.to_unit_symbol}' not found in accessible catalogue."
            )

        return cls.calculate_conversion(
            from_unit=from_unit,
            to_unit=to_unit,
            value=payload.value,
            confirmed_by_user=payload.confirmed_by_user,
        )
