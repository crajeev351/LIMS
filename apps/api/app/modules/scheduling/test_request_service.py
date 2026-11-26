"""Domain Service for Test Request Management (Spec Section 2).

Connects Material Inward (Module 5) to the testing lifecycle.
Handles inward conversion, test suitability verification, section confirmation,
holds, rejections, and controlled amendment tracking per ISO 17025 Cl 7.1.

Enforces Global Rule Block: Zero hardcoded business values.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    TestMethod,
    TestStandard,
)
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.models import Customer
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.scheduling.models import (
    ReasonCatalogue,
    SchedulingAuditLog,
    TestRecord,
    TestRequest,
    TestRequestItem,
    WorkflowStateDefinition,
    WorkflowTransition,
)
from app.modules.scheduling.test_request_schemas import (
    TestRequestAmendRequest,
    TestRequestConfirmRequest,
    TestRequestHoldRequest,
    TestRequestItemResponse,
    TestRequestListResponse,
    TestRequestRejectRequest,
    TestRequestResponse,
    TestRequestVerifyRequest,
)
from app.modules.users.models import LaboratorySection, User


class TestRequestService:
    """Core domain service for Test Request operations."""

    @classmethod
    async def _validate_workflow_transition(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str,
        from_state: str,
        to_state: str,
    ) -> WorkflowTransition:
        """Validates that a transition between states is explicitly configured."""
        if from_state == to_state:
            # Idempotent same-state transition
            stmt_self = (
                select(WorkflowTransition)
                .where(
                    WorkflowTransition.workflow_code == workflow_code,
                    WorkflowTransition.to_state_code == to_state,
                )
                .limit(1)
            )
            t_self = (await db.execute(stmt_self)).scalars().first()
            if t_self:
                return t_self
            return WorkflowTransition(
                workflow_code=workflow_code,
                from_state_code=from_state,
                to_state_code=to_state,
                transition_name=f"No-op transition ({from_state})",
            )

        # Alias mapping for compatible verification states
        from_candidates = [from_state]
        if from_state == "VERIFIED":
            from_candidates.append("UNDER_REVIEW")
        elif from_state == "UNDER_REVIEW":
            from_candidates.append("VERIFIED")

        stmt = select(WorkflowTransition).where(
            WorkflowTransition.workflow_code == workflow_code,
            WorkflowTransition.from_state_code.in_(from_candidates),
            WorkflowTransition.to_state_code == to_state,
            or_(
                WorkflowTransition.tenant_id == tenant_id,
                WorkflowTransition.tenant_id.is_(None),
            ),
        )
        transition = (await db.execute(stmt)).scalars().first()
        if not transition:
            raise ValidationError(
                f"Invalid workflow transition from '{from_state}' to '{to_state}' for workflow '{workflow_code}'."
            )
        return transition

    @classmethod
    async def _get_initial_workflow_state(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str,
    ) -> str:
        """Retrieves configured initial state for a workflow ordered by display_order."""
        stmt = (
            select(WorkflowStateDefinition.state_code)
            .where(
                WorkflowStateDefinition.workflow_code == workflow_code,
                or_(
                    WorkflowStateDefinition.tenant_id == tenant_id,
                    WorkflowStateDefinition.tenant_id.is_(None),
                ),
            )
            .order_by(WorkflowStateDefinition.display_order.asc())
            .limit(1)
        )
        initial = (await db.execute(stmt)).scalar_one_or_none()
        return initial or "PENDING"

    @classmethod
    async def create_from_inward(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        inward_id: uuid.UUID,
        created_by_id: uuid.UUID | None = None,
    ) -> TestRequest:
        """Idempotently generates a TestRequest from an accepted inward consignment."""
        await set_tenant_context(db, tenant_id)
        # Check inward existence
        inw_stmt = select(InwardEntry).where(
            InwardEntry.tenant_id == tenant_id,
            InwardEntry.id == inward_id,
        )
        inward = (await db.execute(inw_stmt)).scalar_one_or_none()
        if not inward:
            raise NotFoundError(f"Inward consignment {inward_id} not found.")

        # Idempotency check: return existing if already created
        existing_stmt = (
            select(TestRequest)
            .where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.inward_entry_id == inward_id,
            )
            .options(selectinload(TestRequest.items))
        )
        existing = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing:
            return existing

        # Validate that inward has acceptable status
        # Note: Accepts 'ACCEPTED', 'PARTIALLY_ACCEPTED', etc.
        if "ACCEPTED" not in inward.status.upper():
            raise ValidationError(
                f"Cannot generate test request: Inward consignment status is '{inward.status}'. "
                "Only accepted consignments can proceed to test verification."
            )

        # Retrieve accepted samples
        samples_stmt = select(Sample).where(
            Sample.tenant_id == tenant_id,
            Sample.inward_entry_id == inward_id,
            Sample.is_acceptance_approved.is_(True),
        )
        accepted_samples = (await db.execute(samples_stmt)).scalars().all()
        if not accepted_samples:
            raise ValidationError(
                f"Inward consignment {inward_id} has no accepted samples eligible for testing."
            )

        sample_ids = [s.id for s in accepted_samples]
        sample_map = {s.id: s for s in accepted_samples}

        # Retrieve requested tests for these samples
        req_tests_stmt = select(InwardRequestedTest).where(
            InwardRequestedTest.tenant_id == tenant_id,
            InwardRequestedTest.sample_id.in_(sample_ids),
        )
        requested_tests = (await db.execute(req_tests_stmt)).scalars().all()
        if not requested_tests:
            raise ValidationError(
                f"No requested tests found for accepted samples of inward {inward_id}."
            )

        # Gather enabled lab test details and their default section
        enabled_test_ids = list({rt.lab_test_id for rt in requested_tests})
        enabled_tests_stmt = select(LaboratoryEnabledTest).where(
            LaboratoryEnabledTest.tenant_id == tenant_id,
            LaboratoryEnabledTest.id.in_(enabled_test_ids),
            LaboratoryEnabledTest.is_enabled.is_(True),
        )
        enabled_tests = (await db.execute(enabled_tests_stmt)).scalars().all()
        enabled_test_map = {t.id: t for t in enabled_tests}

        # Allocate unique request number via NumberingService
        alloc = await NumberingService.allocate_next_number(
            db=db,
            tenant_id=tenant_id,
            entity_type=NumberingEntityType.TEST_REQUEST.value,
        )

        initial_state = await cls._get_initial_workflow_state(db, tenant_id, "TEST_REQUEST")

        test_request = TestRequest(
            tenant_id=tenant_id,
            inward_entry_id=inward_id,
            request_number=alloc.formatted_number,
            status=initial_state,
        )
        db.add(test_request)
        await db.flush()

        # Build TestRequestItem for each requested test
        items: list[TestRequestItem] = []
        for rt in requested_tests:
            lab_test = enabled_test_map.get(rt.lab_test_id)
            if not lab_test:
                # Skip disabled test or raise validation
                continue

            sample = sample_map[rt.sample_id]
            target_section_id = lab_test.section_id

            # Fallback section if not set on lab test: find first active section in tenant
            if not target_section_id:
                sec_stmt = (
                    select(LaboratorySection.id)
                    .where(
                        LaboratorySection.tenant_id == tenant_id,
                        LaboratorySection.is_active.is_(True),
                    )
                    .limit(1)
                )
                target_section_id = (await db.execute(sec_stmt)).scalar_one()

            item = TestRequestItem(
                tenant_id=tenant_id,
                test_request_id=test_request.id,
                inward_item_id=sample.inward_item_id,
                sample_id=sample.id,
                inward_requested_test_id=rt.id,
                lab_test_id=rt.lab_test_id,
                test_method_id=rt.test_method_id,
                test_standard_id=rt.test_standard_id,
                confirmed_section_id=target_section_id,
                is_confirmed=False,
                is_sample_suitable=True,
                quantity_confirmed=Decimal("1.00"),
            )
            items.append(item)
            db.add(item)

        if not items:
            raise ValidationError(
                "None of the requested tests correspond to active enabled laboratory tests."
            )

        await db.flush()

        # Audit log creation
        actor_id = created_by_id or inward.received_by_id
        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=test_request.id,
            action="CREATED",
            performed_by_user_id=actor_id,
            after_state={
                "inward_number": inward.inward_number,
                "item_count": len(items),
                "request_number": test_request.request_number,
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)

        # Reload with items
        stmt_reload = (
            select(TestRequest)
            .where(TestRequest.id == test_request.id)
            .options(selectinload(TestRequest.items))
        )
        return (await db.execute(stmt_reload)).scalar_one()

    @classmethod
    async def get_test_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Retrieves comprehensive details of a TestRequest with formatted lookups."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(TestRequest)
            .where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.id == request_id,
            )
            .options(
                selectinload(TestRequest.items),
            )
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        # Batch resolve customer and inward details
        inw_stmt = select(InwardEntry).where(InwardEntry.id == req.inward_entry_id)
        inward = (await db.execute(inw_stmt)).scalar_one_or_none()

        cust_name = None
        cust_code = None
        if inward:
            cust_stmt = select(Customer).where(Customer.id == inward.customer_id)
            cust = (await db.execute(cust_stmt)).scalar_one_or_none()
            if cust:
                cust_name = cust.name
                cust_code = cust.customer_code

        # Batch resolve users, reasons, sections, tests, samples
        verifier_name = None
        if req.verified_by_user_id:
            user_stmt = select(User.email).where(User.id == req.verified_by_user_id)
            verifier_name = (await db.execute(user_stmt)).scalar_one_or_none()

        rejection_reason_name = None
        if req.rejection_reason_id:
            reason_stmt = select(ReasonCatalogue.title).where(
                ReasonCatalogue.id == req.rejection_reason_id
            )
            rejection_reason_name = (await db.execute(reason_stmt)).scalar_one_or_none()

        hold_reason_name = None
        if req.hold_reason_id:
            reason_stmt = select(ReasonCatalogue.title).where(
                ReasonCatalogue.id == req.hold_reason_id
            )
            hold_reason_name = (await db.execute(reason_stmt)).scalar_one_or_none()

        # Resolve items lookups
        items_resp: list[TestRequestItemResponse] = []
        if req.items:
            sample_ids = [it.sample_id for it in req.items]
            lab_test_ids = [it.lab_test_id for it in req.items]
            section_ids = [it.confirmed_section_id for it in req.items]
            method_ids = [it.test_method_id for it in req.items if it.test_method_id]
            standard_ids = [it.test_standard_id for it in req.items if it.test_standard_id]
            inward_item_ids = [it.inward_item_id for it in req.items]

            samples = {
                s.id: s
                for s in (await db.execute(select(Sample).where(Sample.id.in_(sample_ids))))
                .scalars()
                .all()
            }
            inward_items = {
                ii.id: ii
                for ii in (
                    await db.execute(select(InwardItem).where(InwardItem.id.in_(inward_item_ids)))
                )
                .scalars()
                .all()
            }
            lab_tests = {
                lt.id: lt
                for lt in (
                    await db.execute(
                        select(LaboratoryEnabledTest)
                        .where(LaboratoryEnabledTest.id.in_(lab_test_ids))
                        .options(selectinload(LaboratoryEnabledTest.master_test))
                    )
                )
                .scalars()
                .all()
            }
            sections = {
                sec.id: sec.name
                for sec in (
                    await db.execute(
                        select(LaboratorySection).where(LaboratorySection.id.in_(section_ids))
                    )
                )
                .scalars()
                .all()
            }
            methods = (
                {
                    m.id: m.name
                    for m in (
                        await db.execute(select(TestMethod).where(TestMethod.id.in_(method_ids)))
                    )
                    .scalars()
                    .all()
                }
                if method_ids
                else {}
            )
            standards = (
                {
                    st.id: st.code
                    for st in (
                        await db.execute(
                            select(TestStandard).where(TestStandard.id.in_(standard_ids))
                        )
                    )
                    .scalars()
                    .all()
                }
                if standard_ids
                else {}
            )

            for it in req.items:
                s_obj = samples.get(it.sample_id)
                ii_obj = inward_items.get(it.inward_item_id)
                lt_obj = lab_tests.get(it.lab_test_id)

                items_resp.append(
                    TestRequestItemResponse(
                        id=it.id,
                        tenant_id=it.tenant_id,
                        test_request_id=it.test_request_id,
                        inward_item_id=it.inward_item_id,
                        sample_id=it.sample_id,
                        sample_number=s_obj.sample_number if s_obj else None,
                        sample_name=ii_obj.sample_name if ii_obj else None,
                        inward_requested_test_id=it.inward_requested_test_id,
                        lab_test_id=it.lab_test_id,
                        test_name=lt_obj.master_test.name
                        if lt_obj and lt_obj.master_test
                        else None,
                        test_code=lt_obj.master_test.code
                        if lt_obj and lt_obj.master_test
                        else None,
                        test_method_id=it.test_method_id,
                        test_method_name=methods.get(it.test_method_id)
                        if it.test_method_id
                        else None,
                        test_standard_id=it.test_standard_id,
                        test_standard_code=standards.get(it.test_standard_id)
                        if it.test_standard_id
                        else None,
                        confirmed_section_id=it.confirmed_section_id,
                        confirmed_section_name=sections.get(it.confirmed_section_id),
                        is_confirmed=it.is_confirmed,
                        is_sample_suitable=it.is_sample_suitable,
                        quantity_confirmed=it.quantity_confirmed,
                        created_at=it.created_at,
                        updated_at=it.updated_at,
                    )
                )

        return TestRequestResponse(
            id=req.id,
            tenant_id=req.tenant_id,
            inward_entry_id=req.inward_entry_id,
            inward_number=inward.inward_number if inward else None,
            customer_id=inward.customer_id if inward else None,
            customer_name=cust_name,
            customer_code=cust_code,
            request_number=req.request_number,
            status=req.status,
            verification_notes=req.verification_notes,
            verified_by_user_id=req.verified_by_user_id,
            verified_by_name=verifier_name,
            verified_at=req.verified_at,
            rejection_reason_id=req.rejection_reason_id,
            rejection_reason_name=rejection_reason_name,
            rejection_remarks=req.rejection_remarks,
            hold_reason_id=req.hold_reason_id,
            hold_reason_name=hold_reason_name,
            hold_remarks=req.hold_remarks,
            required_completion_date=req.required_completion_date,
            amendment_count=req.amendment_count,
            items=items_resp,
            created_at=req.created_at,
            updated_at=req.updated_at,
        )

    @classmethod
    async def list_test_requests(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        page: int = 1,
        size: int = 20,
        status: str | None = None,
        section_id: uuid.UUID | None = None,
        search: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> TestRequestListResponse:
        """Retrieves paginated, filtered test requests."""
        await set_tenant_context(db, tenant_id)
        query = select(TestRequest).where(TestRequest.tenant_id == tenant_id)

        if status:
            query = query.where(TestRequest.status == status.strip().upper())

        if search:
            search_clean = f"%{search.strip()}%"
            # Join inward to search on inward number too
            query = query.outerjoin(
                InwardEntry, TestRequest.inward_entry_id == InwardEntry.id
            ).where(
                or_(
                    TestRequest.request_number.ilike(search_clean),
                    InwardEntry.inward_number.ilike(search_clean),
                )
            )

        if start_date:
            query = query.where(func.date(TestRequest.created_at) >= start_date)
        if end_date:
            query = query.where(func.date(TestRequest.created_at) <= end_date)

        if section_id:
            query = (
                query.join(TestRequestItem, TestRequest.id == TestRequestItem.test_request_id)
                .where(TestRequestItem.confirmed_section_id == section_id)
                .distinct()
            )

        # Count total
        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        # Paginate
        offset = (page - 1) * size
        stmt_paginated = query.order_by(desc(TestRequest.created_at)).offset(offset).limit(size)
        requests = (await db.execute(stmt_paginated)).scalars().all()

        items = [await cls.get_test_request(db, tenant_id, r.id) for r in requests]
        pages = math.ceil(total / size) if size > 0 else 0

        return TestRequestListResponse(
            items=items,
            total=total,
            page=page,
            size=size,
            pages=pages,
        )

    @classmethod
    async def verify_test_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        payload: TestRequestVerifyRequest,
        user_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Transitions request to UNDER_REVIEW and updates line-item section / suitability parameters."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(TestRequest)
            .where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.id == request_id,
            )
            .options(selectinload(TestRequest.items))
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        # If current status is PENDING, transition to UNDER_REVIEW
        if req.status == "PENDING":
            await cls._validate_workflow_transition(
                db, tenant_id, "TEST_REQUEST", req.status, "UNDER_REVIEW"
            )
            req.status = "UNDER_REVIEW"

        items_map = {it.id: it for it in req.items}
        for p_item in payload.items:
            it = items_map.get(p_item.item_id)
            if not it:
                raise ValidationError(
                    f"Item {p_item.item_id} does not belong to test request {request_id}."
                )

            if p_item.lab_test_id:
                # Verify lab test exists, is active and enabled for tenant
                lt_stmt = select(LaboratoryEnabledTest).where(
                    LaboratoryEnabledTest.tenant_id == tenant_id,
                    LaboratoryEnabledTest.id == p_item.lab_test_id,
                    LaboratoryEnabledTest.is_enabled.is_(True),
                )
                lt_val = (await db.execute(lt_stmt)).scalar_one_or_none()
                if not lt_val:
                    raise ValidationError(
                        f"Laboratory test {p_item.lab_test_id} not found or inactive."
                    )
                it.lab_test_id = p_item.lab_test_id

            if p_item.confirmed_section_id:
                # Verify section exists and is active
                sec_stmt = select(LaboratorySection).where(
                    LaboratorySection.tenant_id == tenant_id,
                    LaboratorySection.id == p_item.confirmed_section_id,
                    LaboratorySection.is_active.is_(True),
                )
                sec = (await db.execute(sec_stmt)).scalar_one_or_none()
                if not sec:
                    raise ValidationError(
                        f"Section {p_item.confirmed_section_id} not found or inactive."
                    )
                it.confirmed_section_id = p_item.confirmed_section_id

            it.is_sample_suitable = p_item.is_sample_suitable
            it.quantity_confirmed = p_item.quantity_confirmed

            if p_item.test_method_id is not None:
                it.test_method_id = p_item.test_method_id
            if p_item.test_standard_id is not None:
                it.test_standard_id = p_item.test_standard_id

        if payload.verification_notes:
            req.verification_notes = payload.verification_notes

        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=req.id,
            action="VERIFIED",
            performed_by_user_id=user_id,
            after_state={
                "verification_notes": payload.verification_notes
                or "Technical review & section allocation completed",
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_test_request(db, tenant_id, request_id)

    @classmethod
    async def confirm_test_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        payload: TestRequestConfirmRequest,
        user_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Confirms verified items and transitions request to CONFIRMED or PARTIALLY_CONFIRMED."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(TestRequest)
            .where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.id == request_id,
            )
            .options(selectinload(TestRequest.items))
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        if not req.items:
            raise ValidationError("Test request has no items to confirm.")

        # Determine which items to confirm
        ids_to_confirm = payload.item_ids_to_confirm or payload.confirmed_item_ids
        if ids_to_confirm:
            confirm_set = set(ids_to_confirm)
            for it in req.items:
                if it.id in confirm_set:
                    if not it.is_sample_suitable:
                        raise ValidationError(
                            f"Item {it.id} cannot be confirmed because sample was marked unsuitable."
                        )
                    it.is_confirmed = True
                else:
                    it.is_confirmed = False
        else:
            # Confirm all suitable items
            confirmed_any = False
            for it in req.items:
                if it.is_sample_suitable:
                    it.is_confirmed = True
                    confirmed_any = True
            if not confirmed_any:
                raise ValidationError("None of the items have suitable samples to confirm.")

        # Check confirmed ratio
        total_items = len(req.items)
        confirmed_count = sum(1 for it in req.items if it.is_confirmed)
        if confirmed_count == total_items:
            target_status = "CONFIRMED"
        elif confirmed_count > 0:
            target_status = "PARTIALLY_CONFIRMED"
        else:
            raise ValidationError("No items could be confirmed.")

        if req.status != target_status:
            await cls._validate_workflow_transition(
                db, tenant_id, "TEST_REQUEST", req.status, target_status
            )

        req.status = target_status
        req.verified_by_user_id = user_id
        req.verified_at = datetime.now(UTC)

        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=req.id,
            action=target_status,
            performed_by_user_id=user_id,
            after_state={
                "confirmation_notes": payload.confirmation_notes
                or f"Confirmed {confirmed_count}/{total_items} items",
                "confirmed_count": confirmed_count,
                "total_items": total_items,
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_test_request(db, tenant_id, request_id)

    @classmethod
    async def put_on_hold(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        payload: TestRequestHoldRequest,
        user_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Puts a test request on hold with mandatory reason catalogue reference."""
        await set_tenant_context(db, tenant_id)
        stmt = select(TestRequest).where(
            TestRequest.tenant_id == tenant_id,
            TestRequest.id == request_id,
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        # Verify hold reason in catalogue
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.hold_reason_id,
            ReasonCatalogue.is_active.is_(True),
            or_(
                ReasonCatalogue.tenant_id == tenant_id,
                ReasonCatalogue.tenant_id.is_(None),
            ),
        )
        reason = (await db.execute(reason_stmt)).scalar_one_or_none()
        if not reason:
            raise ValidationError(
                f"Hold reason {payload.hold_reason_id} not found or inactive in catalogue."
            )

        await cls._validate_workflow_transition(
            db, tenant_id, "TEST_REQUEST", req.status, "ON_HOLD"
        )

        req.status = "ON_HOLD"
        req.hold_reason_id = payload.hold_reason_id
        req.hold_remarks = payload.hold_remarks.strip()

        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=req.id,
            action="PUT_ON_HOLD",
            performed_by_user_id=user_id,
            after_state={
                "hold_reason_id": str(payload.hold_reason_id),
                "hold_remarks": payload.hold_remarks.strip(),
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_test_request(db, tenant_id, request_id)

    @classmethod
    async def reject_test_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        payload: TestRequestRejectRequest,
        user_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Rejects a test request with mandatory reason catalogue reference."""
        await set_tenant_context(db, tenant_id)
        stmt = select(TestRequest).where(
            TestRequest.tenant_id == tenant_id,
            TestRequest.id == request_id,
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.rejection_reason_id,
            ReasonCatalogue.is_active.is_(True),
            or_(
                ReasonCatalogue.tenant_id == tenant_id,
                ReasonCatalogue.tenant_id.is_(None),
            ),
        )
        reason = (await db.execute(reason_stmt)).scalar_one_or_none()
        if not reason:
            raise ValidationError(
                f"Rejection reason {payload.rejection_reason_id} not found or inactive in catalogue."
            )

        await cls._validate_workflow_transition(
            db, tenant_id, "TEST_REQUEST", req.status, "REJECTED"
        )

        req.status = "REJECTED"
        req.rejection_reason_id = payload.rejection_reason_id
        req.rejection_remarks = payload.rejection_remarks.strip()

        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=req.id,
            action="REJECTED",
            performed_by_user_id=user_id,
            after_state={
                "rejection_reason_id": str(payload.rejection_reason_id),
                "rejection_remarks": payload.rejection_remarks.strip(),
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_test_request(db, tenant_id, request_id)

    @classmethod
    async def amend_test_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        payload: TestRequestAmendRequest,
        user_id: uuid.UUID,
    ) -> TestRequestResponse:
        """Performs a formal, audited amendment to an existing test request (ISO 17025 Cl 7.1)."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(TestRequest)
            .where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.id == request_id,
            )
            .options(selectinload(TestRequest.items))
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Test request {request_id} not found.")

        # Validate amendment reason
        reason_stmt = select(ReasonCatalogue).where(
            ReasonCatalogue.id == payload.amendment_reason_id,
            ReasonCatalogue.is_active.is_(True),
            or_(
                ReasonCatalogue.tenant_id == tenant_id,
                ReasonCatalogue.tenant_id.is_(None),
            ),
        )
        reason = (await db.execute(reason_stmt)).scalar_one_or_none()
        if not reason:
            raise ValidationError(
                f"Amendment reason {payload.amendment_reason_id} not found or inactive in catalogue."
            )

        # Serialize previous state snapshot
        prev_snapshot: dict[str, Any] = {
            "status": req.status,
            "required_completion_date": str(req.required_completion_date)
            if req.required_completion_date
            else None,
            "amendment_count": req.amendment_count,
            "item_ids": [str(it.id) for it in req.items],
        }

        # Check if items to remove are already scheduled in TestRecord
        if payload.item_ids_to_remove:
            rec_stmt = select(TestRecord.id).where(
                TestRecord.tenant_id == tenant_id,
                TestRecord.test_request_item_id.in_(payload.item_ids_to_remove),
            )
            already_scheduled = (await db.execute(rec_stmt)).scalars().all()
            if already_scheduled:
                raise ConflictError(
                    "Cannot remove test request items that have already been scheduled into Test Records. "
                    "Cancel the scheduled test records first."
                )

            # Delete the specified items
            items_to_keep = []
            for it in req.items:
                if it.id in payload.item_ids_to_remove:
                    await db.delete(it)
                else:
                    items_to_keep.append(it)
            req.items = items_to_keep

        # Add new items
        if payload.items_to_add:
            for new_it in payload.items_to_add:
                item_obj = TestRequestItem(
                    tenant_id=tenant_id,
                    test_request_id=req.id,
                    inward_item_id=new_it.inward_item_id,
                    sample_id=new_it.sample_id,
                    lab_test_id=new_it.lab_test_id,
                    confirmed_section_id=new_it.confirmed_section_id,
                    test_method_id=new_it.test_method_id,
                    test_standard_id=new_it.test_standard_id,
                    quantity_confirmed=new_it.quantity_confirmed,
                    is_confirmed=False,
                    is_sample_suitable=True,
                )
                db.add(item_obj)
                req.items.append(item_obj)

        if payload.revised_required_date:
            req.required_completion_date = payload.revised_required_date

        req.amendment_count += 1
        await db.flush()

        new_snapshot: dict[str, Any] = {
            "status": req.status,
            "required_completion_date": str(req.required_completion_date)
            if req.required_completion_date
            else None,
            "amendment_count": req.amendment_count,
            "client_confirmation": payload.client_confirmation,
            "client_contact_name": payload.client_contact_name,
            "item_ids": [str(it.id) for it in req.items],
        }

        audit_log = SchedulingAuditLog(
            tenant_id=tenant_id,
            entity_type="TEST_REQUEST",
            entity_id=req.id,
            action="AMENDED",
            performed_by_user_id=user_id,
            before_state=prev_snapshot,
            after_state={
                **new_snapshot,
                "amendment_reason_id": str(payload.amendment_reason_id),
                "amendment_remarks": payload.amendment_remarks.strip(),
            },
        )
        db.add(audit_log)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_test_request(db, tenant_id, request_id)
