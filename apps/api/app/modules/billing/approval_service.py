"""Generic Multi-Level & Maker-Checker Approval Workflow Service for Module 9.

Reuses the shared `approval_policies`, `approval_requests`, `approval_decisions`,
`UserRole`/`Role`, `InAppNotification`, and `ConfigurationAuditService` across
Financial Periods (L9.5), Quotation Discounts (L9.6), Opening Balances (L9.9),
Credit/Debit Notes & Refunds (L9.10), and Expenses (L9.11).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.access_control.dependencies import is_tenant_lab_admin
from app.modules.access_control.models import Role, UserRole
from app.modules.billing.models_config import ApprovalDecision, ApprovalPolicy, ApprovalRequest
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.users.models import UserTenantMembership

_ZERO = Decimal("0.00")


class BillingApprovalService:
    """Single generic approval workflow service for Module 9 financial subjects."""

    @staticmethod
    async def get_matching_policy(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        subject_type: str,
        amount: Decimal = _ZERO,
    ) -> ApprovalPolicy | None:
        normalized_subject = subject_type.strip().upper()
        stmt = (
            select(ApprovalPolicy)
            .where(
                ApprovalPolicy.subject_type == normalized_subject,
                ApprovalPolicy.is_active.is_(True),
                ApprovalPolicy.min_amount_threshold <= amount,
                or_(ApprovalPolicy.tenant_id == tenant_id, ApprovalPolicy.tenant_id.is_(None)),
            )
            .order_by(
                ApprovalPolicy.tenant_id.desc().nullslast(),
                ApprovalPolicy.min_amount_threshold.desc(),
            )
        )
        return (await db.execute(stmt)).scalars().first()

    @staticmethod
    async def get_user_role_codes(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[str]:
        rows = (
            await db.execute(
                select(Role.code, Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .join(UserTenantMembership, UserRole.membership_id == UserTenantMembership.id)
                .where(
                    UserTenantMembership.tenant_id == tenant_id,
                    UserTenantMembership.user_id == user_id,
                    UserTenantMembership.status == "ACTIVE",
                )
            )
        ).all()
        codes: list[str] = []
        for code, name in rows:
            if code:
                codes.append(str(code).upper())
            if name:
                codes.append(str(name).upper())

        # Initial onboarding admin memberships (M1/M3) act with LAB_ADMIN authority per permission_engine.py
        membership = await db.scalar(
            select(UserTenantMembership).where(
                UserTenantMembership.tenant_id == tenant_id,
                UserTenantMembership.user_id == user_id,
                UserTenantMembership.status == "ACTIVE",
            )
        )
        if membership and getattr(membership, "is_initial_admin", False):
            admin_role = await db.scalar(
                select(Role).where(
                    or_(Role.tenant_id == tenant_id, Role.tenant_id.is_(None)),
                    Role.code == "LAB_ADMIN",
                )
            )
            admin_code = str(admin_role.code).upper() if admin_role else "LAB_ADMIN"
            if admin_code not in codes:
                codes.append(admin_code)
        return codes

    @staticmethod
    def _matches_role_requirements(user_codes: list[str], allowed_roles: list[str]) -> bool:
        if not allowed_roles:
            return True
        normalized_allowed = [r.strip().upper() for r in allowed_roles if r]
        for uc in user_codes:
            for req in normalized_allowed:
                if uc == req or uc.startswith(f"{req}_"):
                    return True
        return False

    @staticmethod
    async def submit_approval(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        subject_type: str,
        subject_id: uuid.UUID,
        requested_by_user_id: uuid.UUID,
        amount: Decimal = _ZERO,
        reason: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ApprovalRequest:
        normalized_subject = subject_type.strip().upper()
        policy = await BillingApprovalService.get_matching_policy(
            db, tenant_id, normalized_subject, amount=amount
        )
        req = ApprovalRequest(
            tenant_id=tenant_id,
            subject_type=normalized_subject,
            subject_id=subject_id,
            policy_id=policy.id if policy else None,
            status="PENDING",
            requested_by_user_id=requested_by_user_id,
            current_level=1,
            required_levels=policy.required_levels if policy else 1,
            amount_snapshot=amount,
            reason=reason.strip() if reason else None,
            metadata_json=metadata or {},
        )
        db.add(req)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type=f"APPROVAL_{normalized_subject}",
            entity_id=req.id,
            action="SUBMIT",
            changed_by_user_id=requested_by_user_id,
            after_state={
                "subject_id": str(subject_id),
                "amount": str(amount),
                "required_levels": req.required_levels,
            },
            change_reason=reason,
        )
        return req

    @staticmethod
    async def decide_approval(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        approval_request_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        decision: str,
        *,
        remarks: str | None = None,
        override_role_check: bool = False,
    ) -> ApprovalRequest:
        normalized_decision = decision.strip().upper()
        if normalized_decision not in ("APPROVED", "REJECTED"):
            raise ValidationError(
                f"Invalid approval decision '{decision}'; expected 'APPROVED' or 'REJECTED'."
            )

        stmt = (
            select(ApprovalRequest)
            .where(
                ApprovalRequest.tenant_id == tenant_id,
                ApprovalRequest.id == approval_request_id,
            )
            .options(selectinload(ApprovalRequest.decisions))
            .with_for_update()
        )
        req = (await db.execute(stmt)).scalar_one_or_none()
        if not req:
            raise NotFoundError(f"Approval request '{approval_request_id}' was not found.")
        if req.status != "PENDING":
            raise ValidationError(
                f"Approval request '{approval_request_id}' is already '{req.status}'."
            )

        policy: ApprovalPolicy | None = None
        if req.policy_id:
            policy = await db.scalar(
                select(ApprovalPolicy).where(ApprovalPolicy.id == req.policy_id)
            )
        if policy is None:
            policy = await BillingApprovalService.get_matching_policy(
                db, tenant_id, req.subject_type, amount=req.amount_snapshot or _ZERO
            )

        user_codes = await BillingApprovalService.get_user_role_codes(db, tenant_id, actor_user_id)
        is_lab_admin = any(
            c == "LAB_ADMIN" or c.startswith("LAB_ADMIN_") for c in user_codes
        ) or await is_tenant_lab_admin(db, tenant_id, actor_user_id)

        enforce_mc = policy.enforce_maker_checker if policy is not None else True
        if enforce_mc and req.requested_by_user_id == actor_user_id and not is_lab_admin:
            raise ForbiddenError(
                "Maker-checker control: the user who submitted this request cannot approve or reject it."
            )

        if (
            not is_lab_admin
            and not override_role_check
            and policy is not None
            and policy.approver_role_codes_json
        ):
            if not BillingApprovalService._matches_role_requirements(
                user_codes, policy.approver_role_codes_json
            ):
                raise ForbiddenError(
                    f"Authorization denied: approval for '{req.subject_type}' requires one of roles {policy.approver_role_codes_json}."
                )

        decision_row = ApprovalDecision(
            tenant_id=tenant_id,
            approval_request_id=req.id,
            level_number=req.current_level,
            decision=normalized_decision,
            decided_by_user_id=actor_user_id,
            remarks=remarks.strip() if remarks else None,
        )
        db.add(decision_row)

        if normalized_decision == "REJECTED":
            req.status = "REJECTED"
            req.resolved_at = datetime.now(UTC)
        else:
            if req.current_level >= req.required_levels:
                req.status = "APPROVED"
                req.resolved_at = datetime.now(UTC)
            else:
                req.current_level += 1

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type=f"APPROVAL_{req.subject_type}",
            entity_id=req.id,
            action=normalized_decision,
            changed_by_user_id=actor_user_id,
            after_state={"status": req.status, "current_level": req.current_level},
            change_reason=remarks,
        )
        return req

    @staticmethod
    async def list_requests(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        *,
        subject_type: str | None = None,
        status: str | None = None,
    ) -> list[ApprovalRequest]:
        stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.tenant_id == tenant_id)
            .options(selectinload(ApprovalRequest.decisions))
            .order_by(ApprovalRequest.requested_at.desc())
        )
        if subject_type:
            stmt = stmt.where(ApprovalRequest.subject_type == subject_type.strip().upper())
        if status:
            stmt = stmt.where(ApprovalRequest.status == status.strip().upper())
        return list((await db.execute(stmt)).scalars().all())
