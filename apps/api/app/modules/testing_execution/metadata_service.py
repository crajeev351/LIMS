"""Service layer for Module 7 Dynamic Metadata, State Definitions, and Settings."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scheduling.models import (
    ReasonCatalogue,
    WorkflowStateDefinition,
    WorkflowTransition,
)
from app.modules.testing_execution.metadata_schemas import (
    ExecutionSettingsMetadata,
    ReasonItemMetadata,
    TestingMetadataOverviewResponse,
    ValidationPolicyMetadata,
    WorkflowStateMetadata,
    WorkflowTransitionMetadata,
)
from app.modules.testing_execution.models import (
    ExecutionSettings,
    ValidationPolicy,
)


class TestingMetadataService:
    """Provides dynamic, laboratory-configurable metadata for testing execution and datasheets."""

    @classmethod
    async def get_overview(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> TestingMetadataOverviewResponse:
        """Retrieves consolidated workflow definitions, reason options, and execution policies."""
        # 1. Workflow states
        states_stmt = (
            select(WorkflowStateDefinition)
            .where(
                WorkflowStateDefinition.workflow_code.in_(
                    ["TEST_EXECUTION", "DATASHEET", "JOB_CARD"]
                ),
                or_(
                    WorkflowStateDefinition.tenant_id.is_(None),
                    WorkflowStateDefinition.tenant_id == tenant_id,
                ),
            )
            .order_by(WorkflowStateDefinition.display_order.asc())
        )
        states_res = await db.execute(states_stmt)
        all_states = states_res.scalars().all()

        exec_states = [
            WorkflowStateMetadata.model_validate(s)
            for s in all_states
            if s.workflow_code == "TEST_EXECUTION"
        ]
        ds_states = [
            WorkflowStateMetadata.model_validate(s)
            for s in all_states
            if s.workflow_code == "DATASHEET"
        ]
        all_states_meta = [WorkflowStateMetadata.model_validate(s) for s in all_states]

        # 2. Workflow transitions
        trans_stmt = select(WorkflowTransition).where(
            WorkflowTransition.workflow_code.in_(["TEST_EXECUTION", "DATASHEET", "JOB_CARD"]),
            or_(
                WorkflowTransition.tenant_id.is_(None),
                WorkflowTransition.tenant_id == tenant_id,
            ),
        )
        trans_res = await db.execute(trans_stmt)
        all_trans = trans_res.scalars().all()

        exec_trans = [
            WorkflowTransitionMetadata.model_validate(t)
            for t in all_trans
            if t.workflow_code == "TEST_EXECUTION"
        ]
        ds_trans = [
            WorkflowTransitionMetadata.model_validate(t)
            for t in all_trans
            if t.workflow_code == "DATASHEET"
        ]
        all_trans_meta = [WorkflowTransitionMetadata.model_validate(t) for t in all_trans]

        # 3. Reason catalogue
        reasons_stmt = (
            select(ReasonCatalogue)
            .where(
                or_(
                    ReasonCatalogue.tenant_id.is_(None),
                    ReasonCatalogue.tenant_id == tenant_id,
                ),
            )
            .order_by(ReasonCatalogue.code.asc())
        )
        reasons_res = await db.execute(reasons_stmt)
        all_reasons = reasons_res.scalars().all()

        reasons_by_category: dict[str, list[ReasonItemMetadata]] = {}
        for r in all_reasons:
            cat = r.category
            if cat not in reasons_by_category:
                reasons_by_category[cat] = []
            reasons_by_category[cat].append(ReasonItemMetadata.model_validate(r))

        # 4. Execution settings
        settings_stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tenant_id)
        settings_res = await db.execute(settings_stmt)
        settings = settings_res.scalars().first()
        settings_dto = ExecutionSettingsMetadata.model_validate(settings) if settings else None

        # 5. Validation policies
        policy_stmt = select(ValidationPolicy).where(ValidationPolicy.tenant_id == tenant_id)
        policy_res = await db.execute(policy_stmt)
        policies = policy_res.scalars().all()
        policy_dtos = [ValidationPolicyMetadata.model_validate(p) for p in policies]

        return TestingMetadataOverviewResponse(
            execution_states=exec_states,
            datasheet_states=ds_states,
            states=all_states_meta,
            execution_transitions=exec_trans,
            datasheet_transitions=ds_trans,
            transitions=all_trans_meta,
            reasons=reasons_by_category,
            execution_settings=settings_dto,
            validation_policies=policy_dtos,
        )

    @classmethod
    async def get_or_create_default_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> ExecutionSettings:
        """Retrieves existing execution settings or provisions default settings for a tenant."""
        stmt = select(ExecutionSettings).where(ExecutionSettings.tenant_id == tenant_id)
        res = await db.execute(stmt)
        settings = res.scalars().first()
        if not settings:
            settings = ExecutionSettings(
                tenant_id=tenant_id,
                required_sample_verification_checks=[
                    "IDENTITY",
                    "CONDITION",
                    "QUANTITY",
                    "EQUIPMENT",
                    "INSTRUCTIONS",
                ],
                allow_technician_pause=True,
                max_pause_duration_hours=24,
                equipment_calibration_enforcement="BLOCK",
                max_attachment_size_mb=10,
                allowed_attachment_mimes=["image/jpeg", "image/png", "application/pdf"],
                offline_sync_max_batch_size=50,
                offline_cache_ttl_hours=72,
                idempotency_ttl_seconds=86400,
            )
            db.add(settings)
            await db.flush()
        return settings
