"""Service layer for Concurrency-Safe Document Numbering Engine."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import NumberingSequence, VoidedNumberRecord
from app.modules.configuration.numbering_schemas import (
    AllocatedBatchResponse,
    AllocatedNumberResponse,
    ConfigureNumberingSequenceRequest,
    NumberingEntityType,
    NumberingSequenceListResponse,
    NumberingSequenceResponse,
    NumberPreviewResponse,
    ResetFrequency,
)


def compute_financial_year(dt: date | datetime | None = None) -> tuple[int, str, str]:
    """Computes Indian Financial Year (April 1 to March 31).

    Returns:
        (fy_start_year, fy_short, fy_long)
        e.g. for 2026-11-16 -> (2026, "26-27", "2026-2027")
        e.g. for 2026-02-15 -> (2025, "25-26", "2025-2026")
    """
    if dt is None:
        dt = date.today()
    if isinstance(dt, datetime):
        dt = dt.date()

    if dt.month >= 4:
        start_year = dt.year
        end_year = dt.year + 1
    else:
        start_year = dt.year - 1
        end_year = dt.year

    fy_short = f"{str(start_year)[-2:]}-{str(end_year)[-2:]}"
    fy_long = f"{start_year}-{end_year}"
    return start_year, fy_short, fy_long


def expand_template(template: str, dt: date | None = None, entity_type: str = "") -> str:
    """Replaces supported tokens ({YYYY}, {YY}, {MM}, {FY}, {FY_LONG}, {ENTITY}) in a template string."""
    if not template:
        return ""
    if dt is None:
        dt = date.today()

    _fy_start, fy_short, fy_long = compute_financial_year(dt)

    replacements = {
        "{YYYY}": str(dt.year),
        "{YY}": str(dt.year)[-2:],
        "{MM}": f"{dt.month:02d}",
        "{FY}": fy_short,
        "{FY_LONG}": fy_long,
        "{ENTITY}": entity_type.upper(),
    }
    result = template
    for token, val in replacements.items():
        result = result.replace(token, val)
    return result


def format_identifier(
    prefix: str,
    suffix: str | None,
    number: int,
    padding: int,
    dt: date | None = None,
    entity_type: str = "",
) -> str:
    """Formats full sequential document code from template, counter, and padding."""
    expanded_prefix = expand_template(prefix, dt, entity_type)
    counter_str = str(number).zfill(padding)
    expanded_suffix = expand_template(suffix or "", dt, entity_type)
    return f"{expanded_prefix}{counter_str}{expanded_suffix}"


class NumberingService:
    """Atomic, concurrency-safe sequence generator using PostgreSQL SELECT ... FOR UPDATE."""

    DEFAULT_PREFIXES: dict[str, str] = {
        NumberingEntityType.CUSTOMER.value: "CUST-",
        NumberingEntityType.INWARD.value: "INW-{YYYY}-",
        NumberingEntityType.SAMPLE.value: "SMP/{FY}/",
        NumberingEntityType.TEST_REQUEST.value: "REQ/{FY}/",
        NumberingEntityType.TEST_RECORD.value: "TST/{FY}/",
        NumberingEntityType.JOB_CARD.value: "JOB/{FY}/",
        NumberingEntityType.WORKSHEET.value: "WS/{FY}/",
        NumberingEntityType.REPORT.value: "REP/{FY}/",
        NumberingEntityType.INVOICE.value: "INV/{FY}/",
        NumberingEntityType.RECEIPT.value: "RCT/{FY}/",
        NumberingEntityType.EQUIPMENT.value: "EQ/",
        NumberingEntityType.CALIBRATION.value: "CAL/{FY}/",
    }

    @classmethod
    def _to_response(
        cls, seq: NumberingSequence, dt: date | None = None
    ) -> NumberingSequenceResponse:
        """Transforms a NumberingSequence entity into response schema with next preview."""
        today = dt or date.today()
        # Preview next sequence number
        next_num = seq.current_number + 1
        preview = format_identifier(
            prefix=seq.prefix,
            suffix=seq.suffix,
            number=next_num,
            padding=seq.padding_length,
            dt=today,
            entity_type=seq.entity_type,
        )

        return NumberingSequenceResponse(
            id=seq.id,
            tenant_id=seq.tenant_id,
            entity_type=seq.entity_type,
            prefix=seq.prefix,
            suffix=seq.suffix,
            current_number=seq.current_number,
            padding_length=seq.padding_length,
            reset_frequency=seq.reset_frequency,
            last_reset_year=seq.last_reset_year,
            last_reset_month=seq.last_reset_month,
            is_active=seq.is_active,
            next_preview=preview,
            created_at=seq.created_at,
            updated_at=seq.updated_at,
        )

    @classmethod
    async def get_or_create_sequence(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
        lock_for_update: bool = False,
    ) -> NumberingSequence:
        """Atomically retrieves or initializes the numbering sequence for a tenant and entity type.

        Uses PostgreSQL ON CONFLICT DO NOTHING followed by SELECT ... FOR UPDATE when locking.
        """
        normalized_entity = entity_type.strip().upper()
        default_prefix = cls.DEFAULT_PREFIXES.get(normalized_entity, f"{normalized_entity}/")

        # 1. Native atomic upsert to guarantee row existence without race conditions
        insert_stmt = (
            pg_insert(NumberingSequence)
            .values(
                tenant_id=tenant_id,
                entity_type=normalized_entity,
                prefix=default_prefix,
                suffix=None,
                padding_length=4,
                reset_frequency=ResetFrequency.FINANCIAL_YEAR.value,
                current_number=0,
                is_active=True,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "entity_type"])
        )
        await db.execute(insert_stmt)
        await db.flush()

        # 2. Select with row-level lock if requested
        stmt = select(NumberingSequence).where(
            NumberingSequence.tenant_id == tenant_id,
            NumberingSequence.entity_type == normalized_entity,
        )
        if lock_for_update:
            stmt = stmt.with_for_update()

        return (await db.execute(stmt)).scalar_one()

    @classmethod
    async def configure_sequence(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
        payload: ConfigureNumberingSequenceRequest,
    ) -> NumberingSequenceResponse:
        """Configures prefix, suffix, padding, and reset rules for an entity sequence."""
        sequence = await cls.get_or_create_sequence(
            db=db,
            tenant_id=tenant_id,
            entity_type=entity_type,
            lock_for_update=True,
        )

        sequence.prefix = payload.prefix
        sequence.suffix = payload.suffix
        sequence.padding_length = payload.padding_length
        sequence.reset_frequency = payload.reset_frequency.value
        sequence.is_active = payload.is_active

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="NUMBERING",
            entity_id=sequence.id,
            action="CONFIGURE",
            after_state={
                "prefix": sequence.prefix,
                "suffix": sequence.suffix,
                "padding_length": sequence.padding_length,
                "reset_frequency": sequence.reset_frequency,
            },
        )

        return cls._to_response(sequence)

    @classmethod
    async def preview_next_number(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
    ) -> NumberPreviewResponse:
        """Previews the formatted identifier that will be assigned next without incrementing the counter."""
        sequence = await cls.get_or_create_sequence(
            db=db,
            tenant_id=tenant_id,
            entity_type=entity_type,
            lock_for_update=False,
        )

        today = date.today()
        _start_year, _fy_short, fy_long = compute_financial_year(today)

        # Check if a reset would occur on the next allocation
        next_num = sequence.current_number + 1
        if sequence.reset_frequency == ResetFrequency.FINANCIAL_YEAR.value:
            fy_start, _, _ = compute_financial_year(today)
            if sequence.last_reset_year is not None and sequence.last_reset_year != fy_start:
                next_num = 1
        elif sequence.reset_frequency == ResetFrequency.CALENDAR_YEAR.value:
            if sequence.last_reset_year is not None and sequence.last_reset_year != today.year:
                next_num = 1
        elif sequence.reset_frequency == ResetFrequency.MONTHLY.value:
            if (
                sequence.last_reset_year is not None
                and sequence.last_reset_month is not None
                and (
                    sequence.last_reset_year != today.year
                    or sequence.last_reset_month != today.month
                )
            ):
                next_num = 1

        formatted = format_identifier(
            prefix=sequence.prefix,
            suffix=sequence.suffix,
            number=next_num,
            padding=sequence.padding_length,
            dt=today,
            entity_type=sequence.entity_type,
        )

        return NumberPreviewResponse(
            entity_type=sequence.entity_type,
            next_number=next_num,
            formatted_preview=formatted,
            reset_frequency=sequence.reset_frequency,
            current_financial_year=fy_long,
        )

    @classmethod
    async def allocate_next_number(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
    ) -> AllocatedNumberResponse:
        """Atomically allocates the next sequential document identifier using row-level locking."""
        sequence = await cls.get_or_create_sequence(
            db=db,
            tenant_id=tenant_id,
            entity_type=entity_type,
            lock_for_update=True,
        )

        if not sequence.is_active:
            raise ValidationError(
                f"Numbering sequence for entity '{sequence.entity_type}' is deactivated."
            )

        today = date.today()

        # Check periodic counter reset rules
        if sequence.reset_frequency == ResetFrequency.FINANCIAL_YEAR.value:
            fy_start, _, _ = compute_financial_year(today)
            if sequence.last_reset_year != fy_start:
                sequence.current_number = 0
                sequence.last_reset_year = fy_start
        elif sequence.reset_frequency == ResetFrequency.CALENDAR_YEAR.value:
            if sequence.last_reset_year != today.year:
                sequence.current_number = 0
                sequence.last_reset_year = today.year
        elif sequence.reset_frequency == ResetFrequency.MONTHLY.value:
            if sequence.last_reset_year != today.year or sequence.last_reset_month != today.month:
                sequence.current_number = 0
                sequence.last_reset_year = today.year
                sequence.last_reset_month = today.month

        # Monotonic atomic increment
        sequence.current_number += 1
        allocated_num = sequence.current_number

        formatted = format_identifier(
            prefix=sequence.prefix,
            suffix=sequence.suffix,
            number=allocated_num,
            padding=sequence.padding_length,
            dt=today,
            entity_type=sequence.entity_type,
        )

        await db.flush()

        return AllocatedNumberResponse(
            entity_type=sequence.entity_type,
            formatted_number=formatted,
            sequence_number=allocated_num,
            allocated_at=datetime.now(UTC),
        )

    @classmethod
    async def allocate_batch(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
        count: int = 1,
    ) -> AllocatedBatchResponse:
        """Atomically allocates a contiguous block of sequential document identifiers."""
        if count <= 0:
            raise ValidationError("Batch allocation count must be at least 1.")

        sequence = await cls.get_or_create_sequence(
            db=db,
            tenant_id=tenant_id,
            entity_type=entity_type,
            lock_for_update=True,
        )

        if not sequence.is_active:
            raise ValidationError(
                f"Numbering sequence for entity '{sequence.entity_type}' is deactivated."
            )

        today = date.today()

        # Check periodic reset rules
        if sequence.reset_frequency == ResetFrequency.FINANCIAL_YEAR.value:
            fy_start, _, _ = compute_financial_year(today)
            if sequence.last_reset_year != fy_start:
                sequence.current_number = 0
                sequence.last_reset_year = fy_start
        elif sequence.reset_frequency == ResetFrequency.CALENDAR_YEAR.value:
            if sequence.last_reset_year != today.year:
                sequence.current_number = 0
                sequence.last_reset_year = today.year
        elif sequence.reset_frequency == ResetFrequency.MONTHLY.value:
            if sequence.last_reset_year != today.year or sequence.last_reset_month != today.month:
                sequence.current_number = 0
                sequence.last_reset_year = today.year
                sequence.last_reset_month = today.month

        start_num = sequence.current_number + 1
        sequence.current_number += count
        end_num = sequence.current_number

        formatted_list = [
            format_identifier(
                prefix=sequence.prefix,
                suffix=sequence.suffix,
                number=n,
                padding=sequence.padding_length,
                dt=today,
                entity_type=sequence.entity_type,
            )
            for n in range(start_num, end_num + 1)
        ]

        await db.flush()

        return AllocatedBatchResponse(
            entity_type=sequence.entity_type,
            count=count,
            start_number=start_num,
            end_number=end_num,
            formatted_numbers=formatted_list,
            allocated_at=datetime.now(UTC),
        )

    @classmethod
    async def list_sequences(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> NumberingSequenceListResponse:
        """Lists all configured numbering sequences for the calling laboratory."""
        stmt = (
            select(NumberingSequence)
            .where(NumberingSequence.tenant_id == tenant_id)
            .order_by(NumberingSequence.entity_type.asc())
        )
        sequences = (await db.execute(stmt)).scalars().all()

        items = [cls._to_response(seq) for seq in sequences]
        return NumberingSequenceListResponse(items=items, total=len(items))

    @classmethod
    async def void_number(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str,
        allocated_number: str,
        reason: str,
        user_id: uuid.UUID | None = None,
    ) -> VoidedNumberRecord:
        """Permanently marks an allocated sequence identifier as voided, ensuring it is never reused."""
        normalized_entity = entity_type.strip().upper()
        clean_num = allocated_number.strip()
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("A valid voiding reason must be provided.")

        record = VoidedNumberRecord(
            tenant_id=tenant_id,
            entity_type=normalized_entity,
            allocated_number=clean_num,
            voided_reason=clean_reason,
            voided_by_user_id=user_id,
            voided_at=datetime.now(UTC),
        )
        db.add(record)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="NUMBERING",
            entity_id=record.id,
            action="VOID_NUMBER",
            changed_by_user_id=user_id,
            change_reason=clean_reason,
            after_state={"entity_type": normalized_entity, "allocated_number": clean_num},
        )
        return record

    @classmethod
    async def list_voided_numbers(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entity_type: str | None = None,
    ) -> list[VoidedNumberRecord]:
        """Lists all voided number audit entries for a tenant."""
        stmt = select(VoidedNumberRecord).where(VoidedNumberRecord.tenant_id == tenant_id)
        if entity_type:
            stmt = stmt.where(VoidedNumberRecord.entity_type == entity_type.strip().upper())
        stmt = stmt.order_by(VoidedNumberRecord.voided_at.desc())
        return (await db.execute(stmt)).scalars().all()
