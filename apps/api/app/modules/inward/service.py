"""Domain Service Layer for Material Inward Consignments & Sample Traceability."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import ceil

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.storage import get_storage_service
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.models import Customer, CustomerContact
from app.modules.inward.labels import render_label_html
from app.modules.inward.models import (
    DeliveryModeMaster,
    InwardAcceptanceRecord,
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    InwardStatusHistory,
    InwardStatusMaster,
    LabelFormatMaster,
    MaterialCategory,
    RejectionReasonMaster,
    Sample,
    SampleAttachment,
    SampleIdentifier,
    SampleLabel,
    SampleOperationalStatusMaster,
)
from app.modules.inward.schemas import (
    DeliveryModeResponse,
    InwardAcceptanceDecisionRequest,
    InwardAcceptanceRecordResponse,
    InwardBatchLabelPrintResponse,
    InwardEntryCreateRequest,
    InwardEntryListItem,
    InwardEntryListResponse,
    InwardEntryResponse,
    InwardItemResponse,
    InwardRequestedTestResponse,
    InwardStatusHistoryResponse,
    InwardStatusResponse,
    LabelFormatResponse,
    MaterialCategoryResponse,
    RejectionReasonResponse,
    SampleAttachmentResponse,
    SampleCreate,
    SampleIdentifierResponse,
    SampleLabelResponse,
    SampleOperationalStatusResponse,
    SampleResponse,
    SampleTokenResolutionResponse,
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

    @classmethod
    async def list_rejection_reasons(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[RejectionReasonResponse]:
        """Lists active specimen rejection criteria available to the tenant."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(RejectionReasonMaster)
            .where(
                RejectionReasonMaster.is_active.is_(True),
                or_(
                    RejectionReasonMaster.tenant_id.is_(None),
                    RejectionReasonMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(RejectionReasonMaster.display_name)
        )
        res = await db.execute(stmt)
        return [RejectionReasonResponse.model_validate(r) for r in res.scalars().all()]

    @classmethod
    async def list_label_formats(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> list[LabelFormatResponse]:
        """Lists active specimen label printing formats available to the tenant."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(LabelFormatMaster)
            .where(
                LabelFormatMaster.is_active.is_(True),
                or_(
                    LabelFormatMaster.tenant_id.is_(None),
                    LabelFormatMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(LabelFormatMaster.display_name)
        )
        res = await db.execute(stmt)
        return [LabelFormatResponse.model_validate(r) for r in res.scalars().all()]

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

    # =========================================================================
    # Part 5.6: Quality Acceptance / Rejection & Photo Attachments
    # =========================================================================
    @classmethod
    async def record_acceptance_decision(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        req: InwardAcceptanceDecisionRequest,
        actor_id: uuid.UUID,
    ) -> InwardAcceptanceRecordResponse:
        """Formal quality review decision: ACCEPTED, PARTIALLY_ACCEPTED, or REJECTED."""
        await set_tenant_context(db, tenant_id)
        decision_val = req.decision.upper().strip()
        if decision_val not in ("ACCEPTED", "PARTIALLY_ACCEPTED", "REJECTED"):
            raise ValueError(
                f"Invalid acceptance decision '{req.decision}'. Allowed decisions: ['ACCEPTED', 'PARTIALLY_ACCEPTED', 'REJECTED']"
            )

        stmt = (
            select(InwardEntry)
            .where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.id == inward_id,
                InwardEntry.deleted_at.is_(None),
            )
            .options(
                selectinload(InwardEntry.items).selectinload(InwardItem.samples),
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        if entry.status in ("CANCELLED", "REJECTED"):
            raise ValueError(
                f"Consignment is currently '{entry.status}'; cannot record acceptance review."
            )

        all_samples = [s for it in entry.items for s in it.samples]
        sample_map = {s.id: s for s in all_samples}

        if decision_val == "PARTIALLY_ACCEPTED":
            if not req.rejections:
                raise ValueError(
                    "PARTIALLY_ACCEPTED decision mandates at least one rejected sample."
                )
            if len(req.rejections) >= len(all_samples):
                raise ValueError(
                    "All samples cannot be rejected under PARTIALLY_ACCEPTED; use REJECTED decision instead."
                )

        if decision_val == "REJECTED" and not req.rejections and not req.remarks:
            raise ValueError("REJECTED decision mandates rejection remarks or rejection details.")

        # Validate rejection reasons and sample IDs
        if req.rejections:
            for rej in req.rejections:
                if rej.sample_id not in sample_map:
                    raise ValueError(
                        f"Sample with ID '{rej.sample_id}' does not belong to inward consignment."
                    )

            rej_reason_ids = {r.rejection_reason_id for r in req.rejections}
            rej_stmt = select(RejectionReasonMaster.id).where(
                RejectionReasonMaster.id.in_(rej_reason_ids),
                RejectionReasonMaster.is_active.is_(True),
                or_(
                    RejectionReasonMaster.tenant_id.is_(None),
                    RejectionReasonMaster.tenant_id == tenant_id,
                ),
            )
            valid_reasons = set((await db.execute(rej_stmt)).scalars().all())
            missing_reasons = rej_reason_ids - valid_reasons
            if missing_reasons:
                raise ValueError(f"Invalid rejection reason ID(s): {missing_reasons}")

        rejected_sample_ids = {r.sample_id for r in req.rejections}
        rejection_dict = {r.sample_id: r for r in req.rejections}

        # Apply acceptance/rejection to individual physical samples
        for s in all_samples:
            if decision_val == "ACCEPTED":
                s.is_acceptance_approved = True
                s.rejection_reason_id = None
                s.rejection_remarks = None
            elif decision_val == "REJECTED":
                s.is_acceptance_approved = False
                if s.id in rejection_dict:
                    s.rejection_reason_id = rejection_dict[s.id].rejection_reason_id
                    s.rejection_remarks = rejection_dict[s.id].rejection_remarks
                elif req.rejections:
                    s.rejection_reason_id = req.rejections[0].rejection_reason_id
                    s.rejection_remarks = req.rejections[0].rejection_remarks or req.remarks
            elif decision_val == "PARTIALLY_ACCEPTED":
                if s.id in rejected_sample_ids:
                    s.is_acceptance_approved = False
                    s.rejection_reason_id = rejection_dict[s.id].rejection_reason_id
                    s.rejection_remarks = rejection_dict[s.id].rejection_remarks
                else:
                    s.is_acceptance_approved = True
                    s.rejection_reason_id = None
                    s.rejection_remarks = None

        prev_status = entry.status
        entry.status = decision_val

        # Insert InwardAcceptanceRecord
        record = InwardAcceptanceRecord(
            tenant_id=tenant_id,
            inward_entry_id=entry.id,
            reviewed_by_id=actor_id,
            decision=decision_val,
            decision_date=datetime.now(UTC),
            remarks=req.remarks.strip() if req.remarks else None,
            discrepancy_details={
                "rejections_count": len(req.rejections),
                "rejections": [r.model_dump(mode="json") for r in req.rejections],
            }
            if req.rejections
            else None,
            acceptance_protocol_version="v1.0",
        )
        db.add(record)

        # Log status transition
        hist = InwardStatusHistory(
            tenant_id=tenant_id,
            inward_entry_id=entry.id,
            previous_status=prev_status,
            new_status=decision_val,
            changed_by_id=actor_id,
            reason=req.remarks.strip() if req.remarks else f"Formal quality review: {decision_val}",
        )
        db.add(hist)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return InwardAcceptanceRecordResponse.model_validate(record)

    @classmethod
    async def upload_attachment(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        file_bytes: bytes,
        filename: str,
        attachment_category: str = "SAMPLE_PHOTO_RECEIPT",
        sample_id: uuid.UUID | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> SampleAttachmentResponse:
        """Stores evidence photo or consignment document in object storage."""
        await set_tenant_context(db, tenant_id)
        inw_res = await db.execute(
            select(InwardEntry).where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.id == inward_id,
                InwardEntry.deleted_at.is_(None),
            )
        )
        if not inw_res.scalar_one_or_none():
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        storage = get_storage_service()
        meta = await storage.upload_file(
            data=file_bytes,
            tenant_id=str(tenant_id),
            category="inward",
            filename=filename,
        )

        attachment = SampleAttachment(
            tenant_id=tenant_id,
            inward_entry_id=inward_id,
            sample_id=sample_id,
            file_name=filename,
            file_key=meta.object_key,
            file_size_bytes=meta.size_bytes,
            mime_type=meta.content_type,
            attachment_category=attachment_category,
            uploaded_by_id=actor_id,
        )
        db.add(attachment)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return SampleAttachmentResponse.model_validate(attachment)

    @classmethod
    async def list_attachments(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
    ) -> list[SampleAttachmentResponse]:
        """Lists photographic evidence and documentation attached to an inward consignment."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(SampleAttachment)
            .where(
                SampleAttachment.tenant_id == tenant_id,
                SampleAttachment.inward_entry_id == inward_id,
            )
            .order_by(SampleAttachment.created_at.desc())
        )
        res = await db.execute(stmt)
        return [SampleAttachmentResponse.model_validate(a) for a in res.scalars().all()]

    # =========================================================================
    # Part 5.7: Barcode, QR Code & Label Printing Lifecycle
    # =========================================================================
    @classmethod
    async def resolve_sample_by_token(
        cls, db: AsyncSession, tenant_id: uuid.UUID, qr_token: str
    ) -> SampleTokenResolutionResponse:
        """Authorized server-side resolution of an opaque QR token with tenant RLS isolation."""
        await set_tenant_context(db, tenant_id)

        # Query SampleIdentifier scoped strictly to active tenant
        ident_stmt = select(SampleIdentifier).where(
            SampleIdentifier.tenant_id == tenant_id,
            SampleIdentifier.qr_token == qr_token.strip(),
        )
        ident_res = await db.execute(ident_stmt)
        ident = ident_res.scalar_one_or_none()
        if not ident:
            raise ValueError(
                f"Specimen with QR token '{qr_token}' was not found or access is unauthorized."
            )

        # Load complete sample hierarchy
        sample_stmt = (
            select(Sample)
            .options(
                selectinload(Sample.inward_item).selectinload(InwardItem.inward_entry),
                selectinload(Sample.requested_tests),
            )
            .where(
                Sample.tenant_id == tenant_id,
                Sample.id == ident.sample_id,
            )
        )
        sample_res = await db.execute(sample_stmt)
        sample = sample_res.scalar_one_or_none()
        if not sample:
            raise ValueError("Referenced sample entity could not be found.")

        inw_item = sample.inward_item
        inw_entry = inw_item.inward_entry

        # Load customer name
        cust_stmt = select(Customer).where(Customer.id == inw_entry.customer_id)
        cust_res = await db.execute(cust_stmt)
        customer = cust_res.scalar_one_or_none()
        cust_name = customer.name if customer else "Unknown"
        cust_code = customer.customer_code if customer else "N/A"

        # Requested test summaries
        tests_data = []
        for t in sample.requested_tests:
            tests_data.append(
                {
                    "id": str(t.id),
                    "lab_test_id": str(t.lab_test_id),
                    "status": t.status,
                    "priority": t.priority,
                }
            )

        return SampleTokenResolutionResponse(
            sample_id=sample.id,
            sample_number=ident.barcode_value,
            qr_token=ident.qr_token,
            barcode_value=ident.barcode_value,
            sample_name=inw_item.sample_name,
            operational_status=sample.operational_status,
            is_acceptance_approved=sample.is_acceptance_approved,
            inward_id=inw_entry.id,
            inward_number=inw_entry.inward_number,
            inward_status=inw_entry.status,
            received_date=inw_entry.received_date,
            customer_id=inw_entry.customer_id,
            customer_name=cust_name,
            customer_code=cust_code,
            requested_tests=tests_data,
        )

    @classmethod
    async def print_sample_label(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        sample_id: uuid.UUID,
        label_format: str = "THERMAL_50X25",
        print_quantity: int = 1,
        actor_id: uuid.UUID | None = None,
    ) -> SampleLabelResponse:
        """Generates print-ready label HTML/SVG and records audit log in sample_labels."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch sample and relations
        stmt = (
            select(Sample)
            .options(
                selectinload(Sample.identifier),
                selectinload(Sample.inward_item).selectinload(InwardItem.inward_entry),
                selectinload(Sample.labels),
            )
            .where(
                Sample.tenant_id == tenant_id,
                Sample.id == sample_id,
            )
        )
        res = await db.execute(stmt)
        sample = res.scalar_one_or_none()
        if not sample:
            raise ValueError(f"Sample with ID '{sample_id}' was not found.")

        if not sample.identifier:
            raise ValueError("Sample has no associated barcode/QR identifier.")

        # 2. Validate Label Format
        fmt_stmt = select(LabelFormatMaster).where(
            LabelFormatMaster.code == label_format.upper(),
            LabelFormatMaster.is_active.is_(True),
            or_(
                LabelFormatMaster.tenant_id.is_(None),
                LabelFormatMaster.tenant_id == tenant_id,
            ),
        )
        fmt = (await db.execute(fmt_stmt)).scalar_one_or_none()
        if not fmt:
            raise ValueError(f"Label format '{label_format}' is not valid or active.")

        inw_item = sample.inward_item
        inw_entry = inw_item.inward_entry

        # Load customer name
        cust_stmt = select(Customer.name).where(Customer.id == inw_entry.customer_id)
        cust_name = (await db.execute(cust_stmt)).scalar_one_or_none() or "Unknown"

        # Calculate print count from database
        prev_count = (
            await db.execute(
                select(func.count(SampleLabel.id)).where(
                    SampleLabel.tenant_id == tenant_id,
                    SampleLabel.sample_id == sample_id,
                )
            )
        ).scalar() or 0
        current_print_count = prev_count + 1

        # Generate print-ready HTML
        content_html = render_label_html(
            sample_number=sample.identifier.barcode_value,
            inward_number=inw_entry.inward_number,
            sample_name=inw_item.sample_name,
            customer_name=cust_name,
            received_date=inw_entry.received_date.strftime("%Y-%m-%d"),
            qr_token=sample.identifier.qr_token,
            format_code=fmt.code,
            is_reprint=False,
            reprint_reason=None,
            print_count=current_print_count,
        )

        label_record = SampleLabel(
            tenant_id=tenant_id,
            sample_id=sample.id,
            label_format=fmt.code,
            printed_by_id=actor_id,
            print_count=current_print_count,
            is_reprint=False,
            reprint_reason=None,
        )
        db.add(label_record)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return SampleLabelResponse(
            id=label_record.id,
            sample_id=sample.id,
            sample_number=sample.identifier.barcode_value,
            inward_number=inw_entry.inward_number,
            sample_name=inw_item.sample_name,
            customer_name=cust_name,
            received_date=inw_entry.received_date,
            label_format=fmt.code,
            width_mm=fmt.width_mm,
            height_mm=fmt.height_mm,
            qr_token=sample.identifier.qr_token,
            barcode_value=sample.identifier.barcode_value,
            print_count=current_print_count,
            is_reprint=False,
            reprint_reason=None,
            printable_content_html=content_html,
            created_at=label_record.created_at,
        )

    @classmethod
    async def reprint_sample_label(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        sample_id: uuid.UUID,
        label_format: str,
        reprint_reason: str,
        print_quantity: int = 1,
        actor_id: uuid.UUID | None = None,
    ) -> SampleLabelResponse:
        """Executes controlled label re-printing with mandatory audit justification."""
        await set_tenant_context(db, tenant_id)

        reason_clean = (reprint_reason or "").strip()
        if not reason_clean or len(reason_clean) < 3:
            raise ValueError("A clear reprint justification of at least 3 characters is mandatory.")

        stmt = (
            select(Sample)
            .options(
                selectinload(Sample.identifier),
                selectinload(Sample.inward_item).selectinload(InwardItem.inward_entry),
                selectinload(Sample.labels),
            )
            .where(
                Sample.tenant_id == tenant_id,
                Sample.id == sample_id,
            )
        )
        res = await db.execute(stmt)
        sample = res.scalar_one_or_none()
        if not sample:
            raise ValueError(f"Sample with ID '{sample_id}' was not found.")

        if not sample.identifier:
            raise ValueError("Sample has no associated barcode/QR identifier.")

        fmt_stmt = select(LabelFormatMaster).where(
            LabelFormatMaster.code == label_format.upper(),
            LabelFormatMaster.is_active.is_(True),
            or_(
                LabelFormatMaster.tenant_id.is_(None),
                LabelFormatMaster.tenant_id == tenant_id,
            ),
        )
        fmt = (await db.execute(fmt_stmt)).scalar_one_or_none()
        if not fmt:
            raise ValueError(f"Label format '{label_format}' is not valid or active.")

        inw_item = sample.inward_item
        inw_entry = inw_item.inward_entry

        cust_stmt = select(Customer.name).where(Customer.id == inw_entry.customer_id)
        cust_name = (await db.execute(cust_stmt)).scalar_one_or_none() or "Unknown"

        prev_count = (
            await db.execute(
                select(func.count(SampleLabel.id)).where(
                    SampleLabel.tenant_id == tenant_id,
                    SampleLabel.sample_id == sample_id,
                )
            )
        ).scalar() or 0
        current_print_count = prev_count + 1

        content_html = render_label_html(
            sample_number=sample.identifier.barcode_value,
            inward_number=inw_entry.inward_number,
            sample_name=inw_item.sample_name,
            customer_name=cust_name,
            received_date=inw_entry.received_date.strftime("%Y-%m-%d"),
            qr_token=sample.identifier.qr_token,
            format_code=fmt.code,
            is_reprint=True,
            reprint_reason=reason_clean,
            print_count=current_print_count,
        )

        label_record = SampleLabel(
            tenant_id=tenant_id,
            sample_id=sample.id,
            label_format=fmt.code,
            printed_by_id=actor_id,
            print_count=current_print_count,
            is_reprint=True,
            reprint_reason=reason_clean,
        )
        db.add(label_record)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return SampleLabelResponse(
            id=label_record.id,
            sample_id=sample.id,
            sample_number=sample.identifier.barcode_value,
            inward_number=inw_entry.inward_number,
            sample_name=inw_item.sample_name,
            customer_name=cust_name,
            received_date=inw_entry.received_date,
            label_format=fmt.code,
            width_mm=fmt.width_mm,
            height_mm=fmt.height_mm,
            qr_token=sample.identifier.qr_token,
            barcode_value=sample.identifier.barcode_value,
            print_count=current_print_count,
            is_reprint=True,
            reprint_reason=reason_clean,
            printable_content_html=content_html,
            created_at=label_record.created_at,
        )

    @classmethod
    async def list_sample_labels_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        sample_id: uuid.UUID,
    ) -> list[SampleLabelResponse]:
        """Returns the complete print and reprint audit trail for a specimen."""
        await set_tenant_context(db, tenant_id)

        sample_stmt = (
            select(Sample)
            .options(
                selectinload(Sample.identifier),
                selectinload(Sample.inward_item).selectinload(InwardItem.inward_entry),
                selectinload(Sample.labels),
            )
            .where(
                Sample.tenant_id == tenant_id,
                Sample.id == sample_id,
            )
        )
        sample = (await db.execute(sample_stmt)).scalar_one_or_none()
        if not sample:
            raise ValueError(f"Sample with ID '{sample_id}' was not found.")

        inw_item = sample.inward_item
        inw_entry = inw_item.inward_entry
        cust_name = (
            await db.execute(select(Customer.name).where(Customer.id == inw_entry.customer_id))
        ).scalar_one_or_none() or "Unknown"

        # Load labels directly from database
        lbl_stmt = (
            select(SampleLabel)
            .where(
                SampleLabel.tenant_id == tenant_id,
                SampleLabel.sample_id == sample_id,
            )
            .order_by(SampleLabel.created_at.desc())
        )
        labels_list = (await db.execute(lbl_stmt)).scalars().all()

        # Load formats mapping
        fmt_res = await db.execute(select(LabelFormatMaster))
        fmt_map = {f.code: f for f in fmt_res.scalars().all()}

        output = []
        for lbl in labels_list:
            f_obj = fmt_map.get(lbl.label_format)
            width = f_obj.width_mm if f_obj else Decimal("50.00")
            height = f_obj.height_mm if f_obj else Decimal("25.00")

            html_rendered = render_label_html(
                sample_number=sample.identifier.barcode_value if sample.identifier else "N/A",
                inward_number=inw_entry.inward_number,
                sample_name=inw_item.sample_name,
                customer_name=cust_name,
                received_date=inw_entry.received_date.strftime("%Y-%m-%d"),
                qr_token=sample.identifier.qr_token if sample.identifier else "",
                format_code=lbl.label_format,
                is_reprint=lbl.is_reprint,
                reprint_reason=lbl.reprint_reason,
                print_count=lbl.print_count,
            )

            output.append(
                SampleLabelResponse(
                    id=lbl.id,
                    sample_id=sample.id,
                    sample_number=sample.identifier.barcode_value if sample.identifier else "N/A",
                    inward_number=inw_entry.inward_number,
                    sample_name=inw_item.sample_name,
                    customer_name=cust_name,
                    received_date=inw_entry.received_date,
                    label_format=lbl.label_format,
                    width_mm=width,
                    height_mm=height,
                    qr_token=sample.identifier.qr_token if sample.identifier else "",
                    barcode_value=sample.identifier.barcode_value if sample.identifier else "",
                    print_count=lbl.print_count,
                    is_reprint=lbl.is_reprint,
                    reprint_reason=lbl.reprint_reason,
                    printable_content_html=html_rendered,
                    created_at=lbl.created_at,
                )
            )
        return output

    @classmethod
    async def batch_print_inward_labels(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        label_format: str = "THERMAL_50X25",
        sample_ids: list[uuid.UUID] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> InwardBatchLabelPrintResponse:
        """Batch generates and records print logs for all or selected specimens in an inward consignment."""
        await set_tenant_context(db, tenant_id)

        inw_stmt = (
            select(InwardEntry)
            .options(
                selectinload(InwardEntry.items)
                .selectinload(InwardItem.samples)
                .selectinload(Sample.identifier),
            )
            .where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.id == inward_id,
                InwardEntry.deleted_at.is_(None),
            )
        )
        inw = (await db.execute(inw_stmt)).scalar_one_or_none()
        if not inw:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        all_samples = [s for item in inw.items for s in item.samples]
        if sample_ids:
            target_ids = set(sample_ids)
            target_samples = [s for s in all_samples if s.id in target_ids]
            if not target_samples:
                raise ValueError(
                    "None of the specified sample IDs belong to this inward consignment."
                )
        else:
            target_samples = all_samples

        labels_resp: list[SampleLabelResponse] = []
        for s in target_samples:
            lbl = await cls.print_sample_label(
                db=db,
                tenant_id=tenant_id,
                sample_id=s.id,
                label_format=label_format,
                print_quantity=1,
                actor_id=actor_id,
            )
            labels_resp.append(lbl)

        return InwardBatchLabelPrintResponse(
            inward_id=inw.id,
            inward_number=inw.inward_number,
            label_format=label_format.upper(),
            total_labels=len(labels_resp),
            labels=labels_resp,
        )
