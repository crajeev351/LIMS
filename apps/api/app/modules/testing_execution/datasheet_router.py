"""FastAPI Router for Module 7 Part L7.3: Dynamic Datasheet Engine & Autosave Drafts.

Endpoints:
- GET  /api/v1/lab/datasheets/{datasheet_id}/render: Pinned template schema + observation draft + ETag
- POST /api/v1/lab/datasheets/{datasheet_id}/draft: Autosave draft observations with optimistic locking
- GET  /api/v1/lab/datasheets/{datasheet_id}/history: Field-level mutation audit trail
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.core.exceptions import ForbiddenError
from app.modules.testing_execution.calculation_schemas import (
    CalculationTriggerRequest,
    DatasheetCalculationResponse,
    DatasheetValidationResponse,
)
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    DatasheetFieldHistoryResponse,
    DatasheetRenderSchemaResponse,
)
from app.modules.testing_execution.datasheet_service import DatasheetService
from app.modules.testing_execution.service import ExecutionService
from app.modules.testing_execution.submission_schemas import (
    DatasheetApproveRequest,
    DatasheetRecordVersionResponse,
    DatasheetReopenRequest,
    DatasheetReturnRequest,
    DatasheetSubmitRequest,
    QualityVerificationRequest,
    QualityVerificationResponse,
    RetestInitiationRequest,
    RetestInitiationResponse,
    ReviewDatasheetDetailResponse,
    ReviewQueueResponse,
    ReviewStage,
    TechnicalReviewDecisionRequest,
    TechnicalReviewDecisionResponse,
    TestReportApprovalResponse,
    VersionDiffResponse,
)
from app.modules.testing_execution.submission_service import SubmissionService

__test__ = False

datasheet_router = APIRouter(
    prefix="/lab/datasheets",
    tags=["Datasheet Engine (Module 7)"],
)


@datasheet_router.get(
    "/module8/review-queue",
    response_model=ReviewQueueResponse,
    summary="Module 8 Integration: Review Queue (Technical Review / Quality Verification)",
)
async def get_module8_review_queue(
    page: int = 1,
    page_size: int = 20,
    section_id: uuid.UUID | None = None,
    status: str | None = None,
    stage: ReviewStage | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ReviewQueueResponse:
    """Returns datasheets for Technical Review or Quality Verification queue.

    - TECHNICAL_REVIEW: Shows datasheets in SUBMITTED status (awaiting technical review)
    - QUALITY_VERIFICATION: Shows datasheets in APPROVED status (awaiting quality verification)

    Role-based filtering:
    - Technical Reviewer: Can access TECHNICAL_REVIEW stage
    - Quality Manager / Lab Admin: Can access QUALITY_VERIFICATION stage
    """
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Technical Managers, Quality Managers, Section Heads, or Lab Administrators can access the Review Queue."
        )

    # Role-based stage enforcement
    if stage:
        user_role = await ExecutionService.get_user_role(db, tenant_id, user_id)
        if stage == ReviewStage.TECHNICAL_REVIEW and user_role not in (
            "technical_manager",
            "section_head",
            "lab_admin",
        ):
            raise ForbiddenError(
                "Technical Review queue is restricted to Technical Managers, Section Heads, and Lab Administrators."
            )
        if stage == ReviewStage.QUALITY_VERIFICATION and user_role not in (
            "quality_manager",
            "lab_admin",
        ):
            raise ForbiddenError(
                "Quality Verification queue is restricted to Quality Managers and Lab Administrators."
            )

    return await SubmissionService.get_review_queue(
        db=db,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        section_id=section_id,
        status_filter=status,
        stage=stage.value if stage else None,
    )


@datasheet_router.get(
    "/{datasheet_id}/review-detail",
    response_model=ReviewDatasheetDetailResponse,
    summary="Inspect Submitted or Approved Datasheet Details for Technical Manager / Admin",
)
async def get_review_datasheet_detail(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ReviewDatasheetDetailResponse:
    """Returns full entered parameter values, AST calculations, observations, and audit timeline for inspection."""
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Technical Managers, Quality Managers, Section Heads, or Lab Administrators can inspect review datasheets."
        )
    return await SubmissionService.get_review_datasheet_detail(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )


@datasheet_router.get(
    "/by-execution/{execution_id}",
    response_model=DatasheetRenderSchemaResponse,
    summary="Get Dynamic Datasheet by Execution ID",
)
async def get_datasheet_by_execution(
    execution_id: uuid.UUID,
    response: Response,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> DatasheetRenderSchemaResponse:
    """Retrieves dynamic datasheet schema and active draft for an execution."""
    result = await DatasheetService.get_datasheet_render_schema_by_execution(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )
    response.headers["ETag"] = f'W/"{result.version}"'
    return result


@datasheet_router.get(
    "/{datasheet_id}",
    response_model=DatasheetRenderSchemaResponse,
    summary="Get Dynamic Datasheet by Datasheet ID",
)
@datasheet_router.get(
    "/{datasheet_id}/render",
    response_model=DatasheetRenderSchemaResponse,
    summary="Get Dynamic Datasheet Rendering Schema & Active Draft",
)
async def get_datasheet_render(
    datasheet_id: uuid.UUID,
    response: Response,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> DatasheetRenderSchemaResponse:
    """Returns dynamic layout parameters, pinned template metadata, and active draft values with ETag."""
    result = await DatasheetService.get_datasheet_render_schema(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )
    response.headers["ETag"] = f'W/"{result.version}"'
    return result


@datasheet_router.post(
    "/{datasheet_id}/draft",
    response_model=DatasheetRenderSchemaResponse,
    summary="Autosave Datasheet Draft Observations",
)
async def save_datasheet_draft(
    datasheet_id: uuid.UUID,
    payload: DatasheetDraftSaveRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetRenderSchemaResponse:
    """Autosaves draft field values and tabular observations with optimistic concurrency control."""
    result = await DatasheetService.save_draft(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )
    response.headers["ETag"] = f'W/"{result.version}"'
    return result


@datasheet_router.get(
    "/{datasheet_id}/history",
    response_model=list[DatasheetFieldHistoryResponse],
    summary="Get Field Modification Audit History",
)
async def get_datasheet_field_history(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[DatasheetFieldHistoryResponse]:
    """Returns complete field modification audit trail documenting all changes, timestamps, and authors."""
    return await DatasheetService.get_field_history(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )


@datasheet_router.post(
    "/{datasheet_id}/calculate",
    response_model=DatasheetCalculationResponse,
    summary="Execute Pinned Formula AST Evaluation on Datasheet Observations",
)
async def calculate_datasheet(
    datasheet_id: uuid.UUID,
    payload: CalculationTriggerRequest | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetCalculationResponse:
    """Executes safe mathematical evaluation with arbitrary-precision Decimal arithmetic and records calculation ledger."""
    return await CalculationService.calculate_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )


@datasheet_router.post(
    "/{datasheet_id}/validate",
    response_model=DatasheetValidationResponse,
    summary="Execute Full Pre-Submission Validation Matrix",
)
async def validate_datasheet(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetValidationResponse:
    """Validates required observations, numeric ranges, and calculated outcomes against laboratory quality policies."""
    return await CalculationService.validate_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
    )


@datasheet_router.post(
    "/{datasheet_id}/submit",
    response_model=DatasheetRecordVersionResponse,
    summary="Submit Completed Datasheet for Technical Review",
)
async def submit_datasheet(
    datasheet_id: uuid.UUID,
    payload: DatasheetSubmitRequest | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetRecordVersionResponse:
    """Locks datasheet, captures immutable revision snapshot, and transitions to SUBMITTED state."""
    return await SubmissionService.submit_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )


@datasheet_router.post(
    "/{datasheet_id}/approve",
    summary="Technical Manager / Admin Approves Submitted Datasheet (Ready for Report)",
)
async def approve_datasheet(
    datasheet_id: uuid.UUID,
    payload: DatasheetApproveRequest | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """Technical Manager / Quality Manager / Section Head accepts submitted datasheet and forwards to Lab Admin Ready-for-Report queue."""
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Technical Managers, Quality Managers, Section Heads, or Lab Administrators can approve datasheets."
        )
    result = await SubmissionService.approve_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
        is_supervisor=is_sup,
    )
    await db.commit()
    return result


@datasheet_router.post(
    "/{datasheet_id}/decision",
    response_model=TechnicalReviewDecisionResponse,
    summary="Technical Review Decision: Approve, Return for Correction, or Request Clarification",
)
async def technical_review_decision(
    datasheet_id: uuid.UUID,
    payload: TechnicalReviewDecisionRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TechnicalReviewDecisionResponse:
    """Technical Reviewer decision on submitted datasheet.

    - APPROVE: Locks datasheet and moves to APPROVED (ready for Quality Verification)
    - RETURN_FOR_CORRECTION: Unlocks datasheet, increments version, returns to technician workbench
    - REQUEST_CLARIFICATION: Keeps datasheet locked, marks status for clarification

    Enforces segregation of duties: reviewer cannot be the original submitter.
    """
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Technical Managers, Section Heads, or Lab Administrators can perform technical review decisions."
        )

    # Role-based check: only technical managers, section heads, lab admins can do technical review
    user_role = await ExecutionService.get_user_role(db, tenant_id, user_id)
    if user_role not in ("technical_manager", "section_head", "lab_admin"):
        raise ForbiddenError(
            "Technical Review is restricted to Technical Managers, Section Heads, and Lab Administrators."
        )

    result = await SubmissionService.technical_review_decision(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
        is_supervisor=is_sup,
    )
    await db.commit()
    return result


@datasheet_router.post(
    "/{datasheet_id}/return",
    summary="Return Submitted Datasheet for Correction",
)
async def return_datasheet_for_correction(
    datasheet_id: uuid.UUID,
    payload: DatasheetReturnRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """Unlocks datasheet, increments revision number, and returns to technician workbench with feedback."""
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError(
            "Only Technical Managers, Quality Managers, Section Heads, or Lab Administrators can return datasheets."
        )
    return await SubmissionService.return_for_correction(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
        is_supervisor=is_sup,
    )


@datasheet_router.post(
    "/{datasheet_id}/reopen",
    summary="Reopen Approved / Submitted Datasheet",
)
async def reopen_datasheet(
    datasheet_id: uuid.UUID,
    payload: DatasheetReopenRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """Authorized supervisor reopens datasheet, unlocking it for amendment and incrementing version number."""
    is_sup = await ExecutionService.is_user_supervisor_or_admin(db, tenant_id, user_id)
    if not is_sup:
        raise ForbiddenError("Only supervisors or authorized reviewers can reopen datasheets.")
    return await SubmissionService.reopen_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
        is_supervisor=is_sup,
    )


@datasheet_router.post(
    "/{datasheet_id}/retest",
    response_model=RetestInitiationResponse,
    summary="Initiate Full Test Retest for Non-Conformance",
)
async def initiate_retest(
    datasheet_id: uuid.UUID,
    payload: RetestInitiationRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> RetestInitiationResponse:
    """Spawns child TestRecord with retest suffix and links it to original test in TestRetestRecord."""
    return await SubmissionService.initiate_retest(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )


@datasheet_router.get(
    "/{datasheet_id}/versions",
    response_model=list[DatasheetRecordVersionResponse],
    summary="List Immutable Historical Datasheet Versions",
)
async def list_datasheet_versions(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[DatasheetRecordVersionResponse]:
    """Lists all immutable snapshots across versions for the given datasheet."""
    return await SubmissionService.get_datasheet_versions(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )


@datasheet_router.get(
    "/{datasheet_id}/versions/{version_number}",
    response_model=DatasheetRecordVersionResponse,
    summary="Get Specific Historical Revision Snapshot",
)
async def get_datasheet_version_snapshot(
    datasheet_id: uuid.UUID,
    version_number: int,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> DatasheetRecordVersionResponse:
    """Retrieves full snapshot data of a specific version."""
    return await SubmissionService.get_version_snapshot(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        version_number=version_number,
    )


@datasheet_router.get(
    "/{datasheet_id}/versions/{version_a}/compare/{version_b}",
    response_model=VersionDiffResponse,
    summary="L8.4 Compare Two Datasheet Versions - Side-by-Side Diff",
)
async def compare_datasheet_versions(
    datasheet_id: uuid.UUID,
    version_a: int,
    version_b: int,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> VersionDiffResponse:
    """Compare two datasheet versions and return a structured diff.

    **Use Cases:**
    - Quality Manager verifies changes between versions after Return for Correction
    - Technical Reviewer compares current vs. previous submission
    - Audit trail: what changed between version N and N+1

    **Comparison includes:**
    - field_values_snapshot: Parameter values, units, calculated flags, out-of-range status
    - observations_snapshot: Specimen observations, tabular data
    - calculations_snapshot: Formula inputs, outputs, rounding, calculation status
    - validation_snapshot: Validation errors, warnings, out-of-range action

    **Response Structure:**
    - Each diff category contains added, removed, and modified arrays
    - Each FieldDiff includes field_path (dot notation), human-readable name, values, diff_type, severity
    - Summary counts for quick overview

    **Permissions:** Lab technicians, supervisors, and admins can access.
    """
    return await SubmissionService.compare_versions(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        version_a=version_a,
        version_b=version_b,
    )


# ============================================================================
# L8.3 Quality Manager Verification Endpoints
# ============================================================================


@datasheet_router.post(
    "/{datasheet_id}/verify",
    response_model=QualityVerificationResponse,
    summary="L8.3 Quality Manager Verifies Tech Review Approval for Test Report Generation",
)
async def verify_datasheet(
    datasheet_id: uuid.UUID,
    payload: QualityVerificationRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> QualityVerificationResponse:
    """Quality Manager verifies technical review outcome and approves datasheet for test report generation.

    **Status Flow:** APPROVED → QUALITY_VERIFIED

    **Segregation of Duties:**
    - Verifier ≠ submitter
    - Verifier ≠ technical reviewer

    **Compliance:** ISO 17025 immutable snapshot archiving, audit trail recording.
    """
    # Check user role for quality verification authorization
    user_role = await ExecutionService.get_user_role(db, tenant_id, user_id)
    if user_role not in ("quality_manager", "technical_manager", "lab_admin"):
        raise ForbiddenError(
            "Only Quality Managers, Technical Managers, or Lab Administrators can verify datasheets for test report generation."
        )

    result = await SubmissionService.verify_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )
    await db.commit()
    return result


@datasheet_router.get(
    "/{datasheet_id}/test-report-approval",
    response_model=TestReportApprovalResponse,
    summary="L8.3 Check Test Report Approval Status for Datasheet",
)
async def get_test_report_approval(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> TestReportApprovalResponse:
    """Check if a datasheet has been quality-verified and is ready for test report generation.

    Returns test report readiness status, approval timestamp, and approving Quality Manager info.
    """
    return await SubmissionService.get_test_report_approval(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )
