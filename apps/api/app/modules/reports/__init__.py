"""Reports Module - Test Report Generation, Versioning, and Authorized Signatories."""

from app.modules.reports.models import (
    AuthorizedSignatory,
    ReportDeliveryLog,
    ReportSection,
    ReportSignature,
    ReportTemplateSignatory,
    TestReport,
    TestReportVersion,
)
from app.modules.reports.router import router as reports_router
from app.modules.reports.schemas import (
    AuthorizedSignatoryCreate,
    AuthorizedSignatoryResponse,
    ReportAmendRequest,
    ReportGenerationRequest,
    ReportGenerationResponse,
    ReportListResponse,
    ReportReleaseRequest,
    ReportSectionCreate,
    ReportSectionResponse,
    ReportSignatureResponse,
    ReportTemplateCreate,
    ReportTemplateResponse,
    TestReportResponse,
    TestReportVersionResponse,
)
from app.modules.reports.service import ReportGenerationService

__all__ = [
    # Models
    "TestReport",
    "TestReportVersion",
    "ReportSection",
    "AuthorizedSignatory",
    "ReportDeliveryLog",
    "ReportTemplateSignatory",
    "ReportSignature",
    # Service
    "ReportGenerationService",
    # Router
    "reports_router",
    # Schemas
    "ReportGenerationRequest",
    "ReportGenerationResponse",
    "ReportReleaseRequest",
    "ReportAmendRequest",
    "ReportListResponse",
    "TestReportResponse",
    "TestReportVersionResponse",
    "ReportSignatureResponse",
    "AuthorizedSignatoryCreate",
    "AuthorizedSignatoryResponse",
    "ReportTemplateCreate",
    "ReportTemplateResponse",
    "ReportSectionCreate",
    "ReportSectionResponse",
]
