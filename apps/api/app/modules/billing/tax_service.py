"""Tax & GST Calculation Engine, GSTIN Validator, Rounding & Config Service (Module 9 Part L9.2)."""

from __future__ import annotations

import decimal
import re
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.billing.models_config import (
    GstinValidationRule,
    HsnSacMaster,
    RoundingRule,
    TaxComponent,
    TaxConfiguration,
    TaxRule,
)
from app.modules.billing.tax_schemas import (
    GstinValidateResponse,
    GstinValidationRuleUpsertRequest,
    HsnSacCreateRequest,
    HsnSacUpdateRequest,
    RoundingRuleUpsertRequest,
    TaxCalculationComponentBreakup,
    TaxCalculationLineResult,
    TaxCalculationRequest,
    TaxCalculationResponse,
    TaxConfigurationCloneVersionRequest,
    TaxConfigurationCreateRequest,
    TaxConfigurationUpdateRequest,
    TaxConfigurationValidateActivateRequest,
    TaxRuleInput,
    TaxRuleUpdateRequest,
)
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer
from app.modules.laboratories.models import Laboratory, Tenant

_ALPHABET_MOD36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_ROUNDING_MODE_MAP: dict[str, str] = {
    "HALF_UP": decimal.ROUND_HALF_UP,
    "HALF_EVEN": decimal.ROUND_HALF_EVEN,
    "UP": decimal.ROUND_CEILING,
    "DOWN": decimal.ROUND_DOWN,
}
_SPECIAL_SUPPLY_CATEGORIES = {"EXEMPT", "NIL_RATED", "EXPORT", "SEZ", "REVERSE_CHARGE"}


def _quantize(value: Decimal, decimal_places: int, mode: str) -> Decimal:
    exponent = Decimal("1") if decimal_places <= 0 else Decimal("10") ** (-decimal_places)
    return value.quantize(exponent, rounding=_ROUNDING_MODE_MAP.get(mode, decimal.ROUND_HALF_UP))


def _verify_mod36_gstin_checksum(gstin: str) -> bool:
    if len(gstin) != 15:
        return False
    digit_sum = 0
    for idx, ch in enumerate(gstin[:14]):
        pos = _ALPHABET_MOD36.find(ch)
        if pos < 0:
            return False
        factor = 1 if idx % 2 == 0 else 2
        product = pos * factor
        digit_sum += (product // 36) + (product % 36)
    remainder = digit_sum % 36
    check_index = (36 - remainder) % 36
    return gstin[14] == _ALPHABET_MOD36[check_index]


def compute_mod36_check_digit(gstin_prefix_14: str) -> str:
    """Compute the 15th weighted Mod-36 checksum character for a 14-char GSTIN prefix."""
    clean = gstin_prefix_14.strip().upper()
    if len(clean) != 14:
        raise ValueError("GSTIN prefix must be exactly 14 characters")
    digit_sum = 0
    for idx, ch in enumerate(clean):
        pos = _ALPHABET_MOD36.find(ch)
        if pos < 0:
            raise ValueError(f"Unsupported GSTIN character '{ch}'")
        factor = 1 if idx % 2 == 0 else 2
        product = pos * factor
        digit_sum += (product // 36) + (product % 36)
    remainder = digit_sum % 36
    return _ALPHABET_MOD36[(36 - remainder) % 36]


class TaxEngineService:
    """Single source of truth for Tax/GST config, GSTIN validation, rounding, and calculations."""

    # ------------------------------------------------------------------
    # Tax Configuration Lifecycle & Version History
    # ------------------------------------------------------------------

    @staticmethod
    async def list_tax_configurations(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        is_active: bool | None = None,
    ) -> list[TaxConfiguration]:
        stmt = (
            select(TaxConfiguration)
            .options(
                selectinload(TaxConfiguration.components),
                selectinload(TaxConfiguration.rules),
            )
            .where(TaxConfiguration.tenant_id == tenant_id)
            .order_by(TaxConfiguration.code.asc(), TaxConfiguration.version.desc())
        )
        if is_active is not None:
            stmt = stmt.where(TaxConfiguration.is_active.is_(is_active))
        return list((await db.scalars(stmt)).all())

    @staticmethod
    async def get_tax_configuration(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        config_id: uuid.UUID,
    ) -> TaxConfiguration:
        cfg = await db.scalar(
            select(TaxConfiguration)
            .options(
                selectinload(TaxConfiguration.components),
                selectinload(TaxConfiguration.rules),
            )
            .where(
                TaxConfiguration.id == config_id,
                TaxConfiguration.tenant_id == tenant_id,
            )
        )
        if not cfg:
            raise NotFoundError(f"Tax configuration '{config_id}' was not found.")
        return cfg

    @staticmethod
    async def create_tax_configuration(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: TaxConfigurationCreateRequest,
    ) -> TaxConfiguration:
        existing_v1 = await db.scalar(
            select(TaxConfiguration.id).where(
                TaxConfiguration.tenant_id == tenant_id,
                TaxConfiguration.code == payload.code.strip().upper(),
                TaxConfiguration.version == 1,
            )
        )
        if existing_v1:
            raise ConflictError(
                f"Tax configuration code '{payload.code}' already exists for this laboratory."
            )

        cfg = TaxConfiguration(
            tenant_id=tenant_id,
            code=payload.code.strip().upper(),
            name=payload.name.strip(),
            tax_regime=payload.tax_regime.strip().upper(),
            is_active=False,  # Must be explicitly validated/activated before live billing
            effective_from=payload.effective_from or date.today(),
            effective_to=payload.effective_to,
            version=1,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(cfg)
        await db.flush()

        for comp in payload.components:
            db.add(
                TaxComponent(
                    tenant_id=tenant_id,
                    tax_configuration_id=cfg.id,
                    component_code=comp.component_code.strip().upper(),
                    component_name=comp.component_name.strip(),
                    display_order=comp.display_order,
                    is_active=comp.is_active,
                    created_by=user_id,
                    updated_by=user_id,
                )
            )

        for rule in payload.rules:
            db.add(
                TaxRule(
                    tenant_id=tenant_id,
                    tax_configuration_id=cfg.id,
                    supply_category=rule.supply_category.strip().upper(),
                    place_of_supply_mode=rule.place_of_supply_mode.strip().upper(),
                    component_rates_json=[
                        {
                            "component_code": item.component_code.strip().upper(),
                            "rate_percent": str(item.rate_percent),
                        }
                        for item in rule.component_rates
                    ],
                    is_reverse_charge=rule.is_reverse_charge,
                    effective_from=rule.effective_from or cfg.effective_from,
                    effective_to=rule.effective_to,
                    is_active=False,
                    version=1,
                    created_by=user_id,
                    updated_by=user_id,
                )
            )

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_CONFIGURATION",
            entity_id=cfg.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"code": cfg.code, "version": cfg.version, "is_active": cfg.is_active},
        )
        return await TaxEngineService.get_tax_configuration(db, tenant_id, cfg.id)

    @staticmethod
    async def update_tax_configuration(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        config_id: uuid.UUID,
        payload: TaxConfigurationUpdateRequest,
    ) -> TaxConfiguration:
        cfg = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        if cfg.is_active:
            raise ConflictError(
                "Active validated tax configuration cannot be overwritten in place; create a new effective-dated version instead."
            )

        before = {
            "name": cfg.name,
            "effective_from": str(cfg.effective_from),
            "effective_to": str(cfg.effective_to),
        }
        if payload.name is not None:
            cfg.name = payload.name.strip()
        if payload.effective_from is not None:
            cfg.effective_from = payload.effective_from
        if payload.effective_to is not None:
            if payload.effective_to < cfg.effective_from:
                raise ValidationError("effective_to cannot precede effective_from")
            cfg.effective_to = payload.effective_to
        cfg.updated_by = user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_CONFIGURATION",
            entity_id=cfg.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "name": cfg.name,
                "effective_from": str(cfg.effective_from),
                "effective_to": str(cfg.effective_to),
            },
            change_reason=payload.change_reason,
        )
        return await TaxEngineService.get_tax_configuration(db, tenant_id, cfg.id)

    @staticmethod
    async def clone_tax_configuration_version(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        config_id: uuid.UUID,
        payload: TaxConfigurationCloneVersionRequest,
    ) -> TaxConfiguration:
        """Create a new effective-dated version preserving past tax history cleanly."""
        source = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        max_ver = await db.scalar(
            select(func.max(TaxConfiguration.version)).where(
                TaxConfiguration.tenant_id == tenant_id,
                TaxConfiguration.code == source.code,
            )
        )
        next_ver = int(max_ver or source.version) + 1

        if payload.close_previous_effective_to and source.effective_to is None:
            if payload.effective_from > source.effective_from:
                source.effective_to = date.fromordinal(payload.effective_from.toordinal() - 1)
                source.updated_by = user_id

        new_cfg = TaxConfiguration(
            tenant_id=tenant_id,
            code=source.code,
            name=(payload.name or source.name).strip(),
            tax_regime=source.tax_regime,
            is_active=False,
            effective_from=payload.effective_from,
            effective_to=None,
            version=next_ver,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(new_cfg)
        await db.flush()

        for comp in source.components:
            db.add(
                TaxComponent(
                    tenant_id=tenant_id,
                    tax_configuration_id=new_cfg.id,
                    component_code=comp.component_code,
                    component_name=comp.component_name,
                    display_order=comp.display_order,
                    is_active=True,
                    created_by=user_id,
                    updated_by=user_id,
                )
            )

        if payload.rules is not None:
            for rule in payload.rules:
                db.add(
                    TaxRule(
                        tenant_id=tenant_id,
                        tax_configuration_id=new_cfg.id,
                        supply_category=rule.supply_category.strip().upper(),
                        place_of_supply_mode=rule.place_of_supply_mode.strip().upper(),
                        component_rates_json=[
                            {
                                "component_code": r.component_code.strip().upper(),
                                "rate_percent": str(r.rate_percent),
                            }
                            for r in rule.component_rates
                        ],
                        is_reverse_charge=rule.is_reverse_charge,
                        effective_from=rule.effective_from or new_cfg.effective_from,
                        effective_to=rule.effective_to,
                        is_active=False,
                        version=next_ver,
                        created_by=user_id,
                        updated_by=user_id,
                    )
                )
        else:
            for src_rule in source.rules:
                db.add(
                    TaxRule(
                        tenant_id=tenant_id,
                        tax_configuration_id=new_cfg.id,
                        supply_category=src_rule.supply_category,
                        place_of_supply_mode=src_rule.place_of_supply_mode,
                        component_rates_json=list(src_rule.component_rates_json),
                        is_reverse_charge=src_rule.is_reverse_charge,
                        effective_from=new_cfg.effective_from,
                        effective_to=None,
                        is_active=False,
                        version=next_ver,
                        created_by=user_id,
                        updated_by=user_id,
                    )
                )

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_CONFIGURATION",
            entity_id=new_cfg.id,
            action="CLONE_VERSION",
            changed_by_user_id=user_id,
            before_state={"source_config_id": str(source.id), "source_version": source.version},
            after_state={"version": new_cfg.version, "effective_from": str(new_cfg.effective_from)},
            change_reason=payload.change_reason,
        )
        return await TaxEngineService.get_tax_configuration(db, tenant_id, new_cfg.id)

    @staticmethod
    async def validate_and_activate_tax_configuration(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        config_id: uuid.UUID,
        payload: TaxConfigurationValidateActivateRequest,
    ) -> TaxConfiguration:
        cfg = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        if not cfg.rules:
            raise ValidationError("Cannot activate tax configuration with zero tax rules.")

        before = {"is_active": cfg.is_active, "validated_at": str(cfg.validated_at)}
        cfg.is_active = True
        cfg.validated_by_professional_name = payload.validated_by_professional_name.strip()
        cfg.validated_at = datetime.now(UTC)
        cfg.updated_by = user_id

        for comp in cfg.components:
            comp.is_active = True
            comp.updated_by = user_id

        if payload.activate_rules:
            for rule in cfg.rules:
                rule.is_active = True
                rule.updated_by = user_id

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_CONFIGURATION",
            entity_id=cfg.id,
            action="ACTIVATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "is_active": True,
                "validated_by": cfg.validated_by_professional_name,
                "validated_at": cfg.validated_at.isoformat(),
            },
            change_reason=payload.change_reason,
        )
        return await TaxEngineService.get_tax_configuration(db, tenant_id, cfg.id)

    @staticmethod
    async def deactivate_tax_configuration(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        config_id: uuid.UUID,
        reason: str | None = None,
    ) -> TaxConfiguration:
        cfg = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        cfg.is_active = False
        cfg.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_CONFIGURATION",
            entity_id=cfg.id,
            action="DEACTIVATE",
            changed_by_user_id=user_id,
            before_state={"is_active": True},
            after_state={"is_active": False},
            change_reason=reason,
        )
        return await TaxEngineService.get_tax_configuration(db, tenant_id, cfg.id)

    @staticmethod
    async def add_tax_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        config_id: uuid.UUID,
        payload: TaxRuleInput,
    ) -> TaxRule:
        cfg = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        if cfg.is_active:
            raise ConflictError(
                "Cannot add rules directly to an active tax configuration; create a new version first."
            )
        rule = TaxRule(
            tenant_id=tenant_id,
            tax_configuration_id=cfg.id,
            supply_category=payload.supply_category.strip().upper(),
            place_of_supply_mode=payload.place_of_supply_mode.strip().upper(),
            component_rates_json=[
                {
                    "component_code": item.component_code.strip().upper(),
                    "rate_percent": str(item.rate_percent),
                }
                for item in payload.component_rates
            ],
            is_reverse_charge=payload.is_reverse_charge,
            effective_from=payload.effective_from or cfg.effective_from,
            effective_to=payload.effective_to,
            is_active=payload.is_active,
            version=cfg.version,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(rule)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_RULE",
            entity_id=rule.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "tax_configuration_id": str(cfg.id),
                "supply_category": rule.supply_category,
                "component_rates": rule.component_rates_json,
            },
        )
        return rule

    @staticmethod
    async def update_tax_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        rule_id: uuid.UUID,
        payload: TaxRuleUpdateRequest,
    ) -> TaxRule:
        rule = await db.scalar(
            select(TaxRule).where(TaxRule.id == rule_id, TaxRule.tenant_id == tenant_id)
        )
        if not rule:
            raise NotFoundError(f"Tax rule '{rule_id}' was not found.")
        parent_cfg = await TaxEngineService.get_tax_configuration(
            db, tenant_id, rule.tax_configuration_id
        )
        if parent_cfg.is_active:
            raise ConflictError(
                "Cannot mutate tax rules on an active configuration; clone a new version to retain history."
            )

        before = {
            "supply_category": rule.supply_category,
            "component_rates_json": rule.component_rates_json,
            "is_active": rule.is_active,
        }
        if payload.supply_category is not None:
            rule.supply_category = payload.supply_category.strip().upper()
        if payload.place_of_supply_mode is not None:
            rule.place_of_supply_mode = payload.place_of_supply_mode.strip().upper()
        if payload.component_rates is not None:
            rule.component_rates_json = [
                {
                    "component_code": item.component_code.strip().upper(),
                    "rate_percent": str(item.rate_percent),
                }
                for item in payload.component_rates
            ]
        if payload.is_reverse_charge is not None:
            rule.is_reverse_charge = payload.is_reverse_charge
        if payload.effective_from is not None:
            rule.effective_from = payload.effective_from
        if payload.effective_to is not None:
            if payload.effective_to < rule.effective_from:
                raise ValidationError("effective_to cannot precede effective_from")
            rule.effective_to = payload.effective_to
        if payload.is_active is not None:
            rule.is_active = payload.is_active
        rule.updated_by = user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="TAX_RULE",
            entity_id=rule.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={
                "supply_category": rule.supply_category,
                "component_rates_json": rule.component_rates_json,
                "is_active": rule.is_active,
            },
            change_reason=payload.change_reason,
        )
        return rule

    @staticmethod
    async def list_tax_history(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        config_id: uuid.UUID,
    ) -> list[ConfigurationAuditLog]:
        cfg = await TaxEngineService.get_tax_configuration(db, tenant_id, config_id)
        rule_ids = [r.id for r in cfg.rules]
        target_ids = [cfg.id, *rule_ids]
        return list(
            (
                await db.scalars(
                    select(ConfigurationAuditLog)
                    .where(
                        ConfigurationAuditLog.tenant_id == tenant_id,
                        ConfigurationAuditLog.entity_id.in_(target_ids),
                    )
                    .order_by(ConfigurationAuditLog.created_at.desc())
                )
            ).all()
        )

    # ------------------------------------------------------------------
    # HSN / SAC Master
    # ------------------------------------------------------------------

    @staticmethod
    async def list_hsn_sac(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        is_active: bool | None = None,
    ) -> list[HsnSacMaster]:
        stmt = (
            select(HsnSacMaster)
            .where(or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)))
            .order_by(HsnSacMaster.code.asc())
        )
        if is_active is not None:
            stmt = stmt.where(HsnSacMaster.is_active.is_(is_active))
        return list((await db.scalars(stmt)).all())

    @staticmethod
    async def create_hsn_sac(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: HsnSacCreateRequest,
    ) -> HsnSacMaster:
        code = payload.code.strip().upper()
        exists = await db.scalar(
            select(HsnSacMaster.id).where(
                HsnSacMaster.tenant_id == tenant_id,
                HsnSacMaster.code == code,
            )
        )
        if exists:
            raise ConflictError(f"HSN/SAC code '{code}' already exists.")
        if payload.default_tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.default_tax_configuration_id
            )
        row = HsnSacMaster(
            tenant_id=tenant_id,
            code=code,
            code_type=payload.code_type,
            description=payload.description.strip(),
            default_tax_configuration_id=payload.default_tax_configuration_id,
            effective_from=payload.effective_from or date.today(),
            effective_to=payload.effective_to,
            is_active=payload.is_active,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(row)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="HSN_SAC",
            entity_id=row.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"code": row.code, "code_type": row.code_type, "is_active": row.is_active},
        )
        return row

    @staticmethod
    async def update_hsn_sac(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        hsn_id: uuid.UUID,
        payload: HsnSacUpdateRequest,
    ) -> HsnSacMaster:
        row = await db.scalar(
            select(HsnSacMaster).where(
                HsnSacMaster.id == hsn_id,
                HsnSacMaster.tenant_id == tenant_id,
            )
        )
        if not row:
            raise NotFoundError(f"HSN/SAC record '{hsn_id}' was not found.")
        before = {"description": row.description, "is_active": row.is_active}
        if payload.description is not None:
            row.description = payload.description.strip()
        if payload.default_tax_configuration_id is not None:
            await TaxEngineService.get_tax_configuration(
                db, tenant_id, payload.default_tax_configuration_id
            )
            row.default_tax_configuration_id = payload.default_tax_configuration_id
        if payload.effective_from is not None:
            row.effective_from = payload.effective_from
        if payload.effective_to is not None:
            row.effective_to = payload.effective_to
        if payload.is_active is not None:
            row.is_active = payload.is_active
        row.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="HSN_SAC",
            entity_id=row.id,
            action="UPDATE",
            changed_by_user_id=user_id,
            before_state=before,
            after_state={"description": row.description, "is_active": row.is_active},
            change_reason=payload.change_reason,
        )
        return row

    # ------------------------------------------------------------------
    # GSTIN Validation Rules & Rounding Rules
    # ------------------------------------------------------------------

    @staticmethod
    async def list_gstin_rules(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> list[GstinValidationRule]:
        return list(
            (
                await db.scalars(
                    select(GstinValidationRule).where(
                        or_(
                            GstinValidationRule.tenant_id == tenant_id,
                            GstinValidationRule.tenant_id.is_(None),
                        )
                    )
                )
            ).all()
        )

    @staticmethod
    async def upsert_gstin_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: GstinValidationRuleUpsertRequest,
    ) -> GstinValidationRule:
        country = payload.country_code.strip().upper()
        rule = await db.scalar(
            select(GstinValidationRule).where(
                GstinValidationRule.tenant_id == tenant_id,
                GstinValidationRule.country_code == country,
            )
        )
        if not rule:
            rule = GstinValidationRule(
                tenant_id=tenant_id,
                country_code=country,
                regex_pattern=payload.regex_pattern,
                checksum_algorithm=payload.checksum_algorithm.strip().upper(),
                state_code_map_json=payload.state_code_map_json,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(rule)
        else:
            rule.regex_pattern = payload.regex_pattern
            rule.checksum_algorithm = payload.checksum_algorithm.strip().upper()
            rule.state_code_map_json = payload.state_code_map_json
            rule.is_active = payload.is_active
            rule.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="GSTIN_VALIDATION_RULE",
            entity_id=rule.id,
            action="UPSERT",
            changed_by_user_id=user_id,
            after_state={"country_code": rule.country_code, "algorithm": rule.checksum_algorithm},
        )
        return rule

    @staticmethod
    async def validate_gstin(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        raw_gstin: str,
        *,
        country_code: str | None = None,
    ) -> GstinValidateResponse:
        """Validate a GSTIN using tenant/platform rule configuration (regex + state map + Mod-36)."""
        normalized = re.sub(r"[\s\-]", "", raw_gstin).upper()
        stmt = select(GstinValidationRule).where(
            GstinValidationRule.is_active.is_(True),
            or_(
                GstinValidationRule.tenant_id == tenant_id,
                GstinValidationRule.tenant_id.is_(None),
            ),
        )
        if country_code:
            stmt = stmt.where(GstinValidationRule.country_code == country_code.strip().upper())
        # Prefer tenant-specific override over platform starter rule
        rules = list((await db.scalars(stmt)).all())
        rules.sort(key=lambda r: 0 if r.tenant_id is not None else 1)
        if not rules:
            raise ValidationError("No active GSTIN validation rule configured.")
        rule = rules[0]

        errors: list[str] = []
        if not re.match(rule.regex_pattern, normalized):
            errors.append("GSTIN does not match configured format pattern.")

        state_code = normalized[:2] if len(normalized) >= 2 else None
        state_name = rule.state_code_map_json.get(state_code) if state_code else None
        if not state_name:
            errors.append(f"State code '{state_code}' is not recognized in configured state map.")

        if rule.checksum_algorithm == "INDIA_GSTIN_MOD36" and not _verify_mod36_gstin_checksum(
            normalized
        ):
            errors.append("GSTIN checksum digit verification failed.")

        pan_extracted = normalized[2:12] if len(normalized) >= 12 else None
        return GstinValidateResponse(
            is_valid=len(errors) == 0,
            normalized_gstin=normalized,
            state_code=state_code,
            state_name=state_name,
            pan_extracted=pan_extracted,
            checksum_algorithm=rule.checksum_algorithm,
            errors=errors,
        )

    @staticmethod
    async def list_rounding_rules(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> list[RoundingRule]:
        return list(
            (
                await db.scalars(
                    select(RoundingRule).where(
                        or_(RoundingRule.tenant_id == tenant_id, RoundingRule.tenant_id.is_(None))
                    )
                )
            ).all()
        )

    @staticmethod
    async def upsert_rounding_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: RoundingRuleUpsertRequest,
    ) -> RoundingRule:
        code = payload.code.strip().upper()
        if payload.is_default:
            existing_defaults = list(
                (
                    await db.scalars(
                        select(RoundingRule).where(
                            RoundingRule.tenant_id == tenant_id,
                            RoundingRule.is_default.is_(True),
                        )
                    )
                ).all()
            )
            for row in existing_defaults:
                row.is_default = False

        rule = await db.scalar(
            select(RoundingRule).where(
                RoundingRule.tenant_id == tenant_id,
                RoundingRule.code == code,
            )
        )
        if not rule:
            rule = RoundingRule(
                tenant_id=tenant_id,
                code=code,
                rounding_scope=payload.rounding_scope,
                rounding_mode=payload.rounding_mode,
                decimal_places=payload.decimal_places,
                emit_round_off_line=payload.emit_round_off_line,
                is_default=payload.is_default,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(rule)
        else:
            rule.rounding_scope = payload.rounding_scope
            rule.rounding_mode = payload.rounding_mode
            rule.decimal_places = payload.decimal_places
            rule.emit_round_off_line = payload.emit_round_off_line
            rule.is_default = payload.is_default
            rule.is_active = payload.is_active
            rule.updated_by = user_id
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="ROUNDING_RULE",
            entity_id=rule.id,
            action="UPSERT",
            changed_by_user_id=user_id,
            after_state={
                "code": rule.code,
                "scope": rule.rounding_scope,
                "mode": rule.rounding_mode,
                "decimal_places": rule.decimal_places,
                "is_default": rule.is_default,
            },
        )
        return rule

    # ------------------------------------------------------------------
    # Tax Calculation Engine
    # ------------------------------------------------------------------

    @staticmethod
    async def _resolve_rounding_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        rounding_rule_code: str | None,
    ) -> RoundingRule:
        stmt = select(RoundingRule).where(
            RoundingRule.is_active.is_(True),
            or_(RoundingRule.tenant_id == tenant_id, RoundingRule.tenant_id.is_(None)),
        )
        if rounding_rule_code:
            stmt = stmt.where(RoundingRule.code == rounding_rule_code.strip().upper())
        else:
            stmt = stmt.where(RoundingRule.is_default.is_(True))
        rules = list((await db.scalars(stmt)).all())
        rules.sort(key=lambda r: 0 if r.tenant_id is not None else 1)
        if not rules:
            raise ValidationError("No active rounding rule configured.")
        return rules[0]

    @staticmethod
    async def _resolve_state_codes_and_supply(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: TaxCalculationRequest,
    ) -> tuple[str | None, str | None, str]:
        lab_state = payload.lab_state_code
        if not lab_state:
            tenant_row = await db.scalar(select(Tenant).where(Tenant.id == tenant_id))
            lab = (
                await db.scalar(select(Laboratory).where(Laboratory.id == tenant_row.laboratory_id))
                if tenant_row
                else None
            )
            if lab and lab.state_code:
                lab_state = lab.state_code

        pos_state = payload.place_of_supply_state_code
        if not pos_state and payload.customer_id is not None:
            cust = await db.scalar(
                select(Customer).where(
                    Customer.id == payload.customer_id,
                    Customer.tenant_id == tenant_id,
                )
            )
            if cust:
                pos_state = cust.state_code
                if not pos_state and cust.encrypted_gstin:
                    decrypted = CustomerCrypto.decrypt_field(cust.encrypted_gstin)
                    if decrypted and len(decrypted.strip()) >= 2:
                        pos_state = decrypted.strip()[:2]

        if payload.override_supply_category:
            supply_category = payload.override_supply_category.strip().upper()
            return lab_state, pos_state, supply_category

        if not lab_state or not pos_state:
            raise ValidationError(
                "Laboratory state_code and customer/place_of_supply state_code are required unless supply category is explicitly overridden."
            )

        supply_category = "INTRA_STATE" if lab_state.strip() == pos_state.strip() else "INTER_STATE"
        return lab_state.strip(), pos_state.strip(), supply_category

    @staticmethod
    async def _resolve_active_tax_config_and_rule(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        tax_configuration_id: uuid.UUID | None,
        hsn_sac_id: uuid.UUID | None,
        supply_category: str,
        as_of_date: date,
        is_reverse_charge: bool,
    ) -> tuple[TaxConfiguration, TaxRule, str | None]:
        hsn_code: str | None = None
        resolved_cfg_id = tax_configuration_id

        if hsn_sac_id is not None:
            hsn = await db.scalar(
                select(HsnSacMaster).where(
                    HsnSacMaster.id == hsn_sac_id,
                    or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)),
                )
            )
            if not hsn:
                raise NotFoundError(f"HSN/SAC record '{hsn_sac_id}' was not found.")
            if not hsn.is_active:
                raise ValidationError(
                    f"HSN/SAC '{hsn.code}' is inactive and must be reviewed and activated before billing."
                )
            hsn_code = hsn.code
            if resolved_cfg_id is None:
                resolved_cfg_id = hsn.default_tax_configuration_id

        if resolved_cfg_id is None:
            raise ValidationError(
                "tax_configuration_id (or HSN/SAC with default tax configuration) is required."
            )

        cfg = await db.scalar(
            select(TaxConfiguration).where(
                TaxConfiguration.id == resolved_cfg_id,
                TaxConfiguration.tenant_id == tenant_id,
            )
        )
        if not cfg:
            raise NotFoundError(f"Tax configuration '{resolved_cfg_id}' was not found.")
        if not cfg.is_active:
            raise ValidationError(
                f"Tax configuration '{cfg.code}' is inactive and must be validated/activated by a tax professional before billing."
            )
        if not (
            cfg.effective_from <= as_of_date
            and (cfg.effective_to is None or cfg.effective_to >= as_of_date)
        ):
            raise ValidationError(
                f"Tax configuration '{cfg.code}' (v{cfg.version}) is not effective on {as_of_date.isoformat()}."
            )

        rules = list(
            (
                await db.scalars(
                    select(TaxRule)
                    .where(
                        TaxRule.tenant_id == tenant_id,
                        TaxRule.tax_configuration_id == cfg.id,
                        TaxRule.is_active.is_(True),
                        TaxRule.effective_from <= as_of_date,
                        or_(TaxRule.effective_to.is_(None), TaxRule.effective_to >= as_of_date),
                    )
                    .order_by(TaxRule.effective_from.desc(), TaxRule.version.desc())
                )
            ).all()
        )
        matched_rule: TaxRule | None = None
        if is_reverse_charge:
            for candidate in rules:
                if candidate.supply_category == supply_category and candidate.is_reverse_charge:
                    matched_rule = candidate
                    break
            if matched_rule is None:
                for candidate in rules:
                    if candidate.supply_category == "REVERSE_CHARGE":
                        matched_rule = candidate
                        break
        if matched_rule is None:
            for candidate in rules:
                if candidate.supply_category == supply_category and not candidate.is_reverse_charge:
                    matched_rule = candidate
                    break
        if matched_rule is None:
            for candidate in rules:
                if candidate.supply_category == supply_category:
                    matched_rule = candidate
                    break

        if matched_rule is None:
            raise ValidationError(
                f"No active effective-dated tax rule found in '{cfg.code}' for supply category '{supply_category}' on {as_of_date.isoformat()}."
            )
        return cfg, matched_rule, hsn_code

    @staticmethod
    async def resolve_default_tax_config_id(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        as_of_date: date,
        hsn_sac_id: uuid.UUID | None = None,
        hsn_sac_code: str | None = None,
    ) -> uuid.UUID | None:
        """Resolve an active effective-dated TaxConfiguration from HSN/SAC or tenant default."""
        if hsn_sac_id is not None:
            hsn = await db.scalar(
                select(HsnSacMaster).where(
                    HsnSacMaster.id == hsn_sac_id,
                    or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)),
                    HsnSacMaster.is_active.is_(True),
                )
            )
            if hsn and hsn.default_tax_configuration_id is not None:
                cfg = await db.scalar(
                    select(TaxConfiguration).where(
                        TaxConfiguration.id == hsn.default_tax_configuration_id,
                        TaxConfiguration.tenant_id == tenant_id,
                        TaxConfiguration.is_active.is_(True),
                        TaxConfiguration.effective_from <= as_of_date,
                        or_(
                            TaxConfiguration.effective_to.is_(None),
                            TaxConfiguration.effective_to >= as_of_date,
                        ),
                    )
                )
                if cfg:
                    return cfg.id

        if hsn_sac_code and hsn_sac_code.strip():
            hsn_by_code = await db.scalar(
                select(HsnSacMaster)
                .where(
                    HsnSacMaster.code == hsn_sac_code.strip(),
                    or_(HsnSacMaster.tenant_id == tenant_id, HsnSacMaster.tenant_id.is_(None)),
                    HsnSacMaster.is_active.is_(True),
                )
                .order_by(HsnSacMaster.tenant_id.desc().nullslast())
                .limit(1)
            )
            if hsn_by_code and hsn_by_code.default_tax_configuration_id is not None:
                cfg = await db.scalar(
                    select(TaxConfiguration).where(
                        TaxConfiguration.id == hsn_by_code.default_tax_configuration_id,
                        TaxConfiguration.tenant_id == tenant_id,
                        TaxConfiguration.is_active.is_(True),
                        TaxConfiguration.effective_from <= as_of_date,
                        or_(
                            TaxConfiguration.effective_to.is_(None),
                            TaxConfiguration.effective_to >= as_of_date,
                        ),
                    )
                )
                if cfg:
                    return cfg.id

        default_cfg = await db.scalar(
            select(TaxConfiguration)
            .where(
                TaxConfiguration.tenant_id == tenant_id,
                TaxConfiguration.is_active.is_(True),
                TaxConfiguration.effective_from <= as_of_date,
                or_(
                    TaxConfiguration.effective_to.is_(None),
                    TaxConfiguration.effective_to >= as_of_date,
                ),
            )
            .order_by(TaxConfiguration.effective_from.desc(), TaxConfiguration.version.desc())
            .limit(1)
        )
        return default_cfg.id if default_cfg else None

    @staticmethod
    async def calculate_tax(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        payload: TaxCalculationRequest,
    ) -> TaxCalculationResponse:
        """Execute deterministic Decimal GST/Tax calculation using active effective-dated rules."""
        as_of_date = payload.as_of_date or date.today()
        rounding_rule = await TaxEngineService._resolve_rounding_rule(
            db, tenant_id, payload.rounding_rule_code
        )
        lab_state, pos_state, base_supply = await TaxEngineService._resolve_state_codes_and_supply(
            db, tenant_id, payload
        )

        dp = rounding_rule.decimal_places
        rmode = rounding_rule.rounding_mode

        raw_comp_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        line_results: list[TaxCalculationLineResult] = []
        taxable_subtotal = Decimal("0.00")
        unrounded_tax_sum = Decimal("0.00")

        for idx, line in enumerate(payload.lines, start=1):
            line_supply = (
                line.override_supply_category.strip().upper()
                if line.override_supply_category
                else base_supply
            )
            cfg, rule, hsn_code = await TaxEngineService._resolve_active_tax_config_and_rule(
                db,
                tenant_id,
                tax_configuration_id=line.tax_configuration_id,
                hsn_sac_id=line.hsn_sac_id,
                supply_category=line_supply,
                as_of_date=as_of_date,
                is_reverse_charge=payload.is_reverse_charge,
            )

            line_taxable = _quantize(line.taxable_value, 2, rmode)
            taxable_subtotal += line_taxable

            comp_breakups: list[TaxCalculationComponentBreakup] = []
            line_comp_map: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
            total_rate_pct = Decimal("0.00")
            line_raw_tax = Decimal("0.00")

            # Exempt / Nil-rated / Export / Zero-rate rules carry empty component_rates_json or 0% rates
            rates_list = (
                [] if line_supply in {"EXEMPT", "NIL_RATED"} else (rule.component_rates_json or [])
            )

            for rate_item in rates_list:
                comp_code = str(rate_item["component_code"]).strip().upper()
                rate_pct = Decimal(str(rate_item["rate_percent"]))
                total_rate_pct += rate_pct
                raw_amt = line_taxable * (rate_pct / Decimal("100"))
                line_raw_tax += raw_amt
                raw_comp_totals[comp_code] += raw_amt

                display_amt = (
                    _quantize(raw_amt, dp, rmode)
                    if rounding_rule.rounding_scope == "LINE_LEVEL"
                    else _quantize(raw_amt, 2, rmode)
                )
                line_comp_map[comp_code] += display_amt
                comp_breakups.append(
                    TaxCalculationComponentBreakup(
                        component_code=comp_code,
                        rate_percent=rate_pct,
                        tax_amount=display_amt,
                    )
                )

            unrounded_tax_sum += line_raw_tax
            line_tax_total = sum((c.tax_amount for c in comp_breakups), Decimal("0.00"))
            cgst_l = line_comp_map.get("CGST", Decimal("0.00"))
            sgst_l = line_comp_map.get("SGST", Decimal("0.00"))
            igst_l = line_comp_map.get("IGST", Decimal("0.00"))
            cess_l = line_comp_map.get("CESS", Decimal("0.00"))

            line_results.append(
                TaxCalculationLineResult(
                    line_index=idx,
                    line_reference=line.line_reference,
                    taxable_value=line_taxable,
                    tax_configuration_id=cfg.id,
                    tax_rule_id=rule.id,
                    hsn_sac_code=hsn_code,
                    supply_category=line_supply,
                    is_reverse_charge=bool(rule.is_reverse_charge or payload.is_reverse_charge),
                    total_tax_rate_percent=total_rate_pct,
                    components=comp_breakups,
                    cgst_amount=cgst_l,
                    sgst_amount=sgst_l,
                    igst_amount=igst_l,
                    cess_amount=cess_l,
                    tax_amount=line_tax_total,
                    line_total=line_taxable + line_tax_total,
                )
            )

        if rounding_rule.rounding_scope == "LINE_LEVEL":
            comp_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
            for lr in line_results:
                for cb in lr.components:
                    comp_totals[cb.component_code] += cb.tax_amount
            total_tax_amount = sum(comp_totals.values(), Decimal("0.00"))
            rounded_grand_total = _quantize(taxable_subtotal + total_tax_amount, dp, rmode)
            round_off_amount = (
                _quantize(
                    rounded_grand_total - (taxable_subtotal + total_tax_amount),
                    2,
                    rmode,
                )
                if rounding_rule.emit_round_off_line
                else Decimal("0.00")
            )
        else:
            comp_totals = {
                code: _quantize(raw_val, 2, rmode) for code, raw_val in raw_comp_totals.items()
            }
            total_tax_amount = sum(comp_totals.values(), Decimal("0.00"))
            unrounded_payable = taxable_subtotal + total_tax_amount
            rounded_grand_total = _quantize(unrounded_payable, dp, rmode)
            round_off_amount = (
                _quantize(rounded_grand_total - unrounded_payable, 2, rmode)
                if rounding_rule.emit_round_off_line
                else Decimal("0.00")
            )
            if not rounding_rule.emit_round_off_line and dp > 0:
                rounded_grand_total = unrounded_payable

        cgst_total = comp_totals.get("CGST", Decimal("0.00"))
        sgst_total = comp_totals.get("SGST", Decimal("0.00"))
        igst_total = comp_totals.get("IGST", Decimal("0.00"))
        cess_total = comp_totals.get("CESS", Decimal("0.00"))
        other_tax = total_tax_amount - (cgst_total + sgst_total + igst_total + cess_total)

        any_rcm = any(lr.is_reverse_charge for lr in line_results)
        return TaxCalculationResponse(
            as_of_date=as_of_date,
            lab_state_code=lab_state,
            place_of_supply_state_code=pos_state,
            supply_category=base_supply,
            is_reverse_charge=any_rcm,
            rounding_rule_code=rounding_rule.code,
            rounding_scope=rounding_rule.rounding_scope,
            rounding_mode=rounding_rule.rounding_mode,
            taxable_subtotal=taxable_subtotal,
            cgst_amount=cgst_total,
            sgst_amount=sgst_total,
            igst_amount=igst_total,
            cess_amount=cess_total,
            other_tax_amount=other_tax,
            total_tax_amount=total_tax_amount,
            round_off_amount=round_off_amount,
            grand_total=rounded_grand_total,
            component_totals=dict(comp_totals),
            lines=line_results,
        )
