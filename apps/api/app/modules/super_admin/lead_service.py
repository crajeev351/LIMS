"""Service handling Demo Booking Leads ingestion and governance."""

import math
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.platform.models import DemoBookingLead
from app.modules.super_admin.lead_schemas import (
    DemoBookingCreateRequest,
    DemoBookingLeadResponse,
    DemoBookingListResponse,
)


class DemoLeadService:
    """Service to create, query, and manage prospective live demo leads."""

    async def create_lead(
        self,
        db: AsyncSession,
        payload: DemoBookingCreateRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> DemoBookingLeadResponse:
        """Stores a new demo booking request from the public landing page with device source telemetry."""
        await set_super_admin_context(db, True)

        # Inferred device type fallback if not explicitly provided by client
        device_type = payload.device_type
        if not device_type and user_agent:
            ua_lower = user_agent.lower()
            if any(m in ua_lower for m in ["mobile", "android", "iphone", "ipod"]):
                device_type = "Mobile Phone"
            elif any(t in ua_lower for t in ["ipad", "tablet"]):
                device_type = "Tablet"
            else:
                device_type = "PC / Desktop"

        lead = DemoBookingLead(
            full_name=payload.full_name,
            email=payload.email.lower(),
            phone=payload.phone,
            lab_name=payload.lab_name,
            role_designation=payload.role_designation,
            daily_test_volume=payload.daily_test_volume,
            preferred_date=payload.preferred_date,
            preferred_time_slot=payload.preferred_time_slot,
            specific_needs=payload.specific_needs,
            status="NEW",
            ip_address=client_ip,
            screen_resolution=payload.screen_resolution,
            device_type=device_type or "Unknown Device",
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(lead)
        await db.commit()
        await db.refresh(lead)

        return DemoBookingLeadResponse.model_validate(lead)

    async def list_leads(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 25,
        status: str | None = None,
        search: str | None = None,
    ) -> DemoBookingListResponse:
        """Returns paginated demo leads for Super Admin platform user workspace."""
        await set_super_admin_context(db, True)

        query = select(DemoBookingLead)

        if status and status.upper() != "ALL":
            query = query.where(DemoBookingLead.status == status.upper())

        if search:
            pattern = f"%{search.strip()}%"
            query = query.where(
                or_(
                    DemoBookingLead.full_name.ilike(pattern),
                    DemoBookingLead.email.ilike(pattern),
                    DemoBookingLead.phone.ilike(pattern),
                    DemoBookingLead.lab_name.ilike(pattern),
                )
            )

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total_res = await db.execute(count_query)
        total = total_res.scalar_one()

        # Order and paginate
        query = (
            query.order_by(DemoBookingLead.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items_res = await db.execute(query)
        leads = items_res.scalars().all()

        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        return DemoBookingListResponse(
            items=[DemoBookingLeadResponse.model_validate(l) for l in leads],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def update_lead_status(
        self,
        db: AsyncSession,
        lead_id: uuid.UUID,
        new_status: str,
    ) -> DemoBookingLeadResponse:
        """Updates workflow status of a demo lead."""
        await set_super_admin_context(db, True)

        query = select(DemoBookingLead).where(DemoBookingLead.id == lead_id)
        res = await db.execute(query)
        lead = res.scalar_one_or_none()

        if not lead:
            raise NotFoundError(f"Demo lead with ID '{lead_id}' not found.")

        lead.status = new_status.upper()
        await db.commit()
        await db.refresh(lead)

        return DemoBookingLeadResponse.model_validate(lead)

    async def delete_lead(
        self,
        db: AsyncSession,
        lead_id: uuid.UUID,
    ) -> dict[str, str]:
        """Removes a demo lead record."""
        await set_super_admin_context(db, True)

        query = select(DemoBookingLead).where(DemoBookingLead.id == lead_id)
        res = await db.execute(query)
        lead = res.scalar_one_or_none()

        if not lead:
            raise NotFoundError(f"Demo lead with ID '{lead_id}' not found.")

        await db.delete(lead)
        await db.commit()

        return {"message": "Demo lead deleted successfully.", "id": str(lead_id)}
