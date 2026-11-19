"""Pydantic v2 Schemas for Roles, Custom Role Builder, and Access Control Management."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.modules.access_control.schemas import PermissionCatalogueItem


class RoleResponse(BaseModel):
    """Public summary representation of a laboratory role or system template."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    name: str
    code: str
    description: str | None = None
    is_system_template: bool
    is_active: bool
    can_approve_work: bool
    can_access_sensitive: bool
    members_count: int = 0
    permissions_count: int = 0
    permissions: list[PermissionCatalogueItem] = Field(default_factory=list)


class RoleListResponse(BaseModel):
    """Response containing list of available laboratory and template roles."""

    roles: list[RoleResponse]
    total: int


class RoleDetailResponse(RoleResponse):
    """Detailed role representation including its active permission catalogue."""

    pass


class CreateRoleRequest(BaseModel):
    """Payload for creating a custom laboratory role."""

    name: str = Field(..., min_length=2, max_length=100, description="Display role name")
    code: str | None = Field(
        default=None, max_length=50, description="Optional custom alphanumeric code"
    )
    description: str | None = Field(default=None, max_length=255)
    can_approve_work: bool = Field(
        default=False, description="Whether role has technical sign-off privilege"
    )
    can_access_sensitive: bool = Field(
        default=False, description="Whether role can view restricted/sensitive data"
    )
    permission_ids: list[uuid.UUID] = Field(
        default_factory=list, description="Initial list of granted permission IDs"
    )


class UpdateRoleRequest(BaseModel):
    """Payload for updating role metadata."""

    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    can_approve_work: bool | None = None
    can_access_sensitive: bool | None = None
    is_active: bool | None = None


class UpdateRolePermissionsRequest(BaseModel):
    """Payload for updating permission matrix of an existing role."""

    permission_ids: list[uuid.UUID] = Field(
        ..., description="Complete set of permission IDs assigned to role"
    )
    reason: str = Field(
        default="Administrative role permission update", min_length=3, max_length=255
    )


class CloneRoleRequest(BaseModel):
    """Payload for cloning an existing template or custom role into a new tenant role."""

    name: str = Field(..., min_length=2, max_length=100, description="New role display name")
    code: str | None = Field(default=None, max_length=50, description="Optional new machine code")
    description: str | None = Field(default=None, max_length=255)


class ModuleAccessOverviewItem(BaseModel):
    """Module-level capability summary across laboratory roles."""

    module: str
    actions: list[str]
    roles: list[dict[str, Any]] = Field(description="Role summaries with action grant states")


class ModuleAccessOverviewResponse(BaseModel):
    """Matrix overview of module privileges across roles."""

    modules: list[ModuleAccessOverviewItem]


class BulkModuleAccessRequest(BaseModel):
    """Payload for enabling or disabling all actions of a module for a role."""

    role_id: uuid.UUID
    module: str
    enabled: bool
    scope: str = Field(
        default="own",
        description="Target scope boundary when enabling: own, assigned, section, all",
    )
    reason: str = Field(default="Bulk module access toggle", min_length=3, max_length=255)
