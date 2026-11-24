"""Service layer for Module 6 Scheduling Metadata Endpoints."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scheduling.models import (
    PriorityDefinition,
    ReasonCatalogue,
    SchedulingSettings,
    TestSpecimenMappingRule,
    WorkflowStateDefinition,
    WorkflowTransition,
)


class SchedulingMetadataService:
    """Provides dynamic, laboratory-scoped metadata for states, reasons, priorities, and rules."""

    @staticmethod
    async def get_states(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        workflow_code: str | None = None,
    ) -> list[WorkflowStateDefinition]:
        stmt = select(WorkflowStateDefinition).where(
            or_(
                WorkflowStateDefinition.tenant_id.is_(None),
                WorkflowStateDefinition.tenant_id == tenant_id,
            )
        )
        if workflow_code:
            stmt = stmt.where(WorkflowStateDefinition.workflow_code == workflow_code)
        stmt = stmt.order_by(
            WorkflowStateDefinition.workflow_code,
            WorkflowStateDefinition.display_order,
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_transitions(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        workflow_code: str | None = None,
    ) -> list[WorkflowTransition]:
        stmt = select(WorkflowTransition).where(
            or_(
                WorkflowTransition.tenant_id.is_(None),
                WorkflowTransition.tenant_id == tenant_id,
            )
        )
        if workflow_code:
            stmt = stmt.where(WorkflowTransition.workflow_code == workflow_code)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_priorities(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
    ) -> list[PriorityDefinition]:
        stmt = (
            select(PriorityDefinition)
            .where(
                or_(
                    PriorityDefinition.tenant_id.is_(None),
                    PriorityDefinition.tenant_id == tenant_id,
                ),
                PriorityDefinition.is_active.is_(True),
            )
            .order_by(PriorityDefinition.weight.asc())
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_reasons(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        category: str | None = None,
    ) -> list[ReasonCatalogue]:
        stmt = select(ReasonCatalogue).where(
            or_(
                ReasonCatalogue.tenant_id.is_(None),
                ReasonCatalogue.tenant_id == tenant_id,
            ),
            ReasonCatalogue.is_active.is_(True),
        )
        if category:
            stmt = stmt.where(ReasonCatalogue.category == category)
        stmt = stmt.order_by(ReasonCatalogue.category, ReasonCatalogue.code)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_specimen_mapping_rules(
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
    ) -> list[TestSpecimenMappingRule]:
        stmt = (
            select(TestSpecimenMappingRule)
            .where(
                or_(
                    TestSpecimenMappingRule.tenant_id.is_(None),
                    TestSpecimenMappingRule.tenant_id == tenant_id,
                )
            )
            .order_by(TestSpecimenMappingRule.rule_code)
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_settings(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> SchedulingSettings | None:
        stmt = select(SchedulingSettings).where(SchedulingSettings.tenant_id == tenant_id)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()
