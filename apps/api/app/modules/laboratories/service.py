"""Business Service Layer for Laboratory & Tenant Onboarding and Management.

Implements:
- Atomic creation of Laboratory, Tenant, LabContact, Subscription, and Initial Transaction.
- Unique activation email rule enforcement.
- Deterministic server-side Decimal billing calculations.
- Comprehensive filtering, search, and pagination.
- Audit logging with recursive redaction.
"""

import logging
import math
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.exceptions import ConflictError, NotFoundError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import (
    ActorType,
    EmailLogStatus,
    LaboratoryStatus,
    LicenseStatus,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, LabUser, Tenant
from app.modules.laboratories.schemas import (
    LabContactResponse,
    LaboratoryCreateRequest,
    LaboratoryEventResponse,
    LaboratoryListResponse,
    LaboratoryResponse,
    LaboratoryTypeCreateRequest,
    LaboratoryTypeResponse,
    LaboratoryUpdateRequest,
    LocationLookupsResponse,
    SubscriptionDurationOptionResponse,
    SubscriptionPlanResponse,
    SubscriptionSummaryResponse,
    TenantResponse,
    TransactionSummaryResponse,
    compute_subscription_pricing,
)
from app.modules.licenses.models import EmailLog, LicenseKey, RefreshSession
from app.modules.licenses.schemas import LicenseSummaryResponse
from app.modules.notifications.email_service import get_email_service
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)
from app.modules.super_admin.confirmation import verify_admin_action_confirmation

logger = logging.getLogger(__name__)

# Standard geographical lookups
INDIAN_STATES = [
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi (National Capital Territory)",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
]

SUPPORTED_COUNTRIES = [
    "India",
    "United States",
    "United Kingdom",
    "United Arab Emirates",
    "Singapore",
    "Australia",
    "Canada",
    "Germany",
]


class LaboratoryService:
    """Service handling laboratory lifecycle, multi-tenant isolation, and onboarding."""

    @staticmethod
    def _generate_slug(lab_name: str) -> str:
        """Generates a URL-safe lowercase slug from laboratory name."""
        base_slug = re.sub(r"[^a-z0-9]+", "-", lab_name.lower()).strip("-")
        if not base_slug:
            base_slug = "lab"
        # Append 4 hex chars of randomness to prevent collisions
        suffix = secrets.token_hex(2)
        return f"{base_slug[:85]}-{suffix}"

    async def _format_laboratory_response(
        self,
        db: AsyncSession,
        lab: Laboratory,
        subscription: Subscription | None = None,
        latest_transaction: SubscriptionTransaction | None = None,
        include_details: bool = True,
    ) -> LaboratoryResponse:
        """Enriches and converts Laboratory model to standard API response.

        Uses already-loaded relationships when available to avoid N+1 queries.
        """
        # 1. Resolve Laboratory Type - use already loaded relationship
        lab_type_resp = None
        if "laboratory_type" in lab.__dict__ and lab.laboratory_type is not None:
            lab_type_resp = LaboratoryTypeResponse.model_validate(lab.laboratory_type)
        elif lab.lab_type_id:
            lab_type = await db.get(LaboratoryType, lab.lab_type_id)
            if lab_type:
                lab_type_resp = LaboratoryTypeResponse.model_validate(lab_type)

        # 2. Resolve Tenant - use already loaded relationship
        tenant_resp = None
        if "tenant" in lab.__dict__ and lab.tenant is not None:
            tenant_resp = TenantResponse.model_validate(lab.tenant)
        else:
            tenant_res = await db.execute(select(Tenant).where(Tenant.laboratory_id == lab.id))
            tenant_obj = tenant_res.scalar_one_or_none()
            if tenant_obj:
                tenant_resp = TenantResponse.model_validate(tenant_obj)

        # 3. Resolve Primary Contact - use already loaded relationship
        primary_contact_resp = None
        if "contacts" in lab.__dict__ and lab.contacts:
            primary_contact = next((c for c in lab.contacts if c.is_primary), lab.contacts[0])
            primary_contact_resp = LabContactResponse.model_validate(primary_contact)
        else:
            contact_res = await db.execute(
                select(LabContact)
                .where(LabContact.laboratory_id == lab.id)
                .order_by(LabContact.is_primary.desc())
            )
            contact_obj = contact_res.scalars().first()
            if contact_obj:
                primary_contact_resp = LabContactResponse.model_validate(contact_obj)

        # 4. Resolve Subscription & Transaction - use already loaded relationship if available
        if subscription is None:
            # Try to get from already-loaded relationship
            if "subscriptions" in lab.__dict__ and lab.subscriptions:
                subscription = max(lab.subscriptions, key=lambda s: s.created_at)
            else:
                sub_query = (
                    select(Subscription)
                    .options(
                        selectinload(Subscription.plan),
                        selectinload(Subscription.duration_option),
                        selectinload(Subscription.transactions),
                    )
                    .where(Subscription.laboratory_id == lab.id)
                    .order_by(Subscription.created_at.desc())
                    .limit(1)
                )
                sub_result = await db.execute(sub_query)
                subscription = sub_result.scalar_one_or_none()

        sub_resp = None
        trans_resp = None
        if subscription:
            sub_resp = SubscriptionSummaryResponse(
                id=subscription.id,
                plan_id=subscription.plan_id,
                plan_name=subscription.plan.name if subscription.plan else None,
                plan_code=subscription.plan.code if subscription.plan else None,
                duration_option_id=subscription.duration_option_id,
                duration_name=subscription.duration_option.name
                if subscription.duration_option
                else None,
                custom_duration_days=subscription.custom_duration_days,
                status=subscription.status,
                start_date=subscription.start_date,
                end_date=subscription.end_date,
                activation_deadline=subscription.activation_deadline,
                is_trial=subscription.is_trial,
                internal_notes=subscription.internal_notes,
            )

            if latest_transaction is None and subscription.transactions:
                sorted_trans = sorted(
                    subscription.transactions, key=lambda t: t.created_at, reverse=True
                )
                latest_transaction = sorted_trans[0]

        if latest_transaction:
            trans_resp = TransactionSummaryResponse.model_validate(latest_transaction)

        # 5. Resolve Licenses, Transactions, and Events if detailed view
        licenses_resp: list[LicenseSummaryResponse] = []
        transactions_resp: list[TransactionSummaryResponse] = []
        events_resp: list[LaboratoryEventResponse] = []

        if include_details:
            # Licenses - use already loaded if available, otherwise query
            if "license_keys" in lab.__dict__ and lab.license_keys is not None:
                licenses_resp = [
                    LicenseSummaryResponse.model_validate(lic) for lic in lab.license_keys
                ]
            else:
                lic_query = (
                    select(LicenseKey)
                    .where(LicenseKey.laboratory_id == lab.id)
                    .order_by(LicenseKey.created_at.desc())
                )
                lic_result = await db.execute(lic_query)
                licenses_resp = [
                    LicenseSummaryResponse.model_validate(lic) for lic in lic_result.scalars().all()
                ]

            # Transactions - use already loaded if available
            if (
                "subscription_transactions" in lab.__dict__
                and lab.subscription_transactions is not None
            ):
                transactions_resp = [
                    TransactionSummaryResponse.model_validate(t)
                    for t in lab.subscription_transactions
                ]
            else:
                trans_query = (
                    select(SubscriptionTransaction)
                    .where(SubscriptionTransaction.laboratory_id == lab.id)
                    .order_by(SubscriptionTransaction.created_at.desc())
                )
                trans_result = await db.execute(trans_query)
                transactions_resp = [
                    TransactionSummaryResponse.model_validate(t)
                    for t in trans_result.scalars().all()
                ]

            # Events - use already loaded if available
            if "subscription_events" in lab.__dict__ and lab.subscription_events is not None:
                events_resp = [
                    LaboratoryEventResponse(
                        id=e.id,
                        event_type=e.event_type,
                        description=f"Status transitioned from {e.previous_status or 'INITIAL'} to {e.new_status}",
                        actor_id=e.actor_id,
                        created_at=e.created_at,
                    )
                    for e in lab.subscription_events
                ]
            else:
                events_query = (
                    select(SubscriptionEvent)
                    .where(SubscriptionEvent.laboratory_id == lab.id)
                    .order_by(SubscriptionEvent.created_at.desc())
                )
                events_result = await db.execute(events_query)
                events_resp = [
                    LaboratoryEventResponse(
                        id=e.id,
                        event_type=e.event_type,
                        description=f"Status transitioned from {e.previous_status or 'INITIAL'} to {e.new_status}",
                        actor_id=e.actor_id,
                        created_at=e.created_at,
                    )
                    for e in events_result.scalars().all()
                ]

        return LaboratoryResponse(
            id=lab.id,
            name=lab.name,
            legal_name=lab.legal_name,
            lab_type_id=lab.lab_type_id,
            lab_type=lab_type_resp,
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
            suspended_at=lab.suspended_at,
            suspended_reason=lab.suspended_reason,
            internal_notes=lab.internal_notes,
            tenant=tenant_resp,
            primary_contact=primary_contact_resp,
            subscription=sub_resp,
            latest_transaction=trans_resp,
            licenses=licenses_resp,
            transactions=transactions_resp,
            events=events_resp,
            created_at=lab.created_at,
            updated_at=lab.updated_at,
        )

    async def create_laboratory(
        self,
        db: AsyncSession,
        payload: LaboratoryCreateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LaboratoryResponse:
        """Atomically creates a Laboratory, Tenant, LabContact, Subscription, and Transaction.

        Enforces:
        - Unique activation email constraint.
        - Foreign key validation for Plan, Duration Option, and Laboratory Type.
        - Server-side Decimal calculation of subscription totals.
        - Atomicity (failure at any step rolls back all created entities).
        - Audit trail logging.
        """
        norm_admin_email = normalize_email(payload.admin_email)

        # 1. Enforce Unique Activation Email Invariant
        # Check initial lab users
        user_dup = await db.execute(
            select(LabUser.id).where(
                LabUser.normalized_email == norm_admin_email,
                LabUser.is_initial_admin.is_(True),
            )
        )
        if user_dup.scalar_one_or_none():
            raise ConflictError(
                message="The specified administrator email is already registered with another laboratory.",
                code="EMAIL_ALREADY_REGISTERED",
            )

        # Check existing unrevoked license keys
        license_dup = await db.execute(
            select(LicenseKey.id).where(
                LicenseKey.normalized_email == norm_admin_email,
                LicenseKey.status != LicenseStatus.REVOKED.value,
            )
        )
        if license_dup.scalar_one_or_none():
            raise ConflictError(
                message="The specified administrator email is already registered with another laboratory.",
                code="EMAIL_ALREADY_REGISTERED",
            )

        # Check existing primary lab contacts
        contact_dup = await db.execute(
            select(LabContact.id).where(
                LabContact.email == norm_admin_email,
                LabContact.is_primary.is_(True),
            )
        )
        if contact_dup.scalar_one_or_none():
            raise ConflictError(
                message="The specified administrator email is already registered with another laboratory.",
                code="EMAIL_ALREADY_REGISTERED",
            )

        # 2. Validate Foreign Keys
        lab_type = await db.get(LaboratoryType, payload.lab_type_id)
        if not lab_type or not lab_type.is_active:
            raise NotFoundError("Laboratory category not found or is currently inactive.")

        plan = await db.get(SubscriptionPlan, payload.plan_id)
        if not plan or not plan.is_active:
            raise NotFoundError("Subscription plan not found or is currently inactive.")

        duration_option = await db.get(SubscriptionDurationOption, payload.duration_option_id)
        if not duration_option or not duration_option.is_active:
            raise NotFoundError("Subscription duration option not found or is currently inactive.")

        # 3. Server-side Deterministic Decimal Pricing Calculation
        pricing = compute_subscription_pricing(
            base_price_monthly=plan.base_price_monthly,
            duration_months=duration_option.months,
            default_discount_percent=duration_option.discount_percentage,
            override_base_amount=payload.base_amount,
            override_discount_amount=payload.discount_amount,
            override_discount_percent=payload.discount_percent,
            gst_rate_percent=payload.gst_rate_percent,
        )

        # 4. Generate Unique Tenant Slug
        tenant_slug = self._generate_slug(payload.name)
        # Verify slug uniqueness loop
        while True:
            slug_exists = await db.execute(select(Tenant.id).where(Tenant.slug == tenant_slug))
            if not slug_exists.scalar_one_or_none():
                break
            tenant_slug = f"{tenant_slug[:80]}-{secrets.token_hex(2)}"

        # 5. Atomic Creation Execution
        # 5.1 Create Laboratory Entity
        laboratory = Laboratory(
            lab_type_id=payload.lab_type_id,
            name=payload.name,
            legal_name=payload.legal_name,
            gst_number=payload.gst_number,
            pan_number=payload.pan_number,
            contact_number=payload.contact_number,
            official_email=payload.official_email,
            website=payload.website,
            address_line1=payload.address_line1,
            address_line2=payload.address_line2,
            city=payload.city,
            state=payload.state,
            pincode=payload.pincode,
            country=payload.country,
            status=LaboratoryStatus.PENDING_ACTIVATION.value,
            internal_notes=payload.internal_notes,
        )
        db.add(laboratory)
        await db.flush()

        # 5.2 Create Tenant Identity (1:1 with Laboratory, access disabled initially)
        tenant = Tenant(
            laboratory_id=laboratory.id,
            slug=tenant_slug,
            is_active=False,
        )
        db.add(tenant)
        await db.flush()

        # 5.3 Create Primary Lab Contact Record
        contact = LabContact(
            tenant_id=tenant.id,
            laboratory_id=laboratory.id,
            full_name=payload.admin_name,
            designation=payload.admin_designation,
            email=norm_admin_email,
            phone=payload.admin_phone,
            is_primary=True,
        )
        db.add(contact)

        # 5.4 Create Subscription Record in PENDING state (clock NOT started)
        activation_deadline = payload.activation_deadline or (
            datetime.now(UTC) + timedelta(days=30)
        )
        subscription = Subscription(
            laboratory_id=laboratory.id,
            tenant_id=tenant.id,
            plan_id=payload.plan_id,
            duration_option_id=payload.duration_option_id,
            custom_duration_days=payload.custom_duration_days,
            status=SubscriptionStatus.PENDING.value,
            start_date=None,  # Spec rule: starts at activation, NOT onboarding
            end_date=None,
            activation_deadline=activation_deadline,
            is_trial=False,
            auto_renew=False,
            internal_notes=payload.internal_notes,
        )
        db.add(subscription)
        await db.flush()

        # 5.5 Record Initial Subscription Event
        event = SubscriptionEvent(
            subscription_id=subscription.id,
            laboratory_id=laboratory.id,
            event_type=SubscriptionEventType.CREATED.value,
            previous_status=None,
            new_status=SubscriptionStatus.PENDING.value,
            effective_date=datetime.now(UTC),
            actor_type=ActorType.PLATFORM_ADMIN.value,
            actor_id=current_admin.id,
            metadata={
                "plan_code": plan.code,
                "duration_code": duration_option.code,
                "pricing": pricing.model_dump(mode="json"),
            },
        )
        db.add(event)

        # 5.6 Create Initial Subscription Transaction
        payment_date = payload.payment_date
        if not payment_date and payload.payment_status == PaymentStatus.PAID:
            payment_date = datetime.now(UTC)

        transaction = SubscriptionTransaction(
            subscription_id=subscription.id,
            laboratory_id=laboratory.id,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            amount=pricing.base_amount,
            tax_amount=pricing.tax_amount,
            discount_amount=pricing.discount_amount,
            total_amount=pricing.total_amount,
            currency="INR",
            payment_status=payload.payment_status.value,
            payment_method=payload.payment_method.value if payload.payment_method else None,
            payment_reference=payload.payment_reference,
            payment_date=payment_date,
            recorded_by_admin_id=current_admin.id,
            notes=f"Initial onboarding billing for {laboratory.name}",
        )
        db.add(transaction)
        await db.flush()

        # 5.7 Audit Trail Recording
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LABORATORY_CREATED",
            entity_type="laboratory",
            entity_id=str(laboratory.id),
            tenant_id=tenant.id,
            laboratory_id=laboratory.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            after_state={
                "laboratory_id": str(laboratory.id),
                "name": laboratory.name,
                "status": laboratory.status,
                "tenant_slug": tenant.slug,
                "primary_contact_email": contact.email,
                "plan_id": str(plan.id),
                "total_amount": str(pricing.total_amount),
                "payment_status": transaction.payment_status,
            },
            details={
                "lab_name": laboratory.name,
                "plan_name": plan.name,
                "duration_name": duration_option.name,
                "total_amount": str(pricing.total_amount),
            },
        )

        # 5.8 Commit transaction
        await db.commit()
        await set_super_admin_context(db, True)

        # Query freshly committed laboratory with all eager associations
        fresh_query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == laboratory.id)
        )
        fresh_lab = (await db.execute(fresh_query)).scalar_one()

        fresh_sub_query = (
            select(Subscription)
            .options(
                selectinload(Subscription.plan),
                selectinload(Subscription.duration_option),
                selectinload(Subscription.transactions),
            )
            .where(Subscription.id == subscription.id)
        )
        fresh_sub = (await db.execute(fresh_sub_query)).scalar_one()

        return await self._format_laboratory_response(
            db=db,
            lab=fresh_lab,
            subscription=fresh_sub,
            latest_transaction=transaction,
        )

    async def get_laboratory(self, db: AsyncSession, lab_id: uuid.UUID) -> LaboratoryResponse:
        """Retrieves laboratory profile with associated tenant and subscription summary."""
        query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
                selectinload(Laboratory.subscriptions).options(
                    selectinload(Subscription.plan),
                    selectinload(Subscription.duration_option),
                    selectinload(Subscription.transactions),
                ),
                selectinload(Laboratory.license_keys),
                selectinload(Laboratory.subscription_transactions),
                selectinload(Laboratory.subscription_events),
            )
            .where(Laboratory.id == lab_id)
        )
        result = await db.execute(query)
        lab = result.scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        return await self._format_laboratory_response(db=db, lab=lab, include_details=True)

    async def list_laboratories(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        status: LaboratoryStatus | None = None,
        lab_type_id: uuid.UUID | None = None,
        payment_status: PaymentStatus | None = None,
        expiry_window: str | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> LaboratoryListResponse:
        """Lists laboratories with multi-dimensional filtering, searching, and pagination."""
        conditions = []

        # Status filter
        if status:
            conditions.append(Laboratory.status == status.value)

        # Category filter
        if lab_type_id:
            conditions.append(Laboratory.lab_type_id == lab_type_id)

        # Search filter
        if search and search.strip():
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Laboratory.name.ilike(term),
                    Laboratory.legal_name.ilike(term),
                    Laboratory.official_email.ilike(term),
                    Laboratory.contact_number.ilike(term),
                    Laboratory.city.ilike(term),
                )
            )

        # Payment status filter (subquery against latest transaction)
        if payment_status:
            trans_subquery = (
                select(SubscriptionTransaction.laboratory_id)
                .where(SubscriptionTransaction.payment_status == payment_status.value)
                .distinct()
            )
            conditions.append(Laboratory.id.in_(trans_subquery))

        # Expiry window filter
        if expiry_window:
            now_utc = datetime.now(UTC)
            if expiry_window == "expired":
                sub_expired = select(Subscription.laboratory_id).where(
                    or_(
                        and_(Subscription.end_date.is_not(None), Subscription.end_date < now_utc),
                        and_(
                            Subscription.status == SubscriptionStatus.PENDING.value,
                            Subscription.activation_deadline < now_utc,
                        ),
                    )
                )
                conditions.append(Laboratory.id.in_(sub_expired))
            elif expiry_window in ("7d", "30d", "60d"):
                days = int(expiry_window.replace("d", ""))
                cutoff = now_utc + timedelta(days=days)
                sub_expiring = select(Subscription.laboratory_id).where(
                    or_(
                        and_(
                            Subscription.end_date.is_not(None),
                            Subscription.end_date >= now_utc,
                            Subscription.end_date <= cutoff,
                        ),
                        and_(
                            Subscription.status == SubscriptionStatus.PENDING.value,
                            Subscription.activation_deadline >= now_utc,
                            Subscription.activation_deadline <= cutoff,
                        ),
                    )
                )
                conditions.append(Laboratory.id.in_(sub_expiring))

        # Base query
        base_query = select(Laboratory)
        if conditions:
            base_query = base_query.where(and_(*conditions))

        # Count total matching rows
        count_query = select(func.count(Laboratory.id))
        if conditions:
            count_query = count_query.where(and_(*conditions))
        total = (await db.execute(count_query)).scalar_one()

        # Sorting
        sort_column_map = {
            "created_at": Laboratory.created_at,
            "name": Laboratory.name,
            "status": Laboratory.status,
            "city": Laboratory.city,
        }
        sort_col = sort_column_map.get(sort_by, Laboratory.created_at)
        base_query = base_query.order_by(
            sort_col.desc() if sort_order == "desc" else sort_col.asc()
        )

        # Pagination
        offset = (page - 1) * page_size
        paginated_query = (
            base_query.options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
                selectinload(Laboratory.subscriptions).options(
                    selectinload(Subscription.plan),
                    selectinload(Subscription.duration_option),
                    selectinload(Subscription.transactions),
                ),
            )
            .offset(offset)
            .limit(page_size)
        )

        labs = (await db.execute(paginated_query)).scalars().all()

        items = []
        for lab in labs:
            item = await self._format_laboratory_response(db=db, lab=lab, include_details=False)
            items.append(item)

        total_pages = math.ceil(total / page_size) if total > 0 else 1

        return LaboratoryListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def update_laboratory(
        self,
        db: AsyncSession,
        lab_id: uuid.UUID,
        payload: LaboratoryUpdateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LaboratoryResponse:
        """Updates editable laboratory profile and contact details."""
        query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab_id)
        )
        lab = (await db.execute(query)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        # Capture before state snapshot
        before_state = {
            "name": lab.name,
            "legal_name": lab.legal_name,
            "lab_type_id": str(lab.lab_type_id),
            "gst_number": lab.gst_number,
            "pan_number": lab.pan_number,
            "contact_number": lab.contact_number,
            "official_email": lab.official_email,
            "website": lab.website,
            "address_line1": lab.address_line1,
            "address_line2": lab.address_line2,
            "city": lab.city,
            "state": lab.state,
            "pincode": lab.pincode,
            "country": lab.country,
            "internal_notes": lab.internal_notes,
        }

        # Apply Laboratory Updates
        if payload.name is not None:
            lab.name = payload.name
        if payload.legal_name is not None:
            lab.legal_name = payload.legal_name
        if payload.lab_type_id is not None:
            lab_type = await db.get(LaboratoryType, payload.lab_type_id)
            if not lab_type or not lab_type.is_active:
                raise NotFoundError("Specified laboratory category not found or inactive.")
            lab.lab_type_id = payload.lab_type_id
        if payload.gst_number is not None:
            lab.gst_number = payload.gst_number
        if payload.pan_number is not None:
            lab.pan_number = payload.pan_number
        if payload.contact_number is not None:
            lab.contact_number = payload.contact_number
        if payload.official_email is not None:
            lab.official_email = payload.official_email
        if payload.website is not None:
            lab.website = payload.website
        if payload.address_line1 is not None:
            lab.address_line1 = payload.address_line1
        if payload.address_line2 is not None:
            lab.address_line2 = payload.address_line2
        if payload.city is not None:
            lab.city = payload.city
        if payload.state is not None:
            lab.state = payload.state
        if payload.pincode is not None:
            lab.pincode = payload.pincode
        if payload.country is not None:
            lab.country = payload.country
        if payload.internal_notes is not None:
            lab.internal_notes = payload.internal_notes

        # Apply Primary Contact Updates if provided
        primary_contact = next((c for c in lab.contacts if c.is_primary), None)
        if primary_contact:
            if payload.admin_name is not None:
                primary_contact.full_name = payload.admin_name
            if payload.admin_designation is not None:
                primary_contact.designation = payload.admin_designation
            if payload.admin_phone is not None:
                primary_contact.phone = payload.admin_phone

        after_state = {
            "name": lab.name,
            "legal_name": lab.legal_name,
            "lab_type_id": str(lab.lab_type_id),
            "gst_number": lab.gst_number,
            "pan_number": lab.pan_number,
            "contact_number": lab.contact_number,
            "official_email": lab.official_email,
            "website": lab.website,
            "address_line1": lab.address_line1,
            "address_line2": lab.address_line2,
            "city": lab.city,
            "state": lab.state,
            "pincode": lab.pincode,
            "country": lab.country,
            "internal_notes": lab.internal_notes,
        }

        # Record audit log
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LABORATORY_UPDATED",
            entity_type="laboratory",
            entity_id=str(lab.id),
            tenant_id=lab.tenant.id if lab.tenant else None,
            laboratory_id=lab.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            before_state=before_state,
            after_state=after_state,
            details={
                "updated_fields": [k for k in before_state if before_state[k] != after_state[k]]
            },
        )

        await db.commit()
        await set_super_admin_context(db, True)

        fresh_query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab.id)
        )
        fresh_lab = (await db.execute(fresh_query)).scalar_one()
        return await self._format_laboratory_response(db=db, lab=fresh_lab)

    async def create_laboratory_type(
        self,
        db: AsyncSession,
        payload: LaboratoryTypeCreateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LaboratoryTypeResponse:
        """Creates a new laboratory category."""
        existing = await db.execute(
            select(LaboratoryType).where(
                or_(
                    LaboratoryType.code == payload.code,
                    LaboratoryType.name.ilike(payload.name.strip()),
                )
            )
        )
        if existing.scalar_one_or_none():
            raise ConflictError("Laboratory category with this code or name already exists.")

        lab_type = LaboratoryType(
            code=payload.code,
            name=payload.name.strip(),
            description=payload.description,
            is_active=payload.is_active,
        )
        db.add(lab_type)
        await db.flush()

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LABORATORY_TYPE_CREATED",
            entity_type="laboratory_type",
            entity_id=str(lab_type.id),
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            after_state={
                "code": lab_type.code,
                "name": lab_type.name,
                "is_active": lab_type.is_active,
            },
        )

        await db.commit()
        await set_super_admin_context(db, True)
        return LaboratoryTypeResponse.model_validate(lab_type)

    async def list_laboratory_types(
        self, db: AsyncSession, active_only: bool = True
    ) -> list[LaboratoryTypeResponse]:
        """Lists laboratory classification types."""
        query = select(LaboratoryType)
        if active_only:
            query = query.where(LaboratoryType.is_active.is_(True))
        query = query.order_by(LaboratoryType.name.asc())
        result = await db.execute(query)
        types = result.scalars().all()
        return [LaboratoryTypeResponse.model_validate(t) for t in types]

    async def list_subscription_plans(
        self, db: AsyncSession, active_only: bool = True
    ) -> list[SubscriptionPlanResponse]:
        """Lists SaaS subscription plans."""
        query = select(SubscriptionPlan)
        if active_only:
            query = query.where(SubscriptionPlan.is_active.is_(True))
        query = query.order_by(SubscriptionPlan.base_price_monthly.asc())
        result = await db.execute(query)
        plans = result.scalars().all()
        return [SubscriptionPlanResponse.model_validate(p) for p in plans]

    async def list_duration_options(
        self, db: AsyncSession, active_only: bool = True
    ) -> list[SubscriptionDurationOptionResponse]:
        """Lists duration options ordered by sort_order."""
        query = select(SubscriptionDurationOption)
        if active_only:
            query = query.where(SubscriptionDurationOption.is_active.is_(True))
        query = query.order_by(SubscriptionDurationOption.sort_order.asc())
        result = await db.execute(query)
        options = result.scalars().all()
        return [SubscriptionDurationOptionResponse.model_validate(o) for o in options]

    @staticmethod
    def get_location_lookups() -> LocationLookupsResponse:
        """Returns standard geographical dropdowns for states and countries."""
        return LocationLookupsResponse(
            countries=SUPPORTED_COUNTRIES,
            indian_states=INDIAN_STATES,
        )

    async def suspend_laboratory(
        self,
        db: AsyncSession,
        lab_id: uuid.UUID,
        reason: str,
        current_admin: PlatformAdmin,
        confirmation_password: str | None = None,
        confirmation_mfa_code: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LaboratoryResponse:
        """Suspends an operating laboratory, revokes active sessions, and evicts gatekeeper cache."""
        verify_admin_action_confirmation(
            admin=current_admin,
            confirmation_password=confirmation_password,
            confirmation_mfa_code=confirmation_mfa_code,
        )

        await set_super_admin_context(db, True)
        query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab_id)
        )
        lab = (await db.execute(query)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        lab.status = LaboratoryStatus.SUSPENDED.value
        lab.suspended_at = datetime.now(UTC)
        lab.suspended_reason = reason

        # Invalidate active refresh sessions for all users of this tenant
        if lab.tenant:
            await db.execute(
                update(RefreshSession)
                .where(
                    RefreshSession.tenant_id == lab.tenant.id,
                    RefreshSession.is_revoked.is_(False),
                )
                .values(
                    is_revoked=True,
                )
            )

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LABORATORY_SUSPENDED",
            entity_type="laboratory",
            entity_id=str(lab.id),
            tenant_id=lab.tenant.id if lab.tenant else None,
            laboratory_id=lab.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={"reason": reason},
        )

        await db.commit()

        # Invalidate gatekeeper cache immediately
        if lab.tenant:
            from app.modules.laboratories.auth_service import get_lab_auth_service

            auth_service = get_lab_auth_service()
            await auth_service.invalidate_tenant_gatekeeper_cache(lab.tenant.id)

        # Dispatch notification email
        to_email = lab.official_email
        primary_contact = next((c for c in lab.contacts if c.is_primary), None)
        if primary_contact and primary_contact.email:
            to_email = primary_contact.email

        if to_email:
            email_service = get_email_service()
            subject, html_body, text_body = email_service.render_lab_suspended_email(
                laboratory_name=lab.name,
                reason=reason,
                suspended_at=lab.suspended_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
            )
            email_log = EmailLog(
                id=uuid.uuid4(),
                laboratory_id=lab.id,
                tenant_id=lab.tenant.id if lab.tenant else None,
                recipient_email=to_email,
                template_name="LAB_SUSPENDED",
                subject=subject,
                status=EmailLogStatus.QUEUED.value,
                retry_count=0,
            )
            db.add(email_log)
            await db.commit()

            try:
                send_email_task.delay(
                    email_log_id_str=str(email_log.id),
                    recipient_email=to_email,
                    subject=subject,
                    html_content=html_body,
                    text_content=text_body,
                )
            except Exception as mail_exc:
                logger.warning("Failed to queue suspension email notification: %s", mail_exc)

        return await self.get_laboratory(db=db, lab_id=lab.id)

    async def reactivate_laboratory(
        self,
        db: AsyncSession,
        lab_id: uuid.UUID,
        current_admin: PlatformAdmin,
        reason: str | None = None,
        confirmation_password: str | None = None,
        confirmation_mfa_code: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LaboratoryResponse:
        """Reactivates a suspended laboratory, restoring tenant access immediately."""
        verify_admin_action_confirmation(
            admin=current_admin,
            confirmation_password=confirmation_password,
            confirmation_mfa_code=confirmation_mfa_code,
        )

        await set_super_admin_context(db, True)
        query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.laboratory_type),
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab_id)
        )
        lab = (await db.execute(query)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        lab.status = LaboratoryStatus.ACTIVE.value
        lab.suspended_at = None
        lab.suspended_reason = None

        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LABORATORY_REACTIVATED",
            entity_type="laboratory",
            entity_id=str(lab.id),
            tenant_id=lab.tenant.id if lab.tenant else None,
            laboratory_id=lab.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={"reason": reason or "Administrative reinstatement"},
        )

        await db.commit()

        # Invalidate gatekeeper cache immediately
        if lab.tenant:
            from app.modules.laboratories.auth_service import get_lab_auth_service

            auth_service = get_lab_auth_service()
            await auth_service.invalidate_tenant_gatekeeper_cache(lab.tenant.id)

        # Dispatch notification email
        to_email = lab.official_email
        primary_contact = next((c for c in lab.contacts if c.is_primary), None)
        if primary_contact and primary_contact.email:
            to_email = primary_contact.email

        if to_email:
            email_service = get_email_service()
            subject, html_body, text_body = email_service.render_lab_reactivated_email(
                laboratory_name=lab.name,
                reactivated_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
            )
            email_log = EmailLog(
                id=uuid.uuid4(),
                laboratory_id=lab.id,
                tenant_id=lab.tenant.id if lab.tenant else None,
                recipient_email=to_email,
                template_name="LAB_REACTIVATED",
                subject=subject,
                status=EmailLogStatus.QUEUED.value,
                retry_count=0,
            )
            db.add(email_log)
            await db.commit()

            try:
                send_email_task.delay(
                    email_log_id_str=str(email_log.id),
                    recipient_email=to_email,
                    subject=subject,
                    html_content=html_body,
                    text_content=text_body,
                )
            except Exception as mail_exc:
                logger.warning("Failed to queue suspension email notification: %s", mail_exc)

        return await self.get_laboratory(db=db, lab_id=lab.id)
