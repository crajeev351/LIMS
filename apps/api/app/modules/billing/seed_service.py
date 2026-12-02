"""Idempotent Module 9 Starter Seed Loader.

Loads all tenant-editable starter definitions (payment methods, ageing buckets,
expense categories, financial workflow states & transitions, reason catalogue
entries, document labels, collection statuses, rounding rules, GSTIN rules,
approval policies, financial report definitions, and INACTIVE sample tax/HSN
templates) strictly from versioned JSON files under ``apps/api/data/seeds/``.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.models_config import (
    AgeingBucketDefinition,
    ApprovalPolicy,
    BillingTriggerPolicy,
    CollectionStatusMaster,
    CreditPolicy,
    DocumentLabel,
    ExpenseCategory,
    FinancialReportDefinition,
    GstinValidationRule,
    HsnSacMaster,
    PaymentMethodConfig,
    RoundingRule,
    TaxComponent,
    TaxConfiguration,
    TaxRule,
)
from app.modules.scheduling.models import (
    NotificationTemplate,
    ReasonCatalogue,
    WorkflowStateDefinition,
    WorkflowTransition,
)

SEEDS_DIR = Path(__file__).resolve().parents[3] / "data" / "seeds"


def _load_seed_json(filename: str) -> Any:
    path = SEEDS_DIR / filename
    return json.loads(path.read_text(encoding="utf-8"))


async def load_policies_and_labels_catalogue() -> dict[str, Any]:
    """Return the versioned policies & labels seed dictionary."""
    data = _load_seed_json("module9_policies_and_labels.json")
    return dict(data) if isinstance(data, dict) else {}


async def seed_billing_starters(db: AsyncSession) -> dict[str, int]:
    """Idempotently load platform starter records (tenant_id=NULL) for Module 9."""
    inserted: dict[str, int] = {}

    # 1. Payment Methods
    payment_methods = _load_seed_json("module9_payment_methods.json")
    inserted["payment_methods"] = 0
    for row in payment_methods:
        exists = await db.scalar(
            select(PaymentMethodConfig.id).where(
                PaymentMethodConfig.tenant_id.is_(None),
                PaymentMethodConfig.code == row["code"],
            )
        )
        if not exists:
            db.add(PaymentMethodConfig(tenant_id=None, **row))
            inserted["payment_methods"] += 1

    # 2. Ageing Buckets
    ageing_buckets = _load_seed_json("module9_ageing_buckets.json")
    inserted["ageing_buckets"] = 0
    for row in ageing_buckets:
        exists = await db.scalar(
            select(AgeingBucketDefinition.id).where(
                AgeingBucketDefinition.tenant_id.is_(None),
                AgeingBucketDefinition.code == row["code"],
            )
        )
        if not exists:
            db.add(AgeingBucketDefinition(tenant_id=None, **row))
            inserted["ageing_buckets"] += 1

    # 3. Expense Categories
    expense_categories = _load_seed_json("module9_expense_categories.json")
    inserted["expense_categories"] = 0
    for row in expense_categories:
        exists = await db.scalar(
            select(ExpenseCategory.id).where(
                ExpenseCategory.tenant_id.is_(None),
                ExpenseCategory.code == row["code"],
            )
        )
        if not exists:
            db.add(ExpenseCategory(tenant_id=None, **row))
            inserted["expense_categories"] += 1

    # 4. Workflow States & Transitions
    wf_data = _load_seed_json("module9_workflow_states.json")
    inserted["workflow_states"] = 0
    known_wf_state_keys = {
        "workflow_code",
        "state_code",
        "display_name",
        "display_order",
        "color_code",
        "is_terminal",
        "locks_editing",
        "posts_to_ledger",
        "counts_as_outstanding",
        "is_immutable",
        "is_financial_terminal",
        "allows_billing",
    }
    for row in wf_data.get("states", []):
        existing_state = await db.scalar(
            select(WorkflowStateDefinition).where(
                WorkflowStateDefinition.tenant_id.is_(None),
                WorkflowStateDefinition.workflow_code == row["workflow_code"],
                WorkflowStateDefinition.state_code == row["state_code"],
            )
        )
        extra_meta = {k: v for k, v in row.items() if k not in known_wf_state_keys}
        if not existing_state:
            payload = {k: row[k] for k in known_wf_state_keys if k in row}
            db.add(
                WorkflowStateDefinition(
                    tenant_id=None,
                    custom_metadata=extra_meta or None,
                    **payload,
                )
            )
            inserted["workflow_states"] += 1
        else:
            existing_state.posts_to_ledger = row.get("posts_to_ledger", False)
            existing_state.counts_as_outstanding = row.get("counts_as_outstanding", False)
            existing_state.is_immutable = row.get("is_immutable", False)
            existing_state.is_financial_terminal = row.get("is_financial_terminal", False)
            existing_state.allows_billing = row.get("allows_billing", False)
            if extra_meta:
                existing_state.custom_metadata = {
                    **(existing_state.custom_metadata or {}),
                    **extra_meta,
                }

    inserted["workflow_transitions"] = 0
    for row in wf_data.get("transitions", []):
        exists = await db.scalar(
            select(WorkflowTransition.id).where(
                WorkflowTransition.tenant_id.is_(None),
                WorkflowTransition.workflow_code == row["workflow_code"],
                WorkflowTransition.from_state_code == row["from_state_code"],
                WorkflowTransition.to_state_code == row["to_state_code"],
            )
        )
        if not exists:
            db.add(WorkflowTransition(tenant_id=None, **row))
            inserted["workflow_transitions"] += 1

    # 5. Financial Reason Catalogue Entries
    reasons = _load_seed_json("module9_reason_catalogue.json")
    inserted["reasons"] = 0
    for row in reasons:
        exists = await db.scalar(
            select(ReasonCatalogue.id).where(
                ReasonCatalogue.tenant_id.is_(None),
                ReasonCatalogue.category == row["category"],
                ReasonCatalogue.code == row["code"],
            )
        )
        if not exists:
            db.add(ReasonCatalogue(tenant_id=None, **row))
            inserted["reasons"] += 1

    # 6. Labels, Collection Statuses, Rounding, GSTIN Rules, Approval Policies, Reports
    policies_data = _load_seed_json("module9_policies_and_labels.json")

    inserted["document_labels"] = 0
    for row in policies_data.get("document_labels", []):
        exists = await db.scalar(
            select(DocumentLabel.id).where(
                DocumentLabel.tenant_id.is_(None),
                DocumentLabel.code == row["code"],
                DocumentLabel.locale == row["locale"],
            )
        )
        if not exists:
            db.add(DocumentLabel(tenant_id=None, **row))
            inserted["document_labels"] += 1

    inserted["collection_statuses"] = 0
    for row in policies_data.get("collection_statuses", []):
        exists = await db.scalar(
            select(CollectionStatusMaster.id).where(
                CollectionStatusMaster.tenant_id.is_(None),
                CollectionStatusMaster.code == row["code"],
            )
        )
        if not exists:
            db.add(CollectionStatusMaster(tenant_id=None, **row))
            inserted["collection_statuses"] += 1

    inserted["rounding_rules"] = 0
    for row in policies_data.get("rounding_rules", []):
        exists = await db.scalar(
            select(RoundingRule.id).where(
                RoundingRule.tenant_id.is_(None),
                RoundingRule.code == row["code"],
            )
        )
        if not exists:
            db.add(RoundingRule(tenant_id=None, **row))
            inserted["rounding_rules"] += 1

    inserted["gstin_validation_rules"] = 0
    for row in policies_data.get("gstin_validation_rules", []):
        exists = await db.scalar(
            select(GstinValidationRule.id).where(
                GstinValidationRule.tenant_id.is_(None),
                GstinValidationRule.country_code == row["country_code"],
            )
        )
        if not exists:
            db.add(GstinValidationRule(tenant_id=None, **row))
            inserted["gstin_validation_rules"] += 1

    inserted["approval_policies"] = 0
    for row in policies_data.get("approval_policies", []):
        threshold = Decimal(str(row["min_amount_threshold"]))
        exists = await db.scalar(
            select(ApprovalPolicy.id).where(
                ApprovalPolicy.tenant_id.is_(None),
                ApprovalPolicy.subject_type == row["subject_type"],
                ApprovalPolicy.min_amount_threshold == threshold,
            )
        )
        if not exists:
            db.add(
                ApprovalPolicy(
                    tenant_id=None,
                    subject_type=row["subject_type"],
                    required_levels=row["required_levels"],
                    min_amount_threshold=threshold,
                    approver_role_codes_json=row["approver_role_codes_json"],
                    enforce_maker_checker=row["enforce_maker_checker"],
                )
            )
            inserted["approval_policies"] += 1

    inserted["financial_report_definitions"] = 0
    for row in policies_data.get("financial_report_definitions", []):
        exists = await db.scalar(
            select(FinancialReportDefinition.id).where(
                FinancialReportDefinition.tenant_id.is_(None),
                FinancialReportDefinition.report_code == row["report_code"],
            )
        )
        if not exists:
            db.add(FinancialReportDefinition(tenant_id=None, **row))
            inserted["financial_report_definitions"] += 1

    inserted["notification_templates"] = await ensure_billing_notification_templates(db)

    await db.flush()
    await ensure_module9_rbac_templates(db)
    return inserted


async def ensure_billing_notification_templates(
    db: AsyncSession,
    tenant_id: uuid.UUID | None = None,
) -> int:
    """Idempotently seed Module 9 multi-channel notification templates from JSON."""
    policies_data = _load_seed_json("module9_policies_and_labels.json")
    added = 0
    for evt in policies_data.get("notification_events", []):
        event_code = str(evt["event_code"])
        title_tpl = str(evt["title_template"])
        body_tpl = str(evt["body_template"])
        wa_tpl = str(evt.get("whatsapp_template") or "").strip()
        for chan in evt.get("channels", ["IN_APP"]):
            chan_code = str(chan).upper()
            tpl_body = wa_tpl if chan_code == "WHATSAPP" and wa_tpl else body_tpl
            cond = (
                NotificationTemplate.tenant_id.is_(None)
                if tenant_id is None
                else NotificationTemplate.tenant_id == tenant_id
            )
            exists = await db.scalar(
                select(NotificationTemplate.id).where(
                    cond,
                    NotificationTemplate.event_code == event_code,
                    NotificationTemplate.channel == chan_code,
                )
            )
            if not exists:
                db.add(
                    NotificationTemplate(
                        tenant_id=tenant_id,
                        event_code=event_code,
                        channel=chan_code,
                        title_template=title_tpl[:200],
                        body_template=tpl_body,
                        is_active=True,
                    )
                )
                added += 1
    await db.flush()
    return added


async def seed_tenant_billing_defaults(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    include_inactive_tax_samples: bool = True,
) -> dict[str, int]:
    """Idempotently initialize tenant-owned default billing policies and inactive tax templates."""
    await seed_billing_starters(db)

    policies_data = _load_seed_json("module9_policies_and_labels.json")
    inserted: dict[str, int] = {
        "credit_policies": 0,
        "billing_trigger_policies": 0,
        "inactive_tax_configs": 0,
        "inactive_hsn_sac": 0,
    }

    existing_credit = await db.scalar(
        select(CreditPolicy.id).where(CreditPolicy.tenant_id == tenant_id)
    )
    if not existing_credit:
        db.add(CreditPolicy(tenant_id=tenant_id, **policies_data["default_credit_policy"]))
        inserted["credit_policies"] = 1

    existing_trigger = await db.scalar(
        select(BillingTriggerPolicy.id).where(BillingTriggerPolicy.tenant_id == tenant_id)
    )
    if not existing_trigger:
        db.add(
            BillingTriggerPolicy(
                tenant_id=tenant_id,
                **policies_data["default_billing_trigger_policy"],
            )
        )
        inserted["billing_trigger_policies"] = 1

    # Seed M9 document numbering defaults idempotently via shared NumberingService
    from app.modules.configuration.numbering_service import NumberingService

    inserted["numbering_sequences"] = 0
    for entity_code in policies_data.get("default_numbering_sequences", {}):
        await NumberingService.get_or_create_sequence(
            db=db,
            tenant_id=tenant_id,
            entity_type=entity_code,
            lock_for_update=False,
        )
        inserted["numbering_sequences"] += 1

    if include_inactive_tax_samples:
        tax_sample = _load_seed_json("module9_tax_sample_inactive.json")
        default_cfg_id: uuid.UUID | None = None
        for cfg in tax_sample.get("tax_configurations", []):
            existing_cfg = await db.scalar(
                select(TaxConfiguration).where(
                    TaxConfiguration.tenant_id == tenant_id,
                    TaxConfiguration.code == cfg["code"],
                    TaxConfiguration.version == 1,
                )
            )
            if not existing_cfg:
                # Always enforce inactive starter status until CA/tax professional validates & activates
                existing_cfg = TaxConfiguration(
                    tenant_id=tenant_id,
                    code=cfg["code"],
                    name=cfg["name"],
                    tax_regime=cfg["tax_regime"],
                    is_active=False,
                    version=1,
                )
                db.add(existing_cfg)
                await db.flush()
                inserted["inactive_tax_configs"] += 1

                for comp in cfg.get("components", []):
                    db.add(
                        TaxComponent(
                            tenant_id=tenant_id,
                            tax_configuration_id=existing_cfg.id,
                            component_code=comp["component_code"],
                            component_name=comp["component_name"],
                            display_order=comp["display_order"],
                            is_active=False,
                        )
                    )
                for rule in cfg.get("rules", []):
                    db.add(
                        TaxRule(
                            tenant_id=tenant_id,
                            tax_configuration_id=existing_cfg.id,
                            supply_category=rule["supply_category"],
                            place_of_supply_mode=rule["place_of_supply_mode"],
                            component_rates_json=rule["component_rates_json"],
                            is_reverse_charge=rule.get("is_reverse_charge", False),
                            is_active=False,
                        )
                    )
            if default_cfg_id is None:
                default_cfg_id = existing_cfg.id

        for hsn in tax_sample.get("hsn_sac_samples", []):
            exists_hsn = await db.scalar(
                select(HsnSacMaster.id).where(
                    HsnSacMaster.tenant_id == tenant_id,
                    HsnSacMaster.code == hsn["code"],
                )
            )
            if not exists_hsn:
                db.add(
                    HsnSacMaster(
                        tenant_id=tenant_id,
                        code=hsn["code"],
                        code_type=hsn["code_type"],
                        description=hsn["description"],
                        default_tax_configuration_id=default_cfg_id,
                        is_active=False,
                    )
                )
                inserted["inactive_hsn_sac"] += 1

    await db.flush()
    return inserted


async def ensure_module9_rbac_templates(db: AsyncSession) -> dict[str, int]:
    """Idempotently seed Module 9 permissions & system role templates from versioned JSON."""
    from app.modules.access_control.models import Permission, Role, RolePermission

    policies_data = _load_seed_json("module9_policies_and_labels.json")
    counts = {"permissions": 0, "roles": 0, "role_permissions": 0}

    for mod_entry in policies_data.get("module9_permissions_seed", []):
        module_name = str(mod_entry["module"])
        for action_name in mod_entry.get("actions", []):
            act = str(action_name)
            code = f"{module_name}:{act}:all"
            exists = await db.scalar(select(Permission.id).where(Permission.code == code))
            if not exists:
                db.add(
                    Permission(
                        module=module_name,
                        action=act,
                        scope="all",
                        code=code,
                        name=f"{module_name} {act.title()} (All)",
                        description=f"Module 9 billing operation permission: {code}",
                        is_active=True,
                    )
                )
                counts["permissions"] += 1
    await db.flush()

    for tpl in policies_data.get("module9_role_templates", []):
        role_code = str(tpl["code"])
        role = await db.scalar(select(Role).where(Role.tenant_id.is_(None), Role.code == role_code))
        if role is None:
            role = Role(
                tenant_id=None,
                name=str(tpl["name"]),
                code=role_code,
                description=str(tpl["description"]),
                is_system_template=True,
                is_active=True,
                can_approve_work=bool(tpl.get("can_approve_work", False)),
                can_access_sensitive=bool(tpl.get("can_access_sensitive", False)),
            )
            db.add(role)
            await db.flush()
            counts["roles"] += 1

        for grant in tpl.get("grants", []):
            mod = str(grant["module"])
            acts = [str(a) for a in grant.get("actions", [])]
            perms = list(
                (
                    await db.scalars(
                        select(Permission).where(
                            Permission.module == mod,
                            Permission.action.in_(acts),
                            Permission.scope == "all",
                        )
                    )
                ).all()
            )
            for p in perms:
                rp_exists = await db.scalar(
                    select(RolePermission.id).where(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_id == p.id,
                    )
                )
                if not rp_exists:
                    db.add(RolePermission(tenant_id=None, role_id=role.id, permission_id=p.id))
                    counts["role_permissions"] += 1

    await db.flush()
    return counts
