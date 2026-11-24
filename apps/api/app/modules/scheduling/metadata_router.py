"""FastAPI router for Module 6 Scheduling Metadata Endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.scheduling.metadata_schemas import (
    PriorityDefinitionResponse,
    ReasonCatalogueItemResponse,
    SchedulingMetadataOverviewResponse,
    SchedulingSettingsResponse,
    SpecimenMappingRuleResponse,
    WorkflowStateResponse,
    WorkflowTransitionResponse,
)
from app.modules.scheduling.metadata_service import SchedulingMetadataService
from app.modules.users.dependencies import AuthenticatedContext

metadata_router = APIRouter(prefix="/lab/scheduling/metadata", tags=["Scheduling Metadata"])


@metadata_router.get(
    "/states",
    response_model=list[WorkflowStateResponse],
    summary="Get workflow state definitions",
)
async def get_workflow_states(
    workflow_code: str | None = Query(None, description="Optional workflow code filter"),
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[WorkflowStateResponse]:
    states = await SchedulingMetadataService.get_states(
        db=db,
        tenant_id=auth.tenant_id,
        workflow_code=workflow_code,
    )
    return [WorkflowStateResponse.model_validate(s) for s in states]


@metadata_router.get(
    "/transitions",
    response_model=list[WorkflowTransitionResponse],
    summary="Get allowed workflow transitions",
)
async def get_workflow_transitions(
    workflow_code: str | None = Query(None, description="Optional workflow code filter"),
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[WorkflowTransitionResponse]:
    transitions = await SchedulingMetadataService.get_transitions(
        db=db,
        tenant_id=auth.tenant_id,
        workflow_code=workflow_code,
    )
    return [WorkflowTransitionResponse.model_validate(t) for t in transitions]


@metadata_router.get(
    "/priorities",
    response_model=list[PriorityDefinitionResponse],
    summary="Get test scheduling priority definitions",
)
async def get_priorities(
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[PriorityDefinitionResponse]:
    priorities = await SchedulingMetadataService.get_priorities(
        db=db,
        tenant_id=auth.tenant_id,
    )
    return [PriorityDefinitionResponse.model_validate(p) for p in priorities]


@metadata_router.get(
    "/reasons",
    response_model=list[ReasonCatalogueItemResponse],
    summary="Get reason catalogue options",
)
async def get_reasons(
    category: str | None = Query(None, description="Optional reason category filter"),
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[ReasonCatalogueItemResponse]:
    reasons = await SchedulingMetadataService.get_reasons(
        db=db,
        tenant_id=auth.tenant_id,
        category=category,
    )
    return [ReasonCatalogueItemResponse.model_validate(r) for r in reasons]


@metadata_router.get(
    "/specimen-mapping-rules",
    response_model=list[SpecimenMappingRuleResponse],
    summary="Get test specimen mapping rules",
)
async def get_specimen_mapping_rules(
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[SpecimenMappingRuleResponse]:
    rules = await SchedulingMetadataService.get_specimen_mapping_rules(
        db=db,
        tenant_id=auth.tenant_id,
    )
    return [SpecimenMappingRuleResponse.model_validate(r) for r in rules]


@metadata_router.get(
    "/overview",
    response_model=SchedulingMetadataOverviewResponse,
    summary="Get consolidated scheduling metadata bundle",
)
async def get_metadata_overview(
    auth: AuthenticatedContext = Depends(
        require_permission(PermissionModule.TEST_SCHEDULING, PermissionAction.VIEW)
    ),
    db: AsyncSession = Depends(get_db_session),
) -> SchedulingMetadataOverviewResponse:
    states = await SchedulingMetadataService.get_states(db=db, tenant_id=auth.tenant_id)
    transitions = await SchedulingMetadataService.get_transitions(db=db, tenant_id=auth.tenant_id)
    priorities = await SchedulingMetadataService.get_priorities(db=db, tenant_id=auth.tenant_id)
    reasons = await SchedulingMetadataService.get_reasons(db=db, tenant_id=auth.tenant_id)
    rules = await SchedulingMetadataService.get_specimen_mapping_rules(
        db=db, tenant_id=auth.tenant_id
    )
    settings = await SchedulingMetadataService.get_settings(db=db, tenant_id=auth.tenant_id)

    return SchedulingMetadataOverviewResponse(
        states=[WorkflowStateResponse.model_validate(s) for s in states],
        transitions=[WorkflowTransitionResponse.model_validate(t) for t in transitions],
        priorities=[PriorityDefinitionResponse.model_validate(p) for p in priorities],
        reasons=[ReasonCatalogueItemResponse.model_validate(r) for r in reasons],
        specimen_mapping_rules=[SpecimenMappingRuleResponse.model_validate(r) for r in rules],
        settings=SchedulingSettingsResponse.model_validate(settings) if settings else None,
    )
