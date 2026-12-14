"""FastAPI Modular Monolith Application Factory.

Initializes configuration, logging, exception handlers, security middleware,
OpenAPI documentation policies, and API version routers.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.v1.health import health_live, health_ready, health_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import RequestCorrelationMiddleware
from app.infrastructure.db.engine import close_engine
from app.infrastructure.redis.client import close_redis_clients
from app.modules.access_control.role_router import access_control_admin_router, roles_router
from app.modules.access_control.router import access_control_router, permissions_router
from app.modules.billing.router import router as billing_router
from app.modules.catalogues.datasheet_router import (
    datasheets_router,
    super_admin_datasheets_router,
)
from app.modules.catalogues.lab_test_router import lab_quote_router, lab_tests_router
from app.modules.catalogues.master_test_router import (
    master_tests_router,
    super_admin_master_tests_router,
)
from app.modules.catalogues.report_template_router import (
    report_templates_router,
    super_admin_report_templates_router,
)
from app.modules.catalogues.standards_router import (
    methods_router,
    standards_router,
    super_admin_methods_router,
    super_admin_standards_router,
)
from app.modules.catalogues.units_router import super_admin_units_router, units_router
from app.modules.common.unified_auth_router import unified_auth_router
from app.modules.configuration.numbering_router import numbering_router
from app.modules.configuration.settings_router import settings_router
from app.modules.customers.portal_router import (
    customer_portal_admin_router,
    customer_portal_public_router,
)
from app.modules.customers.router import customer_router
from app.modules.equipment.calibration_router import calibration_router
from app.modules.equipment.router import equipment_router
from app.modules.formulas.router import formulas_router, super_admin_formulas_router
from app.modules.inward.router import inward_register_router
from app.modules.inward.router import router as inward_router
from app.modules.laboratories.auth_router import lab_auth_router, lab_portal_router
from app.modules.laboratories.router import laboratories_router, lookups_router
from app.modules.licenses.activation_router import activation_router
from app.modules.licenses.router import lab_licenses_router, licenses_router
from app.modules.notifications.router import notifications_router
from app.modules.reports.portal_report_router import customer_report_portal_router
from app.modules.reports.router import router as reports_router
from app.modules.scheduling.job_card_router import job_card_router
from app.modules.scheduling.metadata_router import metadata_router as scheduling_metadata_router
from app.modules.scheduling.sample_handover_router import sample_handover_router
from app.modules.scheduling.schedule_router import schedule_router
from app.modules.scheduling.test_record_router import test_record_router
from app.modules.scheduling.test_request_router import test_request_router
from app.modules.scheduling.workload_router import workload_router
from app.modules.subscriptions.router import payments_router, subscriptions_router
from app.modules.super_admin.audit_router import audit_router
from app.modules.super_admin.dashboard_router import dashboard_router
from app.modules.super_admin.jobs_router import jobs_router
from app.modules.super_admin.lead_router import leads_router
from app.modules.super_admin.master_settings_router import master_settings_router
from app.modules.super_admin.recovery_router import recovery_router
from app.modules.super_admin.router import auth_router
from app.modules.super_admin.user_router import platform_roles_router, platform_users_router
from app.modules.testing_execution.datasheet_router import datasheet_router
from app.modules.testing_execution.equipment_router import (
    equipment_router as testing_equipment_router,
)
from app.modules.testing_execution.metadata_router import router as testing_metadata_router
from app.modules.testing_execution.router import execution_router
from app.modules.users.auth_router import users_auth_router
from app.modules.users.invitation_router import invitations_router
from app.modules.users.section_router import sections_router, user_sections_router
from app.modules.users.security_router import (
    lab_audit_router,
    security_policy_router,
    sessions_router,
)
from app.modules.users.user_router import users_management_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager for startup and shutdown routines."""
    settings: Settings = app.state.settings
    setup_logging(level="DEBUG" if settings.debug else "INFO")

    # Initialize Sentry error telemetry if DSN is configured (disabled when empty)
    sentry_dsn_val = settings.sentry_dsn.get_secret_value().strip()
    if sentry_dsn_val:
        import sentry_sdk

        sentry_sdk.init(
            dsn=sentry_dsn_val,
            environment=settings.sentry_environment or settings.environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            send_default_pii=False,  # Enforce HIPAA zero-PII leak policy
        )

    # Defense-in-depth: Verify production CORS invariants at startup
    if settings.is_production:
        for origin in settings.cors_origins:
            if origin.strip() == "*":
                raise RuntimeError(
                    "Startup aborted: Wildcard '*' CORS origin is forbidden in production."
                )

    yield
    # Clean up database and cache connection pools
    await close_engine()
    await close_redis_clients()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory for FastAPI instance creation."""
    current_settings = settings or get_settings()

    # Configure documentation availability based on environment
    docs_url = "/docs" if current_settings.docs_enabled else None
    redoc_url = "/redoc" if current_settings.docs_enabled else None
    openapi_url = "/openapi.json" if current_settings.docs_enabled else None

    application = FastAPI(
        title=current_settings.app_name,
        version="0.1.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    # Attach settings to application state
    application.state.settings = current_settings

    # 1. Register Centralized Exception Handlers
    register_exception_handlers(application, current_settings)

    # 2. Register Response Compression & Request Correlation Middleware
    application.add_middleware(GZipMiddleware, minimum_size=1024)
    application.add_middleware(RequestCorrelationMiddleware)

    # 3. Register Explicit CORS Middleware
    # In non-production environments, also allow any localhost / 127.0.0.1 port
    # so running the frontend on fallback dev ports (e.g. 3001) never triggers CORS lockouts.
    dev_cors_origin_regex = (
        None if current_settings.is_production else r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=current_settings.cors_origins,
        allow_origin_regex=dev_cors_origin_regex,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # 4. Mount Root Infrastructure Health Probes
    application.add_api_route(
        "/health/live",
        health_live,
        methods=["GET"],
        include_in_schema=False,
    )
    application.add_api_route(
        "/health/ready",
        health_ready,
        methods=["GET"],
        include_in_schema=False,
    )

    # 5. Mount API Version 1 Routers
    application.include_router(health_router, prefix=current_settings.api_v1_prefix)
    application.include_router(unified_auth_router, prefix=current_settings.api_v1_prefix)
    application.include_router(users_auth_router, prefix=current_settings.api_v1_prefix)
    application.include_router(sections_router, prefix=current_settings.api_v1_prefix)
    application.include_router(units_router, prefix=current_settings.api_v1_prefix)
    application.include_router(super_admin_units_router, prefix=current_settings.api_v1_prefix)
    application.include_router(standards_router, prefix=current_settings.api_v1_prefix)
    application.include_router(super_admin_standards_router, prefix=current_settings.api_v1_prefix)
    application.include_router(methods_router, prefix=current_settings.api_v1_prefix)
    application.include_router(super_admin_methods_router, prefix=current_settings.api_v1_prefix)
    application.include_router(master_tests_router, prefix=current_settings.api_v1_prefix)
    application.include_router(
        super_admin_master_tests_router, prefix=current_settings.api_v1_prefix
    )
    application.include_router(lab_tests_router, prefix=current_settings.api_v1_prefix)
    application.include_router(lab_quote_router, prefix=current_settings.api_v1_prefix)
    application.include_router(formulas_router, prefix=current_settings.api_v1_prefix)
    application.include_router(super_admin_formulas_router, prefix=current_settings.api_v1_prefix)
    application.include_router(datasheets_router, prefix=current_settings.api_v1_prefix)
    application.include_router(super_admin_datasheets_router, prefix=current_settings.api_v1_prefix)
    application.include_router(report_templates_router, prefix=current_settings.api_v1_prefix)
    application.include_router(
        super_admin_report_templates_router, prefix=current_settings.api_v1_prefix
    )
    application.include_router(settings_router, prefix=current_settings.api_v1_prefix)
    application.include_router(numbering_router, prefix=current_settings.api_v1_prefix)
    application.include_router(customer_router, prefix=current_settings.api_v1_prefix)
    application.include_router(customer_portal_admin_router, prefix=current_settings.api_v1_prefix)
    application.include_router(customer_portal_public_router, prefix=current_settings.api_v1_prefix)
    application.include_router(
        customer_report_portal_router,
        prefix=f"{current_settings.api_v1_prefix}/customer-portal",
    )
    application.include_router(
        customer_report_portal_router,
        prefix=f"{current_settings.api_v1_prefix}/portal",
        include_in_schema=False,
    )
    application.include_router(inward_router, prefix=current_settings.api_v1_prefix)
    application.include_router(inward_register_router, prefix=current_settings.api_v1_prefix)
    application.include_router(scheduling_metadata_router, prefix=current_settings.api_v1_prefix)
    application.include_router(testing_metadata_router, prefix=current_settings.api_v1_prefix)
    application.include_router(execution_router, prefix=current_settings.api_v1_prefix)
    application.include_router(testing_equipment_router, prefix=current_settings.api_v1_prefix)
    application.include_router(datasheet_router, prefix=current_settings.api_v1_prefix)
    application.include_router(test_request_router, prefix=current_settings.api_v1_prefix)
    application.include_router(test_record_router, prefix=current_settings.api_v1_prefix)
    application.include_router(schedule_router, prefix=current_settings.api_v1_prefix)
    application.include_router(workload_router, prefix=current_settings.api_v1_prefix)
    application.include_router(job_card_router, prefix=current_settings.api_v1_prefix)
    application.include_router(sample_handover_router, prefix=current_settings.api_v1_prefix)
    application.include_router(equipment_router, prefix=current_settings.api_v1_prefix)
    application.include_router(calibration_router, prefix=current_settings.api_v1_prefix)
    application.include_router(user_sections_router, prefix=current_settings.api_v1_prefix)
    application.include_router(users_management_router, prefix=current_settings.api_v1_prefix)
    application.include_router(sessions_router, prefix=current_settings.api_v1_prefix)
    application.include_router(security_policy_router, prefix=current_settings.api_v1_prefix)
    application.include_router(lab_audit_router, prefix=current_settings.api_v1_prefix)
    application.include_router(invitations_router, prefix=current_settings.api_v1_prefix)
    application.include_router(access_control_router, prefix=current_settings.api_v1_prefix)
    application.include_router(access_control_admin_router, prefix=current_settings.api_v1_prefix)
    application.include_router(roles_router, prefix=current_settings.api_v1_prefix)
    application.include_router(permissions_router, prefix=current_settings.api_v1_prefix)
    application.include_router(auth_router, prefix=current_settings.api_v1_prefix)
    application.include_router(laboratories_router, prefix=current_settings.api_v1_prefix)
    application.include_router(lab_licenses_router, prefix=current_settings.api_v1_prefix)
    application.include_router(licenses_router, prefix=current_settings.api_v1_prefix)
    application.include_router(lookups_router, prefix=current_settings.api_v1_prefix)
    application.include_router(subscriptions_router, prefix=current_settings.api_v1_prefix)
    application.include_router(payments_router, prefix=current_settings.api_v1_prefix)
    application.include_router(platform_users_router, prefix=current_settings.api_v1_prefix)
    application.include_router(platform_roles_router, prefix=current_settings.api_v1_prefix)
    application.include_router(leads_router, prefix=current_settings.api_v1_prefix)
    application.include_router(master_settings_router, prefix=current_settings.api_v1_prefix)
    application.include_router(recovery_router, prefix=current_settings.api_v1_prefix)
    application.include_router(audit_router, prefix=current_settings.api_v1_prefix)
    application.include_router(dashboard_router, prefix=current_settings.api_v1_prefix)
    application.include_router(jobs_router, prefix=current_settings.api_v1_prefix)
    application.include_router(activation_router, prefix=f"{current_settings.api_v1_prefix}/lab")
    application.include_router(lab_auth_router, prefix=f"{current_settings.api_v1_prefix}/lab")
    application.include_router(lab_portal_router, prefix=f"{current_settings.api_v1_prefix}/lab")
    application.include_router(reports_router, prefix=f"{current_settings.api_v1_prefix}/lab")
    application.include_router(reports_router, prefix=current_settings.api_v1_prefix)
    application.include_router(notifications_router, prefix=current_settings.api_v1_prefix)
    application.include_router(
        notifications_router,
        prefix=f"{current_settings.api_v1_prefix}/lab",
        include_in_schema=False,
    )
    application.include_router(billing_router, prefix=f"{current_settings.api_v1_prefix}/lab")
    application.include_router(
        billing_router, prefix=current_settings.api_v1_prefix, include_in_schema=False
    )

    return application


# Default entry point application instance
app = create_app()
