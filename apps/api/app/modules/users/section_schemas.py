"""Pydantic v2 validation schemas for Laboratory Sections and Departmental Multi-Section Governance."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SectionAccessRules(BaseModel):
    """Structured section-level operational access constraints."""

    model_config = ConfigDict(extra="ignore")

    allowed_sub_disciplines: list[str] = Field(
        default_factory=list,
        description="List of specialized sub-disciplines permitted under this section",
    )
    require_two_person_verification: bool = Field(
        default=False,
        description="Requires dual authorization for test result approvals in this section",
    )
    auto_assign_samples: bool = Field(
        default=True,
        description="Whether newly accessioned samples in this section auto-queue to assigned technicians",
    )
    ip_allowlist: list[str] = Field(
        default_factory=list,
        description="Optional CIDR / IP restrictions for sensitive test benches",
    )
    custom_properties: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional section-specific metadata and operational flags",
    )


class CreateSectionRequest(BaseModel):
    """Payload to create a new operational section within a laboratory."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Display name of the section (e.g. 'Soil Testing', 'Building Materials')",
    )
    code: str = Field(
        ...,
        min_length=2,
        max_length=50,
        pattern=r"^[A-Z0-9_-]+$",
        description="Machine-readable unique section code (uppercase, digits, hyphens, underscores)",
    )
    description: str | None = Field(
        default=None,
        max_length=255,
        description="Detailed description of testing scope",
    )
    section_manager_id: uuid.UUID | None = Field(
        default=None,
        description="Optional employee profile ID of the designated Section Manager",
    )
    manager_membership_id: uuid.UUID | None = Field(
        default=None,
        description="Optional employee membership ID of the designated Section Manager",
    )
    access_rules: SectionAccessRules | None = Field(
        default=None,
        description="Section-specific operational and security rules",
    )
    numbering_prefix: str | None = Field(
        default=None,
        max_length=20,
        description="Optional custom numbering prefix for this section",
    )


class UpdateSectionRequest(BaseModel):
    """Payload to update an existing laboratory operational section."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        description="Updated display name",
    )
    code: str | None = Field(
        default=None,
        description="Section code (immutable; accepted and ignored)",
    )
    description: str | None = Field(
        default=None,
        max_length=255,
        description="Updated description",
    )
    section_manager_id: uuid.UUID | None = Field(
        default=None,
        description="Assigned section manager employee profile ID (or None to unassign)",
    )
    manager_membership_id: uuid.UUID | None = Field(
        default=None,
        description="Assigned section manager membership ID (or None to unassign)",
    )
    is_active: bool | None = Field(
        default=None,
        description="Operational status (deactivated sections preserve history)",
    )
    access_rules: SectionAccessRules | None = Field(
        default=None,
        description="Updated section access rules",
    )
    numbering_prefix: str | None = Field(
        default=None,
        max_length=20,
        description="Updated numbering prefix",
    )


class SectionMemberSummary(BaseModel):
    """Summary of an employee assigned to an operational section."""

    model_config = ConfigDict(from_attributes=True)

    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    employee_id: str | None = None
    designation: str | None = None
    role_names: list[str] = Field(default_factory=list)
    assigned_at: datetime


class SectionResponse(BaseModel):
    """Summary of a laboratory section."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    laboratory_id: uuid.UUID
    name: str
    code: str
    description: str | None = None
    numbering_prefix: str | None = None
    section_manager_id: uuid.UUID | None = None
    section_manager_name: str | None = None
    manager_membership_id: uuid.UUID | None = None
    manager_name: str | None = None
    is_active: bool
    access_rules: dict[str, Any] | None = None
    assigned_user_count: int = 0
    member_count: int = 0
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def sync_alias_fields(self) -> "SectionResponse":
        if self.manager_name is None:
            self.manager_name = self.section_manager_name
        if self.section_manager_name is None:
            self.section_manager_name = self.manager_name
        if self.manager_membership_id is None:
            self.manager_membership_id = self.section_manager_id
        if self.member_count == 0 and self.assigned_user_count > 0:
            self.member_count = self.assigned_user_count
        if self.assigned_user_count == 0 and self.member_count > 0:
            self.assigned_user_count = self.member_count
        return self


class SectionDetailResponse(SectionResponse):
    """Detailed section representation including current active members."""

    assigned_members: list[SectionMemberSummary] = Field(default_factory=list)


class AssignSectionUsersRequest(BaseModel):
    """Payload to reconcile members assigned to a section."""

    model_config = ConfigDict(extra="forbid")

    membership_ids: list[uuid.UUID] = Field(
        ...,
        description="Complete list of tenant membership IDs assigned to this section",
    )


class AssignUserSectionsRequest(BaseModel):
    """Payload to reconcile sections assigned to an employee membership."""

    model_config = ConfigDict(extra="forbid")

    section_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="List of section IDs to assign to this member",
    )
    assign_all_technical_sections: bool = Field(
        default=False,
        description="Helper flag to assign all active operational sections (e.g. for Technical Manager)",
    )


class UserSectionsResponse(BaseModel):
    """Listing of sections currently assigned to a user membership."""

    model_config = ConfigDict(from_attributes=True)

    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    sections: list[SectionResponse]


class AssignSectionManagerRequest(BaseModel):
    """Payload to assign or update the designated manager of a laboratory section."""

    model_config = ConfigDict(extra="ignore")

    manager_membership_id: uuid.UUID | None = Field(
        default=None,
        description="Tenant membership ID of designated section manager (or None to unassign)",
    )
    section_manager_id: uuid.UUID | None = Field(
        default=None,
        description="Employee profile ID of designated section manager (or None to unassign)",
    )
