"""Module 9 Part L9.11 — Operational Expenses & Vendors (Basic Tracking Only).

Scope boundary: Basic laboratory spend visibility & optional equipment maintenance attribution only.
Does NOT implement general ledger journals, accounts payable subledgers, payroll, or statutory filing.
"""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.billing.approval_service import BillingApprovalService
from app.modules.billing.document_utils import (
    get_tenant_local_today_and_currency,
    validate_workflow_transition,
)
from app.modules.billing.expense_schemas import (
    ExpenseApprovalPolicyItem,
    ExpenseApprovalPolicyUpsertRequest,
    ExpenseCategoryAggregate,
    ExpenseCategoryItem,
    ExpenseCategoryUpsertRequest,
    ExpenseCreateRequest,
    ExpenseResponse,
    ExpenseSummaryResponse,
    VendorCreateRequest,
    VendorResponse,
    VendorUpdateRequest,
)
from app.modules.billing.models_config import (
    ExpenseApprovalPolicy,
    ExpenseCategory,
    PaymentMethodConfig,
)
from app.modules.billing.models_ledger import Expense, Vendor
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.billing.tax_service import TaxEngineService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.equipment.models import Instrument

_ZERO = Decimal("0.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ExpenseAndVendorService:
    """Tenant-configurable operational expense categories, vendors, thresholds & tracking."""

    # ------------------------------------------------------------------
    # Expense Categories (Copy-on-Write Tenant Customization)
    # ------------------------------------------------------------------
    @staticmethod
    async def list_categories(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        active_only: bool = False,
    ) -> list[ExpenseCategory]:
        tenant_rows = list(
            (
                await db.scalars(
                    select(ExpenseCategory)
                    .where(ExpenseCategory.tenant_id == tenant_id)
                    .order_by(ExpenseCategory.sort_order.asc(), ExpenseCategory.code.asc())
                )
            ).all()
        )
        source_rows = tenant_rows
        if not source_rows:
            source_rows = list(
                (
                    await db.scalars(
                        select(ExpenseCategory)
                        .where(ExpenseCategory.tenant_id.is_(None))
                        .order_by(ExpenseCategory.sort_order.asc(), ExpenseCategory.code.asc())
                    )
                ).all()
            )
        if active_only:
            return [r for r in source_rows if r.is_active]
        return source_rows

    @staticmethod
    async def upsert_category(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExpenseCategoryUpsertRequest,
    ) -> ExpenseCategoryItem:
        code = payload.code.strip().upper()
        existing_tenant_count = await db.scalar(
            select(func.count(ExpenseCategory.id)).where(ExpenseCategory.tenant_id == tenant_id)
        )
        if not existing_tenant_count:
            defaults = await db.scalars(
                select(ExpenseCategory).where(ExpenseCategory.tenant_id.is_(None))
            )
            for d in defaults:
                db.add(
                    ExpenseCategory(
                        tenant_id=tenant_id,
                        code=d.code,
                        name=d.name,
                        description=d.description,
                        requires_attachment=d.requires_attachment,
                        sort_order=d.sort_order,
                        is_active=d.is_active,
                        created_by=user_id,
                        updated_by=user_id,
                    )
                )
            await db.flush()

        cat = await db.scalar(
            select(ExpenseCategory).where(
                ExpenseCategory.tenant_id == tenant_id,
                ExpenseCategory.code == code,
            )
        )
        if cat is None:
            cat = ExpenseCategory(
                tenant_id=tenant_id,
                code=code,
                name=payload.name.strip(),
                description=payload.description,
                requires_attachment=payload.requires_attachment,
                sort_order=payload.sort_order,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(cat)
            action = "CREATE"
        else:
            cat.name = payload.name.strip()
            cat.description = payload.description
            cat.requires_attachment = payload.requires_attachment
            cat.sort_order = payload.sort_order
            cat.is_active = payload.is_active
            cat.updated_by = user_id
            action = "UPDATE"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EXPENSE_CATEGORY",
            entity_id=cat.id,
            action=action,
            changed_by_user_id=user_id,
            after_state={"code": cat.code, "requires_attachment": cat.requires_attachment},
        )
        return ExpenseCategoryItem.model_validate(cat)

    # ------------------------------------------------------------------
    # Expense Approval Threshold Policies
    # ------------------------------------------------------------------
    @staticmethod
    async def list_approval_policies(
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> list[ExpenseApprovalPolicyItem]:
        rows = list(
            (
                await db.scalars(
                    select(ExpenseApprovalPolicy)
                    .where(ExpenseApprovalPolicy.tenant_id == tenant_id)
                    .order_by(ExpenseApprovalPolicy.expense_category_id.asc().nullsfirst())
                )
            ).all()
        )
        return [ExpenseApprovalPolicyItem.model_validate(r) for r in rows]

    @staticmethod
    async def upsert_approval_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExpenseApprovalPolicyUpsertRequest,
    ) -> ExpenseApprovalPolicyItem:
        if payload.expense_category_id is not None:
            cat = await db.scalar(
                select(ExpenseCategory).where(
                    ExpenseCategory.id == payload.expense_category_id,
                    or_(
                        ExpenseCategory.tenant_id == tenant_id,
                        ExpenseCategory.tenant_id.is_(None),
                    ),
                )
            )
            if not cat:
                raise NotFoundError(
                    f"Expense category '{payload.expense_category_id}' was not found."
                )

        if payload.approval_required_above_amount < payload.auto_approve_up_to_amount:
            raise ValidationError(
                "approval_required_above_amount cannot be less than auto_approve_up_to_amount."
            )

        stmt = select(ExpenseApprovalPolicy).where(
            ExpenseApprovalPolicy.tenant_id == tenant_id,
            ExpenseApprovalPolicy.expense_category_id == payload.expense_category_id
            if payload.expense_category_id is not None
            else ExpenseApprovalPolicy.expense_category_id.is_(None),
        )
        policy = await db.scalar(stmt)
        role_code = payload.approver_role_code.strip().upper()
        if policy is None:
            policy = ExpenseApprovalPolicy(
                tenant_id=tenant_id,
                expense_category_id=payload.expense_category_id,
                auto_approve_up_to_amount=_q2(payload.auto_approve_up_to_amount),
                approval_required_above_amount=_q2(payload.approval_required_above_amount),
                approver_role_code=role_code,
                is_active=payload.is_active,
                created_by=user_id,
                updated_by=user_id,
            )
            db.add(policy)
            action = "CREATE"
        else:
            policy.auto_approve_up_to_amount = _q2(payload.auto_approve_up_to_amount)
            policy.approval_required_above_amount = _q2(payload.approval_required_above_amount)
            policy.approver_role_code = role_code
            policy.is_active = payload.is_active
            policy.updated_by = user_id
            action = "UPDATE"
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EXPENSE_APPROVAL_POLICY",
            entity_id=policy.id,
            action=action,
            changed_by_user_id=user_id,
            after_state={
                "auto_approve_up_to_amount": str(policy.auto_approve_up_to_amount),
                "approver_role_code": policy.approver_role_code,
            },
        )
        return ExpenseApprovalPolicyItem.model_validate(policy)

    # ------------------------------------------------------------------
    # Vendor Master
    # ------------------------------------------------------------------
    @staticmethod
    async def create_vendor(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: VendorCreateRequest,
    ) -> VendorResponse:
        clean_gstin: str | None = None
        if payload.gstin and payload.gstin.strip():
            gst_res = await TaxEngineService.validate_gstin(db, tenant_id, payload.gstin)
            if not gst_res.is_valid:
                raise ValidationError("; ".join(gst_res.errors))
            clean_gstin = gst_res.normalized_gstin

        clean_name = payload.name.strip()
        dup = await db.scalar(
            select(Vendor.id).where(
                Vendor.tenant_id == tenant_id,
                func.lower(Vendor.name) == clean_name.lower(),
            )
        )
        if dup:
            raise ConflictError(f"Vendor '{clean_name}' already exists.")

        vendor = Vendor(
            tenant_id=tenant_id,
            name=clean_name,
            gstin=clean_gstin,
            contact_email=payload.contact_email.strip() if payload.contact_email else None,
            contact_phone=payload.contact_phone.strip() if payload.contact_phone else None,
            address=payload.address.strip() if payload.address else None,
            is_active=True,
            created_by=user_id,
            updated_by=user_id,
        )
        try:
            async with db.begin_nested():
                db.add(vendor)
                await db.flush()
        except IntegrityError as exc:
            raise ConflictError(f"Vendor '{vendor.name}' already exists.") from exc

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="VENDOR",
            entity_id=vendor.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={"name": vendor.name, "gstin": vendor.gstin},
        )
        return VendorResponse.model_validate(vendor)

    @staticmethod
    async def update_vendor(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        vendor_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: VendorUpdateRequest,
    ) -> VendorResponse:
        vendor = await db.scalar(
            select(Vendor).where(Vendor.tenant_id == tenant_id, Vendor.id == vendor_id)
        )
        if not vendor:
            raise NotFoundError(f"Vendor '{vendor_id}' was not found.")
        if payload.name is not None:
            vendor.name = payload.name.strip()
        if payload.gstin is not None:
            if payload.gstin.strip():
                gst_res = await TaxEngineService.validate_gstin(db, tenant_id, payload.gstin)
                if not gst_res.is_valid:
                    raise ValidationError("; ".join(gst_res.errors))
                vendor.gstin = gst_res.normalized_gstin
            else:
                vendor.gstin = None
        if payload.contact_email is not None:
            vendor.contact_email = payload.contact_email.strip() or None
        if payload.contact_phone is not None:
            vendor.contact_phone = payload.contact_phone.strip() or None
        if payload.address is not None:
            vendor.address = payload.address.strip() or None
        if payload.is_active is not None:
            vendor.is_active = payload.is_active
        vendor.updated_by = user_id
        try:
            await db.flush()
        except IntegrityError as exc:
            raise ConflictError(f"Vendor '{vendor.name}' already exists.") from exc
        return VendorResponse.model_validate(vendor)

    @staticmethod
    async def list_vendors(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        active_only: bool = False,
    ) -> list[VendorResponse]:
        stmt = select(Vendor).where(Vendor.tenant_id == tenant_id)
        if active_only:
            stmt = stmt.where(Vendor.is_active.is_(True))
        rows = list((await db.scalars(stmt.order_by(Vendor.name.asc()))).all())
        return [VendorResponse.model_validate(r) for r in rows]

    # ------------------------------------------------------------------
    # Operational Expenses & Threshold Approval
    # ------------------------------------------------------------------
    @staticmethod
    async def _enrich_expenses(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        expenses: list[Expense],
    ) -> list[ExpenseResponse]:
        if not expenses:
            return []
        cat_ids = {e.expense_category_id for e in expenses}
        vendor_ids = {e.vendor_id for e in expenses if e.vendor_id is not None}
        inst_ids = {e.instrument_id for e in expenses if e.instrument_id is not None}

        cat_map: dict[uuid.UUID, ExpenseCategory] = {}
        if cat_ids:
            for c in await db.scalars(
                select(ExpenseCategory).where(
                    ExpenseCategory.id.in_(cat_ids),
                    or_(
                        ExpenseCategory.tenant_id == tenant_id,
                        ExpenseCategory.tenant_id.is_(None),
                    ),
                )
            ):
                cat_map[c.id] = c

        vendor_map: dict[uuid.UUID, Vendor] = {}
        if vendor_ids:
            for v in await db.scalars(
                select(Vendor).where(Vendor.tenant_id == tenant_id, Vendor.id.in_(vendor_ids))
            ):
                vendor_map[v.id] = v

        inst_map: dict[uuid.UUID, Instrument] = {}
        if inst_ids:
            for inst in await db.scalars(
                select(Instrument).where(
                    Instrument.tenant_id == tenant_id, Instrument.id.in_(inst_ids)
                )
            ):
                inst_map[inst.id] = inst

        results: list[ExpenseResponse] = []
        for e in expenses:
            cat = cat_map.get(e.expense_category_id)
            vend = vendor_map.get(e.vendor_id) if e.vendor_id else None
            inst_row = inst_map.get(e.instrument_id) if e.instrument_id else None
            results.append(
                ExpenseResponse(
                    id=e.id,
                    tenant_id=e.tenant_id,
                    expense_number=e.expense_number,
                    expense_date=e.expense_date,
                    vendor_id=e.vendor_id,
                    vendor_name=vend.name if vend else None,
                    expense_category_id=e.expense_category_id,
                    category_code=cat.code if cat else None,
                    category_name=cat.name if cat else None,
                    instrument_id=e.instrument_id,
                    instrument_code=inst_row.instrument_id if inst_row else None,
                    description=e.description,
                    amount=e.amount,
                    tax_amount=e.tax_amount,
                    total_amount=e.total_amount,
                    tax_details_json=e.tax_details_json,
                    vendor_gstin=e.vendor_gstin,
                    payment_method_code=e.payment_method_code,
                    bill_attachment_key=e.bill_attachment_key,
                    entered_by_user_id=e.entered_by_user_id,
                    approved_by_user_id=e.approved_by_user_id,
                    approval_request_id=e.approval_request_id,
                    status=e.status,
                    remarks=e.remarks,
                    created_at=e.created_at,
                    updated_at=e.updated_at,
                )
            )
        return results

    @staticmethod
    async def _resolve_matching_expense_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        expense_category_id: uuid.UUID,
    ) -> ExpenseApprovalPolicy | None:
        cat_policy = await db.scalar(
            select(ExpenseApprovalPolicy).where(
                ExpenseApprovalPolicy.tenant_id == tenant_id,
                ExpenseApprovalPolicy.expense_category_id == expense_category_id,
                ExpenseApprovalPolicy.is_active.is_(True),
            )
        )
        if cat_policy is not None:
            return cat_policy
        return await db.scalar(
            select(ExpenseApprovalPolicy).where(
                ExpenseApprovalPolicy.tenant_id == tenant_id,
                ExpenseApprovalPolicy.expense_category_id.is_(None),
                ExpenseApprovalPolicy.is_active.is_(True),
            )
        )

    @staticmethod
    async def create_expense(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ExpenseCreateRequest,
    ) -> ExpenseResponse:
        cat = await db.scalar(
            select(ExpenseCategory).where(
                ExpenseCategory.id == payload.expense_category_id,
                ExpenseCategory.is_active.is_(True),
                or_(
                    ExpenseCategory.tenant_id == tenant_id,
                    ExpenseCategory.tenant_id.is_(None),
                ),
            )
        )
        if not cat:
            raise ValidationError("Configured active expense category was not found.")

        vendor: Vendor | None = None
        if payload.vendor_id is not None:
            vendor = await db.scalar(
                select(Vendor).where(
                    Vendor.tenant_id == tenant_id,
                    Vendor.id == payload.vendor_id,
                    Vendor.is_active.is_(True),
                )
            )
            if not vendor:
                raise NotFoundError(f"Active vendor '{payload.vendor_id}' was not found.")

        if payload.instrument_id is not None:
            inst = await db.scalar(
                select(Instrument).where(
                    Instrument.tenant_id == tenant_id,
                    Instrument.id == payload.instrument_id,
                )
            )
            if not inst:
                raise NotFoundError(f"Instrument '{payload.instrument_id}' was not found.")

        method_code = payload.payment_method_code.strip().upper()
        method_cfg = await db.scalar(
            select(PaymentMethodConfig).where(
                PaymentMethodConfig.code == method_code,
                PaymentMethodConfig.is_active.is_(True),
                or_(
                    PaymentMethodConfig.tenant_id == tenant_id,
                    PaymentMethodConfig.tenant_id.is_(None),
                ),
            )
        )
        if not method_cfg:
            raise ValidationError(f"Payment method '{method_code}' is not active or configured.")

        eff_gstin: str | None = vendor.gstin if vendor else None
        if payload.vendor_gstin and payload.vendor_gstin.strip():
            gst_res = await TaxEngineService.validate_gstin(db, tenant_id, payload.vendor_gstin)
            if not gst_res.is_valid:
                raise ValidationError("; ".join(gst_res.errors))
            eff_gstin = gst_res.normalized_gstin

        local_today, _ = await get_tenant_local_today_and_currency(db, tenant_id)
        exp_date = payload.expense_date or local_today
        await FinancialPeriodService.ensure_date_in_open_period(db, tenant_id, exp_date, "EXPENSE")

        base_amt = _q2(payload.amount)
        tax_amt = _q2(payload.tax_amount)
        total_amt = _q2(base_amt + tax_amt)

        alloc = await NumberingService.allocate_next_number(
            db, tenant_id, NumberingEntityType.EXPENSE.value, as_of_date=exp_date
        )

        exp = Expense(
            tenant_id=tenant_id,
            expense_number=alloc.formatted_number,
            expense_date=exp_date,
            vendor_id=vendor.id if vendor else None,
            expense_category_id=cat.id,
            instrument_id=payload.instrument_id,
            description=payload.description.strip(),
            amount=base_amt,
            tax_amount=tax_amt,
            total_amount=total_amt,
            tax_details_json=payload.tax_details_json,
            vendor_gstin=eff_gstin,
            payment_method_code=method_code,
            bill_attachment_key=payload.bill_attachment_key,
            entered_by_user_id=user_id,
            status="DRAFT",
            remarks=payload.remarks,
            created_by=user_id,
            updated_by=user_id,
        )
        db.add(exp)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EXPENSE",
            entity_id=exp.id,
            action="CREATE",
            changed_by_user_id=user_id,
            after_state={
                "expense_number": exp.expense_number,
                "total_amount": str(exp.total_amount),
                "instrument_id": str(exp.instrument_id) if exp.instrument_id else None,
            },
        )

        if payload.submit:
            return await ExpenseAndVendorService.submit_expense(db, tenant_id, exp.id, user_id)
        return (await ExpenseAndVendorService._enrich_expenses(db, tenant_id, [exp]))[0]

    @staticmethod
    async def submit_expense(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        expense_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ExpenseResponse:
        exp = (
            await db.execute(
                select(Expense)
                .where(Expense.tenant_id == tenant_id, Expense.id == expense_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not exp:
            raise NotFoundError(f"Expense '{expense_id}' was not found.")
        if exp.status != "DRAFT":
            raise ConflictError(f"Expense is already '{exp.status}' and cannot be submitted.")

        cat = await db.scalar(
            select(ExpenseCategory).where(ExpenseCategory.id == exp.expense_category_id)
        )
        if cat and cat.requires_attachment and not exp.bill_attachment_key:
            raise ValidationError(
                f"Expense category '{cat.name}' requires a supporting bill attachment before submission."
            )

        policy = await ExpenseAndVendorService._resolve_matching_expense_policy(
            db, tenant_id, exp.expense_category_id
        )
        if policy is not None and exp.total_amount <= policy.auto_approve_up_to_amount:
            await validate_workflow_transition(db, tenant_id, "EXPENSE", exp.status, "APPROVED")
            exp.status = "APPROVED"
            exp.approved_by_user_id = user_id
            exp.updated_by = user_id
            await db.flush()
            await ConfigurationAuditService.log_change(
                db=db,
                tenant_id=tenant_id,
                entity_type="EXPENSE",
                entity_id=exp.id,
                action="AUTO_APPROVE",
                changed_by_user_id=user_id,
                after_state={"status": "APPROVED", "total_amount": str(exp.total_amount)},
            )
        else:
            await validate_workflow_transition(
                db, tenant_id, "EXPENSE", exp.status, "PENDING_APPROVAL"
            )
            req = await BillingApprovalService.submit_approval(
                db,
                tenant_id,
                subject_type="EXPENSE",
                subject_id=exp.id,
                requested_by_user_id=user_id,
                amount=exp.total_amount,
                reason=exp.description,
            )
            exp.status = "PENDING_APPROVAL"
            exp.approval_request_id = req.id
            exp.updated_by = user_id
            await db.flush()
            enriched_exp = (await ExpenseAndVendorService._enrich_expenses(db, tenant_id, [exp]))[0]
            _, currency_code = await get_tenant_local_today_and_currency(db, tenant_id)
            from app.modules.billing.document_utils import emit_billing_lifecycle_event

            await emit_billing_lifecycle_event(
                db,
                tenant_id,
                event_code="EXPENSE_PENDING_APPROVAL",
                entity_type="EXPENSE",
                entity_id=exp.id,
                actor_user_id=user_id,
                context_data={
                    "document_number": exp.expense_number,
                    "category_name": enriched_exp.category_name or "",
                    "currency_code": currency_code,
                    "total_amount": str(exp.total_amount),
                },
            )
            return enriched_exp

        return (await ExpenseAndVendorService._enrich_expenses(db, tenant_id, [exp]))[0]

    @staticmethod
    async def decide_expense(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        expense_id: uuid.UUID,
        approver_user_id: uuid.UUID,
        decision: str,
        reason: str | None = None,
    ) -> ExpenseResponse:
        exp = (
            await db.execute(
                select(Expense)
                .where(Expense.tenant_id == tenant_id, Expense.id == expense_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not exp:
            raise NotFoundError(f"Expense '{expense_id}' was not found.")
        if exp.status != "PENDING_APPROVAL":
            raise ConflictError(f"Expense '{exp.expense_number}' is '{exp.status}', not pending.")
        if exp.approval_request_id is None:
            raise ValidationError("Expense has no active approval request.")

        # Check ExpenseApprovalPolicy specific approver role if configured
        exp_policy = await ExpenseAndVendorService._resolve_matching_expense_policy(
            db, tenant_id, exp.expense_category_id
        )
        if exp_policy is not None and exp_policy.approver_role_code:
            user_codes = await BillingApprovalService.get_user_role_codes(
                db, tenant_id, approver_user_id
            )
            allowed = [exp_policy.approver_role_code, "LAB_ADMIN", "LAB_DIRECTOR"]
            if not BillingApprovalService._matches_role_requirements(user_codes, allowed):
                raise ForbiddenError(
                    f"Expense approval requires role '{exp_policy.approver_role_code}' (or LAB_ADMIN/LAB_DIRECTOR)."
                )

        normalized = "APPROVED" if decision.strip().upper() == "APPROVE" else "REJECTED"
        req = await BillingApprovalService.decide_approval(
            db,
            tenant_id,
            approval_request_id=exp.approval_request_id,
            actor_user_id=approver_user_id,
            decision=normalized,
            remarks=reason,
        )

        if req.status == "REJECTED":
            await validate_workflow_transition(
                db, tenant_id, "EXPENSE", exp.status, "REJECTED", reason=reason or exp.description
            )
            exp.status = "REJECTED"
            exp.updated_by = approver_user_id
        elif req.status == "APPROVED":
            await validate_workflow_transition(db, tenant_id, "EXPENSE", exp.status, "APPROVED")
            exp.status = "APPROVED"
            exp.approved_by_user_id = approver_user_id
            exp.updated_by = approver_user_id
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="EXPENSE",
            entity_id=exp.id,
            action=normalized,
            changed_by_user_id=approver_user_id,
            after_state={"status": exp.status},
            change_reason=reason,
        )
        return (await ExpenseAndVendorService._enrich_expenses(db, tenant_id, [exp]))[0]

    @staticmethod
    async def list_expenses(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        expense_category_id: uuid.UUID | None = None,
        vendor_id: uuid.UUID | None = None,
        instrument_id: uuid.UUID | None = None,
        status_filter: str | None = None,
    ) -> list[ExpenseResponse]:
        stmt = select(Expense).where(Expense.tenant_id == tenant_id)
        if expense_category_id is not None:
            stmt = stmt.where(Expense.expense_category_id == expense_category_id)
        if vendor_id is not None:
            stmt = stmt.where(Expense.vendor_id == vendor_id)
        if instrument_id is not None:
            stmt = stmt.where(Expense.instrument_id == instrument_id)
        if status_filter is not None:
            stmt = stmt.where(Expense.status == status_filter.strip().upper())
        rows = list((await db.scalars(stmt.order_by(Expense.expense_date.desc()))).all())
        return await ExpenseAndVendorService._enrich_expenses(db, tenant_id, rows)

    @staticmethod
    async def get_expense_summary(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        date_from: Any = None,
        date_to: Any = None,
    ) -> ExpenseSummaryResponse:
        _, currency = await get_tenant_local_today_and_currency(db, tenant_id)
        stmt = select(Expense).where(Expense.tenant_id == tenant_id)
        if date_from is not None:
            stmt = stmt.where(Expense.expense_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Expense.expense_date <= date_to)
        rows = list((await db.scalars(stmt)).all())

        cats = await ExpenseAndVendorService.list_categories(db, tenant_id, active_only=False)
        cat_map = {c.id: c for c in cats}

        approved_cnt = 0
        pending_cnt = 0
        base_sum = _ZERO
        tax_sum = _ZERO
        total_sum = _ZERO
        agg_by_cat: dict[str, dict[str, Any]] = {}

        for e in rows:
            if e.status == "PENDING_APPROVAL":
                pending_cnt += 1
            if e.status != "APPROVED":
                continue
            approved_cnt += 1
            base_sum = _q2(base_sum + e.amount)
            tax_sum = _q2(tax_sum + e.tax_amount)
            total_sum = _q2(total_sum + e.total_amount)
            cat = cat_map.get(e.expense_category_id)
            c_code = cat.code if cat else "UNKNOWN"
            c_name = cat.name if cat else "Unknown"
            entry = agg_by_cat.setdefault(
                c_code,
                {
                    "category_code": c_code,
                    "category_name": c_name,
                    "count": 0,
                    "total_amount": _ZERO,
                    "total_tax_amount": _ZERO,
                },
            )
            entry["count"] += 1
            entry["total_amount"] = _q2(entry["total_amount"] + e.total_amount)
            entry["total_tax_amount"] = _q2(entry["total_tax_amount"] + e.tax_amount)

        return ExpenseSummaryResponse(
            currency_code=currency,
            date_from=date_from,
            date_to=date_to,
            approved_count=approved_cnt,
            pending_count=pending_cnt,
            total_approved_base_amount=base_sum,
            total_approved_tax_amount=tax_sum,
            total_approved_amount=total_sum,
            by_category=[
                ExpenseCategoryAggregate(**v)
                for v in sorted(agg_by_cat.values(), key=lambda x: x["category_code"])
            ],
            scope_boundary_note="Basic laboratory operational expense tracking only; not a general ledger, AP subledger, or payroll system.",
        )
