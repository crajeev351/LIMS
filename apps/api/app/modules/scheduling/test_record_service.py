"""Service layer for Test ID Generation, Specimen Mapping, Version Pinning, and Lifecycle State Transitions."""

import logging
import math
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.catalogues.models import (
    LaboratoryEnabledTest,
    MasterTest,
)
from app.modules.configuration.models import DatasheetTemplate, ReportTemplate
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.formulas.models import FormulaVersion
from app.modules.inward.models import InwardEntry, Sample
from app.modules.scheduling.models import (
    ReasonCatalogue,
    SchedulingAuditLog,
    TestRecord,
    TestRecordSample,
    TestRequest,
    TestRequestItem,
    TestSpecimenMappingRule,
    TestStatusHistory,
    WorkflowStateDefinition,
    WorkflowTransition,
)
from app.modules.scheduling.test_record_schemas import (
    TestRecordListResponse,
    TestRecordResponse,
    TestRecordRetestRequest,
    TestRecordSampleResponse,
    TestRecordStatusUpdateRequest,
    TestStatusHistoryResponse,
)
from app.modules.users.models import LaboratorySection, User

logger = logging.getLogger("app.scheduling.test_record_service")

# Prevent pytest from collecting this file as tests
__test__ = False


class TestRecordService:
    """Core domain service for Test Records, Specimen Cardinality, and Version Pinning."""

    __test__ = False

    # -------------------------------------------------------------------------
    # Helper: Fetch initial workflow state dynamically from DB
    # -------------------------------------------------------------------------
    @classmethod
    async def _get_initial_workflow_state(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str = "TEST_RECORD",
    ) -> str:
        """Retrieves the configured initial state from database definitions."""
        stmt = (
            select(WorkflowStateDefinition)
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
        res = (await db.execute(stmt)).scalars().first()
        return res.state_code if res else "CREATED"

    # -------------------------------------------------------------------------
    # Helper: Validate transition dynamically from DB
    # -------------------------------------------------------------------------
    @classmethod
    async def _validate_transition(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        workflow_code: str,
        from_state: str,
        to_state: str,
    ) -> WorkflowTransition:
        """Validates that a transition between states is explicitly configured in DB."""
        stmt = select(WorkflowTransition).where(
            WorkflowTransition.workflow_code == workflow_code,
            WorkflowTransition.from_state_code == from_state,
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

    # -------------------------------------------------------------------------
    # 1. Generate Test Records from Confirmed Test Request
    # -------------------------------------------------------------------------
    @classmethod
    async def generate_records_from_request(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
        priority: str | None = None,
    ) -> list[TestRecordResponse]:
        """Generates immutable TestRecords with unique Test IDs, specimen mapping, and version pins."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch TestRequest
        req_stmt = (
            select(TestRequest)
            .where(TestRequest.id == request_id, TestRequest.tenant_id == tenant_id)
            .options(
                selectinload(TestRequest.items).selectinload(TestRequestItem.test_records),
            )
        )
        req = (await db.execute(req_stmt)).scalars().first()
        if not req:
            raise NotFoundError("Test request not found.")

        # Request must be confirmed or partially confirmed to generate test records
        if req.status not in ("CONFIRMED", "PARTIALLY_CONFIRMED"):
            raise ConflictError(
                f"Cannot generate test records for request in '{req.status}' state. "
                "Request must be CONFIRMED or PARTIALLY_CONFIRMED."
            )

        # 2. Get initial state for TEST_RECORD
        initial_status = await cls._get_initial_workflow_state(db, tenant_id, "TEST_RECORD")

        created_records: list[TestRecord] = []

        # 3. Process confirmed items
        for item in req.items:
            # Only process confirmed items
            if not item.is_confirmed:
                continue

            # Idempotency check: if records already exist for this item, skip
            if item.test_records:
                continue

            # Load enabled test and master test with full relationships
            lab_test_stmt = (
                select(LaboratoryEnabledTest)
                .where(
                    LaboratoryEnabledTest.id == item.lab_test_id,
                    LaboratoryEnabledTest.tenant_id == tenant_id,
                )
                .options(
                    selectinload(LaboratoryEnabledTest.master_test).selectinload(
                        MasterTest.standard
                    ),
                    selectinload(LaboratoryEnabledTest.master_test).selectinload(MasterTest.method),
                    selectinload(LaboratoryEnabledTest.master_test).selectinload(
                        MasterTest.formula
                    ),
                )
            )
            lab_test = (await db.execute(lab_test_stmt)).scalars().first()
            if not lab_test:
                raise NotFoundError(f"Enabled laboratory test '{item.lab_test_id}' not found.")

            master_test: MasterTest = lab_test.master_test

            # Resolve configuration snapshot pins
            cat_version = master_test.version if master_test else 1
            pinned_method_id = master_test.method_id if master_test else None
            pinned_method_rev = (
                master_test.method.code if (master_test and master_test.method) else None
            )
            pinned_standard_id = master_test.standard_id if master_test else None
            pinned_standard_rev = (
                master_test.standard.year or master_test.standard.code
                if (master_test and master_test.standard)
                else None
            )

            # Formula and version
            pinned_formula_id = lab_test.custom_formula_id or (
                master_test.formula_id if master_test else None
            )
            pinned_formula_ver: int | None = None
            if pinned_formula_id:
                f_ver_stmt = (
                    select(FormulaVersion.version_number)
                    .where(FormulaVersion.formula_id == pinned_formula_id)
                    .order_by(FormulaVersion.version_number.desc())
                    .limit(1)
                )
                pinned_formula_ver = (await db.execute(f_ver_stmt)).scalar() or 1

            # Datasheet Template and version
            pinned_ds_id = master_test.datasheet_template_id if master_test else None
            pinned_ds_ver: int | None = None
            if pinned_ds_id:
                ds_stmt = select(DatasheetTemplate.version).where(
                    DatasheetTemplate.id == pinned_ds_id
                )
                pinned_ds_ver = (await db.execute(ds_stmt)).scalar() or 1

            # Report Template and version
            pinned_rpt_id = master_test.report_template_id if master_test else None
            pinned_rpt_ver: int | None = None
            if pinned_rpt_id:
                rpt_stmt = select(ReportTemplate.version).where(ReportTemplate.id == pinned_rpt_id)
                pinned_rpt_ver = (await db.execute(rpt_stmt)).scalar() or 1

            # Section ID
            section_id = item.confirmed_section_id or lab_test.section_id
            if not section_id:
                # Default to first active section
                sec_stmt = (
                    select(LaboratorySection.id)
                    .where(
                        LaboratorySection.tenant_id == tenant_id,
                        LaboratorySection.is_active.is_(True),
                    )
                    .limit(1)
                )
                section_id = (await db.execute(sec_stmt)).scalar()

            # Specimen mapping rule resolution
            rule_stmt = select(TestSpecimenMappingRule).where(
                or_(
                    TestSpecimenMappingRule.tenant_id == tenant_id,
                    TestSpecimenMappingRule.tenant_id.is_(None),
                )
            )
            mapping_rules = (await db.execute(rule_stmt)).scalars().all()
            mapping_rule_map = {r.rule_code: r for r in mapping_rules}

            # Gather physical specimens for this inward item
            samples_stmt = (
                select(Sample)
                .where(
                    Sample.inward_item_id == item.inward_item_id,
                    Sample.tenant_id == tenant_id,
                )
                .order_by(Sample.sample_sub_index.asc())
            )
            samples = (await db.execute(samples_stmt)).scalars().all()
            if not samples and item.sample_id:
                sample_fb = (
                    (
                        await db.execute(
                            select(Sample).where(
                                Sample.id == item.sample_id, Sample.tenant_id == tenant_id
                            )
                        )
                    )
                    .scalars()
                    .first()
                )
                if sample_fb:
                    samples = [sample_fb]

            # Determine specimen mapping rule
            if "ONE_PER_SPECIMEN" in mapping_rule_map:
                rule_code = "ONE_PER_SPECIMEN"
                mapping_rule_id = mapping_rule_map["ONE_PER_SPECIMEN"].id
            elif "MANY_SPECIMENS_TO_ONE_TEST" in mapping_rule_map:
                rule_code = "MANY_SPECIMENS_TO_ONE_TEST"
                mapping_rule_id = mapping_rule_map["MANY_SPECIMENS_TO_ONE_TEST"].id
            else:
                rule_code = (
                    list(mapping_rule_map.keys())[0] if mapping_rule_map else "ONE_PER_SPECIMEN"
                )
                mapping_rule_id = mapping_rule_map[rule_code].id if mapping_rule_map else None

            item_priority = priority or "NORMAL"

            # Execute specimen mapping
            if rule_code == "MANY_SPECIMENS_TO_ONE_TEST" and samples:
                # 1 Test Record covering all specimens
                alloc = await NumberingService.allocate_next_number(
                    db=db,
                    tenant_id=tenant_id,
                    entity_type=NumberingEntityType.TEST_RECORD.value,
                )
                test_rec = TestRecord(
                    tenant_id=tenant_id,
                    test_id_number=alloc.formatted_number,
                    test_request_item_id=item.id,
                    inward_entry_id=req.inward_entry_id,
                    lab_test_id=lab_test.id,
                    section_id=section_id,
                    pinned_catalogue_version=cat_version,
                    pinned_method_id=pinned_method_id,
                    pinned_method_revision=pinned_method_rev,
                    pinned_standard_id=pinned_standard_id,
                    pinned_standard_revision=pinned_standard_rev,
                    pinned_formula_id=pinned_formula_id,
                    pinned_formula_version=pinned_formula_ver,
                    pinned_datasheet_template_id=pinned_ds_id,
                    pinned_datasheet_template_version=pinned_ds_ver,
                    pinned_report_template_id=pinned_rpt_id,
                    pinned_report_template_version=pinned_rpt_ver,
                    status=initial_status,
                    priority=item_priority,
                    specimen_mapping_rule_id=mapping_rule_id,
                    is_retest=False,
                )
                db.add(test_rec)
                await db.flush()

                for s in samples:
                    rec_sample = TestRecordSample(
                        tenant_id=tenant_id,
                        test_record_id=test_rec.id,
                        sample_id=s.id,
                        specimen_sub_index=s.sample_sub_index,
                        contribution_role="PRIMARY",
                    )
                    db.add(rec_sample)

                # History and audit
                db.add(
                    TestStatusHistory(
                        tenant_id=tenant_id,
                        test_record_id=test_rec.id,
                        from_status="NONE",
                        to_status=initial_status,
                        changed_by_user_id=user_id,
                        reason="Initial generation from test request",
                    )
                )
                db.add(
                    SchedulingAuditLog(
                        tenant_id=tenant_id,
                        entity_type="TEST_RECORD",
                        entity_id=test_rec.id,
                        action="GENERATED",
                        performed_by_user_id=user_id,
                        after_state={
                            "test_id_number": test_rec.test_id_number,
                            "status": test_rec.status,
                            "request_id": str(request_id),
                            "specimen_count": len(samples),
                        },
                    )
                )
                created_records.append(test_rec)

            else:
                # Default: ONE_PER_SPECIMEN (1 TestRecord per physical sample)
                target_samples = samples if samples else [None]
                for s in target_samples:
                    alloc = await NumberingService.allocate_next_number(
                        db=db,
                        tenant_id=tenant_id,
                        entity_type=NumberingEntityType.TEST_RECORD.value,
                    )
                    test_rec = TestRecord(
                        tenant_id=tenant_id,
                        test_id_number=alloc.formatted_number,
                        test_request_item_id=item.id,
                        inward_entry_id=req.inward_entry_id,
                        lab_test_id=lab_test.id,
                        section_id=section_id,
                        pinned_catalogue_version=cat_version,
                        pinned_method_id=pinned_method_id,
                        pinned_method_revision=pinned_method_rev,
                        pinned_standard_id=pinned_standard_id,
                        pinned_standard_revision=pinned_standard_rev,
                        pinned_formula_id=pinned_formula_id,
                        pinned_formula_version=pinned_formula_ver,
                        pinned_datasheet_template_id=pinned_ds_id,
                        pinned_datasheet_template_version=pinned_ds_ver,
                        pinned_report_template_id=pinned_rpt_id,
                        pinned_report_template_version=pinned_rpt_ver,
                        status=initial_status,
                        priority=item_priority,
                        specimen_mapping_rule_id=mapping_rule_id,
                        is_retest=False,
                    )
                    db.add(test_rec)
                    await db.flush()

                    if s:
                        rec_sample = TestRecordSample(
                            tenant_id=tenant_id,
                            test_record_id=test_rec.id,
                            sample_id=s.id,
                            specimen_sub_index=s.sample_sub_index,
                            contribution_role="PRIMARY",
                        )
                        db.add(rec_sample)

                    # History & Audit
                    db.add(
                        TestStatusHistory(
                            tenant_id=tenant_id,
                            test_record_id=test_rec.id,
                            from_status="NONE",
                            to_status=initial_status,
                            changed_by_user_id=user_id,
                            reason="Initial generation from test request",
                        )
                    )
                    db.add(
                        SchedulingAuditLog(
                            tenant_id=tenant_id,
                            entity_type="TEST_RECORD",
                            entity_id=test_rec.id,
                            action="GENERATED",
                            performed_by_user_id=user_id,
                            after_state={
                                "test_id_number": test_rec.test_id_number,
                                "status": test_rec.status,
                                "request_id": str(request_id),
                                "sample_id": str(s.id) if s else None,
                            },
                        )
                    )
                    created_records.append(test_rec)

        if created_records:
            await db.execute(
                update(InwardEntry)
                .where(
                    InwardEntry.id == req.inward_entry_id,
                    InwardEntry.tenant_id == tenant_id,
                )
                .values(is_downstream_locked=True)
            )

        await db.commit()

        # Build responses with joined details
        response_list: list[TestRecordResponse] = []
        for r in created_records:
            resp = await cls.get_test_record(db, tenant_id, r.id)
            response_list.append(resp)

        return response_list

    # -------------------------------------------------------------------------
    # 2. Get Test Record by ID
    # -------------------------------------------------------------------------
    @classmethod
    async def get_test_record(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        record_id: uuid.UUID,
    ) -> TestRecordResponse:
        """Fetches a single TestRecord with joined sample metadata and pinned version info."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestRecord)
            .where(TestRecord.id == record_id, TestRecord.tenant_id == tenant_id)
            .options(
                selectinload(TestRecord.samples),
            )
        )
        rec = (await db.execute(stmt)).scalars().first()
        if not rec:
            raise NotFoundError("Test record not found.")

        # Inward number
        inw_stmt = select(InwardEntry.inward_number).where(InwardEntry.id == rec.inward_entry_id)
        inward_number = (await db.execute(inw_stmt)).scalar()

        # Request number
        req_num_stmt = (
            select(TestRequest.request_number)
            .select_from(TestRequestItem)
            .join(TestRequest, TestRequestItem.test_request_id == TestRequest.id)
            .where(TestRequestItem.id == rec.test_request_item_id)
        )
        request_number = (await db.execute(req_num_stmt)).scalar()

        # Test name & code
        test_stmt = (
            select(MasterTest.name, MasterTest.code)
            .select_from(LaboratoryEnabledTest)
            .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
            .where(LaboratoryEnabledTest.id == rec.lab_test_id)
        )
        test_row = (await db.execute(test_stmt)).first()
        test_name = test_row[0] if test_row else None
        test_code = test_row[1] if test_row else None

        # Section name
        sec_stmt = select(LaboratorySection.name).where(LaboratorySection.id == rec.section_id)
        section_name = (await db.execute(sec_stmt)).scalar()

        # Samples list
        sample_responses: list[TestRecordSampleResponse] = []
        for s in rec.samples:
            s_num_stmt = select(Sample.sample_number).where(Sample.id == s.sample_id)
            sample_number = (await db.execute(s_num_stmt)).scalar()
            sample_responses.append(
                TestRecordSampleResponse(
                    id=s.id,
                    test_record_id=s.test_record_id,
                    sample_id=s.sample_id,
                    sample_number=sample_number,
                    specimen_sub_index=s.specimen_sub_index,
                    contribution_role=s.contribution_role,
                )
            )

        return TestRecordResponse(
            id=rec.id,
            tenant_id=rec.tenant_id,
            test_id_number=rec.test_id_number,
            test_request_item_id=rec.test_request_item_id,
            inward_entry_id=rec.inward_entry_id,
            inward_number=inward_number,
            request_number=request_number,
            lab_test_id=rec.lab_test_id,
            test_name=test_name,
            test_code=test_code,
            section_id=rec.section_id,
            section_name=section_name,
            status=rec.status,
            priority=rec.priority,
            is_retest=rec.is_retest,
            parent_test_record_id=rec.parent_test_record_id,
            retest_reason_id=rec.retest_reason_id,
            specimen_mapping_rule_id=rec.specimen_mapping_rule_id,
            pinned_catalogue_version=rec.pinned_catalogue_version,
            pinned_method_id=rec.pinned_method_id,
            pinned_method_revision=rec.pinned_method_revision,
            pinned_standard_id=rec.pinned_standard_id,
            pinned_standard_revision=rec.pinned_standard_revision,
            pinned_formula_id=rec.pinned_formula_id,
            pinned_formula_version=rec.pinned_formula_version,
            pinned_datasheet_template_id=rec.pinned_datasheet_template_id,
            pinned_datasheet_template_version=rec.pinned_datasheet_template_version,
            pinned_report_template_id=rec.pinned_report_template_id,
            pinned_report_template_version=rec.pinned_report_template_version,
            samples=sample_responses,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
        )

    # -------------------------------------------------------------------------
    # 3. List Test Records (with Pagination & Multi-Criteria Filtering)
    # -------------------------------------------------------------------------
    @classmethod
    async def list_test_records(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        section_id: uuid.UUID | None = None,
        priority: str | None = None,
        inward_id: uuid.UUID | None = None,
        search: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> TestRecordListResponse:
        """Lists test records matching search criteria with pagination."""
        await set_tenant_context(db, tenant_id)

        query = select(TestRecord).where(TestRecord.tenant_id == tenant_id)

        if status:
            query = query.where(TestRecord.status == status)
        if section_id:
            query = query.where(TestRecord.section_id == section_id)
        if priority:
            query = query.where(TestRecord.priority == priority)
        if inward_id:
            query = query.where(TestRecord.inward_entry_id == inward_id)
        if start_date:
            query = query.where(TestRecord.created_at >= start_date)
        if end_date:
            query = query.where(TestRecord.created_at <= end_date)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.where(TestRecord.test_id_number.ilike(term))

        # Total count
        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        # Pagination
        offset = (page - 1) * page_size
        paginated_stmt = (
            query.order_by(TestRecord.created_at.desc()).offset(offset).limit(page_size)
        )
        records = (await db.execute(paginated_stmt)).scalars().all()

        items: list[TestRecordResponse] = []
        for r in records:
            items.append(await cls.get_test_record(db, tenant_id, r.id))

        total_pages = math.ceil(total / page_size) if page_size > 0 else 1

        return TestRecordListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    # -------------------------------------------------------------------------
    # 4. Advance Test Record Workflow Status
    # -------------------------------------------------------------------------
    @classmethod
    async def update_test_record_status(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        record_id: uuid.UUID,
        payload: TestRecordStatusUpdateRequest,
        user_id: uuid.UUID,
    ) -> TestRecordResponse:
        """Transitions a TestRecord state validating configured transition rules and reason mandates."""
        await set_tenant_context(db, tenant_id)

        stmt = select(TestRecord).where(
            TestRecord.id == record_id, TestRecord.tenant_id == tenant_id
        )
        rec = (await db.execute(stmt)).scalars().first()
        if not rec:
            raise NotFoundError("Test record not found.")

        old_status = rec.status
        target_status = payload.target_status

        if old_status == target_status:
            return await cls.get_test_record(db, tenant_id, rec.id)

        # Validate transition
        trans = await cls._validate_transition(
            db, tenant_id, "TEST_RECORD", old_status, target_status
        )

        # Check reason requirement
        reason_text = payload.remarks
        if trans.requires_reason:
            if not payload.reason_id and not payload.remarks:
                raise ValidationError(
                    f"Transition from '{old_status}' to '{target_status}' requires a mandatory reason."
                )

        if payload.reason_id:
            reason_row = (
                (
                    await db.execute(
                        select(ReasonCatalogue).where(
                            ReasonCatalogue.id == payload.reason_id,
                            or_(
                                ReasonCatalogue.tenant_id == tenant_id,
                                ReasonCatalogue.tenant_id.is_(None),
                            ),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if reason_row:
                reason_text = (
                    f"[{reason_row.code}] {reason_row.title}: {payload.remarks or ''}".strip()
                )

        # Update status
        rec.status = target_status

        # Add to immutable status history
        db.add(
            TestStatusHistory(
                tenant_id=tenant_id,
                test_record_id=rec.id,
                from_status=old_status,
                to_status=target_status,
                changed_by_user_id=user_id,
                reason=reason_text or f"Advanced status to {target_status}",
            )
        )

        # Audit log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_RECORD",
                entity_id=rec.id,
                action="STATUS_CHANGED",
                performed_by_user_id=user_id,
                before_state={"status": old_status},
                after_state={
                    "status": target_status,
                    "reason": reason_text,
                    "reason_id": str(payload.reason_id) if payload.reason_id else None,
                },
            )
        )

        await db.commit()
        return await cls.get_test_record(db, tenant_id, rec.id)

    # -------------------------------------------------------------------------
    # 5. Create Retest Record (Preserving Version Pins & Linking Parent)
    # -------------------------------------------------------------------------
    @classmethod
    async def create_retest(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        parent_test_id: uuid.UUID,
        payload: TestRecordRetestRequest,
        user_id: uuid.UUID,
    ) -> TestRecordResponse:
        """Generates a Retest Record linked to parent, inheriting all pinned configuration versions."""
        await set_tenant_context(db, tenant_id)

        # 1. Fetch parent record
        stmt = (
            select(TestRecord)
            .where(TestRecord.id == parent_test_id, TestRecord.tenant_id == tenant_id)
            .options(selectinload(TestRecord.samples))
        )
        parent = (await db.execute(stmt)).scalars().first()
        if not parent:
            raise NotFoundError("Parent test record not found.")

        # Validate retest reason from catalogue
        reason = (
            (
                await db.execute(
                    select(ReasonCatalogue).where(
                        ReasonCatalogue.id == payload.retest_reason_id,
                        or_(
                            ReasonCatalogue.tenant_id == tenant_id,
                            ReasonCatalogue.tenant_id.is_(None),
                        ),
                    )
                )
            )
            .scalars()
            .first()
        )
        if not reason:
            raise ValidationError("Invalid retest reason ID.")

        initial_status = await cls._get_initial_workflow_state(db, tenant_id, "TEST_RECORD")

        # 2. Allocate next unique Test ID
        alloc = await NumberingService.allocate_next_number(
            db=db,
            tenant_id=tenant_id,
            entity_type=NumberingEntityType.TEST_RECORD.value,
        )

        # 3. Create Retest Record inheriting configuration pins from parent
        retest_rec = TestRecord(
            tenant_id=tenant_id,
            test_id_number=alloc.formatted_number,
            test_request_item_id=parent.test_request_item_id,
            inward_entry_id=parent.inward_entry_id,
            lab_test_id=parent.lab_test_id,
            section_id=parent.section_id,
            pinned_catalogue_version=parent.pinned_catalogue_version,
            pinned_method_id=parent.pinned_method_id,
            pinned_method_revision=parent.pinned_method_revision,
            pinned_standard_id=parent.pinned_standard_id,
            pinned_standard_revision=parent.pinned_standard_revision,
            pinned_formula_id=parent.pinned_formula_id,
            pinned_formula_version=parent.pinned_formula_version,
            pinned_datasheet_template_id=parent.pinned_datasheet_template_id,
            pinned_datasheet_template_version=parent.pinned_datasheet_template_version,
            pinned_report_template_id=parent.pinned_report_template_id,
            pinned_report_template_version=parent.pinned_report_template_version,
            status=initial_status,
            priority=payload.priority or parent.priority,
            specimen_mapping_rule_id=parent.specimen_mapping_rule_id,
            is_retest=True,
            parent_test_record_id=parent.id,
            retest_reason_id=payload.retest_reason_id,
        )
        db.add(retest_rec)
        await db.flush()

        # Link same specimens from parent
        for s in parent.samples:
            rec_sample = TestRecordSample(
                tenant_id=tenant_id,
                test_record_id=retest_rec.id,
                sample_id=s.sample_id,
                specimen_sub_index=s.specimen_sub_index,
                contribution_role=s.contribution_role,
            )
            db.add(rec_sample)

        # History entry
        db.add(
            TestStatusHistory(
                tenant_id=tenant_id,
                test_record_id=retest_rec.id,
                from_status="NONE",
                to_status=initial_status,
                changed_by_user_id=user_id,
                reason=f"Retest generated for parent {parent.test_id_number}: [{reason.code}] {reason.title}",
            )
        )

        # Audit log
        db.add(
            SchedulingAuditLog(
                tenant_id=tenant_id,
                entity_type="TEST_RECORD",
                entity_id=retest_rec.id,
                action="RETEST_GENERATED",
                performed_by_user_id=user_id,
                after_state={
                    "test_id_number": retest_rec.test_id_number,
                    "parent_test_id": str(parent.id),
                    "parent_test_id_number": parent.test_id_number,
                    "retest_reason_id": str(payload.retest_reason_id),
                    "remarks": payload.remarks,
                },
            )
        )

        await db.commit()
        return await cls.get_test_record(db, tenant_id, retest_rec.id)

    # -------------------------------------------------------------------------
    # 6. Retrieve Test Record Status History Timeline
    # -------------------------------------------------------------------------
    @classmethod
    async def get_test_record_history(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        record_id: uuid.UUID,
    ) -> list[TestStatusHistoryResponse]:
        """Returns the complete immutable status progression timeline for a test record."""
        await set_tenant_context(db, tenant_id)

        stmt = (
            select(TestStatusHistory)
            .where(
                TestStatusHistory.test_record_id == record_id,
                TestStatusHistory.tenant_id == tenant_id,
            )
            .order_by(TestStatusHistory.recorded_at.asc())
        )
        rows = (await db.execute(stmt)).scalars().all()

        responses: list[TestStatusHistoryResponse] = []
        for r in rows:
            u_stmt = select(User.email).where(User.id == r.changed_by_user_id)
            user_email = (await db.execute(u_stmt)).scalar()
            responses.append(
                TestStatusHistoryResponse(
                    id=r.id,
                    test_record_id=r.test_record_id,
                    from_status=r.from_status,
                    to_status=r.to_status,
                    changed_by_user_id=r.changed_by_user_id,
                    changed_by_name=user_email,
                    reason=r.reason,
                    recorded_at=r.recorded_at,
                )
            )

        return responses
