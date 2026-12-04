"""FastAPI Router for Platform Super Admin Master Settings & Configuration Governance.

Provides full administrative governance for:
1. Super Admin Identity & Credentials (Name, Email, Argon2id Password, TOTP MFA, Active Sessions)
2. SaaS Subscription Plans (Catalog tiers, monthly pricing, active status, feature tags)
3. Commitment Duration Options (1, 3, 6, 12, 24, 36 months, discount percentage, sort order)
4. Laboratory Diagnostic Categories (Clinical pathology, biochemistry, molecular biology, etc.)
5. Live Demo Booking Form Options (Roles/Designations and Estimated Daily Test Volumes)
"""

import json
import logging
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.exceptions import APIException, ConflictError, NotFoundError
from app.core.security.password import PasswordService, validate_password_strength
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import ActorType
from app.modules.laboratories.models import Laboratory, LaboratoryType
from app.modules.laboratories.schemas import (
    LaboratoryTypeResponse,
    SubscriptionDurationOptionResponse,
    SubscriptionPlanResponse,
)
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)
from app.modules.super_admin.permissions import get_current_super_admin

logger = logging.getLogger("app.master_settings")

master_settings_router = APIRouter(
    prefix="/super-admin/master-settings",
    tags=["Master Settings & Platform Governance"],
)

# Persistent storage file for dynamic demo options
DATA_DIR = Path(__file__).resolve().parents[3] / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DEMO_OPTIONS_FILE = DATA_DIR / "demo_options.json"

DEFAULT_DEMO_OPTIONS = {
    "roles": [
        "Laboratory Director / Owner",
        "Consultant Pathologist",
        "Chief Biochemist / Microbiologist",
        "Laboratory Operations Manager",
        "Quality Manager (NABL/CAP)",
        "Senior Medical Technologist",
        "Healthcare IT / Administrator",
        "Other",
    ],
    "volumes": [
        "< 100 tests / day (Small Lab / Collection Center)",
        "100 - 500 tests / day (Medium Diagnostic Lab)",
        "500 - 2,000 tests / day (Large Pathology Center)",
        "2,000+ tests / day (Multi-branch / Hospital Chain)",
    ],
}


def _load_demo_options() -> dict[str, list[str]]:
    if DEMO_OPTIONS_FILE.exists():
        try:
            with open(DEMO_OPTIONS_FILE, encoding="utf-8") as f:
                data = json.load(f)
                return {
                    "roles": data.get("roles", DEFAULT_DEMO_OPTIONS["roles"]),
                    "volumes": data.get("volumes", DEFAULT_DEMO_OPTIONS["volumes"]),
                }
        except Exception as exc:
            logger.warning("Could not read demo options file, falling back to defaults: %s", exc)
    return DEFAULT_DEMO_OPTIONS.copy()


def _save_demo_options(data: dict[str, list[str]]) -> None:
    with open(DEMO_OPTIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


DISCIPLINES_FILE = DATA_DIR / "disciplines.json"
DEPARTMENTS_FILE = DATA_DIR / "departments.json"

DEFAULT_DISCIPLINES = [
    {
        "code": "MECHANICAL_CIVIL",
        "name": "Mechanical / Civil Construction",
        "description": "Mechanical testing, compressive strength, tensile, civil and building structural materials",
        "is_active": True,
    },
    {
        "code": "CHEMICAL",
        "name": "Chemical",
        "description": "Analytical chemistry, wet chemical testing, elemental analysis, spectrometry",
        "is_active": True,
    },
    {
        "code": "NON_DESTRUCTIVE",
        "name": "Non-Destructive Testing (NDT)",
        "description": "Ultrasonic, radiographic, magnetic particle, dye penetrant, and rebound hammer testing",
        "is_active": True,
    },
    {
        "code": "BIOLOGICAL",
        "name": "Biological",
        "description": "Microbiological examination, bio-burden, pathogens, sterility, environmental cultures",
        "is_active": True,
    },
    {
        "code": "ELECTRICAL",
        "name": "Electrical",
        "description": "Dielectric strength, conductivity, insulation resistance, resistivity",
        "is_active": True,
    },
    {
        "code": "OTHER",
        "name": "Other",
        "description": "Specialized, environmental, or multi-disciplinary evaluation",
        "is_active": True,
    },
]

DEFAULT_DEPARTMENTS = [
    {
        "code": "BUILDING_MATERIALS",
        "name": "Building Materials",
        "description": "Mechanical and physical testing of cement, concrete, aggregates, bricks, and tiles",
        "is_active": True,
    },
    {
        "code": "SOIL_TESTING",
        "name": "Soil Testing",
        "description": "Geotechnical and soil mechanics testing including CBR, shear, and grain size analysis",
        "is_active": True,
    },
    {
        "code": "WATER_CHEMICAL",
        "name": "Water Chemical",
        "description": "Chemical analysis of drinking, effluent, construction, and packaged water samples",
        "is_active": True,
    },
    {
        "code": "METAL_CHEMICAL",
        "name": "Metal Chemical",
        "description": "Spectrometry, metallurgy, and elemental chemical composition",
        "is_active": True,
    },
    {
        "code": "NDT",
        "name": "NDT",
        "description": "Non-Destructive Testing (Ultrasonic, rebound hammer, dye penetrant)",
        "is_active": True,
    },
    {
        "code": "CHEMICAL_ENV",
        "name": "Chemical & Environmental Analysis Division",
        "description": "Environmental, air quality, effluent, and heavy metals trace analysis",
        "is_active": True,
    },
    {
        "code": "CIVIL_BM_DIVISION",
        "name": "Civil & Building Materials Testing Division",
        "description": "Structural construction materials, cube compression, core cutting, tensile rebar",
        "is_active": True,
    },
    {
        "code": "OTHER",
        "name": "Other / Specialized Department",
        "description": "Specialized, custom, or multi-disciplinary laboratory department",
        "is_active": True,
    },
]


def _load_disciplines() -> list[dict[str, Any]]:
    if DISCIPLINES_FILE.exists():
        try:
            with open(DISCIPLINES_FILE, encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    return data
        except Exception as exc:
            logger.warning("Could not read disciplines file, falling back to defaults: %s", exc)
    _save_disciplines(DEFAULT_DISCIPLINES)
    return [d.copy() for d in DEFAULT_DISCIPLINES]


def _save_disciplines(data: list[dict[str, Any]]) -> None:
    with open(DISCIPLINES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _load_departments() -> list[dict[str, Any]]:
    if DEPARTMENTS_FILE.exists():
        try:
            with open(DEPARTMENTS_FILE, encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    if not any(str(d.get("code", "")).upper() == "OTHER" for d in data):
                        data.append(DEFAULT_DEPARTMENTS[-1].copy())
                        _save_departments(data)
                    return data
        except Exception as exc:
            logger.warning("Could not read departments file, falling back to defaults: %s", exc)
    _save_departments(DEFAULT_DEPARTMENTS)
    return [d.copy() for d in DEFAULT_DEPARTMENTS]


def _save_departments(data: list[dict[str, Any]]) -> None:
    with open(DEPARTMENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


# ==============================================================================
# SCHEMAS
# ==============================================================================


class MasterSettingsCredentialsRequest(BaseModel):
    """Payload to modify master credentials of the single Super Administrator."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str | None = Field(None, min_length=2, max_length=100)
    email: str | None = Field(None, max_length=255)
    current_password: str | None = Field(None, min_length=1, max_length=128)
    new_password: str | None = Field(None, min_length=8, max_length=128)
    reset_mfa: bool = Field(default=False)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str | None) -> str | None:
        if v:
            return normalize_email(v)
        return v


class MasterSettingsProfileResponse(BaseModel):
    """Detailed profile response for the master Super Administrator."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    role: str
    is_mfa_enabled: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SubscriptionPlanCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    base_price_monthly: Decimal = Field(..., ge=0)
    features: list[str] = Field(default_factory=list)
    is_active: bool = Field(default=True)


class SubscriptionPlanUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    base_price_monthly: Decimal | None = Field(None, ge=0)
    features: list[str] | None = None
    is_active: bool | None = None


class SubscriptionDurationCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    months: int | None = Field(None, ge=1, le=120)
    discount_percentage: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    sort_order: int = Field(default=1, ge=1)
    is_active: bool = Field(default=True)


class SubscriptionDurationUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=100)
    months: int | None = Field(None, ge=1, le=120)
    discount_percentage: Decimal | None = Field(None, ge=0, le=100)
    sort_order: int | None = Field(None, ge=1)
    is_active: bool | None = None


class LaboratoryCategoryCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)


class LaboratoryCategoryUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool | None = None


class DemoDropdownOptions(BaseModel):
    roles: list[str] = Field(default_factory=list)
    volumes: list[str] = Field(default_factory=list)


class DisciplineItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)


class DisciplineCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)


class DisciplineUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool | None = None


class DepartmentItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)


class DepartmentCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool = Field(default=True)


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_active: bool | None = None


# ==============================================================================
# SECTION 1: SUPER ADMIN CREDENTIALS & SESSIONS
# ==============================================================================


@master_settings_router.get(
    "",
    response_model=MasterSettingsProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Master Super Admin Credentials & Security Profile",
)
async def get_master_settings(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MasterSettingsProfileResponse:
    await set_super_admin_context(db, True)
    query = (
        select(PlatformAdmin)
        .options(selectinload(PlatformAdmin.role))
        .where(PlatformAdmin.id == current_admin.id)
    )
    res = await db.execute(query)
    admin = res.scalar_one_or_none() or current_admin

    return MasterSettingsProfileResponse(
        id=admin.id,
        full_name=admin.full_name,
        email=admin.email,
        role=admin.role.name if admin.role else "SUPER_ADMIN",
        is_mfa_enabled=admin.is_mfa_enabled,
        last_login_at=admin.last_login_at,
        created_at=admin.created_at,
        updated_at=admin.updated_at,
    )


@master_settings_router.patch(
    "/credentials",
    response_model=MasterSettingsProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Master Super Admin Credentials",
)
async def update_master_credentials(
    payload: MasterSettingsCredentialsRequest,
    request: Request,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MasterSettingsProfileResponse:
    await set_super_admin_context(db, True)
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")

    query = (
        select(PlatformAdmin)
        .options(selectinload(PlatformAdmin.role))
        .where(PlatformAdmin.id == current_admin.id)
    )
    res = await db.execute(query)
    admin = res.scalar_one_or_none()
    if not admin:
        raise APIException(
            code="ADMIN_NOT_FOUND", message="Super Admin account not found.", status_code=404
        )

    changes: dict[str, str] = {}

    if payload.full_name is not None and payload.full_name.strip():
        changes["full_name"] = f"{admin.full_name} -> {payload.full_name.strip()}"
        admin.full_name = payload.full_name.strip()

    if payload.email is not None and payload.email != admin.email:
        existing = await db.execute(
            select(PlatformAdmin.id).where(
                PlatformAdmin.email == payload.email,
                PlatformAdmin.id != admin.id,
            )
        )
        if existing.scalar_one_or_none():
            raise ConflictError(
                message=f"Administrator email '{payload.email}' is already in use.",
                code="ADMIN_EMAIL_EXISTS",
            )
        changes["email"] = f"{admin.email} -> {payload.email}"
        admin.email = payload.email

    if payload.new_password:
        if not payload.current_password:
            raise APIException(
                code="MISSING_CURRENT_PASSWORD",
                message="Your current password is required to establish a new password.",
                status_code=400,
            )
        if not PasswordService.verify_password(payload.current_password, admin.password_hash):
            raise APIException(
                code="INVALID_CURRENT_PASSWORD",
                message="The current password provided is incorrect.",
                status_code=400,
            )
        strength = validate_password_strength(payload.new_password)
        if not strength.is_valid:
            raise APIException(
                code="WEAK_PASSWORD",
                message=strength.error_message
                or "Password does not meet enterprise security requirements.",
                status_code=400,
            )
        admin.password_hash = PasswordService.hash_password(payload.new_password)
        changes["password"] = "Password successfully rotated"  # noqa: S105

    if payload.reset_mfa:
        admin.is_mfa_enabled = False
        admin.mfa_secret = None
        changes["mfa"] = "MFA TOTP configuration reset; re-enrollment required on next login"

    admin.updated_at = datetime.utcnow()
    await db.commit()

    await record_audit_log(
        session=db,
        actor_type=ActorType.PLATFORM_ADMIN,
        actor_id=admin.id,
        action="MASTER_SETTINGS_CREDENTIALS_UPDATED",
        entity_type="PlatformAdmin",
        entity_id=str(admin.id),
        ip_address=client_ip,
        user_agent=user_agent,
        details={"changes": changes},
    )

    return MasterSettingsProfileResponse(
        id=admin.id,
        full_name=admin.full_name,
        email=admin.email,
        role=admin.role.name if admin.role else "SUPER_ADMIN",
        is_mfa_enabled=admin.is_mfa_enabled,
        last_login_at=admin.last_login_at,
        created_at=admin.created_at,
        updated_at=admin.updated_at,
    )


@master_settings_router.post(
    "/revoke-other-sessions",
    status_code=status.HTTP_200_OK,
    summary="Revoke Other Active Super Admin Sessions",
)
async def revoke_other_sessions(
    request: Request,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await set_super_admin_context(db, True)
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    current_sid = getattr(request.state, "current_session_id", None)

    query = update(RefreshSession).where(
        RefreshSession.user_id == current_admin.id,
        RefreshSession.user_type == ActorType.PLATFORM_ADMIN.value,
        RefreshSession.is_revoked.is_(False),
    )
    if current_sid:
        query = query.where(RefreshSession.id != current_sid)

    await db.execute(query)
    await db.commit()

    await record_audit_log(
        session=db,
        actor_type=ActorType.PLATFORM_ADMIN,
        actor_id=current_admin.id,
        action="MASTER_SETTINGS_SESSIONS_REVOKED",
        entity_type="PlatformAdmin",
        entity_id=str(current_admin.id),
        ip_address=client_ip,
        user_agent=user_agent,
        details={"status": "revoked_other_sessions"},
    )

    return {"message": "All other active sessions have been revoked successfully."}


# ==============================================================================
# SECTION 2: SUBSCRIPTION PLANS MANAGEMENT
# ==============================================================================


@master_settings_router.get(
    "/plans",
    response_model=list[SubscriptionPlanResponse],
    status_code=status.HTTP_200_OK,
    summary="List all Subscription Plans for Master Settings",
)
async def list_all_subscription_plans(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[SubscriptionPlanResponse]:
    await set_super_admin_context(db, True)
    query = select(SubscriptionPlan).order_by(SubscriptionPlan.base_price_monthly.asc())
    result = await db.execute(query)
    plans = result.scalars().all()
    return [SubscriptionPlanResponse.model_validate(p) for p in plans]


@master_settings_router.post(
    "/plans",
    response_model=SubscriptionPlanResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Subscription Plan",
)
async def create_subscription_plan(
    payload: SubscriptionPlanCreateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionPlanResponse:
    await set_super_admin_context(db, True)
    norm_code = payload.code.upper().strip()

    existing = await db.execute(
        select(SubscriptionPlan).where(
            or_(
                SubscriptionPlan.code == norm_code,
                SubscriptionPlan.name.ilike(payload.name.strip()),
            )
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError(
            f"Subscription plan with code '{norm_code}' or name '{payload.name}' already exists."
        )

    plan = SubscriptionPlan(
        code=norm_code,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        base_price_monthly=payload.base_price_monthly,
        features=payload.features,
        is_active=payload.is_active,
    )
    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    return SubscriptionPlanResponse.model_validate(plan)


@master_settings_router.patch(
    "/plans/{plan_id}",
    response_model=SubscriptionPlanResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Subscription Plan",
)
async def update_subscription_plan(
    plan_id: uuid.UUID,
    payload: SubscriptionPlanUpdateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionPlanResponse:
    await set_super_admin_context(db, True)
    plan = await db.get(SubscriptionPlan, plan_id)
    if not plan:
        raise NotFoundError("Subscription plan not found.")

    if payload.name is not None:
        plan.name = payload.name.strip()
    if payload.description is not None:
        plan.description = payload.description.strip()
    if payload.base_price_monthly is not None:
        plan.base_price_monthly = payload.base_price_monthly
    if payload.features is not None:
        plan.features = payload.features
    if payload.is_active is not None:
        plan.is_active = payload.is_active

    await db.commit()
    await db.refresh(plan)
    return SubscriptionPlanResponse.model_validate(plan)


@master_settings_router.delete(
    "/plans/{plan_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete or Deactivate Subscription Plan",
)
async def delete_subscription_plan(
    plan_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await set_super_admin_context(db, True)
    plan = await db.get(SubscriptionPlan, plan_id)
    if not plan:
        raise NotFoundError("Subscription plan not found.")

    # Check if plan is tied to active subscriptions
    res = await db.execute(select(Subscription.id).where(Subscription.plan_id == plan_id).limit(1))
    if res.scalar_one_or_none():
        plan.is_active = False
        await db.commit()
        return {
            "message": f"Plan '{plan.name}' is tied to existing laboratory subscriptions; deactivated instead of deleted."
        }

    await db.delete(plan)
    await db.commit()
    return {"message": f"Plan '{plan.name}' deleted successfully."}


# ==============================================================================
# SECTION 3: COMMITMENT DURATIONS MANAGEMENT
# ==============================================================================


@master_settings_router.get(
    "/durations",
    response_model=list[SubscriptionDurationOptionResponse],
    status_code=status.HTTP_200_OK,
    summary="List all Duration Options for Master Settings",
)
async def list_all_duration_options(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[SubscriptionDurationOptionResponse]:
    await set_super_admin_context(db, True)
    query = select(SubscriptionDurationOption).order_by(SubscriptionDurationOption.sort_order.asc())
    result = await db.execute(query)
    options = result.scalars().all()
    return [SubscriptionDurationOptionResponse.model_validate(o) for o in options]


@master_settings_router.post(
    "/durations",
    response_model=SubscriptionDurationOptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Commitment Duration Option",
)
async def create_duration_option(
    payload: SubscriptionDurationCreateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionDurationOptionResponse:
    await set_super_admin_context(db, True)
    norm_code = payload.code.upper().strip()

    existing = await db.execute(
        select(SubscriptionDurationOption).where(
            or_(
                SubscriptionDurationOption.code == norm_code,
                SubscriptionDurationOption.name.ilike(payload.name.strip()),
            )
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError(
            f"Duration option with code '{norm_code}' or name '{payload.name}' already exists."
        )

    option = SubscriptionDurationOption(
        code=norm_code,
        name=payload.name.strip(),
        months=payload.months,
        discount_percentage=payload.discount_percentage,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    db.add(option)
    await db.commit()
    await db.refresh(option)
    return SubscriptionDurationOptionResponse.model_validate(option)


@master_settings_router.patch(
    "/durations/{duration_id}",
    response_model=SubscriptionDurationOptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Commitment Duration Option",
)
async def update_duration_option(
    duration_id: uuid.UUID,
    payload: SubscriptionDurationUpdateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SubscriptionDurationOptionResponse:
    await set_super_admin_context(db, True)
    option = await db.get(SubscriptionDurationOption, duration_id)
    if not option:
        raise NotFoundError("Duration option not found.")

    if payload.name is not None:
        option.name = payload.name.strip()
    if payload.months is not None:
        option.months = payload.months
    if payload.discount_percentage is not None:
        option.discount_percentage = payload.discount_percentage
    if payload.sort_order is not None:
        option.sort_order = payload.sort_order
    if payload.is_active is not None:
        option.is_active = payload.is_active

    await db.commit()
    await db.refresh(option)
    return SubscriptionDurationOptionResponse.model_validate(option)


@master_settings_router.delete(
    "/durations/{duration_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete or Deactivate Commitment Duration Option",
)
async def delete_duration_option(
    duration_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await set_super_admin_context(db, True)
    option = await db.get(SubscriptionDurationOption, duration_id)
    if not option:
        raise NotFoundError("Duration option not found.")

    res = await db.execute(
        select(Subscription.id).where(Subscription.duration_option_id == duration_id).limit(1)
    )
    if res.scalar_one_or_none():
        option.is_active = False
        await db.commit()
        return {
            "message": f"Duration option '{option.name}' is tied to existing subscriptions; deactivated instead of deleted."
        }

    await db.delete(option)
    await db.commit()
    return {"message": f"Duration option '{option.name}' deleted successfully."}


# ==============================================================================
# SECTION 4: LABORATORY CATEGORIES MANAGEMENT
# ==============================================================================


@master_settings_router.get(
    "/categories",
    response_model=list[LaboratoryTypeResponse],
    status_code=status.HTTP_200_OK,
    summary="List all Laboratory Categories for Master Settings",
)
async def list_all_categories(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> list[LaboratoryTypeResponse]:
    await set_super_admin_context(db, True)
    query = select(LaboratoryType).order_by(LaboratoryType.name.asc())
    result = await db.execute(query)
    categories = result.scalars().all()
    return [LaboratoryTypeResponse.model_validate(c) for c in categories]


@master_settings_router.post(
    "/categories",
    response_model=LaboratoryTypeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Laboratory Category",
)
async def create_category(
    payload: LaboratoryCategoryCreateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryTypeResponse:
    await set_super_admin_context(db, True)
    norm_code = payload.code.upper().strip().replace(" ", "_")

    existing = await db.execute(
        select(LaboratoryType).where(
            or_(
                LaboratoryType.code == norm_code,
                LaboratoryType.name.ilike(payload.name.strip()),
            )
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError(
            f"Category with code '{norm_code}' or name '{payload.name}' already exists."
        )

    cat = LaboratoryType(
        code=norm_code,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        is_active=payload.is_active,
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return LaboratoryTypeResponse.model_validate(cat)


@master_settings_router.patch(
    "/categories/{category_id}",
    response_model=LaboratoryTypeResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory Category",
)
async def update_category(
    category_id: uuid.UUID,
    payload: LaboratoryCategoryUpdateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryTypeResponse:
    await set_super_admin_context(db, True)
    cat = await db.get(LaboratoryType, category_id)
    if not cat:
        raise NotFoundError("Laboratory category not found.")

    if payload.name is not None:
        cat.name = payload.name.strip()
    if payload.description is not None:
        cat.description = payload.description.strip()
    if payload.is_active is not None:
        cat.is_active = payload.is_active

    await db.commit()
    await db.refresh(cat)
    return LaboratoryTypeResponse.model_validate(cat)


@master_settings_router.delete(
    "/categories/{category_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete or Deactivate Laboratory Category",
)
async def delete_category(
    category_id: uuid.UUID,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await set_super_admin_context(db, True)
    cat = await db.get(LaboratoryType, category_id)
    if not cat:
        raise NotFoundError("Laboratory category not found.")

    res = await db.execute(
        select(Laboratory.id).where(Laboratory.lab_type_id == category_id).limit(1)
    )
    if res.scalar_one_or_none():
        cat.is_active = False
        await db.commit()
        return {
            "message": f"Category '{cat.name}' is assigned to existing laboratories; deactivated instead of deleted."
        }

    await db.delete(cat)
    await db.commit()
    return {"message": f"Category '{cat.name}' deleted successfully."}


@master_settings_router.post(
    "/categories/clean-duplicates",
    status_code=status.HTTP_200_OK,
    summary="Clean up dummy testing categories",
)
async def clean_duplicate_categories(
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await set_super_admin_context(db, True)
    # Find all categories linked to active laboratories
    subq = select(Laboratory.lab_type_id).distinct()
    used_ids_res = await db.execute(subq)
    used_ids = set(used_ids_res.scalars().all())

    all_cats_res = await db.execute(select(LaboratoryType))
    all_cats = all_cats_res.scalars().all()

    removed_count = 0
    standard_names = {
        "Clinical Pathology",
        "Biochemistry & Immunoassay",
        "Hematology & Coagulation",
        "Microbiology & Serology",
        "Molecular Biology & Genomics",
        "Histopathology & Cytopathology",
        "Radiology & Imaging",
        "Chemical Testing",
        "Environmental Testing",
        "Food & Agricultural Testing",
        "Building Materials Testing",
        "Metal Testing",
    }

    seen_standard: set[str] = set()
    for cat in all_cats:
        if cat.id in used_ids:
            continue
        # Remove categories with random test hashes like MOLECULAR_0BA303
        if (
            "_" in cat.code
            and len(cat.code) > 13
            and not cat.code.startswith(("CLINICAL_", "BUILDING_", "BIOCHEMISTRY_"))
        ):
            await db.delete(cat)
            removed_count += 1
        elif cat.name in seen_standard:
            await db.delete(cat)
            removed_count += 1
        elif cat.name in standard_names:
            seen_standard.add(cat.name)

    # Ensure clean standard diagnostic categories exist
    standard_defaults = [
        (
            "CLINICAL_PATHOLOGY",
            "Clinical Pathology",
            "Comprehensive clinical pathology, urine analysis, and fluid diagnostics",
        ),
        (
            "BIOCHEMISTRY",
            "Biochemistry & Immunoassay",
            "Clinical biochemistry, hormone assays, immunoassays, and tumor markers",
        ),
        (
            "HEMATOLOGY",
            "Hematology & Coagulation",
            "CBC, coagulation profiles, hemoglobin electrophoresis, and blood banking",
        ),
        (
            "MICROBIOLOGY",
            "Microbiology & Serology",
            "Bacteriology, infectious serology, mycobacteriology, and culture sensitivity",
        ),
        (
            "MOLECULAR_BIOLOGY",
            "Molecular Biology & Genomics",
            "Real-time PCR, genetic sequencing, oncology biomarkers, and NGS",
        ),
        (
            "HISTOPATHOLOGY",
            "Histopathology & Cytopathology",
            "Biopsy examination, FNAC, immunohistochemistry, and Pap smear cytology",
        ),
        (
            "RADIOLOGY",
            "Radiology & Imaging",
            "Digital radiography, ultrasound, MRI, CT, and specialized clinical imaging",
        ),
        (
            "CHEMICAL_TESTING",
            "Chemical Testing",
            "Industrial chemical composition, elemental spectroscopy, and assay services",
        ),
        (
            "ENVIRONMENTAL_TESTING",
            "Environmental Testing",
            "Potable water testing, ambient air quality monitoring, and effluent analysis",
        ),
        (
            "BUILDING_MATERIALS",
            "Building Materials Testing",
            "Concrete, aggregates, soil mechanics, and structural materials",
        ),
    ]

    existing_codes_res = await db.execute(select(LaboratoryType.code))
    existing_codes = set(existing_codes_res.scalars().all())

    for code, name, desc in standard_defaults:
        if code not in existing_codes:
            db.add(
                LaboratoryType(
                    code=code,
                    name=name,
                    description=desc,
                    is_active=True,
                )
            )

    await db.commit()
    return {
        "message": f"Successfully cleaned up {removed_count} randomized test categories and restored standard diagnostic classifications."
    }


# ==============================================================================
# SECTION 5: LIVE DEMO BOOKING FORM DROPDOWNS (ROLES & VOLUMES)
# ==============================================================================


@master_settings_router.get(
    "/demo-options",
    response_model=DemoDropdownOptions,
    status_code=status.HTTP_200_OK,
    summary="Get Dropdown Options for Live Demo Form",
)
async def get_master_demo_options() -> DemoDropdownOptions:
    opts = _load_demo_options()
    return DemoDropdownOptions(roles=opts["roles"], volumes=opts["volumes"])


@master_settings_router.put(
    "/demo-options",
    response_model=DemoDropdownOptions,
    status_code=status.HTTP_200_OK,
    summary="Update Dropdown Options for Live Demo Form",
)
async def update_master_demo_options(
    payload: DemoDropdownOptions,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
) -> DemoDropdownOptions:
    # Filter empty items
    clean_roles = [r.strip() for r in payload.roles if r and r.strip()]
    clean_volumes = [v.strip() for v in payload.volumes if v and v.strip()]

    if not clean_roles:
        clean_roles = DEFAULT_DEMO_OPTIONS["roles"]
    if not clean_volumes:
        clean_volumes = DEFAULT_DEMO_OPTIONS["volumes"]

    data = {"roles": clean_roles, "volumes": clean_volumes}
    _save_demo_options(data)
    return DemoDropdownOptions(roles=clean_roles, volumes=clean_volumes)


# ==============================================================================
# SECTION 6: TESTING DISCIPLINES GOVERNANCE
# ==============================================================================


@master_settings_router.get(
    "/disciplines",
    response_model=list[DisciplineItem],
    status_code=status.HTTP_200_OK,
    summary="Get All Testing Disciplines",
)
async def get_disciplines(
    active_only: bool = Query(default=False),
) -> list[DisciplineItem]:
    items = _load_disciplines()
    if active_only:
        items = [d for d in items if d.get("is_active", True)]
    return [DisciplineItem(**d) for d in items]


@master_settings_router.post(
    "/disciplines",
    response_model=DisciplineItem,
    status_code=status.HTTP_201_CREATED,
    summary="Add New Testing Discipline",
)
async def create_discipline(
    payload: DisciplineCreateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
) -> DisciplineItem:
    items = _load_disciplines()
    clean_code = payload.code.upper().strip().replace(" ", "_")
    if any(d["code"] == clean_code for d in items):
        raise ConflictError(f"Discipline with code '{clean_code}' already exists.")

    new_item = {
        "code": clean_code,
        "name": payload.name.strip(),
        "description": payload.description.strip() if payload.description else None,
        "is_active": payload.is_active,
    }
    items.append(new_item)
    _save_disciplines(items)
    return DisciplineItem(**new_item)


@master_settings_router.put(
    "/disciplines/{code}",
    response_model=DisciplineItem,
    status_code=status.HTTP_200_OK,
    summary="Update Testing Discipline",
)
async def update_discipline(
    code: str,
    payload: DisciplineUpdateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
) -> DisciplineItem:
    items = _load_disciplines()
    target = next((d for d in items if d["code"].upper() == code.upper()), None)
    if not target:
        raise NotFoundError(f"Discipline '{code}' not found.")

    if payload.name is not None:
        target["name"] = payload.name.strip()
    if payload.description is not None:
        target["description"] = payload.description.strip() if payload.description else None
    if payload.is_active is not None:
        target["is_active"] = payload.is_active

    _save_disciplines(items)
    return DisciplineItem(**target)


@master_settings_router.delete(
    "/disciplines/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Testing Discipline",
)
async def delete_discipline(
    code: str,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    items = _load_disciplines()
    target = next((d for d in items if d["code"].upper() == code.upper()), None)
    if not target:
        raise NotFoundError(f"Discipline '{code}' not found.")

    from app.modules.catalogues.models import MasterTest

    await db.execute(
        update(MasterTest).where(MasterTest.discipline == target["code"]).values(discipline="OTHER")
    )
    await db.flush()

    items = [d for d in items if d["code"].upper() != code.upper()]
    _save_disciplines(items)


# ==============================================================================
# SECTION 7: MASTER TESTING DEPARTMENTS / SECTIONS GOVERNANCE
# ==============================================================================


@master_settings_router.get(
    "/departments",
    response_model=list[DepartmentItem],
    status_code=status.HTTP_200_OK,
    summary="Get All Master Testing Departments",
)
async def get_departments(
    active_only: bool = Query(default=False),
) -> list[DepartmentItem]:
    items = _load_departments()
    if active_only:
        items = [d for d in items if d.get("is_active", True)]
    return [DepartmentItem(**d) for d in items]


@master_settings_router.post(
    "/departments",
    response_model=DepartmentItem,
    status_code=status.HTTP_201_CREATED,
    summary="Add New Master Testing Department",
)
async def create_department(
    payload: DepartmentCreateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DepartmentItem:
    items = _load_departments()
    clean_code = payload.code.upper().strip().replace(" ", "_")
    if any(d["code"] == clean_code for d in items):
        raise ConflictError(f"Department with code '{clean_code}' already exists.")

    new_item = {
        "code": clean_code,
        "name": payload.name.strip(),
        "description": payload.description.strip() if payload.description else None,
        "is_active": payload.is_active,
    }
    items.append(new_item)
    _save_departments(items)

    # Immediately propagate new department to all tenant laboratories in the database
    try:
        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.laboratories.models import Tenant
        from app.modules.users.models import LaboratorySection

        await set_super_admin_context(db, True)
        tenants = (await db.execute(select(Tenant))).scalars().all()
        for t in tenants:
            existing = (
                await db.execute(
                    select(LaboratorySection).where(
                        LaboratorySection.tenant_id == t.id,
                        or_(
                            LaboratorySection.code == clean_code,
                            LaboratorySection.name == new_item["name"],
                        ),
                    )
                )
            ).scalar_one_or_none()
            if not existing:
                sec = LaboratorySection(
                    tenant_id=t.id,
                    laboratory_id=t.laboratory_id,
                    name=new_item["name"],
                    code=clean_code,
                    description=new_item["description"] or "",
                    is_active=new_item["is_active"],
                    access_rules={},
                )
                db.add(sec)
        await db.flush()
    except Exception as e:
        logger.warning(f"Error propagating new department to laboratories: {e}")

    return DepartmentItem(**new_item)


@master_settings_router.put(
    "/departments/{code}",
    response_model=DepartmentItem,
    status_code=status.HTTP_200_OK,
    summary="Update Master Testing Department",
)
async def update_department(
    code: str,
    payload: DepartmentUpdateRequest,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> DepartmentItem:
    items = _load_departments()
    target = next((d for d in items if d["code"].upper() == code.upper()), None)
    if not target:
        raise NotFoundError(f"Department '{code}' not found.")

    old_name = target["name"]
    old_code = target["code"]

    if payload.name is not None:
        target["name"] = payload.name.strip()
    if payload.description is not None:
        target["description"] = payload.description.strip() if payload.description else None
    if payload.is_active is not None:
        target["is_active"] = payload.is_active

    _save_departments(items)

    # Propagate update across all laboratory sections
    try:
        from sqlalchemy import update as sa_update

        from app.infrastructure.db.rls import set_super_admin_context
        from app.modules.users.models import LaboratorySection

        await set_super_admin_context(db, True)
        update_vals: dict[str, Any] = {}
        if payload.name is not None:
            update_vals["name"] = payload.name.strip()
        if payload.description is not None:
            update_vals["description"] = payload.description.strip()
        if payload.is_active is not None:
            update_vals["is_active"] = payload.is_active

        if update_vals:
            await db.execute(
                sa_update(LaboratorySection)
                .where(
                    or_(
                        LaboratorySection.code == old_code,
                        LaboratorySection.name == old_name,
                    )
                )
                .values(**update_vals)
            )
            await db.flush()
    except Exception as e:
        logger.warning(f"Error propagating department update to laboratories: {e}")

    return DepartmentItem(**target)


@master_settings_router.delete(
    "/departments/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Master Testing Department",
)
async def delete_department(
    code: str,
    current_admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    items = _load_departments()
    target = next((d for d in items if d["code"].upper() == code.upper()), None)
    if not target:
        raise NotFoundError(f"Department '{code}' not found.")

    from app.infrastructure.db.rls import set_super_admin_context
    from app.modules.catalogues.models import MasterTest
    from app.modules.users.models import LaboratorySection

    await set_super_admin_context(db, True)

    # Unlink department from master tests
    await db.execute(
        update(MasterTest)
        .where(
            or_(
                MasterTest.department == target["name"],
                MasterTest.department == target["code"],
            )
        )
        .values(department=None)
    )

    # Deactivate matching operational section across tenant laboratories
    await db.execute(
        update(LaboratorySection)
        .where(
            or_(
                LaboratorySection.code == target["code"],
                LaboratorySection.name == target["name"],
            )
        )
        .values(is_active=False)
    )
    await db.flush()

    items = [d for d in items if d["code"].upper() != code.upper()]
    _save_departments(items)
