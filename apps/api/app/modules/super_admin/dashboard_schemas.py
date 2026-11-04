"""Pydantic V2 Schemas for Super Admin Dashboard Aggregates & Observability."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RecentActivityItem(BaseModel):
    """Normalized recent platform activity entry."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(description="Unique identifier for the activity record")
    action: str = Field(description="Action verb or event type")
    description: str = Field(description="Human-readable event summary")
    created_at: datetime = Field(description="Timestamp when event occurred (UTC)")
    actor_type: str = Field(
        default="SYSTEM", description="Actor category (SUPER_ADMIN, SYSTEM, LAB_USER)"
    )
    laboratory_name: str | None = Field(
        default=None, description="Associated laboratory name if applicable"
    )
    metadata: dict[str, Any] | None = Field(default=None, description="Supplementary event context")


class SuperAdminDashboardResponse(BaseModel):
    """Aggregate platform health, business metrics, and recent activity for Super Admin dashboard."""

    model_config = ConfigDict(from_attributes=True)

    total_laboratories: int = Field(
        ge=0, description="Total count of registered laboratories across all states"
    )
    active_licenses: int = Field(ge=0, description="Count of redeemed/active laboratory licenses")
    expiring_soon: int = Field(
        ge=0, description="Count of active subscriptions expiring within the next 30 days"
    )
    payments_pending_count: int = Field(
        ge=0, description="Count of unverified/pending payment transactions"
    )
    outstanding_amount: str = Field(
        description="Decimal formatted total outstanding or pending financial balance (e.g. '0.00')"
    )
    recent_activity: list[RecentActivityItem] = Field(
        default_factory=list, description="Latest platform operational and lifecycle events"
    )
    cached_at: datetime = Field(
        description="Timestamp when these aggregate metrics were computed (UTC)"
    )
