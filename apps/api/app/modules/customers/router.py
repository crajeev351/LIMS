"""FastAPI HTTP Router for Customer Management, Master Options, and Duplicate Scoring."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.customers.models import CustomerActivityLog
from app.modules.customers.schemas import (
    CustomerActivityLogResponse,
    CustomerCreateRequest,
    CustomerDuplicateCheckRequest,
    CustomerDuplicateCheckResponse,
    CustomerListResponse,
    CustomerResponse,
    CustomerUpdateRequest,
)
from app.modules.customers.service import CustomerService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

customer_router = APIRouter(prefix="/lab/customers", tags=["Laboratory Customer Management"])


@customer_router.get(
    "/master-data",
    status_code=status.HTTP_200_OK,
    summary="Get Dynamic Master Dropdown Data",
)
async def get_master_data(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> dict[str, list]:
    """Provides customer types, categories, and payment terms for UI selectors."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.get_master_data(db, context.tenant_id)


@customer_router.post(
    "/check-duplicate",
    response_model=CustomerDuplicateCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Check Duplicate Risk Score",
)
async def check_duplicate(
    payload: CustomerDuplicateCheckRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerDuplicateCheckResponse:
    """Evaluates duplicate match score against existing customer database records."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.check_duplicate(db, context.tenant_id, payload)


@customer_router.get(
    "",
    response_model=CustomerListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Customer Accounts",
)
async def list_customers(
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    customer_type: str | None = Query(default=None),
    category: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerListResponse:
    """Lists customers with filtering, full-text / blind-index searching, and pagination."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.list_customers(
        db=db,
        tenant_id=context.tenant_id,
        search=search,
        status=status,
        customer_type=customer_type,
        category=category,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@customer_router.post(
    "",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Customer Account",
)
async def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value)
    ),
) -> CustomerResponse:
    """Registers a new customer account with encryption, blind indexing, and duplicate prevention."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.create_customer(
            db=db,
            tenant_id=context.tenant_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@customer_router.get(
    "/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Details",
)
async def get_customer(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerResponse:
    """Retrieves full customer profile including contacts and addresses."""
    await set_tenant_context(db, context.tenant_id)
    # Check if user has permission to view sensitive data unmasked
    can_view_sensitive = context.has_permission("customers:view_sensitive") or context.has_permission("Customers:view:all")
    try:
        return await CustomerService.get_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            can_view_sensitive=can_view_sensitive,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@customer_router.put(
    "/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Customer Account",
)
async def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> CustomerResponse:
    """Modifies customer attributes and re-encrypts sensitive values if changed."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.update_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@customer_router.delete(
    "/{customer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate Customer Account",
)
async def deactivate_customer(
    customer_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.DELETE.value)
    ),
) -> None:
    """Soft-deactivates customer profile (blocks new inward creations; preserves historical data)."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        await CustomerService.deactivate_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@customer_router.post(
    "/{customer_id}/reactivate",
    status_code=status.HTTP_200_OK,
    summary="Reactivate Customer Account",
)
async def reactivate_customer(
    customer_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    """Reactivates a suspended customer account."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        await CustomerService.reactivate_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
        return {"status": "SUCCESS", "message": "Customer account reactivated successfully."}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@customer_router.get(
    "/{customer_id}/activity-logs",
    response_model=list[CustomerActivityLogResponse],
    status_code=status.HTTP_200_OK,
    summary="Get Customer Activity Audit Logs",
)
async def get_activity_logs(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerActivityLogResponse]:
    """Retrieves full audit log history for a specific customer."""
    await set_tenant_context(db, context.tenant_id)
    stmt = (
        select(CustomerActivityLog)
        .where(
            CustomerActivityLog.tenant_id == context.tenant_id,
            CustomerActivityLog.customer_id == customer_id,
        )
        .order_by(CustomerActivityLog.created_at.desc())
    )
    res = await db.execute(stmt)
    logs = res.scalars().all()
    return [CustomerActivityLogResponse.model_validate(log) for log in logs]
