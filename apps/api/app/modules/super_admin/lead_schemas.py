"""Pydantic v2 schemas for Demo Booking Leads."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DemoBookingCreateRequest(BaseModel):
    """Payload submitted from the public homepage 'Book a Live Demo' form."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    full_name: str = Field(..., min_length=2, max_length=100, description="Applicant full name")
    email: str = Field(..., max_length=255, description="Official or work email address")
    phone: str = Field(
        ..., min_length=7, max_length=30, description="Contact phone or WhatsApp number"
    )
    lab_name: str = Field(
        ...,
        min_length=2,
        max_length=150,
        description="Diagnostic laboratory / medical institution name",
    )
    role_designation: str = Field(
        ..., min_length=2, max_length=100, description="Applicant designation / role"
    )
    daily_test_volume: str = Field(
        ..., max_length=100, description="Estimated daily diagnostic workload"
    )
    preferred_date: str | None = Field(
        default=None, max_length=50, description="Preferred appointment date"
    )
    preferred_time_slot: str | None = Field(
        default=None, max_length=50, description="Preferred appointment time slot"
    )
    specific_needs: str | None = Field(
        default=None, max_length=1000, description="Clinical integrations or questions"
    )
    screen_resolution: str | None = Field(
        default=None, max_length=50, description="Display screen resolution (e.g. 1920x1080)"
    )
    device_type: str | None = Field(
        default=None,
        max_length=50,
        description="Client hardware category (Mobile Phone, Laptop, PC / Desktop)",
    )


class DemoBookingLeadResponse(BaseModel):
    """Public details of a recorded live demo request."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    phone: str
    lab_name: str
    role_designation: str
    daily_test_volume: str
    preferred_date: str | None = None
    preferred_time_slot: str | None = None
    specific_needs: str | None = None
    status: str
    ip_address: str | None = None
    screen_resolution: str | None = None
    device_type: str | None = None
    user_agent: str | None = None
    created_at: datetime
    updated_at: datetime


class DemoBookingListResponse(BaseModel):
    """Paginated list of demo booking leads."""

    items: list[DemoBookingLeadResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class DemoBookingStatusUpdateRequest(BaseModel):
    """Payload to update demo lead workflow status."""

    status: str = Field(..., description="NEW, CONTACTED, SCHEDULED, CONVERTED, ARCHIVED")
