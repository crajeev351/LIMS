"""FastAPI HTTP & WebSocket Router for L8.12 Notification & Escalation Pipeline."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id as get_tenant_id
from app.common.deps import get_current_user_id, get_db
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.notifications.escalation_schemas import (
    EscalationLogListResponse,
    MarkNotificationsReadResponse,
    NotificationEscalationMetadataResponse,
    NotificationEscalationRulesResponse,
    NotificationListResponse,
    RunEscalationSweepResponse,
    UpdateNotificationEscalationRulesRequest,
)
from app.modules.notifications.escalation_service import (
    NotificationEscalationService,
    ws_broker,
)

notifications_router = APIRouter(
    prefix="/notifications",
    tags=["Notifications & SLA Escalation"],
)


@notifications_router.get(
    "/metadata/options",
    response_model=NotificationEscalationMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Notification Events, Channels, Severities & SLA Metadata Options",
)
async def get_notification_metadata_options(
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> NotificationEscalationMetadataResponse:
    """Return dynamic L8.12 configuration options from module8_notification_escalation_config.json."""
    return NotificationEscalationService.get_metadata_options()


@notifications_router.get(
    "/escalation-rules",
    response_model=NotificationEscalationRulesResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory SLA Escalation Rules",
)
async def get_escalation_rules(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> NotificationEscalationRulesResponse:
    """Return effective SLA turnaround thresholds and channel toggles for this laboratory."""
    return await NotificationEscalationService.get_tenant_sla_rules(db=db, tenant_id=tenant_id)


@notifications_router.put(
    "/escalation-rules",
    response_model=NotificationEscalationRulesResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory SLA Escalation Rules",
)
async def update_escalation_rules(
    payload: UpdateNotificationEscalationRulesRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> NotificationEscalationRulesResponse:
    """Update SLA thresholds (24h review / 48h verification / 72h release) with audit logging."""
    result = await NotificationEscalationService.update_tenant_sla_rules(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        payload=payload,
    )
    await db.commit()
    return result


@notifications_router.get(
    "/escalations",
    response_model=EscalationLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List SLA Escalation Audit Logs",
)
async def list_escalation_logs(
    rule_code: str | None = Query(None),
    is_resolved: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> EscalationLogListResponse:
    """List tiered SLA breach escalations for this laboratory."""
    return await NotificationEscalationService.list_escalation_logs(
        db=db,
        tenant_id=tenant_id,
        rule_code=rule_code,
        is_resolved=is_resolved,
        page=page,
        page_size=page_size,
    )


@notifications_router.post(
    "/escalations/run",
    response_model=RunEscalationSweepResponse,
    status_code=status.HTTP_200_OK,
    summary="Run Overdue SLA Escalation Check Now",
)
async def trigger_escalation_sweep(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.APPROVE.value)
    ),
) -> RunEscalationSweepResponse:
    """Immediately scan overdue reviews, quality verifications, and pending releases."""
    res = await NotificationEscalationService.check_and_escalate_overdue_workflows(
        db=db,
        tenant_id=tenant_id,
        triggered_by_user_id=user_id,
    )
    await db.commit()
    return res


@notifications_router.get(
    "",
    response_model=NotificationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List In-App Notifications",
)
async def list_notifications(
    unread_only: bool = Query(False),
    severity: str | None = Query(None),
    event_code: str | None = Query(None),
    include_all_tenant: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> NotificationListResponse:
    """List paginated in-app alerts and live unread count for the authenticated staff member."""
    return await NotificationEscalationService.list_user_notifications(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        unread_only=unread_only,
        severity=severity,
        event_code=event_code,
        include_all_tenant=include_all_tenant,
        page=page,
        page_size=page_size,
    )


@notifications_router.post(
    "/mark-all-read",
    response_model=MarkNotificationsReadResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark All Unread Notifications as Read",
)
async def mark_all_notifications_read(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> MarkNotificationsReadResponse:
    res = await NotificationEscalationService.mark_all_notifications_read(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    await db.commit()
    return res


@notifications_router.post(
    "/{notification_id}/read",
    response_model=MarkNotificationsReadResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark Notification as Read",
)
async def mark_notification_read(
    notification_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.REPORTS.value, PermissionAction.VIEW.value)
    ),
) -> MarkNotificationsReadResponse:
    res = await NotificationEscalationService.mark_notification_read(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        notification_id=notification_id,
    )
    await db.commit()
    return res


@notifications_router.websocket("/ws")
async def notifications_websocket(
    websocket: WebSocket,
    token: str = Query(...),
) -> None:
    """Real-time authenticated WebSocket stream pushing workflow & SLA notifications."""
    try:
        claims = get_jwt_service().decode_access_token(
            token,
            expected_audience=AUDIENCE_LAB,
        )
        user_id = uuid.UUID(str(claims["sub"]))
        tenant_id = uuid.UUID(str(claims.get("tid") or claims["tenant_id"]))
    except Exception:
        await websocket.close(code=1008)
        return

    await ws_broker.connect(websocket, tenant_id, user_id)
    try:
        await websocket.send_json({"type": "connected", "tenant_id": str(tenant_id)})
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        ws_broker.disconnect(websocket, tenant_id, user_id)
    except Exception:
        ws_broker.disconnect(websocket, tenant_id, user_id)
