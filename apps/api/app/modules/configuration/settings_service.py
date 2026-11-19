"""Service layer for Laboratory Profile, General Localization Settings, and Section Operational Configurations."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.configuration.settings_schemas import (
    ConfigurationOptionsResponse,
    FullLaboratorySettingsResponse,
    LaboratoryOperationalSettingsResponse,
    LaboratoryProfileResponse,
    SectionOperationalSettingsResponse,
    UpdateLaboratoryOperationalSettingsRequest,
    UpdateLaboratoryProfileRequest,
    UpdateSectionOperationalSettingsRequest,
)
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.users.models import LaboratorySection


class SettingsService:
    """Business operations for laboratory operational settings, profile management, and section parameters."""

    @staticmethod
    def _to_profile_response(
        lab: Laboratory, tenant_id: uuid.UUID | None = None
    ) -> LaboratoryProfileResponse:
        """Transforms Laboratory domain model to LaboratoryProfileResponse."""
        lab_type_code = lab.laboratory_type.code if lab.laboratory_type else None
        effective_tenant_id = tenant_id or (lab.tenant.id if lab.tenant else None)
        return LaboratoryProfileResponse(
            id=lab.id,
            tenant_id=effective_tenant_id,
            name=lab.name,
            legal_name=lab.legal_name,
            lab_type_code=lab_type_code,
            gst_number=lab.gst_number,
            pan_number=lab.pan_number,
            contact_number=lab.contact_number,
            official_email=lab.official_email,
            website=lab.website,
            address_line1=lab.address_line1,
            address_line2=lab.address_line2,
            city=lab.city,
            state=lab.state,
            pincode=lab.pincode,
            country=lab.country,
            status=lab.status,
            logo_url=getattr(lab, "logo_url", None),
        )

    @staticmethod
    def _to_settings_response(
        settings: LaboratoryOperationalSettings,
    ) -> LaboratoryOperationalSettingsResponse:
        """Transforms LaboratoryOperationalSettings to LaboratoryOperationalSettingsResponse."""
        return LaboratoryOperationalSettingsResponse(
            id=settings.id,
            tenant_id=settings.tenant_id,
            laboratory_id=settings.laboratory_id,
            timezone=settings.timezone,
            date_format=settings.date_format,
            time_format=settings.time_format,
            currency_code=settings.currency_code,
            financial_year_start_month=settings.financial_year_start_month,
            nabl_accreditation_number=settings.nabl_accreditation_number,
            nabl_valid_until=settings.nabl_valid_until,
            report_header_html=settings.report_header_html,
            report_footer_html=settings.report_footer_html,
            report_lab_name=settings.report_lab_name,
            report_address=settings.report_address,
            report_contact_email=settings.report_contact_email,
            report_contact_phone=settings.report_contact_phone,
            equipment_restriction_mode=settings.equipment_restriction_mode or "BLOCK",
            allow_custom_formula_overrides=settings.allow_custom_formula_overrides or False,
            digital_signature_enabled=settings.digital_signature_enabled,
            qr_code_verification_enabled=settings.qr_code_verification_enabled,
            custom_settings=settings.custom_settings or {},
            created_at=settings.created_at,
            updated_at=settings.updated_at,
        )

    @staticmethod
    def _to_section_response(
        section: LaboratorySection,
    ) -> SectionOperationalSettingsResponse:
        """Transforms LaboratorySection to SectionOperationalSettingsResponse."""
        return SectionOperationalSettingsResponse(
            id=section.id,
            tenant_id=section.tenant_id,
            laboratory_id=section.laboratory_id,
            name=section.name,
            code=section.code,
            description=section.description,
            numbering_prefix=section.numbering_prefix,
            operational_settings=section.operational_settings,
            default_test_ids=section.default_test_ids,
            is_active=section.is_active,
        )

    @classmethod
    async def get_or_create_operational_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
    ) -> LaboratoryOperationalSettingsResponse:
        """Retrieves or automatically initializes default operational settings for a laboratory."""
        stmt = select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id,
            LaboratoryOperationalSettings.laboratory_id == laboratory_id,
        )
        settings = (await db.execute(stmt)).scalar_one_or_none()

        if not settings:
            settings = LaboratoryOperationalSettings(
                tenant_id=tenant_id,
                laboratory_id=laboratory_id,
                timezone="Asia/Kolkata",
                date_format="DD/MM/YYYY",
                time_format="24H",
                currency_code="INR",
                financial_year_start_month=4,
                digital_signature_enabled=False,
                qr_code_verification_enabled=True,
                custom_settings={},
            )
            db.add(settings)
            await db.flush()

        return cls._to_settings_response(settings)

    @classmethod
    async def get_full_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
    ) -> FullLaboratorySettingsResponse:
        """Retrieves consolidated organization profile and operational preferences."""
        lab_stmt = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
            )
            .join(Tenant, Tenant.laboratory_id == Laboratory.id)
            .where(Laboratory.id == laboratory_id, Tenant.id == tenant_id)
        )
        lab = (await db.execute(lab_stmt)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{laboratory_id}' was not found.")

        operational = await cls.get_or_create_operational_settings(db, tenant_id, laboratory_id)
        return FullLaboratorySettingsResponse(
            profile=cls._to_profile_response(lab, tenant_id=tenant_id),
            operational_settings=operational,
        )

    @classmethod
    async def update_profile(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        payload: UpdateLaboratoryProfileRequest,
        user_id: uuid.UUID | None = None,
    ) -> LaboratoryProfileResponse:
        """Modifies laboratory contact details and business identification."""
        stmt = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
            )
            .join(Tenant, Tenant.laboratory_id == Laboratory.id)
            .where(Laboratory.id == laboratory_id, Tenant.id == tenant_id)
        )
        lab = (await db.execute(stmt)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{laboratory_id}' was not found.")

        before_state = {
            "name": lab.name,
            "legal_name": lab.legal_name,
            "gst_number": lab.gst_number,
            "pan_number": lab.pan_number,
            "contact_number": lab.contact_number,
            "official_email": lab.official_email,
            "website": lab.website,
            "address_line1": lab.address_line1,
            "city": lab.city,
            "state": lab.state,
            "pincode": lab.pincode,
        }

        if payload.name is not None:
            lab.name = payload.name.strip()
        if payload.legal_name is not None:
            lab.legal_name = payload.legal_name.strip()
        if payload.gst_number is not None:
            lab.gst_number = payload.gst_number.strip().upper() if payload.gst_number else None
        if payload.pan_number is not None:
            lab.pan_number = payload.pan_number.strip().upper() if payload.pan_number else None
        if payload.contact_number is not None:
            lab.contact_number = payload.contact_number.strip()
        if payload.official_email is not None:
            lab.official_email = str(payload.official_email).strip().lower()
        if payload.website is not None:
            lab.website = payload.website.strip() if payload.website else None
        if payload.address_line1 is not None:
            lab.address_line1 = payload.address_line1.strip()
        if payload.address_line2 is not None:
            lab.address_line2 = payload.address_line2.strip() if payload.address_line2 else None
        if payload.city is not None:
            lab.city = payload.city.strip()
        if payload.state is not None:
            lab.state = payload.state.strip()
        if payload.pincode is not None:
            lab.pincode = payload.pincode.strip()
        if payload.country is not None:
            lab.country = payload.country.strip()

        after_state = {
            "name": lab.name,
            "legal_name": lab.legal_name,
            "gst_number": lab.gst_number,
            "pan_number": lab.pan_number,
            "contact_number": lab.contact_number,
            "official_email": lab.official_email,
            "website": lab.website,
            "address_line1": lab.address_line1,
            "city": lab.city,
            "state": lab.state,
            "pincode": lab.pincode,
        }

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="LABORATORY_PROFILE",
            entity_id=lab.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before_state,
            after_state=after_state,
        )

        await db.flush()
        return cls._to_profile_response(lab, tenant_id=tenant_id)

    @classmethod
    async def update_operational_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
        payload: UpdateLaboratoryOperationalSettingsRequest,
        user_id: uuid.UUID | None = None,
    ) -> LaboratoryOperationalSettingsResponse:
        """Updates general operational settings, localization preferences, and NABL accreditation."""
        stmt = select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id,
            LaboratoryOperationalSettings.laboratory_id == laboratory_id,
        )
        settings = (await db.execute(stmt)).scalar_one_or_none()

        action = "UPDATE"
        before_state = None

        if not settings:
            action = "CREATE"
            settings = LaboratoryOperationalSettings(
                tenant_id=tenant_id,
                laboratory_id=laboratory_id,
                timezone=payload.timezone or "Asia/Kolkata",
                date_format=payload.date_format or "YYYY-MM-DD",
                time_format=payload.time_format or "24H",
                currency_code=payload.currency_code or "INR",
                financial_year_start_month=payload.financial_year_start_month or 4,
                nabl_accreditation_number=payload.nabl_accreditation_number,
                nabl_valid_until=payload.nabl_valid_until,
                report_header_html=payload.report_header_html,
                report_footer_html=payload.report_footer_html,
                report_lab_name=payload.report_lab_name,
                report_address=payload.report_address,
                report_contact_email=payload.report_contact_email,
                report_contact_phone=payload.report_contact_phone,
                equipment_restriction_mode=payload.equipment_restriction_mode or "BLOCK",
                digital_signature_enabled=payload.digital_signature_enabled or False,
                qr_code_verification_enabled=(
                    payload.qr_code_verification_enabled
                    if payload.qr_code_verification_enabled is not None
                    else True
                ),
                custom_settings=payload.custom_settings or {},
            )
            db.add(settings)
        else:
            before_state = {
                "timezone": settings.timezone,
                "date_format": settings.date_format,
                "time_format": settings.time_format,
                "currency_code": settings.currency_code,
                "financial_year_start_month": settings.financial_year_start_month,
                "nabl_accreditation_number": settings.nabl_accreditation_number,
                "report_lab_name": settings.report_lab_name,
                "report_address": settings.report_address,
                "report_contact_email": settings.report_contact_email,
                "report_contact_phone": settings.report_contact_phone,
                "equipment_restriction_mode": settings.equipment_restriction_mode,
            }

            if payload.timezone is not None:
                settings.timezone = payload.timezone
            if payload.date_format is not None:
                settings.date_format = payload.date_format
            if payload.time_format is not None:
                settings.time_format = payload.time_format
            if payload.currency_code is not None:
                settings.currency_code = payload.currency_code
            if payload.financial_year_start_month is not None:
                settings.financial_year_start_month = payload.financial_year_start_month
            if payload.nabl_accreditation_number is not None:
                settings.nabl_accreditation_number = (
                    payload.nabl_accreditation_number.strip()
                    if payload.nabl_accreditation_number
                    else None
                )
            if payload.nabl_valid_until is not None:
                settings.nabl_valid_until = payload.nabl_valid_until
            if payload.report_header_html is not None:
                settings.report_header_html = payload.report_header_html
            if payload.report_footer_html is not None:
                settings.report_footer_html = payload.report_footer_html
            if payload.report_lab_name is not None:
                settings.report_lab_name = (
                    payload.report_lab_name.strip() if payload.report_lab_name else None
                )
            if payload.report_address is not None:
                settings.report_address = (
                    payload.report_address.strip() if payload.report_address else None
                )
            if payload.report_contact_email is not None:
                settings.report_contact_email = (
                    payload.report_contact_email.strip().lower()
                    if payload.report_contact_email
                    else None
                )
            if payload.report_contact_phone is not None:
                settings.report_contact_phone = (
                    payload.report_contact_phone.strip() if payload.report_contact_phone else None
                )
            if payload.equipment_restriction_mode is not None:
                settings.equipment_restriction_mode = (
                    payload.equipment_restriction_mode.strip().upper()
                )
            if payload.digital_signature_enabled is not None:
                settings.digital_signature_enabled = payload.digital_signature_enabled
            if payload.qr_code_verification_enabled is not None:
                settings.qr_code_verification_enabled = payload.qr_code_verification_enabled
            if payload.custom_settings is not None:
                current_dict = dict(settings.custom_settings or {})
                current_dict.update(payload.custom_settings)
                settings.custom_settings = current_dict

        await db.flush()

        after_state = {
            "timezone": settings.timezone,
            "date_format": settings.date_format,
            "time_format": settings.time_format,
            "currency_code": settings.currency_code,
            "financial_year_start_month": settings.financial_year_start_month,
            "nabl_accreditation_number": settings.nabl_accreditation_number,
            "report_lab_name": settings.report_lab_name,
            "report_address": settings.report_address,
            "report_contact_email": settings.report_contact_email,
            "report_contact_phone": settings.report_contact_phone,
            "equipment_restriction_mode": settings.equipment_restriction_mode,
        }

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="LABORATORY_OPERATIONAL_SETTINGS",
            entity_id=settings.id,
            action=action,
            changed_by_user_id=user_id,
            before_state=before_state,
            after_state=after_state,
        )

        return cls._to_settings_response(settings)

    @classmethod
    async def get_section_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
    ) -> SectionOperationalSettingsResponse:
        """Retrieves operational preferences and numbering prefix for a testing section."""
        stmt = select(LaboratorySection).where(
            LaboratorySection.id == section_id,
            LaboratorySection.tenant_id == tenant_id,
        )
        section = (await db.execute(stmt)).scalar_one_or_none()
        if not section:
            raise NotFoundError(f"Laboratory section with ID '{section_id}' was not found.")
        return cls._to_section_response(section)

    @classmethod
    async def list_sections_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
    ) -> list[SectionOperationalSettingsResponse]:
        """Lists operational preferences for all sections in the laboratory."""
        stmt = (
            select(LaboratorySection)
            .where(
                LaboratorySection.tenant_id == tenant_id,
                LaboratorySection.laboratory_id == laboratory_id,
                LaboratorySection.is_active.is_(True),
            )
            .order_by(LaboratorySection.name.asc())
        )
        sections = (await db.execute(stmt)).scalars().all()
        return [cls._to_section_response(s) for s in sections]

    @classmethod
    async def update_section_settings(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        section_id: uuid.UUID,
        payload: UpdateSectionOperationalSettingsRequest,
    ) -> SectionOperationalSettingsResponse:
        """Modifies testing section numbering prefix, default tests, and operational parameters."""
        stmt = select(LaboratorySection).where(
            LaboratorySection.id == section_id,
            LaboratorySection.tenant_id == tenant_id,
        )
        section = (await db.execute(stmt)).scalar_one_or_none()
        if not section:
            raise NotFoundError(f"Laboratory section with ID '{section_id}' was not found.")

        if payload.numbering_prefix is not None:
            section.numbering_prefix = (
                payload.numbering_prefix.strip().upper() if payload.numbering_prefix else None
            )

        if payload.operational_settings is not None:
            current_ops = dict(section.operational_settings or {})
            current_ops.update(payload.operational_settings)
            section.operational_settings = current_ops

        if payload.default_test_ids is not None:
            section.default_test_ids = [str(tid) for tid in payload.default_test_ids]

        await db.flush()
        return cls._to_section_response(section)

    @classmethod
    def get_configuration_options(cls) -> ConfigurationOptionsResponse:
        """Loads and returns metadata options for dropdowns and dynamic forms."""
        import json
        from pathlib import Path

        seeds_dir = Path(__file__).resolve().parent.parent.parent.parent / "data" / "seeds"

        def _read_json(filename: str) -> Any:
            target = seeds_dir / filename
            if target.exists():
                with open(target, encoding="utf-8") as f:
                    return json.load(f)
            return []

        loc_data = _read_json("localization_options.json") or {}
        restriction_modes = _read_json("restriction_modes.json") or []
        numbering_defaults = _read_json("numbering_defaults.json") or []
        tax_categories = _read_json("tax_categories.json") or []
        field_types = _read_json("field_types.json") or []

        return ConfigurationOptionsResponse(
            timezones=loc_data.get("timezones", []),
            date_formats=loc_data.get("date_formats", []),
            time_formats=loc_data.get("time_formats", []),
            currencies=loc_data.get("currencies", []),
            fiscal_year_start_months=loc_data.get("fiscal_year_start_months", []),
            equipment_restriction_modes=restriction_modes,
            numbering_defaults=numbering_defaults,
            numbering_reset_frequencies=loc_data.get("numbering_reset_frequencies", []),
            supported_tokens=loc_data.get("supported_tokens", []),
            tax_categories=tax_categories,
            field_types=field_types,
        )
