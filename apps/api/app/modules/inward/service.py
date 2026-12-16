"""Domain Service Layer for Material Inward Consignments & Sample Traceability."""

import codecs
import contextlib
import csv
import io
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from math import ceil

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ForbiddenError
from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.storage import get_storage_service
from app.modules.access_control.dependencies import is_tenant_lab_admin
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, CustomerContact
from app.modules.inward.labels import render_label_html
from app.modules.inward.models import (
    DeliveryModeMaster,
    InwardAcceptanceRecord,
    InwardAmendment,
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
    StorageLocation,
)
from app.modules.inward.schemas import (
    DeliveryModeResponse,
    InwardAcceptanceDecisionRequest,
    InwardAcceptanceRecordResponse,
    InwardAmendmentCreateRequest,
    InwardAmendmentListResponse,
    InwardAmendmentResponse,
    InwardAmendmentReviewRequest,
    InwardBatchLabelPrintResponse,
    InwardDetailCustomerResponse,
    InwardDetailReceivingResponse,
    InwardDetailResponse,
    InwardDirectUpdateRequest,
    InwardEntryCreateRequest,
    InwardEntryListItem,
    InwardEntryListResponse,
    InwardEntryResponse,
    InwardItemResponse,
    InwardRegisterResponse,
    InwardRegisterRowResponse,
    InwardRequestedTestResponse,
    InwardSearchResultItem,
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
    SampleSearchResultItem,
    SampleTokenResolutionResponse,
)
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership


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
        can_override_credit: bool | None = None,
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
                or_(
                    LaboratoryEnabledTest.id.in_(unique_test_ids),
                    LaboratoryEnabledTest.master_test_id.in_(unique_test_ids),
                ),
                LaboratoryEnabledTest.is_enabled.is_(True),
            )
            tests_res = await db.execute(tests_stmt)
            valid_tests = tests_res.scalars().all()

            # Map both LET.id and LET.master_test_id to (canonical_LET_id, standard_price)
            resolved_map: dict[uuid.UUID, tuple[uuid.UUID, Decimal]] = {}
            for t in valid_tests:
                resolved_map[t.id] = (t.id, t.standard_price)
                resolved_map[t.master_test_id] = (t.id, t.standard_price)

            missing_test_ids = [tid for tid in unique_test_ids if tid not in resolved_map]
            if missing_test_ids:
                raise ValueError(
                    f"One or more requested tests are not in the laboratory's enabled test catalogue or are disabled: {set(missing_test_ids)}"
                )

            # Re-bind each requested test to the canonical LaboratoryEnabledTest.id
            for rt in all_requested_tests:
                canonical_id, price = resolved_map[rt.lab_test_id]
                rt.lab_test_id = canonical_id
                valid_test_price_map[canonical_id] = price

        # 3b. Module 9 L9.4 Credit Policy Evaluation Hook
        from app.modules.billing.credit_service import CreditControlService

        incremental_amount = sum(
            (
                valid_test_price_map.get(rt.lab_test_id, Decimal("0.00"))
                for rt in all_requested_tests
            ),
            Decimal("0.00"),
        )
        if can_override_credit is None:
            can_override_credit = await CreditControlService.user_has_credit_override_permission(
                db=db,
                tenant_id=tenant_id,
                user_id=actor_id,
            )
        credit_eval = await CreditControlService.evaluate_inward_credit_hook(
            db=db,
            tenant_id=tenant_id,
            customer_id=customer.id,
            actor_id=actor_id,
            stage="INWARD_CREATE",
            incremental_amount=incremental_amount,
            override_credit_limit=req.override_credit_limit,
            override_reason=req.credit_override_reason,
            can_override_credit=bool(can_override_credit),
        )
        effective_entry_status = "ON_HOLD" if credit_eval.move_to_on_hold else req.status.upper()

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
            status=effective_entry_status,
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

        # Trigger Module 6 Test Request generation if accepted
        if entry.status in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
            with contextlib.suppress(Exception):
                from app.modules.scheduling.test_request_service import TestRequestService

                await TestRequestService.create_from_inward(
                    db=db,
                    tenant_id=tenant_id,
                    inward_id=entry.id,
                    created_by_id=actor_id,
                )

            with contextlib.suppress(Exception):
                from app.modules.billing.invoice_service import InvoiceService

                async with db.begin_nested():
                    created_invs = await InvoiceService.auto_assemble_for_trigger(
                        db,
                        tenant_id,
                        actor_id or entry.received_by_id,
                        trigger_stage="ON_INWARD_ACCEPTED",
                        inward_entry_id=entry.id,
                    )
                if created_invs:
                    await db.commit()
                    await set_tenant_context(db, tenant_id)

        resp = await cls.get_inward_entry(db, tenant_id, entry.id)
        resp.credit_warning = credit_eval.warning_message
        return resp

    # =========================================================================
    # Consignment Retrieval & Register List
    # =========================================================================
    @classmethod
    async def get_inward_entry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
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
            .execution_options(populate_existing=True)
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        # Role & Scope IDOR Guard
        if effective_scope == "own":
            if actor_id and entry.received_by_id != actor_id:
                raise ForbiddenError("You are not authorized to access this inward consignment.")
        elif effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            all_rts = [rt for it in entry.items for s in it.samples for rt in s.requested_tests]
            matched = False
            missing_sec_test_ids = set()
            for rt in all_rts:
                if rt.assigned_section_id and rt.assigned_section_id in section_uuids:
                    matched = True
                    break
                elif rt.lab_test_id:
                    missing_sec_test_ids.add(rt.lab_test_id)
            if not matched and missing_sec_test_ids and section_uuids:
                t_res = await db.execute(
                    select(LaboratoryEnabledTest.id).where(
                        LaboratoryEnabledTest.id.in_(missing_sec_test_ids),
                        LaboratoryEnabledTest.section_id.in_(section_uuids),
                    )
                )
                if t_res.first():
                    matched = True
            if not matched:
                raise ForbiddenError(
                    "You are not authorized to access inward consignments outside your assigned sections."
                )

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

        locked_ids = (
            set()
            if entry.is_downstream_locked
            else await cls._get_locked_inward_ids(db, tenant_id, [entry.id])
        )
        effective_locked = bool(entry.is_downstream_locked or entry.id in locked_ids)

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
            is_downstream_locked=effective_locked,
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
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> InwardEntryListResponse:
        """Returns paginated inward register list with filters and customer join."""
        await set_tenant_context(db, tenant_id)

        conditions = [
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.deleted_at.is_(None),
        ]

        if effective_scope == "own":
            if actor_id:
                conditions.append(InwardEntry.received_by_id == actor_id)
        elif effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            if not section_uuids:
                from sqlalchemy import false

                conditions.append(false())
            else:
                subq = (
                    select(InwardItem.inward_entry_id)
                    .join(Sample, Sample.inward_item_id == InwardItem.id)
                    .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        ),
                    )
                )
                conditions.append(InwardEntry.id.in_(subq))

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

        unlocked_ids = [entry.id for entry, _, _ in rows if not entry.is_downstream_locked]
        locked_ids = await cls._get_locked_inward_ids(db, tenant_id, unlocked_ids)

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
                is_downstream_locked=bool(entry.is_downstream_locked or entry.id in locked_ids),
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

        # Trigger Module 6 Test Request generation if accepted
        if entry.status in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
            with contextlib.suppress(Exception):
                from app.modules.scheduling.test_request_service import TestRequestService

                await TestRequestService.create_from_inward(
                    db=db,
                    tenant_id=tenant_id,
                    inward_id=entry.id,
                    created_by_id=actor_id,
                )

            with contextlib.suppress(Exception):
                from app.modules.billing.invoice_service import InvoiceService

                async with db.begin_nested():
                    created_invs = await InvoiceService.auto_assemble_for_trigger(
                        db,
                        tenant_id,
                        actor_id or entry.received_by_id,
                        trigger_stage="ON_INWARD_ACCEPTED",
                        inward_entry_id=entry.id,
                    )
                if created_invs:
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
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        can_override_credit: bool | None = None,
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
                selectinload(InwardEntry.items)
                .selectinload(InwardItem.samples)
                .selectinload(Sample.requested_tests),
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        # Check segregation of duties setting
        setting_stmt = select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
        settings = (await db.execute(setting_stmt)).scalar_one_or_none()
        prevent_self_acceptance = False
        if settings and settings.custom_settings:
            prevent_self_acceptance = bool(
                settings.custom_settings.get("prevent_self_acceptance", False)
            )

        if prevent_self_acceptance and entry.received_by_id == actor_id:
            raise ForbiddenError(
                "Segregation of duties: You cannot approve or reject an inward consignment that you received."
            )

        # Enforce Section Boundary for Assigned Scope
        if effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            all_rts = [rt for it in entry.items for s in it.samples for rt in s.requested_tests]
            for rt in all_rts:
                rt_sec = rt.assigned_section_id
                if rt_sec is None and rt.lab_test_id:
                    lt = (
                        await db.execute(
                            select(LaboratoryEnabledTest).where(
                                LaboratoryEnabledTest.id == rt.lab_test_id
                            )
                        )
                    ).scalar_one_or_none()
                    if lt:
                        rt_sec = lt.section_id
                if rt_sec not in section_uuids:
                    raise ForbiddenError(
                        "Section boundary: You can only approve inward consignments containing tests within your assigned sections."
                    )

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
        credit_warning: str | None = None
        if decision_val in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
            from app.modules.billing.credit_service import CreditControlService

            if can_override_credit is None:
                can_override_credit = (
                    await CreditControlService.user_has_credit_override_permission(
                        db=db,
                        tenant_id=tenant_id,
                        user_id=actor_id,
                    )
                )
            credit_eval = await CreditControlService.evaluate_inward_credit_hook(
                db=db,
                tenant_id=tenant_id,
                customer_id=entry.customer_id,
                actor_id=actor_id,
                stage="INWARD_ACCEPT",
                incremental_amount=Decimal("0.00"),
                override_credit_limit=req.override_credit_limit,
                override_reason=req.credit_override_reason,
                can_override_credit=bool(can_override_credit),
            )
            credit_warning = credit_eval.warning_message
            entry.status = "ON_HOLD" if credit_eval.move_to_on_hold else decision_val
        else:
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
            new_status=entry.status,
            changed_by_id=actor_id,
            reason=req.remarks.strip() if req.remarks else f"Formal quality review: {entry.status}",
        )
        db.add(hist)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        # Trigger Module 6 Test Request generation if accepted (never if held on credit)
        if entry.status in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
            with contextlib.suppress(Exception):
                from app.modules.scheduling.test_request_service import TestRequestService

                await TestRequestService.create_from_inward(
                    db=db,
                    tenant_id=tenant_id,
                    inward_id=entry.id,
                    created_by_id=actor_id,
                )

        resp_record = InwardAcceptanceRecordResponse.model_validate(record)
        resp_record.credit_warning = credit_warning
        return resp_record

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

    # =========================================================================
    # Part 5.8: Inward Register, Multi-Criteria Search & Comprehensive Detail
    # =========================================================================

    @classmethod
    async def get_inward_register(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status: str | None = None,
        customer_id: uuid.UUID | None = None,
        date_from: datetime | date | None = None,
        date_to: datetime | date | None = None,
        delivery_mode: str | None = None,
        received_by_id: uuid.UUID | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 20,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> InwardRegisterResponse:
        """Returns paginated laboratory inward register with multi-criteria filtering."""
        await set_tenant_context(db, tenant_id)

        conditions = [
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.deleted_at.is_(None),
        ]

        if effective_scope == "own":
            if actor_id:
                conditions.append(InwardEntry.received_by_id == actor_id)
        elif effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            if not section_uuids:
                from sqlalchemy import false

                conditions.append(false())
            else:
                subq = (
                    select(InwardItem.inward_entry_id)
                    .join(Sample, Sample.inward_item_id == InwardItem.id)
                    .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        ),
                    )
                )
                conditions.append(InwardEntry.id.in_(subq))

        if status:
            statuses = [s.strip().upper() for s in status.split(",") if s.strip()]
            if len(statuses) == 1:
                conditions.append(InwardEntry.status == statuses[0])
            elif len(statuses) > 1:
                conditions.append(InwardEntry.status.in_(statuses))

        if customer_id:
            conditions.append(InwardEntry.customer_id == customer_id)

        if delivery_mode:
            conditions.append(InwardEntry.delivery_mode == delivery_mode.strip().upper())

        if received_by_id:
            conditions.append(InwardEntry.received_by_id == received_by_id)

        if date_from:
            if isinstance(date_from, date) and not isinstance(date_from, datetime):
                date_from_dt = datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
            else:
                date_from_dt = date_from
            conditions.append(InwardEntry.received_date >= date_from_dt)

        if date_to:
            if isinstance(date_to, date) and not isinstance(date_to, datetime):
                date_to_dt = datetime.combine(date_to, datetime.max.time(), tzinfo=UTC)
            else:
                date_to_dt = date_to
            conditions.append(InwardEntry.received_date <= date_to_dt)

        if search:
            s_clean = search.strip()
            s_pattern = f"%{s_clean}%"
            search_filters = [
                InwardEntry.inward_number.ilike(s_pattern),
                InwardEntry.customer_ref_number.ilike(s_pattern),
                InwardEntry.tracking_number.ilike(s_pattern),
                Customer.name.ilike(s_pattern),
                Customer.customer_code.ilike(s_pattern),
            ]

            digits = re.sub(r"\D", "", s_clean)
            if len(digits) >= 10:
                bidx_mobile = CustomerCrypto.compute_blind_index(s_clean, "MOBILE")
                if bidx_mobile:
                    search_filters.append(Customer.mobile_bidx == bidx_mobile)

            if len(s_clean) >= 10:
                bidx_gstin = CustomerCrypto.compute_blind_index(s_clean, "GSTIN")
                if bidx_gstin:
                    search_filters.append(Customer.gstin_bidx == bidx_gstin)

            conditions.append(or_(*search_filters))

        count_stmt = (
            select(func.count(InwardEntry.id))
            .join(Customer, InwardEntry.customer_id == Customer.id)
            .where(*conditions)
        )
        total_records = (await db.execute(count_stmt)).scalar_one()

        offset = (page - 1) * page_size
        stmt = (
            select(
                InwardEntry,
                Customer.name.label("cust_name"),
                Customer.customer_code.label("cust_code"),
            )
            .join(Customer, InwardEntry.customer_id == Customer.id)
            .options(
                selectinload(InwardEntry.items)
                .selectinload(InwardItem.samples)
                .selectinload(Sample.requested_tests),
            )
            .where(*conditions)
            .order_by(desc(InwardEntry.received_date))
            .offset(offset)
            .limit(page_size)
        )
        rows = (await db.execute(stmt)).all()

        user_ids = {entry.received_by_id for entry, _, _ in rows if entry.received_by_id}
        user_name_map: dict[uuid.UUID, str] = {}
        if user_ids:
            u_stmt = (
                select(User.id, EmployeeProfile.full_name)
                .join(UserTenantMembership, UserTenantMembership.user_id == User.id)
                .join(EmployeeProfile, EmployeeProfile.membership_id == UserTenantMembership.id)
                .where(
                    User.id.in_(user_ids),
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
            u_rows = (await db.execute(u_stmt)).all()
            user_name_map = {r[0]: r[1] for r in u_rows}

        all_lab_test_ids = {
            rt.lab_test_id
            for entry, _, _ in rows
            for item in entry.items
            for s in item.samples
            for rt in s.requested_tests
        }
        test_name_map: dict[uuid.UUID, str] = {}
        if all_lab_test_ids:
            t_stmt = (
                select(LaboratoryEnabledTest.id, MasterTest.name)
                .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                .where(LaboratoryEnabledTest.id.in_(all_lab_test_ids))
            )
            t_rows = (await db.execute(t_stmt)).all()
            test_name_map = {r[0]: r[1] for r in t_rows}

        unlocked_ids = [entry.id for entry, _, _ in rows if not entry.is_downstream_locked]
        locked_ids = await cls._get_locked_inward_ids(db, tenant_id, unlocked_ids)

        items_resp: list[InwardRegisterRowResponse] = []
        for entry, cust_name, cust_code in rows:
            mat_names = [it.sample_name for it in entry.items if it.sample_name]
            materials_summary = ", ".join(mat_names) if mat_names else "No materials"

            all_rts = [rt for it in entry.items for s in it.samples for rt in s.requested_tests]
            rt_names = list(
                dict.fromkeys(test_name_map.get(rt.lab_test_id, "Test") for rt in all_rts)
            )
            requested_tests_summary = ", ".join(rt_names[:5])
            if len(rt_names) > 5:
                requested_tests_summary += f" (+{len(rt_names) - 5} more)"

            items_resp.append(
                InwardRegisterRowResponse(
                    inward_id=entry.id,
                    inward_number=entry.inward_number,
                    received_date=entry.received_date,
                    status=entry.status,
                    customer_id=entry.customer_id,
                    customer_name=cust_name,
                    customer_code=cust_code,
                    materials_summary=materials_summary,
                    total_items_count=entry.total_items_count,
                    total_samples_count=entry.total_samples_count,
                    requested_tests_count=len(all_rts),
                    requested_tests_summary=requested_tests_summary or "None",
                    received_by_name=user_name_map.get(entry.received_by_id, "Receiving Staff"),
                    received_by_id=entry.received_by_id,
                    delivery_mode=entry.delivery_mode,
                    customer_ref_number=entry.customer_ref_number,
                    customer_ref_date=entry.customer_ref_date,
                    is_downstream_locked=bool(entry.is_downstream_locked or entry.id in locked_ids),
                    created_at=entry.created_at,
                    updated_at=entry.updated_at,
                )
            )

        total_pages = ceil(total_records / page_size) if page_size > 0 else 1
        return InwardRegisterResponse(
            items=items_resp,
            total=total_records,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    @classmethod
    async def export_inward_register(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status: str | None = None,
        customer_id: uuid.UUID | None = None,
        date_from: datetime | date | None = None,
        date_to: datetime | date | None = None,
        delivery_mode: str | None = None,
        received_by_id: uuid.UUID | None = None,
        search: str | None = None,
        export_format: str = "csv",
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> tuple[bytes, str, str]:
        """Exports the inward register with CSV formula injection sanitization."""
        register = await cls.get_inward_register(
            db=db,
            tenant_id=tenant_id,
            status=status,
            customer_id=customer_id,
            date_from=date_from,
            date_to=date_to,
            delivery_mode=delivery_mode,
            received_by_id=received_by_id,
            search=search,
            page=1,
            page_size=10000,
            effective_scope=effective_scope,
            assigned_section_ids=assigned_section_ids,
            actor_id=actor_id,
        )

        def sanitize(val: object) -> str:
            if val is None:
                return ""
            s = str(val)
            if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
                return f"'{s}"
            return s

        headers = [
            "Inward Number",
            "Received Date",
            "Status",
            "Customer Name",
            "Customer Code",
            "Materials Summary",
            "Total Items",
            "Total Samples",
            "Requested Tests Count",
            "Requested Tests",
            "Received By",
            "Delivery Mode",
            "Customer Ref No",
            "Downstream Locked",
        ]

        buf = io.StringIO(newline="")
        writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(headers)

        for row in register.items:
            writer.writerow(
                [
                    sanitize(row.inward_number),
                    sanitize(row.received_date.strftime("%Y-%m-%d %H:%M:%S")),
                    sanitize(row.status),
                    sanitize(row.customer_name),
                    sanitize(row.customer_code),
                    sanitize(row.materials_summary),
                    row.total_items_count,
                    row.total_samples_count,
                    row.requested_tests_count,
                    sanitize(row.requested_tests_summary),
                    sanitize(row.received_by_name),
                    sanitize(row.delivery_mode),
                    sanitize(row.customer_ref_number or ""),
                    "YES" if row.is_downstream_locked else "NO",
                ]
            )

        csv_content = codecs.BOM_UTF8 + buf.getvalue().encode("utf-8")
        timestamp_str = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        filename = f"inward_register_{timestamp_str}.csv"
        return csv_content, "text/csv; charset=utf-8", filename

    @classmethod
    async def search_inward(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        query_str: str,
        limit: int = 20,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> list[InwardSearchResultItem]:
        """Rapid autocomplete and cross-attribute search across consignments."""
        await set_tenant_context(db, tenant_id)
        q = (query_str or "").strip()
        if not q:
            return []

        q_pattern = f"%{q}%"
        conditions = [
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.deleted_at.is_(None),
        ]

        if effective_scope == "own":
            if actor_id:
                conditions.append(InwardEntry.received_by_id == actor_id)
        elif effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            if not section_uuids:
                from sqlalchemy import false

                conditions.append(false())
            else:
                subq = (
                    select(InwardItem.inward_entry_id)
                    .join(Sample, Sample.inward_item_id == InwardItem.id)
                    .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        ),
                    )
                )
                conditions.append(InwardEntry.id.in_(subq))

        search_or = [
            InwardEntry.inward_number.ilike(q_pattern),
            InwardEntry.customer_ref_number.ilike(q_pattern),
            InwardEntry.tracking_number.ilike(q_pattern),
            Customer.name.ilike(q_pattern),
            Customer.customer_code.ilike(q_pattern),
        ]

        digits = re.sub(r"\D", "", q)
        if len(digits) >= 10:
            bidx_mobile = CustomerCrypto.compute_blind_index(q, "MOBILE")
            if bidx_mobile:
                search_or.append(Customer.mobile_bidx == bidx_mobile)

        if len(q) >= 10:
            bidx_gstin = CustomerCrypto.compute_blind_index(q, "GSTIN")
            if bidx_gstin:
                search_or.append(Customer.gstin_bidx == bidx_gstin)

        stmt = (
            select(
                InwardEntry,
                Customer.name.label("cust_name"),
                Customer.customer_code.label("cust_code"),
                Customer.mobile_bidx.label("cust_mobile_bidx"),
                Customer.gstin_bidx.label("cust_gstin_bidx"),
            )
            .join(Customer, InwardEntry.customer_id == Customer.id)
            .options(
                selectinload(InwardEntry.items),
            )
            .where(*conditions, or_(*search_or))
            .order_by(desc(InwardEntry.received_date))
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()

        results: list[InwardSearchResultItem] = []
        for entry, cust_name, cust_code, m_bidx, g_bidx in rows:
            matched_field = "INWARD_NUMBER"
            if q.lower() in (entry.inward_number or "").lower():
                matched_field = "INWARD_NUMBER"
            elif entry.customer_ref_number and q.lower() in entry.customer_ref_number.lower():
                matched_field = "CUSTOMER_REF"
            elif entry.tracking_number and q.lower() in entry.tracking_number.lower():
                matched_field = "COURIER_TRACKING"
            elif q.lower() in (cust_name or "").lower():
                matched_field = "CUSTOMER_NAME"
            elif q.lower() in (cust_code or "").lower():
                matched_field = "CUSTOMER_CODE"
            elif (
                len(digits) >= 10
                and m_bidx
                and CustomerCrypto.compute_blind_index(q, "MOBILE") == m_bidx
            ):
                matched_field = "CUSTOMER_MOBILE"
            elif (
                len(q) >= 10 and g_bidx and CustomerCrypto.compute_blind_index(q, "GSTIN") == g_bidx
            ):
                matched_field = "CUSTOMER_GSTIN"

            mat_summary = (
                ", ".join(it.sample_name for it in entry.items if it.sample_name)
                or "Material consignment"
            )

            results.append(
                InwardSearchResultItem(
                    inward_id=entry.id,
                    inward_number=entry.inward_number,
                    received_date=entry.received_date,
                    status=entry.status,
                    customer_id=entry.customer_id,
                    customer_name=cust_name,
                    customer_code=cust_code,
                    matched_field=matched_field,
                    total_samples_count=entry.total_samples_count,
                    materials_summary=mat_summary,
                    customer_ref_number=entry.customer_ref_number,
                    tracking_number=entry.tracking_number,
                )
            )

        return results

    @classmethod
    async def search_samples(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        query_str: str,
        operational_status: str | None = None,
        inward_id: uuid.UUID | None = None,
        limit: int = 50,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> list[SampleSearchResultItem]:
        """Universal physical specimen search by barcode, name, grade, batch, or requested test."""
        await set_tenant_context(db, tenant_id)
        q = (query_str or "").strip()
        if not q:
            return []

        q_pattern = f"%{q}%"
        conditions = [
            Sample.tenant_id == tenant_id,
        ]

        if effective_scope == "own":
            if actor_id:
                conditions.append(InwardEntry.received_by_id == actor_id)
        elif effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            if not section_uuids:
                from sqlalchemy import false

                conditions.append(false())
            else:
                sample_subq = (
                    select(InwardRequestedTest.sample_id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        )
                    )
                )
                conditions.append(Sample.id.in_(sample_subq))

        if operational_status:
            conditions.append(Sample.operational_status == operational_status.strip().upper())

        if inward_id:
            conditions.append(Sample.inward_entry_id == inward_id)

        search_or = [
            Sample.sample_number.ilike(q_pattern),
            SampleIdentifier.barcode_value.ilike(q_pattern),
            SampleIdentifier.qr_token == q,
            InwardItem.sample_name.ilike(q_pattern),
            InwardItem.batch_number.ilike(q_pattern),
            InwardItem.grade_or_specification.ilike(q_pattern),
            InwardEntry.inward_number.ilike(q_pattern),
            Customer.name.ilike(q_pattern),
        ]

        matching_lab_test_ids = (
            (
                await db.execute(
                    select(LaboratoryEnabledTest.id)
                    .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                    .where(
                        LaboratoryEnabledTest.tenant_id == tenant_id,
                        or_(
                            MasterTest.name.ilike(q_pattern),
                            MasterTest.code.ilike(q_pattern),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )

        if matching_lab_test_ids:
            search_or.append(
                Sample.id.in_(
                    select(InwardRequestedTest.sample_id).where(
                        InwardRequestedTest.lab_test_id.in_(matching_lab_test_ids)
                    )
                )
            )

        stmt = (
            select(
                Sample,
                SampleIdentifier.barcode_value,
                SampleIdentifier.qr_token,
                InwardItem.sample_name,
                InwardEntry.id.label("inw_id"),
                InwardEntry.inward_number,
                InwardEntry.sample_condition_on_receipt,
                Customer.id.label("cust_id"),
                Customer.name.label("cust_name"),
                Customer.customer_code.label("cust_code"),
                StorageLocation.name.label("storage_name"),
                StorageLocation.code.label("storage_code"),
            )
            .join(InwardItem, Sample.inward_item_id == InwardItem.id)
            .join(InwardEntry, Sample.inward_entry_id == InwardEntry.id)
            .join(Customer, InwardEntry.customer_id == Customer.id)
            .outerjoin(SampleIdentifier, Sample.id == SampleIdentifier.sample_id)
            .outerjoin(StorageLocation, Sample.storage_location_id == StorageLocation.id)
            .options(selectinload(Sample.requested_tests))
            .where(*conditions, or_(*search_or))
            .order_by(desc(Sample.created_at))
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()

        all_test_ids = {rt.lab_test_id for r in rows for rt in r[0].requested_tests}
        test_names_map: dict[uuid.UUID, str] = {}
        if all_test_ids:
            t_rows = (
                await db.execute(
                    select(LaboratoryEnabledTest.id, MasterTest.name)
                    .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
                    .where(LaboratoryEnabledTest.id.in_(all_test_ids))
                )
            ).all()
            test_names_map = {r[0]: r[1] for r in t_rows}

        results: list[SampleSearchResultItem] = []
        for (
            s_obj,
            b_val,
            qr_tok,
            s_name,
            inw_id,
            inw_num,
            cond,
            c_id,
            c_name,
            c_code,
            stor_name,
            stor_code,
        ) in rows:
            t_names = [test_names_map.get(rt.lab_test_id, "Test") for rt in s_obj.requested_tests]
            results.append(
                SampleSearchResultItem(
                    sample_id=s_obj.id,
                    inward_id=inw_id,
                    inward_number=inw_num,
                    sample_number=s_obj.sample_number,
                    qr_token=qr_tok,
                    barcode_value=b_val or s_obj.sample_number,
                    sample_name=s_name,
                    customer_id=c_id,
                    customer_name=c_name,
                    customer_code=c_code,
                    operational_status=s_obj.operational_status,
                    condition_on_receipt=cond,
                    storage_location_name=stor_name,
                    storage_location_code=stor_code,
                    retention_expiry_date=s_obj.retention_expiry_date,
                    requested_tests=t_names,
                    created_at=s_obj.created_at,
                )
            )

        return results

    @classmethod
    async def get_inward_detail(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> InwardDetailResponse:
        """Aggregates all 10 dimensions for the complete Inward Detail page (PDF Section 10)."""
        await set_tenant_context(db, tenant_id)

        inw_resp = await cls.get_inward_entry(
            db,
            tenant_id,
            inward_id,
            effective_scope=effective_scope,
            assigned_section_ids=assigned_section_ids,
            actor_id=actor_id,
        )

        cust_stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == inw_resp.customer_id,
        )
        cust = (await db.execute(cust_stmt)).scalar_one_or_none()
        if not cust:
            raise ValueError(f"Customer associated with inward '{inward_id}' was not found.")

        gstin_plain = CustomerCrypto.decrypt_field(cust.encrypted_gstin)
        pan_plain = CustomerCrypto.decrypt_field(cust.encrypted_pan)
        email_plain = CustomerCrypto.decrypt_field(cust.encrypted_email)
        mobile_plain = CustomerCrypto.decrypt_field(cust.encrypted_mobile)

        cust_detail = InwardDetailCustomerResponse(
            id=cust.id,
            name=cust.name,
            customer_code=cust.customer_code,
            customer_type=cust.customer_type,
            category=cust.category,
            masked_gstin=CustomerCrypto.mask_field(gstin_plain, "GSTIN"),
            masked_pan=CustomerCrypto.mask_field(pan_plain, "PAN"),
            masked_email=CustomerCrypto.mask_field(email_plain, "EMAIL"),
            masked_mobile=CustomerCrypto.mask_field(mobile_plain, "MOBILE"),
            billing_address=cust.billing_address,
            city=cust.city,
            state=cust.state,
            postal_code=cust.postal_code,
            country=cust.country,
            is_active=cust.is_active,
        )

        user_name = "Receiving Staff"
        if inw_resp.received_by_id:
            u_stmt = (
                select(EmployeeProfile.full_name)
                .join(
                    UserTenantMembership, EmployeeProfile.membership_id == UserTenantMembership.id
                )
                .where(
                    UserTenantMembership.user_id == inw_resp.received_by_id,
                    UserTenantMembership.tenant_id == tenant_id,
                )
            )
            name_val = (await db.execute(u_stmt)).scalar_one_or_none()
            if name_val:
                user_name = name_val

        receiving_info = InwardDetailReceivingResponse(
            received_date=inw_resp.received_date,
            received_by_id=inw_resp.received_by_id,
            received_by_name=user_name,
            delivery_mode=inw_resp.delivery_mode,
            courier_name=inw_resp.courier_name,
            tracking_number=inw_resp.tracking_number,
            carrier_vehicle_no=inw_resp.carrier_vehicle_no,
            customer_ref_number=inw_resp.customer_ref_number,
            customer_ref_date=inw_resp.customer_ref_date,
            sample_condition_on_receipt=inw_resp.sample_condition_on_receipt,
            temperature_celsius=inw_resp.temperature_celsius,
            seal_intact=inw_resp.seal_intact,
            special_instructions=inw_resp.special_instructions,
        )

        acc_stmt = (
            select(InwardAcceptanceRecord)
            .where(
                InwardAcceptanceRecord.tenant_id == tenant_id,
                InwardAcceptanceRecord.inward_entry_id == inward_id,
            )
            .order_by(desc(InwardAcceptanceRecord.decision_date))
        )
        acc_records = (await db.execute(acc_stmt)).scalars().all()
        acc_resp = [InwardAcceptanceRecordResponse.model_validate(r) for r in acc_records]

        att_resp = await cls.list_attachments(db, tenant_id, inward_id)

        all_sample_ids = [s.id for it in inw_resp.items for s in it.samples]
        printed_labels: list[SampleLabelResponse] = []
        if all_sample_ids:
            for s_id in all_sample_ids:
                s_lbls = await cls.list_sample_labels_history(db, tenant_id, s_id)
                printed_labels.extend(s_lbls)

        amd_resp = await cls.list_amendments(db, tenant_id, inward_id)

        return InwardDetailResponse(
            id=inw_resp.id,
            tenant_id=inw_resp.tenant_id,
            inward_number=inw_resp.inward_number,
            status=inw_resp.status,
            total_items_count=inw_resp.total_items_count,
            total_samples_count=inw_resp.total_samples_count,
            is_downstream_locked=inw_resp.is_downstream_locked,
            created_at=inw_resp.created_at,
            updated_at=inw_resp.updated_at,
            customer=cust_detail,
            receiving_info=receiving_info,
            items=inw_resp.items,
            acceptance_records=acc_resp,
            attachments=att_resp,
            printed_labels=printed_labels,
            status_history=inw_resp.status_history,
            amendments=amd_resp.items,
        )

    # =========================================================================
    # Part 5.10: Controlled Inward Amendments & Downstream-Use Protection
    # =========================================================================

    @classmethod
    async def _get_locked_inward_ids(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        entry_ids: list[uuid.UUID],
    ) -> set[uuid.UUID]:
        """Returns inward IDs that already have downstream testing, job cards, custody changes, or billing."""
        if not entry_ids:
            return set()
        from sqlalchemy import union

        from app.modules.billing.models_ledger import BillingLink, Invoice
        from app.modules.scheduling.models import JobCardItem, TestRecord

        q_tr = select(TestRecord.inward_entry_id).where(
            TestRecord.tenant_id == tenant_id,
            TestRecord.inward_entry_id.in_(entry_ids),
            TestRecord.status != "CANCELLED",
        )
        q_jci = (
            select(Sample.inward_entry_id)
            .join(JobCardItem, JobCardItem.sample_id == Sample.id)
            .where(
                Sample.tenant_id == tenant_id,
                Sample.inward_entry_id.in_(entry_ids),
            )
        )
        q_smp = select(Sample.inward_entry_id).where(
            Sample.tenant_id == tenant_id,
            Sample.inward_entry_id.in_(entry_ids),
            Sample.operational_status != "AVAILABLE_FOR_TESTING",
        )
        q_rt = (
            select(Sample.inward_entry_id)
            .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
            .where(
                Sample.tenant_id == tenant_id,
                Sample.inward_entry_id.in_(entry_ids),
                InwardRequestedTest.status != "PENDING_SCHEDULING",
            )
        )
        q_inv = select(Invoice.inward_entry_id).where(
            Invoice.tenant_id == tenant_id,
            Invoice.inward_entry_id.in_(entry_ids),
            Invoice.status != "CANCELLED",
        )
        q_bl = (
            select(Sample.inward_entry_id)
            .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
            .join(BillingLink, BillingLink.source_id == InwardRequestedTest.id)
            .where(
                Sample.tenant_id == tenant_id,
                Sample.inward_entry_id.in_(entry_ids),
                BillingLink.tenant_id == tenant_id,
                BillingLink.is_active_invoice_bill.is_(True),
            )
        )
        rows = (await db.execute(union(q_tr, q_jci, q_smp, q_rt, q_inv, q_bl))).scalars().all()
        return {r for r in rows if r is not None}

    @classmethod
    async def update_inward_entry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        req: InwardDirectUpdateRequest,
        actor_id: uuid.UUID,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
    ) -> InwardEntryResponse:
        """Direct modification of inward consignment metadata. Rejects with 409 Conflict if locked downstream."""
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
                .selectinload(Sample.requested_tests)
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        # Downstream protection gate (PDF Section 2.8 & 5)
        is_locked = entry.is_downstream_locked or (
            entry.id in await cls._get_locked_inward_ids(db, tenant_id, [entry.id])
        )
        if is_locked:
            raise ConflictError(
                "Consignment is locked downstream. Direct modifications are forbidden. Controlled amendment request required."
            )

        if entry.status in ("CANCELLED", "REJECTED"):
            raise ConflictError(f"Cannot update consignment with terminal status '{entry.status}'.")

        # Section-level scope guard
        if effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            all_rts = [rt for it in entry.items for s in it.samples for rt in s.requested_tests]
            matched = len(all_rts) == 0
            missing_sec_test_ids = set()
            for rt in all_rts:
                if rt.assigned_section_id and rt.assigned_section_id in section_uuids:
                    matched = True
                    break
                elif rt.lab_test_id:
                    missing_sec_test_ids.add(rt.lab_test_id)
            if not matched and missing_sec_test_ids and section_uuids:
                t_res = await db.execute(
                    select(LaboratoryEnabledTest.id).where(
                        LaboratoryEnabledTest.id.in_(missing_sec_test_ids),
                        LaboratoryEnabledTest.section_id.in_(section_uuids),
                    )
                )
                if t_res.first():
                    matched = True
            if not matched:
                raise ForbiddenError(
                    "You are not authorized to update inward consignments outside your assigned sections."
                )

        if req.delivery_mode is not None and req.delivery_mode.strip():
            entry.delivery_mode = req.delivery_mode.strip().upper()
        if req.courier_name is not None:
            entry.courier_name = req.courier_name.strip() or None
        if req.tracking_number is not None:
            entry.tracking_number = req.tracking_number.strip() or None
        if req.customer_ref_number is not None:
            entry.customer_ref_number = req.customer_ref_number.strip() or None
        if req.customer_ref_date is not None:
            entry.customer_ref_date = req.customer_ref_date
        if req.carrier_vehicle_no is not None:
            entry.carrier_vehicle_no = req.carrier_vehicle_no.strip() or None
        if req.sample_condition_on_receipt is not None:
            entry.sample_condition_on_receipt = req.sample_condition_on_receipt.strip() or None
        if req.temperature_celsius is not None:
            entry.temperature_celsius = req.temperature_celsius
        if req.special_instructions is not None:
            entry.special_instructions = req.special_instructions.strip() or None

        tests_modified = False
        if req.items:
            from app.modules.scheduling.models import TestRecord, TestRequest, TestRequestItem

            items_by_id = {it.id: it for it in entry.items}
            # Validate requested test ids across all patched items
            all_new_test_ids = {
                tid
                for patch in req.items
                if patch.requested_test_ids is not None
                for tid in patch.requested_test_ids
            }
            enabled_test_map: dict[uuid.UUID, LaboratoryEnabledTest] = {}
            if all_new_test_ids:
                t_rows = (
                    await db.scalars(
                        select(LaboratoryEnabledTest).where(
                            LaboratoryEnabledTest.tenant_id == tenant_id,
                            LaboratoryEnabledTest.id.in_(all_new_test_ids),
                            LaboratoryEnabledTest.is_enabled.is_(True),
                        )
                    )
                ).all()
                enabled_test_map = {t.id: t for t in t_rows}
                missing = all_new_test_ids - set(enabled_test_map.keys())
                if missing:
                    raise ValueError(
                        "One or more selected laboratory tests are invalid or disabled."
                    )

            for patch in req.items:
                item_obj = items_by_id.get(patch.item_id)
                if not item_obj:
                    raise ValueError(f"Material item '{patch.item_id}' not found on consignment.")
                if patch.material_category_id is not None:
                    item_obj.material_category_id = patch.material_category_id
                if patch.sample_name is not None:
                    item_obj.sample_name = patch.sample_name.strip()
                if patch.grade_or_specification is not None:
                    item_obj.grade_or_specification = patch.grade_or_specification.strip() or None
                if patch.batch_number is not None:
                    item_obj.batch_number = patch.batch_number.strip() or None
                if patch.quantity is not None:
                    item_obj.quantity = patch.quantity

                if patch.requested_test_ids is not None:
                    has_active_records = await db.scalar(
                        select(TestRecord.id)
                        .where(
                            TestRecord.tenant_id == tenant_id,
                            TestRecord.inward_entry_id == entry.id,
                            TestRecord.status != "CANCELLED",
                        )
                        .limit(1)
                    )
                    if has_active_records:
                        raise ConflictError(
                            "Tests are already scheduled/executed. Controlled amendment required to alter tests."
                        )
                    # Clear any unscheduled/draft TestRequestItems referencing this item's tests
                    old_rts = [rt for s in item_obj.samples for rt in s.requested_tests]
                    old_rt_ids = [rt.id for rt in old_rts]
                    if old_rt_ids:
                        draft_tris = (
                            await db.scalars(
                                select(TestRequestItem).where(
                                    TestRequestItem.tenant_id == tenant_id,
                                    TestRequestItem.inward_requested_test_id.in_(old_rt_ids),
                                )
                            )
                        ).all()
                        for d_tri in draft_tris:
                            await db.delete(d_tri)
                        for s in item_obj.samples:
                            for rt in list(s.requested_tests):
                                await db.delete(rt)
                        await db.flush()

                    target_sample = item_obj.samples[0] if item_obj.samples else None
                    if target_sample is not None:
                        if entry.status in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
                            target_sample.is_acceptance_approved = True
                        for tid in patch.requested_test_ids:
                            et = enabled_test_map[tid]
                            db.add(
                                InwardRequestedTest(
                                    tenant_id=tenant_id,
                                    sample_id=target_sample.id,
                                    lab_test_id=tid,
                                    status="PENDING_SCHEDULING",
                                    quoted_price=et.standard_price or Decimal("0.00"),
                                    priority="REGULAR",
                                    assigned_section_id=et.section_id,
                                )
                            )
                        # Remove empty TestRequest if no items remain so create_from_inward regenerates cleanly
                        existing_treqs = (
                            await db.scalars(
                                select(TestRequest).where(
                                    TestRequest.tenant_id == tenant_id,
                                    TestRequest.inward_entry_id == entry.id,
                                )
                            )
                        ).all()
                        for treq in existing_treqs:
                            rem_tri = await db.scalar(
                                select(TestRequestItem.id)
                                .where(TestRequestItem.test_request_id == treq.id)
                                .limit(1)
                            )
                            if rem_tri is None:
                                await db.delete(treq)
                    tests_modified = True

        entry_status = entry.status
        await db.commit()
        await set_tenant_context(db, tenant_id)

        if tests_modified and entry_status in ("ACCEPTED", "PARTIALLY_ACCEPTED"):
            with contextlib.suppress(Exception):
                from app.modules.scheduling.test_request_service import TestRequestService

                await TestRequestService.create_from_inward(
                    db=db,
                    tenant_id=tenant_id,
                    inward_id=inward_id,
                    created_by_id=actor_id,
                )

        return await cls.get_inward_entry(db, tenant_id, inward_id)

    @classmethod
    async def delete_inward_entry(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        actor_id: uuid.UUID,
        reason: str | None = None,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
    ) -> dict[str, object]:
        """Safely soft-deletes an accidental/unexecuted inward consignment and cleans unscheduled draft requests."""
        from app.modules.billing.models_ledger import BillingLink, Invoice
        from app.modules.scheduling.models import TestRecord, TestRequest, TestRequestItem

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
                .selectinload(Sample.requested_tests)
            )
            .with_for_update()
        )
        entry = (await db.execute(stmt)).scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        if entry.is_downstream_locked or (
            entry.id in await cls._get_locked_inward_ids(db, tenant_id, [entry.id])
        ):
            raise ConflictError("Consignment is locked downstream and cannot be deleted.")

        has_test_records = await db.scalar(
            select(TestRecord.id)
            .where(
                TestRecord.tenant_id == tenant_id,
                TestRecord.inward_entry_id == entry.id,
                TestRecord.status != "CANCELLED",
            )
            .limit(1)
        )
        if has_test_records:
            raise ConflictError(
                "Cannot delete consignment because testing schedules or job card records already exist."
            )

        has_invoice = await db.scalar(
            select(Invoice.id)
            .where(
                Invoice.tenant_id == tenant_id,
                Invoice.inward_entry_id == entry.id,
                Invoice.status != "CANCELLED",
            )
            .limit(1)
        )
        if has_invoice:
            raise ConflictError(
                "Cannot delete consignment because an active or draft invoice references it."
            )

        all_rts = [rt for it in entry.items for s in it.samples for rt in s.requested_tests]
        if all_rts:
            rt_ids = [rt.id for rt in all_rts]
            has_billing_link = await db.scalar(
                select(BillingLink.id)
                .where(
                    BillingLink.tenant_id == tenant_id,
                    BillingLink.source_id.in_(rt_ids),
                    BillingLink.is_active_invoice_bill.is_(True),
                )
                .limit(1)
            )
            if has_billing_link:
                raise ConflictError("Cannot delete consignment because billed links exist.")

        if effective_scope in ("assigned", "section") and all_rts:
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            matched = any(
                rt.assigned_section_id and rt.assigned_section_id in section_uuids for rt in all_rts
            )
            if not matched:
                raise ForbiddenError(
                    "You are not authorized to delete inward consignments outside your assigned sections."
                )

        # Clean up any unexecuted TestRequests linked solely to this deleted inward
        treqs = (
            await db.scalars(
                select(TestRequest).where(
                    TestRequest.tenant_id == tenant_id,
                    TestRequest.inward_entry_id == entry.id,
                )
            )
        ).all()
        for treq in treqs:
            t_items = (
                await db.scalars(
                    select(TestRequestItem).where(TestRequestItem.test_request_id == treq.id)
                )
            ).all()
            for tri in t_items:
                await db.delete(tri)
            await db.delete(treq)

        prev_status = entry.status
        entry.status = "CANCELLED"
        entry.deleted_at = datetime.now(UTC)
        db.add(
            InwardStatusHistory(
                tenant_id=tenant_id,
                inward_entry_id=entry.id,
                previous_status=prev_status,
                new_status="CANCELLED",
                changed_by_id=actor_id,
                reason=(reason.strip() if reason else "Material inward entry deleted"),
            )
        )
        await db.commit()
        return {
            "deleted": True,
            "inward_id": str(entry.id),
            "inward_number": entry.inward_number,
        }

    @classmethod
    async def set_downstream_lock(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        is_locked: bool = True,
        actor_id: uuid.UUID | None = None,
    ) -> InwardEntryResponse:
        """Toggles the downstream-use freeze lock on an inward consignment."""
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

        entry.is_downstream_locked = is_locked
        await db.commit()
        return await cls.get_inward_entry(db, tenant_id, inward_id)

    @classmethod
    async def request_amendment(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        req: InwardAmendmentCreateRequest,
        actor_id: uuid.UUID,
    ) -> InwardAmendmentResponse:
        """Submits a formal controlled amendment request for a downstream-locked consignment."""
        await set_tenant_context(db, tenant_id)
        stmt = select(InwardEntry).where(
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.id == inward_id,
            InwardEntry.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Inward consignment with ID '{inward_id}' was not found.")

        # Compute next sequential amendment revision number
        max_num_stmt = select(func.coalesce(func.max(InwardAmendment.amendment_number), 0)).where(
            InwardAmendment.tenant_id == tenant_id,
            InwardAmendment.inward_entry_id == inward_id,
        )
        curr_max = (await db.execute(max_num_stmt)).scalar_one()
        next_num = curr_max + 1

        amendment = InwardAmendment(
            tenant_id=tenant_id,
            inward_entry_id=inward_id,
            amendment_number=next_num,
            reason=req.reason.strip(),
            changes_summary=req.changes,
            requested_by_id=actor_id,
            status="PENDING",
        )
        db.add(amendment)

        # Log status history entry
        hist = InwardStatusHistory(
            tenant_id=tenant_id,
            inward_entry_id=inward_id,
            previous_status=entry.status,
            new_status=entry.status,
            changed_by_id=actor_id,
            reason=f"Controlled amendment #{next_num} requested: {req.reason.strip()}",
        )
        db.add(hist)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        await db.refresh(amendment)

        return InwardAmendmentResponse(
            id=amendment.id,
            tenant_id=amendment.tenant_id,
            inward_entry_id=amendment.inward_entry_id,
            amendment_number=amendment.amendment_number,
            reason=amendment.reason,
            changes_summary=amendment.changes_summary,
            requested_by_id=amendment.requested_by_id,
            requested_at=amendment.requested_at,
            approved_by_id=amendment.approved_by_id,
            approved_at=amendment.approved_at,
            status=amendment.status,
            created_at=amendment.created_at,
            updated_at=amendment.updated_at,
        )

    @classmethod
    async def list_amendments(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
    ) -> InwardAmendmentListResponse:
        """Lists all controlled amendment records for an inward consignment."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardAmendment)
            .where(
                InwardAmendment.tenant_id == tenant_id,
                InwardAmendment.inward_entry_id == inward_id,
            )
            .order_by(InwardAmendment.amendment_number.asc())
        )
        res = await db.execute(stmt)
        records = res.scalars().all()
        return InwardAmendmentListResponse(
            items=[
                InwardAmendmentResponse(
                    id=r.id,
                    tenant_id=r.tenant_id,
                    inward_entry_id=r.inward_entry_id,
                    amendment_number=r.amendment_number,
                    reason=r.reason,
                    changes_summary=r.changes_summary,
                    requested_by_id=r.requested_by_id,
                    requested_at=r.requested_at,
                    approved_by_id=r.approved_by_id,
                    approved_at=r.approved_at,
                    status=r.status,
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
                for r in records
            ],
            total=len(records),
        )

    @classmethod
    async def get_amendment(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        amendment_id: uuid.UUID,
    ) -> InwardAmendmentResponse:
        """Fetches details of a specific controlled amendment record."""
        await set_tenant_context(db, tenant_id)
        stmt = select(InwardAmendment).where(
            InwardAmendment.tenant_id == tenant_id,
            InwardAmendment.inward_entry_id == inward_id,
            InwardAmendment.id == amendment_id,
        )
        res = await db.execute(stmt)
        amendment = res.scalar_one_or_none()
        if not amendment:
            raise ValueError(f"Amendment with ID '{amendment_id}' was not found.")
        return InwardAmendmentResponse(
            id=amendment.id,
            tenant_id=amendment.tenant_id,
            inward_entry_id=amendment.inward_entry_id,
            amendment_number=amendment.amendment_number,
            reason=amendment.reason,
            changes_summary=amendment.changes_summary,
            requested_by_id=amendment.requested_by_id,
            requested_at=amendment.requested_at,
            approved_by_id=amendment.approved_by_id,
            approved_at=amendment.approved_at,
            status=amendment.status,
            created_at=amendment.created_at,
            updated_at=amendment.updated_at,
        )

    @classmethod
    async def review_amendment(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        amendment_id: uuid.UUID,
        req: InwardAmendmentReviewRequest,
        actor_id: uuid.UUID,
    ) -> InwardAmendmentResponse:
        """Reviews and approves/rejects a controlled amendment with segregation of duties."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(InwardAmendment)
            .where(
                InwardAmendment.tenant_id == tenant_id,
                InwardAmendment.inward_entry_id == inward_id,
                InwardAmendment.id == amendment_id,
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        amendment = res.scalar_one_or_none()
        if not amendment:
            raise ValueError(f"Amendment with ID '{amendment_id}' was not found.")

        if amendment.status != "PENDING":
            raise ConflictError(
                f"Amendment #{amendment.amendment_number} is already {amendment.status} and cannot be reviewed again."
            )

        # Segregation of duties: Quality reviewer cannot be the amendment requester (Lab Admin retains full end-to-end access)
        if amendment.requested_by_id == actor_id and not await is_tenant_lab_admin(
            db, tenant_id, actor_id
        ):
            raise ForbiddenError(
                "Segregation of duties: The user who requested the amendment cannot review or approve it."
            )

        now_utc = datetime.now(UTC)
        decision = req.decision.upper()

        if decision == "APPROVED":
            amendment.status = "APPROVED"
            amendment.approved_by_id = actor_id
            amendment.approved_at = now_utc

            # Apply changes to InwardEntry / InwardItem
            entry_stmt = (
                select(InwardEntry)
                .where(InwardEntry.id == inward_id, InwardEntry.tenant_id == tenant_id)
                .options(selectinload(InwardEntry.items))
                .with_for_update()
            )
            entry_res = await db.execute(entry_stmt)
            entry = entry_res.scalar_one()

            changes = amendment.changes_summary or {}
            for k, v in changes.items():
                if k == "customer_ref_number" and v is not None:
                    entry.customer_ref_number = str(v)
                elif k == "customer_ref_date" and v is not None:
                    entry.customer_ref_date = (
                        date.fromisoformat(str(v)) if isinstance(v, str) else v
                    )
                elif k == "carrier_vehicle_no" and v is not None:
                    entry.carrier_vehicle_no = str(v)
                elif k == "special_instructions" and v is not None:
                    entry.special_instructions = str(v)
                elif k == "temperature_celsius" and v is not None:
                    entry.temperature_celsius = Decimal(str(v))
                elif k == "sample_condition_on_receipt" and v is not None:
                    entry.sample_condition_on_receipt = str(v)
                elif k == "items" and isinstance(v, list):
                    item_map = {it.item_index: it for it in entry.items}
                    for it_change in v:
                        idx = it_change.get("item_index")
                        if idx in item_map:
                            item = item_map[idx]
                            if "sample_name" in it_change:
                                item.sample_name = str(it_change["sample_name"])
                            if "grade_or_specification" in it_change:
                                item.grade_or_specification = it_change["grade_or_specification"]
                            if "batch_number" in it_change:
                                item.batch_number = it_change["batch_number"]
                            if "lot_number" in it_change:
                                item.lot_number = it_change["lot_number"]
                            if "heat_number" in it_change:
                                item.heat_number = it_change["heat_number"]
                            if "sampling_location" in it_change:
                                item.sampling_location = it_change["sampling_location"]
                            if "quantity" in it_change:
                                item.quantity = Decimal(str(it_change["quantity"]))

            hist = InwardStatusHistory(
                tenant_id=tenant_id,
                inward_entry_id=inward_id,
                previous_status=entry.status,
                new_status=entry.status,
                changed_by_id=actor_id,
                reason=f"Controlled amendment #{amendment.amendment_number} approved. Remarks: {req.remarks or 'Approved'}",
            )
            db.add(hist)
        else:
            amendment.status = "REJECTED"
            amendment.approved_by_id = actor_id
            amendment.approved_at = now_utc

            hist = InwardStatusHistory(
                tenant_id=tenant_id,
                inward_entry_id=inward_id,
                previous_status=amendment.status,
                new_status=amendment.status,
                changed_by_id=actor_id,
                reason=f"Controlled amendment #{amendment.amendment_number} rejected. Remarks: {req.remarks or 'Rejected'}",
            )
            db.add(hist)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        await db.refresh(amendment)

        return InwardAmendmentResponse(
            id=amendment.id,
            tenant_id=amendment.tenant_id,
            inward_entry_id=amendment.inward_entry_id,
            amendment_number=amendment.amendment_number,
            reason=amendment.reason,
            changes_summary=amendment.changes_summary,
            requested_by_id=amendment.requested_by_id,
            requested_at=amendment.requested_at,
            approved_by_id=amendment.approved_by_id,
            approved_at=amendment.approved_at,
            status=amendment.status,
            created_at=amendment.created_at,
            updated_at=amendment.updated_at,
        )
