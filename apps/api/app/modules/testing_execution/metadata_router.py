"""FastAPI router for Module 7 Dynamic Testing Metadata and Workflow Definitions."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.testing_execution.metadata_schemas import TestingMetadataOverviewResponse
from app.modules.testing_execution.metadata_service import TestingMetadataService
from app.modules.users.dependencies import AuthenticatedContext, get_current_authenticated_context

router = APIRouter(prefix="/lab/testing/metadata", tags=["Module 7 - Testing Metadata"])


@router.get(
    "/overview",
    response_model=TestingMetadataOverviewResponse,
    summary="Get consolidated metadata for laboratory testing execution and datasheets",
)
async def get_testing_metadata_overview(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> TestingMetadataOverviewResponse:
    """Returns dynamic workflow states, transitions, reason catalogue, and execution policies."""
    return await TestingMetadataService.get_overview(db=db, tenant_id=context.tenant_id)
