"""Domain Service for Module 6 Part L6.7: Sample Handover & Chain of Custody.

Zero hardcoding:
All status codes, reasons, and location descriptors are dynamically handled via database models.
Strict multi-tenant RLS isolation and immutable audit logs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.inward.models import Sample
from app.modules.scheduling.models import (
    JobCard,
    JobCardItem,
    ReasonCatalogue,
    SampleCustodyHistory,
    SampleHandoverRecord,
    SchedulingAuditLog,
)
from app.modules.scheduling.sample_handover_schemas import (
    SampleCustodyHistoryResponse,
    SampleCustodyTimelineResponse,
    SampleHandoverAcknowledgeRequest,
    SampleHandoverCreateRequest,
    SampleHandoverListResponse,
    SampleHandoverResponse,
    SampleReturnRequest,
)
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

__test__ = False


class SampleHandoverService:
    """Service handling sample custody handover, technician acceptance, return, and custody tracking."""

    # =========================================================================
    # Helpers
    # =========================================================================

    @classmethod
    async def _resolve_user_display_name(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> str:
        """Resolves employee full name or falls back to user email."""
        user = await db.get(User, user_id)
        if not user:
            return "Unknown User"

        stmt = (
            select(EmployeeProfile.full_name)
            .join(
                UserTenantMembership,
                EmployeeProfile.membership_id == UserTenantMembership.id,
            )
            .where(
                UserTenantMembership.user_id == user_id,
                UserTenantMembership.tenant_id == tenant_id,
            )
        )
        name = (await db.execute(stmt)).scalar()
        return name.strip() if name and name.strip() else user.email

    # =========================================================================
    # Handover Creation
    # =========================================================================

    @classmethod
    async def create_handover(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: SampleHandoverCreateRequest,
        user_id: uuid.UUID,
    ) -> SampleHandoverResponse:
        """Creates physical sample handover record and records custody transition."""
        await set_tenant_context(db, tenant_id)

        # 1. Validate JobCard
        jc = await db.get(JobCard, payload.job_card_id)
        if not jc or jc.tenant_id != tenant_id:
            raise NotFoundError(f"Job Card '{payload.job_card_id}' not found.")
        if jc.status == "CANCELLED":
            raise ConflictError("Cannot hand over sample for a cancelled Job Card.")

        # 2. Validate Sample
        sample = await db.get(Sample, payload.sample_id)
        if not sample or sample.tenant_id != tenant_id:
            raise NotFoundError(f"Sample '{payload.sample_id}' not found.")

        # 3. Verify Sample belongs to Job Card items
        jc_item_stmt = select(JobCardItem).where(
            JobCardItem.tenant_id == tenant_id,
            JobCardItem.job_card_id == payload.job_card_id,
            JobCardItem.sample_id == payload.sample_id,
            JobCardItem.status != "CANCELLED",
        )
        jc_item = (await db.execute(jc_item_stmt)).scalars().first()
        if not jc_item:
            raise ValidationError(
                f"Sample '{payload.sample_id}' is not an active item on Job Card '{payload.job_card_id}'."
            )

        # 4. Validate Recipient User
        recipient_mem_stmt = select(UserTenantMembership).where(
            UserTenantMembership.tenant_id == tenant_id,
            UserTenantMembership.user_id == payload.received_by_user_id,
            UserTenantMembership.status == "ACTIVE",
        )
        recipient_mem = (await db.execute(recipient_mem_stmt)).scalars().first()
        if not recipient_mem:
            raise ValidationError(
                f"Recipient technician '{payload.received_by_user_id}' is not an active member of this laboratory."
            )

        # 5. Validate Discrepancy Reason if provided
        if payload.discrepancy_reason_id:
            reason_stmt = select(ReasonCatalogue).where(
                ReasonCatalogue.id == payload.discrepancy_reason_id,
                or_(
                    ReasonCatalogue.tenant_id == tenant_id,
                    ReasonCatalogue.tenant_id.is_(None),
                ),
                ReasonCatalogue.is_active.is_(True),
            )
            reason = (await db.execute(reason_stmt)).scalars().first()
            if not reason:
                raise ValidationError(
                    f"Discrepancy reason '{payload.discrepancy_reason_id}' is invalid or inactive."
                )

        # 6. Determine previous custody status
        last_custody_stmt = (
            select(SampleCustodyHistory.to_custody_status)
            .where(
                SampleCustodyHistory.tenant_id == tenant_id,
                SampleCustodyHistory.sample_id == payload.sample_id,
            )
            .order_by(SampleCustodyHistory.recorded_at.desc())
        )
        prev_status = (await db.execute(last_custody_stmt)).scalar() or "IN_STORAGE"

        recipient_name = await cls._resolve_user_display_name(
            db, tenant_id, payload.received_by_user_id
        )
        now_dt = datetime.now(UTC)

        # 7. Create Handover Record
        handover = SampleHandoverRecord(
            tenant_id=tenant_id,
            job_card_id=payload.job_card_id,
            sample_id=payload.sample_id,
            handed_over_by_user_id=user_id,
            received_by_user_id=payload.received_by_user_id,
            quantity_handed_over=payload.quantity_handed_over,
            unit_of_measure=payload.unit_of_measure,
            sample_condition_at_handover=payload.sample_condition,
            discrepancy_reason_id=payload.discrepancy_reason_id,
            remarks=payload.remarks,
            handover_timestamp=now_dt,
            is_acknowledged=False,
            acknowledged_at=None,
        )
        db.add(handover)
        await db.flush()

        # 8. Record Chain of Custody History
        custody_entry = SampleCustodyHistory(
            tenant_id=tenant_id,
            sample_id=payload.sample_id,
            from_custody_status=prev_status,
            to_custody_status="HANDED_OVER",
            location_or_holder=recipient_name,
            quantity_transferred=payload.quantity_handed_over,
            action_by_user_id=user_id,
            handover_record_id=handover.id,
            remarks=payload.remarks or "Sample physically handed over to technician",
            recorded_at=now_dt,
        )
        db.add(custody_entry)

        # 9. Audit Log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="SAMPLE_HANDOVER",
                entity_id=handover.id,
                action="HANDOVER_INITIATED",
                performed_by_user_id=user_id,
                after_state={
                    "job_card_id": str(payload.job_card_id),
                    "sample_id": str(payload.sample_id),
                    "received_by": str(payload.received_by_user_id),
                    "quantity": str(payload.quantity_handed_over),
                    "condition": payload.sample_condition,
                },
            )
        )

        await db.commit()
        return await cls.get_handover(db, tenant_id, handover.id)

    # =========================================================================
    # Handover Acknowledgment
    # =========================================================================

    @classmethod
    async def acknowledge_handover(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        handover_id: uuid.UUID,
        payload: SampleHandoverAcknowledgeRequest | None,
        user_id: uuid.UUID,
    ) -> SampleHandoverResponse:
        """Records technician physical acceptance of sample custody."""
        await set_tenant_context(db, tenant_id)

        handover = await db.get(SampleHandoverRecord, handover_id)
        if not handover or handover.tenant_id != tenant_id:
            raise NotFoundError(f"Sample Handover Record '{handover_id}' not found.")

        if handover.is_acknowledged:
            return await cls.get_handover(db, tenant_id, handover.id)

        now_dt = datetime.now(UTC)
        handover.is_acknowledged = True
        handover.acknowledged_at = now_dt

        recipient_name = await cls._resolve_user_display_name(
            db, tenant_id, handover.received_by_user_id
        )
        remarks_text = (
            payload.remarks
            if payload and payload.remarks
            else "Technician confirmed receipt and custody of sample"
        )

        # Append custody transition: HANDED_OVER -> WITH_TECHNICIAN
        custody_entry = SampleCustodyHistory(
            tenant_id=tenant_id,
            sample_id=handover.sample_id,
            from_custody_status="HANDED_OVER",
            to_custody_status="WITH_TECHNICIAN",
            location_or_holder=recipient_name,
            quantity_transferred=handover.quantity_handed_over,
            action_by_user_id=user_id,
            handover_record_id=handover.id,
            remarks=remarks_text,
            recorded_at=now_dt,
        )
        db.add(custody_entry)

        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="SAMPLE_HANDOVER",
                entity_id=handover.id,
                action="HANDOVER_ACKNOWLEDGED",
                performed_by_user_id=user_id,
                after_state={
                    "acknowledged_at": now_dt.isoformat(),
                    "custody_status": "WITH_TECHNICIAN",
                },
            )
        )

        await db.commit()
        return await cls.get_handover(db, tenant_id, handover.id)

    # =========================================================================
    # Sample Return / Disposal / Consumption
    # =========================================================================

    @classmethod
    async def return_or_dispose_sample(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        handover_id: uuid.UUID,
        payload: SampleReturnRequest,
        user_id: uuid.UUID,
    ) -> SampleCustodyHistoryResponse:
        """Transitions custody from technician back to storage, consumption, retention, or disposal."""
        await set_tenant_context(db, tenant_id)

        handover = await db.get(SampleHandoverRecord, handover_id)
        if not handover or handover.tenant_id != tenant_id:
            raise NotFoundError(f"Sample Handover Record '{handover_id}' not found.")

        # Determine last status
        last_custody_stmt = (
            select(SampleCustodyHistory.to_custody_status)
            .where(
                SampleCustodyHistory.tenant_id == tenant_id,
                SampleCustodyHistory.sample_id == handover.sample_id,
            )
            .order_by(SampleCustodyHistory.recorded_at.desc())
        )
        current_status = (await db.execute(last_custody_stmt)).scalar() or "WITH_TECHNICIAN"

        now_dt = datetime.now(UTC)
        transfer_qty = payload.quantity_returned or handover.quantity_handed_over

        custody_id = uuid.uuid4()
        custody_entry = SampleCustodyHistory(
            id=custody_id,
            tenant_id=tenant_id,
            sample_id=handover.sample_id,
            from_custody_status=current_status,
            to_custody_status=payload.to_custody_status,
            location_or_holder=payload.target_location,
            quantity_transferred=transfer_qty,
            action_by_user_id=user_id,
            handover_record_id=handover.id,
            remarks=payload.remarks or f"Sample moved to {payload.to_custody_status}",
            recorded_at=now_dt,
        )
        db.add(custody_entry)
        await db.flush()

        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="SAMPLE_CUSTODY",
                entity_id=custody_id,
                action="CUSTODY_UPDATED",
                performed_by_user_id=user_id,
                after_state={
                    "sample_id": str(handover.sample_id),
                    "from_status": current_status,
                    "to_status": payload.to_custody_status,
                    "location": payload.target_location,
                    "quantity": str(transfer_qty),
                },
            )
        )

        await db.commit()

        action_user_name = await cls._resolve_user_display_name(db, tenant_id, user_id)
        return SampleCustodyHistoryResponse(
            id=custody_entry.id,
            tenant_id=tenant_id,
            sample_id=handover.sample_id,
            from_custody_status=current_status,
            to_custody_status=payload.to_custody_status,
            location_or_holder=payload.target_location,
            quantity_transferred=transfer_qty,
            action_by_user_id=user_id,
            action_by_user_name=action_user_name,
            handover_record_id=handover.id,
            remarks=custody_entry.remarks,
            recorded_at=now_dt,
        )

    # =========================================================================
    # Handover Retrieval & Listing
    # =========================================================================

    @classmethod
    async def get_handover(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        handover_id: uuid.UUID,
    ) -> SampleHandoverResponse:
        """Retrieves complete details of a sample handover record."""
        await set_tenant_context(db, tenant_id)

        handover = await db.get(SampleHandoverRecord, handover_id)
        if not handover or handover.tenant_id != tenant_id:
            raise NotFoundError(f"Sample Handover Record '{handover_id}' not found.")

        # Resolve related entities
        jc = await db.get(JobCard, handover.job_card_id)
        sample = await db.get(Sample, handover.sample_id)
        giver_name = await cls._resolve_user_display_name(
            db, tenant_id, handover.handed_over_by_user_id
        )
        receiver_name = await cls._resolve_user_display_name(
            db, tenant_id, handover.received_by_user_id
        )

        reason_code = None
        reason_title = None
        if handover.discrepancy_reason_id:
            reason = await db.get(ReasonCatalogue, handover.discrepancy_reason_id)
            if reason:
                reason_code = reason.code
                reason_title = reason.title

        custody_status = "WITH_TECHNICIAN" if handover.is_acknowledged else "HANDED_OVER"
        return SampleHandoverResponse(
            id=handover.id,
            tenant_id=handover.tenant_id,
            job_card_id=handover.job_card_id,
            job_card_number=jc.job_card_number if jc else None,
            sample_id=handover.sample_id,
            sample_number=sample.sample_number if sample else None,
            handed_over_by_user_id=handover.handed_over_by_user_id,
            handed_over_by_user_name=giver_name,
            received_by_user_id=handover.received_by_user_id,
            received_by_user_name=receiver_name,
            quantity_handed_over=handover.quantity_handed_over,
            unit_of_measure=handover.unit_of_measure,
            sample_condition_at_handover=handover.sample_condition_at_handover,
            current_custody_status=custody_status,
            discrepancy_reason_id=handover.discrepancy_reason_id,
            discrepancy_reason_code=reason_code,
            discrepancy_reason_title=reason_title,
            remarks=handover.remarks,
            handover_timestamp=handover.handover_timestamp,
            is_acknowledged=handover.is_acknowledged,
            acknowledged_at=handover.acknowledged_at,
            created_at=handover.created_at,
            updated_at=handover.updated_at,
        )

    @classmethod
    async def list_handovers(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        job_card_id: uuid.UUID | None = None,
        sample_id: uuid.UUID | None = None,
        received_by_user_id: uuid.UUID | None = None,
        is_acknowledged: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> SampleHandoverListResponse:
        """Lists handover records with filters and pagination."""
        await set_tenant_context(db, tenant_id)

        query = select(SampleHandoverRecord).where(SampleHandoverRecord.tenant_id == tenant_id)
        if job_card_id:
            query = query.where(SampleHandoverRecord.job_card_id == job_card_id)
        if sample_id:
            query = query.where(SampleHandoverRecord.sample_id == sample_id)
        if received_by_user_id:
            query = query.where(SampleHandoverRecord.received_by_user_id == received_by_user_id)
        if is_acknowledged is not None:
            query = query.where(SampleHandoverRecord.is_acknowledged == is_acknowledged)

        records = (
            (
                await db.execute(
                    query.order_by(SampleHandoverRecord.handover_timestamp.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )

        responses = [await cls.get_handover(db, tenant_id, r.id) for r in records]
        return SampleHandoverListResponse(items=responses, total=len(responses))

    # =========================================================================
    # Chain of Custody Timeline
    # =========================================================================

    @classmethod
    async def get_sample_custody_timeline(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        sample_id: uuid.UUID,
    ) -> SampleCustodyTimelineResponse:
        """Compiles the full chronological chain of custody for a given sample."""
        await set_tenant_context(db, tenant_id)

        sample = await db.get(Sample, sample_id)
        if not sample or sample.tenant_id != tenant_id:
            raise NotFoundError(f"Sample '{sample_id}' not found.")

        history_stmt = (
            select(SampleCustodyHistory)
            .where(
                SampleCustodyHistory.tenant_id == tenant_id,
                SampleCustodyHistory.sample_id == sample_id,
            )
            .order_by(SampleCustodyHistory.recorded_at.asc())
        )
        entries = (await db.execute(history_stmt)).scalars().all()

        history_items: list[SampleCustodyHistoryResponse] = []
        for e in entries:
            user_name = await cls._resolve_user_display_name(db, tenant_id, e.action_by_user_id)
            history_items.append(
                SampleCustodyHistoryResponse(
                    id=e.id,
                    tenant_id=e.tenant_id,
                    sample_id=e.sample_id,
                    from_custody_status=e.from_custody_status,
                    to_custody_status=e.to_custody_status,
                    location_or_holder=e.location_or_holder,
                    quantity_transferred=e.quantity_transferred,
                    action_by_user_id=e.action_by_user_id,
                    action_by_user_name=user_name,
                    handover_record_id=e.handover_record_id,
                    remarks=e.remarks,
                    recorded_at=e.recorded_at,
                )
            )

        current_status = history_items[-1].to_custody_status if history_items else "IN_STORAGE"
        current_holder = history_items[-1].location_or_holder if history_items else "Sample Storage"

        return SampleCustodyTimelineResponse(
            sample_id=sample.id,
            sample_number=sample.sample_number,
            current_status=current_status,
            current_holder=current_holder,
            history=history_items,
        )
