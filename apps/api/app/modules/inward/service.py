"""Domain Service Layer for Material Inward Consignments & Sample Traceability."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import ceil

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.models import Customer, CustomerContact
from app.modules.inward.models import (
    DeliveryModeMaster,
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    InwardStatusHistory,
    InwardStatusMaster,
    MaterialCategory,
    Sample,
    SampleIdentifier,
    SampleOperationalStatusMaster,
)
from app.modules.inward.schemas import (
    DeliveryModeResponse,
    InwardEntryCreateRequest,
    InwardEntryListItem,
    InwardEntryListResponse,
    InwardEntryResponse,
    InwardItemResponse,
    InwardRequestedTestResponse,
    InwardStatusHistoryResponse,
    InwardStatusResponse,
    MaterialCategoryResponse,
    SampleCreate,
    SampleIdentifierResponse,
    SampleOperationalStatusResponse,
    SampleResponse,
)


class InwardService:
    """Enterprise domain service governing material inward consignments and physical sample custody."""

    # =========================================================================
    # Metadata Lookups (Rule 2 Compliant)
    # =========================================================================
    @classmethod
    async def list_delivery_modes(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[DeliveryModeResponse]:
        """Lists active transit delivery modes available to the tenant."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(DeliveryModeMaster)
            .where(
                DeliveryModeMaster.is_active.is_(True),
                or_(
                    DeliveryModeMaster.tenant_id.is_(None),
                    DeliveryModeMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(DeliveryModeMaster.display_name)
        )
        res = await db.execute(stmt)
        return [DeliveryModeResponse.model_validate(r) for r in res.scalars().all()]

    @classmethod
    async def list_material_categories(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[MaterialCategoryResponse]:
        """Lists active material categories available to the tenant."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(MaterialCategory)
            .where(
                MaterialCategory.is_active.is_(True),
                or_(
                    MaterialCategory.tenant_id.is_(None),
                    MaterialCategory.tenant_id == tenant_id,
                ),
            )
            .order_by(MaterialCategory.display_name)
        )
        res = await db.execute(stmt)
        return [MaterialCategoryResponse.model_validate(r) for r in res.scalars().all()]

    @classmethod
    async def list_inward_statuses(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[InwardStatusResponse]:
        """Lists configured inward consignment lifecycle states."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardStatusMaster)
            .where(
                or_(
                    InwardStatusMaster.tenant_id.is_(None),
                    InwardStatusMaster.tenant_id == tenant_id,
                )
            )
            .order_by(InwardStatusMaster.sort_order)
        )
        res = await db.execute(stmt)
        return [InwardStatusResponse.model_validate(r) for r in res.scalars().all()]

    @classmethod
    async def list_operational_statuses(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[SampleOperationalStatusResponse]:
        """Lists decoupled physical sample operational states."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(SampleOperationalStatusMaster)
            .where(
                or_(
                    SampleOperationalStatusMaster.tenant_id.is_(None),
                    SampleOperationalStatusMaster.tenant_id == tenant_id,
                )
            )
            .order_by(SampleOperationalStatusMaster.sort_order)
        )
        res = await db.execute(stmt)
        return [SampleOperationalStatusResponse.model_validate(r) for r in res.scalars().all()]

    # =========================================================================
    # Consignment Creation (4-Tier Hierarchy & Atomic Allocation)
    # =========================================================================
    @classmethod
    async def create_inward_entry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        req: InwardEntryCreateRequest,
        actor_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> InwardEntryResponse:
        """Atomically registers a multi-line inward consignment with sample IDs and catalogue bindings."""
        await set_tenant_context(db, tenant_id)

        # 1. Validate Customer
        cust_stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == req.customer_id,
            Customer.deleted_at.is_(None),
        )
        cust_res = await db.execute(cust_stmt)
        customer = cust_res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with ID '{req.customer_id}' was not found.")

        if not customer.is_active or customer.status == "MERGED_INACTIVE":
            raise ValueError(
                f"Customer '{customer.name}' ({customer.customer_code}) is inactive or has been merged; inward creation is blocked."
            )

        # Validate Contact Person if provided
        if req.customer_contact_id:
            cont_stmt = select(CustomerContact).where(
                CustomerContact.tenant_id == tenant_id,
                CustomerContact.id == req.customer_contact_id,
                CustomerContact.customer_id == customer.id,
                CustomerContact.is_active.is_(True),
            )
            cont_res = await db.execute(cont_stmt)
            if not cont_res.scalar_one_or_none():
                raise ValueError(
                    "Selected customer contact is invalid or not active for this customer."
                )

        # 2. Validate Delivery Mode
        del_stmt = select(DeliveryModeMaster).where(
            DeliveryModeMaster.code == req.delivery_mode.upper(),
            DeliveryModeMaster.is_active.is_(True),
            or_(
                DeliveryModeMaster.tenant_id.is_(None),
                DeliveryModeMaster.tenant_id == tenant_id,
            ),
        )
        del_res = await db.execute(del_stmt)
        del_mode = del_res.scalar_one_or_none()
        if not del_mode:
            raise ValueError(f"Delivery mode '{req.delivery_mode}' is not valid or active.")

        if del_mode.requires_courier_details and not (req.courier_name or req.tracking_number):
            raise ValueError(
                "Courier name or tracking number is required for courier delivery mode."
            )

        # 3. Validate Requested Tests against Laboratory Enabled Test Catalogue
        all_requested_tests = []
        for item in req.items:
            samples_to_process = (
                item.samples if item.samples else [SampleCreate(sample_sub_index=1)]
            )
            for s in samples_to_process:
                for rt in s.requested_tests:
                    all_requested_tests.append(rt)

        valid_test_price_map: dict[uuid.UUID, Decimal] = {}
        if all_requested_tests:
            unique_test_ids = {rt.lab_test_id for rt in all_requested_tests}
            tests_stmt = select(LaboratoryEnabledTest).where(
                LaboratoryEnabledTest.tenant_id == tenant_id,
                LaboratoryEnabledTest.id.in_(unique_test_ids),
                LaboratoryEnabledTest.is_enabled.is_(True),
            )
            tests_res = await db.execute(tests_stmt)
            valid_tests = tests_res.scalars().all()
            valid_test_price_map = {t.id: t.standard_price for t in valid_tests}

            missing_test_ids = unique_test_ids - set(valid_test_price_map.keys())
            if missing_test_ids:
                raise ValueError(
                    f"One or more requested tests are not in the laboratory's enabled test catalogue or are disabled: {missing_test_ids}"
                )

        # 4. Allocate Inward Number Atomically via Numbering Service
        allocated = await NumberingService.allocate_next_number(
            db=db,
            tenant_id=tenant_id,
            entity_type=NumberingEntityType.INWARD.value,
        )
        inward_number = allocated.formatted_number

        # 5. Compute Totals
        total_items_count = len(req.items)
        total_samples_count = sum(len(it.samples) if it.samples else 1 for it in req.items)
        received_ts = req.received_date or datetime.now(UTC)

        # 6. Insert Tier 1: Inward Consignment Entry
        entry = InwardEntry(
            tenant_id=tenant_id,
            inward_number=inward_number,
            customer_id=customer.id,
            customer_contact_id=req.customer_contact_id,
            received_date=received_ts,
            received_by_id=actor_id,
            delivery_mode=req.delivery_mode.upper(),
            courier_name=req.courier_name.strip() if req.courier_name else None,
            tracking_number=req.tracking_number.strip() if req.tracking_number else None,
            carrier_vehicle_no=req.carrier_vehicle_no.strip() if req.carrier_vehicle_no else None,
            customer_ref_number=req.customer_ref_number.strip()
            if req.customer_ref_number
            else None,
            customer_ref_date=req.customer_ref_date,
            sample_condition_on_receipt=req.sample_condition_on_receipt,
            temperature_celsius=req.temperature_celsius,
            seal_intact=req.seal_intact,
            special_instructions=req.special_instructions,
            status=req.status.upper(),
            total_items_count=total_items_count,
            total_samples_count=total_samples_count,
            is_downstream_locked=False,
        )
        db.add(entry)
        await db.flush()

        # Insert Initial Status History
        status_hist = InwardStatusHistory(
            tenant_id=tenant_id,
            inward_entry_id=entry.id,
            previous_status="NONE",
            new_status=entry.status,
            changed_by_id=actor_id,
            reason="Initial material inward consignment registration",
        )
        db.add(status_hist)

        # 7. Insert Tiers 2, 3 & 4 (Items -> Samples -> Requested Tests)
        sample_running_counter = 0

        for item_req in req.items:
            item = InwardItem(
                tenant_id=tenant_id,
                inward_entry_id=entry.id,
                item_index=item_req.item_index,
                material_category_id=item_req.material_category_id,
                sample_name=item_req.sample_name.strip(),
                grade_or_specification=item_req.grade_or_specification.strip()
                if item_req.grade_or_specification
                else None,
                batch_number=item_req.batch_number.strip() if item_req.batch_number else None,
                lot_number=item_req.lot_number.strip() if item_req.lot_number else None,
                heat_number=item_req.heat_number.strip() if item_req.heat_number else None,
                sampling_date=item_req.sampling_date,
                sampling_location=item_req.sampling_location.strip()
                if item_req.sampling_location
                else None,
                sampled_by=item_req.sampled_by.strip() if item_req.sampled_by else None,
                quantity=item_req.quantity,
                unit_id=item_req.unit_id,
            )
            db.add(item)
            await db.flush()

            samples_payload = (
                item_req.samples
                if item_req.samples
                else [SampleCreate(sample_sub_index=1, sample_description=item_req.sample_name)]
            )

            for s_req in samples_payload:
                sample_running_counter += 1
                sample_number = f"{inward_number}-{sample_running_counter:02d}"

                retention_expiry = None
                if s_req.retention_period_days > 0:
                    retention_expiry = received_ts.date() + timedelta(
                        days=s_req.retention_period_days
                    )

                sample = Sample(
                    tenant_id=tenant_id,
                    inward_entry_id=entry.id,
                    inward_item_id=item.id,
                    sample_number=sample_number,
                    sample_sub_index=s_req.sample_sub_index,
                    storage_location_id=s_req.storage_location_id,
                    operational_status="AVAILABLE_FOR_TESTING",
                    retention_period_days=s_req.retention_period_days,
                    retention_expiry_date=retention_expiry,
                    is_acceptance_approved=False,
                )
                db.add(sample)
                await db.flush()

                # Generate Opaque QR Token and Barcode Record
                qr_token = f"SMP-TOKEN:{uuid.uuid4()}"
                identifier = SampleIdentifier(
                    tenant_id=tenant_id,
                    sample_id=sample.id,
                    qr_token=qr_token,
                    barcode_value=sample_number,
                    label_type="THERMAL_50X25",
                )
                db.add(identifier)

                # Requested Tests
                for rt_req in s_req.requested_tests:
                    price = (
                        rt_req.quoted_price
                        if rt_req.quoted_price and rt_req.quoted_price > 0
                        else valid_test_price_map.get(rt_req.lab_test_id, Decimal("0.00"))
                    )
                    req_test = InwardRequestedTest(
                        tenant_id=tenant_id,
                        sample_id=sample.id,
                        lab_test_id=rt_req.lab_test_id,
                        test_standard_id=rt_req.test_standard_id,
                        test_method_id=rt_req.test_method_id,
                        status="PENDING_SCHEDULING",
                        quoted_price=price,
                        priority=rt_req.priority.upper(),
                        assigned_section_id=rt_req.assigned_section_id,
                    )
                    db.add(req_test)

        await db.commit()
        await set_tenant_context(db, tenant_id)

        return await cls.get_inward_entry(db, tenant_id, entry.id)

    # =========================================================================
    # Consignment Retrieval & Register List
    # =========================================================================
    @classmethod
    async def get_inward_entry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
    ) -> InwardEntryResponse:
        """Fetches complete multi-line inward entry with all items, samples, and requested tests."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardEntry)
            .where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.id == inward_id,
                InwardEntry.deleted_at.is_(None),
            )
            .options(
                selectinload(InwardEntry.items)
                .selectinload(InwardItem.samples)
                .selectinload(Sample.identifier),
                selectinload(InwardEntry.items)
                .selectinload(InwardItem.samples)
                .selectinload(Sample.requested_tests),
                selectinload(InwardEntry.status_history),
            )
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        # Load Customer name and code
        cust_row = (
            await db.execute(
                select(Customer.name, Customer.customer_code).where(
                    Customer.id == entry.customer_id
                )
            )
        ).one_or_none()
        cust_name = cust_row[0] if cust_row else None
        cust_code = cust_row[1] if cust_row else None

        # Load Material Category names
        cat_ids = {it.material_category_id for it in entry.items if it.material_category_id}
        cat_map = {}
        if cat_ids:
            cat_rows = (
                await db.execute(
                    select(MaterialCategory.id, MaterialCategory.display_name).where(
                        MaterialCategory.id.in_(cat_ids)
                    )
                )
            ).all()
            cat_map = {r[0]: r[1] for r in cat_rows}

        # Load Test details for requested tests
        all_lab_test_ids = {
            rt.lab_test_id for it in entry.items for s in it.samples for rt in s.requested_tests
        }
        test_info_map = {}
        if all_lab_test_ids:
            test_rows = (
                await db.execute(
                    select(
                        LaboratoryEnabledTest.id,
                        MasterTest.name,
                        MasterTest.code,
                    )
                    .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                    .where(LaboratoryEnabledTest.id.in_(all_lab_test_ids))
                )
            ).all()
            test_info_map = {r[0]: {"name": r[1], "code": r[2]} for r in test_rows}

        # Build Items Response
        items_resp = []
        for it in entry.items:
            samples_resp = []
            for s in it.samples:
                tests_resp = []
                for rt in s.requested_tests:
                    t_info = test_info_map.get(rt.lab_test_id, {})
                    tests_resp.append(
                        InwardRequestedTestResponse(
                            id=rt.id,
                            sample_id=rt.sample_id,
                            lab_test_id=rt.lab_test_id,
                            test_name=t_info.get("name"),
                            test_code=t_info.get("code"),
                            test_standard_id=rt.test_standard_id,
                            test_method_id=rt.test_method_id,
                            status=rt.status,
                            priority=rt.priority,
                            quoted_price=rt.quoted_price,
                            assigned_section_id=rt.assigned_section_id,
                            created_at=rt.created_at,
                        )
                    )

                ident_resp = None
                if s.identifier:
                    ident_resp = SampleIdentifierResponse(
                        qr_token=s.identifier.qr_token,
                        barcode_value=s.identifier.barcode_value,
                        label_type=s.identifier.label_type,
                    )

                samples_resp.append(
                    SampleResponse(
                        id=s.id,
                        inward_entry_id=s.inward_entry_id,
                        inward_item_id=s.inward_item_id,
                        sample_number=s.sample_number,
                        sample_sub_index=s.sample_sub_index,
                        storage_location_id=s.storage_location_id,
                        operational_status=s.operational_status,
                        retention_period_days=s.retention_period_days,
                        retention_expiry_date=s.retention_expiry_date,
                        is_acceptance_approved=s.is_acceptance_approved,
                        rejection_reason_id=s.rejection_reason_id,
                        rejection_remarks=s.rejection_remarks,
                        identifier=ident_resp,
                        requested_tests=tests_resp,
                        created_at=s.created_at,
                    )
                )

            items_resp.append(
                InwardItemResponse(
                    id=it.id,
                    inward_entry_id=it.inward_entry_id,
                    item_index=it.item_index,
                    material_category_id=it.material_category_id,
                    material_category_name=cat_map.get(it.material_category_id),
                    sample_name=it.sample_name,
                    grade_or_specification=it.grade_or_specification,
                    batch_number=it.batch_number,
                    lot_number=it.lot_number,
                    heat_number=it.heat_number,
                    sampling_date=it.sampling_date,
                    sampling_location=it.sampling_location,
                    sampled_by=it.sampled_by,
                    quantity=it.quantity,
                    unit_id=it.unit_id,
                    samples=samples_resp,
                    created_at=it.created_at,
                )
            )

        # Build Status History Response
        hist_resp = [
            InwardStatusHistoryResponse(
                id=h.id,
                previous_status=h.previous_status,
                new_status=h.new_status,
                changed_by_id=h.changed_by_id,
                reason=h.reason,
                created_at=h.created_at,
            )
            for h in entry.status_history
        ]

        return InwardEntryResponse(
            id=entry.id,
            tenant_id=entry.tenant_id,
            inward_number=entry.inward_number,
            customer_id=entry.customer_id,
            customer_name=cust_name,
            customer_code=cust_code,
            customer_contact_id=entry.customer_contact_id,
            received_date=entry.received_date,
            received_by_id=entry.received_by_id,
            delivery_mode=entry.delivery_mode,
            courier_name=entry.courier_name,
            tracking_number=entry.tracking_number,
            carrier_vehicle_no=entry.carrier_vehicle_no,
            customer_ref_number=entry.customer_ref_number,
            customer_ref_date=entry.customer_ref_date,
            sample_condition_on_receipt=entry.sample_condition_on_receipt,
            temperature_celsius=entry.temperature_celsius,
            seal_intact=entry.seal_intact,
            special_instructions=entry.special_instructions,
            status=entry.status,
            total_items_count=entry.total_items_count,
            total_samples_count=entry.total_samples_count,
            is_downstream_locked=entry.is_downstream_locked,
            created_at=entry.created_at,
            updated_at=entry.updated_at,
            items=items_resp,
            status_history=hist_resp,
        )

    @classmethod
    async def list_inward_entries(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status: str | None = None,
        customer_id: uuid.UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> InwardEntryListResponse:
        """Returns paginated inward register list with filters and customer join."""
        await set_tenant_context(db, tenant_id)

        conditions = [
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.deleted_at.is_(None),
        ]

        if status:
            conditions.append(InwardEntry.status == status.upper())

        if customer_id:
            conditions.append(InwardEntry.customer_id == customer_id)

        if date_from:
            conditions.append(InwardEntry.received_date >= date_from)

        if date_to:
            conditions.append(InwardEntry.received_date <= date_to)

        if search:
            s_clean = f"%{search.strip()}%"
            conditions.append(
                or_(
                    InwardEntry.inward_number.ilike(s_clean),
                    InwardEntry.customer_ref_number.ilike(s_clean),
                    InwardEntry.tracking_number.ilike(s_clean),
                )
            )

        # Count total records
        count_stmt = select(func.count(InwardEntry.id)).where(*conditions)
        total_res = await db.execute(count_stmt)
        total_records = total_res.scalar_one()

        offset = (page - 1) * page_size
        stmt = (
            select(
                InwardEntry,
                Customer.name.label("customer_name"),
                Customer.customer_code.label("customer_code"),
            )
            .join(Customer, InwardEntry.customer_id == Customer.id)
            .where(*conditions)
            .order_by(desc(InwardEntry.received_date))
            .offset(offset)
            .limit(page_size)
        )
        res = await db.execute(stmt)
        rows = res.all()

        items = [
            InwardEntryListItem(
                id=entry.id,
                inward_number=entry.inward_number,
                customer_id=entry.customer_id,
                customer_name=c_name,
                customer_code=c_code,
                received_date=entry.received_date,
                delivery_mode=entry.delivery_mode,
                status=entry.status,
                total_items_count=entry.total_items_count,
                total_samples_count=entry.total_samples_count,
                is_downstream_locked=entry.is_downstream_locked,
                customer_ref_number=entry.customer_ref_number,
                created_at=entry.created_at,
            )
            for entry, c_name, c_code in rows
        ]

        total_pages = ceil(total_records / page_size) if page_size > 0 else 1
        return InwardEntryListResponse(
            items=items,
            total=total_records,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    # =========================================================================
    # Part 5.5: Inward & Sample Lifecycle State Transitions
    # =========================================================================
    ALLOWED_INWARD_TRANSITIONS: dict[str, set[str]] = {
        "DRAFT": {"RECEIVED", "CANCELLED"},
        "RECEIVED": {
            "UNDER_REVIEW",
            "ACCEPTED",
            "PARTIALLY_ACCEPTED",
            "REJECTED",
            "ON_HOLD",
            "CANCELLED",
        },
        "UNDER_REVIEW": {
            "ACCEPTED",
            "PARTIALLY_ACCEPTED",
            "REJECTED",
            "ON_HOLD",
            "CANCELLED",
        },
        "ON_HOLD": {"UNDER_REVIEW", "RECEIVED", "CANCELLED"},
        "ACCEPTED": {"ON_HOLD"},
        "PARTIALLY_ACCEPTED": {"ON_HOLD"},
        "REJECTED": set(),  # Terminal: requires formal amendment to revise
        "CANCELLED": set(),  # Terminal
    }

    ALLOWED_SAMPLE_OPERATIONAL_TRANSITIONS: dict[str, set[str]] = {
        "AVAILABLE_FOR_TESTING": {
            "IN_TESTING",
            "RETURNED_TO_CUSTOMER",
            "CONSUMED_DISPOSED",
        },
        "IN_TESTING": {
            "TESTED_RETAINED",
            "CONSUMED_DISPOSED",
            "AVAILABLE_FOR_TESTING",
        },
        "TESTED_RETAINED": {
            "CONSUMED_DISPOSED",
            "RETURNED_TO_CUSTOMER",
            "IN_TESTING",
        },
        "CONSUMED_DISPOSED": set(),  # Terminal physical state
        "RETURNED_TO_CUSTOMER": set(),  # Terminal physical state
    }

    @classmethod
    async def transition_inward_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        new_status: str,
        reason: str | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> InwardEntryResponse:
        """Transitions inward consignment state, recording audit history and enforcing downstream locks."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardEntry)
            .where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.id == inward_id,
                InwardEntry.deleted_at.is_(None),
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        target_status = new_status.upper().strip()
        current_status = entry.status

        # 1. Verify target status is configured in master table
        st_stmt = select(InwardStatusMaster).where(
            InwardStatusMaster.code == target_status,
            or_(
                InwardStatusMaster.tenant_id.is_(None),
                InwardStatusMaster.tenant_id == tenant_id,
            ),
        )
        st_res = await db.execute(st_stmt)
        if not st_res.scalar_one_or_none():
            raise ValueError(f"Status '{target_status}' is not a valid configured inward status.")

        # 2. Check downstream lock
        if entry.is_downstream_locked and target_status in ("CANCELLED", "REJECTED"):
            raise ValueError(
                "Inward consignment is locked by downstream testing activities. Cancellation or rejection requires a formal amendment."
            )

        # 3. Enforce valid state machine transitions
        allowed = cls.ALLOWED_INWARD_TRANSITIONS.get(current_status, set())
        if target_status not in allowed:
            raise ValueError(
                f"Invalid inward status transition from '{current_status}' to '{target_status}'. Allowed transitions: {sorted(allowed)}"
            )

        # 4. Apply transition and append to status history
        entry.status = target_status
        history_entry = InwardStatusHistory(
            tenant_id=tenant_id,
            inward_entry_id=entry.id,
            previous_status=current_status,
            new_status=target_status,
            changed_by_id=actor_id,
            reason=reason.strip()
            if reason
            else f"State changed from {current_status} to {target_status}",
        )
        db.add(history_entry)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return await cls.get_inward_entry(db, tenant_id, entry.id)

    @classmethod
    async def get_inward_status_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
    ) -> list[InwardStatusHistoryResponse]:
        """Returns the complete immutable status transition audit trail for an inward consignment."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardStatusHistory)
            .where(
                InwardStatusHistory.tenant_id == tenant_id,
                InwardStatusHistory.inward_entry_id == inward_id,
            )
            .order_by(InwardStatusHistory.created_at.asc())
        )
        res = await db.execute(stmt)
        return [InwardStatusHistoryResponse.model_validate(h) for h in res.scalars().all()]

    @classmethod
    async def transition_sample_operational_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        sample_id: uuid.UUID,
        new_status: str,
        reason: str | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> SampleResponse:
        """Transitions individual sample physical custody/testing operational state."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(Sample)
            .where(
                Sample.tenant_id == tenant_id,
                Sample.id == sample_id,
                Sample.deleted_at.is_(None),
            )
            .options(
                selectinload(Sample.identifier),
                selectinload(Sample.requested_tests),
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        sample = res.scalar_one_or_none()
        if not sample:
            raise ValueError(f"Sample with ID '{sample_id}' was not found.")

        target_status = new_status.upper().strip()
        current_status = sample.operational_status

        # 1. Verify target status is configured in master table
        op_stmt = select(SampleOperationalStatusMaster).where(
            SampleOperationalStatusMaster.code == target_status,
            or_(
                SampleOperationalStatusMaster.tenant_id.is_(None),
                SampleOperationalStatusMaster.tenant_id == tenant_id,
            ),
        )
        op_res = await db.execute(op_stmt)
        if not op_res.scalar_one_or_none():
            raise ValueError(
                f"Status '{target_status}' is not a valid configured sample operational status."
            )

        # 2. Enforce valid state machine transitions
        allowed = cls.ALLOWED_SAMPLE_OPERATIONAL_TRANSITIONS.get(current_status, set())
        if target_status not in allowed:
            raise ValueError(
                f"Invalid sample operational status transition from '{current_status}' to '{target_status}'. Allowed transitions: {sorted(allowed)}"
            )

        # 3. Apply operational transition
        sample.operational_status = target_status
        await db.commit()
        await set_tenant_context(db, tenant_id)

        # Build response
        ident_resp = None
        if sample.identifier:
            ident_resp = SampleIdentifierResponse(
                qr_token=sample.identifier.qr_token,
                barcode_value=sample.identifier.barcode_value,
                label_type=sample.identifier.label_type,
            )

        test_rows = (
            await db.execute(
                select(LaboratoryEnabledTest.id, MasterTest.name, MasterTest.code)
                .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                .where(
                    LaboratoryEnabledTest.id.in_([rt.lab_test_id for rt in sample.requested_tests])
                )
            )
        ).all()
        t_map = {r[0]: {"name": r[1], "code": r[2]} for r in test_rows}

        tests_resp = [
            InwardRequestedTestResponse(
                id=rt.id,
                sample_id=rt.sample_id,
                lab_test_id=rt.lab_test_id,
                test_name=t_map.get(rt.lab_test_id, {}).get("name"),
                test_code=t_map.get(rt.lab_test_id, {}).get("code"),
                test_standard_id=rt.test_standard_id,
                test_method_id=rt.test_method_id,
                status=rt.status,
                priority=rt.priority,
                quoted_price=rt.quoted_price,
                assigned_section_id=rt.assigned_section_id,
                created_at=rt.created_at,
            )
            for rt in sample.requested_tests
        ]

        return SampleResponse(
            id=sample.id,
            inward_entry_id=sample.inward_entry_id,
            inward_item_id=sample.inward_item_id,
            sample_number=sample.sample_number,
            sample_sub_index=sample.sample_sub_index,
            storage_location_id=sample.storage_location_id,
            operational_status=sample.operational_status,
            retention_period_days=sample.retention_period_days,
            retention_expiry_date=sample.retention_expiry_date,
            is_acceptance_approved=sample.is_acceptance_approved,
            rejection_reason_id=sample.rejection_reason_id,
            rejection_remarks=sample.rejection_remarks,
            identifier=ident_resp,
            requested_tests=tests_resp,
            created_at=sample.created_at,
        )
