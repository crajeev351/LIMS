"""Pydantic v2 Schemas for Access Control and Permissions Presentation."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EffectivePermissionsResponse(BaseModel):
    """Effective permissions schema returned to the frontend for UI element rendering."""

    membership_id: uuid.UUID
    tenant_id: uuid.UUID
    permission_version: int
    is_admin: bool
    modules: dict[str, dict[str, dict[str, Any]]] = Field(
        description="Module -> Action -> {granted, scope, flags}"
    )
    flags: dict[str, bool] = Field(description="High-level operational capability flags")
    assigned_sections: list[str] = Field(description="UUIDs of assigned technical sections")


class PermissionCatalogueItem(BaseModel):
    """System-defined granular permission specification."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    module: str
    action: str
    scope: str
    code: str
    name: str
    description: str | None = None
    is_active: bool


class PermissionCatalogueResponse(BaseModel):
    """Response containing platform-level permission catalogue."""

    permissions: list[PermissionCatalogueItem]
    total: int
