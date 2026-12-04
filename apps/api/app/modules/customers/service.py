"""Service Layer for Customer Management, Duplicate Detection Scoring, and Blind Index Queries."""

import csv
import difflib
import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import openpyxl
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError
from app.infrastructure.db.rls import set_tenant_context
from app.infrastructure.storage import get_storage_service
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerActivityLog,
    CustomerAddress,
    CustomerCategoryMaster,
    CustomerContact,
    CustomerDocument,
    CustomerMergeHistory,
    CustomerPortalAccount,
    CustomerTypeMaster,
    PaymentTermMaster,
)
from app.modules.customers.schemas import (
    CustomerAddressResponse,
    CustomerCategoryResponse,
    CustomerContactResponse,
    CustomerCreateRequest,
    CustomerDocumentDownloadResponse,
    CustomerDocumentResponse,
    CustomerDuplicateCandidate,
    CustomerDuplicateCheckRequest,
    CustomerDuplicateCheckResponse,
    CustomerImportCommitRequest,
    CustomerImportCommitResponse,
    CustomerImportDryRunResponse,
    CustomerImportDuplicateWarning,
    CustomerImportRowError,
    CustomerListItemResponse,
    CustomerListResponse,
    CustomerMergeRequest,
    CustomerMergeResponse,
    CustomerResponse,
    CustomerTypeResponse,
    CustomerUpdateRequest,
    PaymentTermResponse,
)


class CustomerService:
    """Enterprise Customer Management Domain Service."""

    @classmethod
    async def get_master_data(cls, db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, list]:
        """Fetches dynamic master dropdown options for customer creation and editing."""
        await set_tenant_context(db, tenant_id)
        types_q = await db.execute(
            select(CustomerTypeMaster)
            .where(
                CustomerTypeMaster.is_active.is_(True),
                or_(
                    CustomerTypeMaster.tenant_id.is_(None),
                    CustomerTypeMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(CustomerTypeMaster.display_name)
        )
        c_types = [CustomerTypeResponse.model_validate(t) for t in types_q.scalars().all()]
        if not any((t.code or "").upper() == "OTHER" for t in c_types):
            other_type = CustomerTypeMaster(
                tenant_id=tenant_id,
                code="OTHER",
                display_name="Other",
                description="Educational institution, NGO, or specialized entity",
                is_system=False,
                is_active=True,
            )
            db.add(other_type)
            await db.flush()
            c_types.append(CustomerTypeResponse.model_validate(other_type))

        cats_q = await db.execute(
            select(CustomerCategoryMaster)
            .where(
                CustomerCategoryMaster.is_active.is_(True),
                or_(
                    CustomerCategoryMaster.tenant_id.is_(None),
                    CustomerCategoryMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(CustomerCategoryMaster.display_name)
        )
        c_cats = [CustomerCategoryResponse.model_validate(c) for c in cats_q.scalars().all()]
        if not any((c.code or "").upper() == "OTHER" for c in c_cats):
            other_cat = CustomerCategoryMaster(
                tenant_id=tenant_id,
                code="OTHER",
                display_name="Other / Custom Category",
                discount_rate_default=Decimal("0.00"),
                description="Other specialized or institutional client category",
                is_active=True,
            )
            db.add(other_cat)
            await db.flush()
            c_cats.append(CustomerCategoryResponse.model_validate(other_cat))

        terms_q = await db.execute(
            select(PaymentTermMaster)
            .where(
                PaymentTermMaster.is_active.is_(True),
                or_(
                    PaymentTermMaster.tenant_id.is_(None),
                    PaymentTermMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(PaymentTermMaster.credit_days)
        )
        p_terms = [PaymentTermResponse.model_validate(p) for p in terms_q.scalars().all()]

        return {
            "customer_types": c_types,
            "customer_categories": c_cats,
            "payment_terms": p_terms,
        }

    @classmethod
    async def check_duplicate(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        req: CustomerDuplicateCheckRequest,
    ) -> CustomerDuplicateCheckResponse:
        """Evaluates duplicate risk score (0-100) using HMAC blind indexes and fuzzy name matching."""
        await set_tenant_context(db, tenant_id)
        gstin_bidx = CustomerCrypto.compute_blind_index(req.gstin, "GSTIN")
        pan_bidx = CustomerCrypto.compute_blind_index(req.pan, "PAN")
        email_bidx = CustomerCrypto.compute_blind_index(req.email, "EMAIL")
        mobile_bidx = CustomerCrypto.compute_blind_index(req.mobile, "MOBILE")

        # Candidate accumulator: customer_id -> {customer, score, reasons}
        candidate_map: dict[uuid.UUID, dict] = {}

        # 1. Exact Blind Index Matches
        bidx_clauses = []
        if gstin_bidx:
            bidx_clauses.append(Customer.gstin_bidx == gstin_bidx)
        if pan_bidx:
            bidx_clauses.append(Customer.pan_bidx == pan_bidx)
        if email_bidx:
            bidx_clauses.append(Customer.email_bidx == email_bidx)
        if mobile_bidx:
            bidx_clauses.append(Customer.mobile_bidx == mobile_bidx)

        if bidx_clauses:
            stmt = select(Customer).where(
                Customer.tenant_id == tenant_id,
                Customer.deleted_at.is_(None),
                or_(*bidx_clauses),
            )
            res = await db.execute(stmt)
            for cust in res.scalars().all():
                if cust.id not in candidate_map:
                    candidate_map[cust.id] = {
                        "customer": cust,
                        "score": 0,
                        "reasons": [],
                    }
                entry = candidate_map[cust.id]
                if gstin_bidx and cust.gstin_bidx == gstin_bidx:
                    entry["score"] += 100
                    entry["reasons"].append("Exact Tax/GSTIN Match (+100)")
                if pan_bidx and cust.pan_bidx == pan_bidx:
                    entry["score"] += 90
                    entry["reasons"].append("Exact PAN Match (+90)")
                if mobile_bidx and cust.mobile_bidx == mobile_bidx:
                    entry["score"] += 80
                    entry["reasons"].append("Exact Mobile Phone Match (+80)")
                if email_bidx and cust.email_bidx == email_bidx:
                    entry["score"] += 75
                    entry["reasons"].append("Exact Email Match (+75)")

        # 2. Name Matching (Exact & Fuzzy Levenshtein/difflib)
        normalized_req_name = " ".join(req.name.strip().lower().split()) if req.name else ""
        if normalized_req_name:
            all_cust_stmt = select(Customer.id, Customer.customer_code, Customer.name).where(
                Customer.tenant_id == tenant_id,
                Customer.deleted_at.is_(None),
            )
            all_res = await db.execute(all_cust_stmt)
            for row in all_res.all():
                cid, _ccode, cname = row[0], row[1], row[2]
                norm_cname = " ".join(cname.strip().lower().split())
                if norm_cname == normalized_req_name:
                    if cid not in candidate_map:
                        candidate_map[cid] = {
                            "customer": row,
                            "score": 0,
                            "reasons": [],
                        }
                    candidate_map[cid]["score"] += 75
                    candidate_map[cid]["reasons"].append("Exact Legal Name Match (+75)")
                else:
                    ratio = difflib.SequenceMatcher(None, normalized_req_name, norm_cname).ratio()
                    if ratio >= 0.85:
                        if cid not in candidate_map:
                            candidate_map[cid] = {
                                "customer": row,
                                "score": 0,
                                "reasons": [],
                            }
                        candidate_map[cid]["score"] += 50
                        candidate_map[cid]["reasons"].append(
                            f"High Name Similarity ({int(ratio * 100)}%) (+50)"
                        )

        candidates: list[CustomerDuplicateCandidate] = []
        highest_score = 0

        for cid, data in candidate_map.items():
            final_score = min(data["score"], 100)
            if final_score > highest_score:
                highest_score = final_score
            cust_obj = data["customer"]
            candidates.append(
                CustomerDuplicateCandidate(
                    customer_id=cid,
                    customer_code=cust_obj.customer_code,
                    customer_name=cust_obj.name,
                    match_score=final_score,
                    matched_reasons=data["reasons"],
                )
            )

        # Sort candidates descending by match score
        candidates.sort(key=lambda c: c.match_score, reverse=True)

        return CustomerDuplicateCheckResponse(
            has_potential_duplicate=highest_score >= 75,
            highest_score=highest_score,
            candidates=candidates,
        )

    @classmethod
    async def create_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        req: CustomerCreateRequest,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> CustomerResponse:
        """Creates a new customer organization account with encryption, blind indexing, and duplicate safety."""
        await set_tenant_context(db, tenant_id)
        # 1. Run Duplicate Verification
        dup_req = CustomerDuplicateCheckRequest(
            name=req.name,
            gstin=req.gstin,
            pan=req.pan,
            email=req.email,
            mobile=req.mobile,
        )
        dup_res = await cls.check_duplicate(db, tenant_id, dup_req)

        if dup_res.has_potential_duplicate and not req.override_duplicate_warning:
            top_match = dup_res.candidates[0] if dup_res.candidates else None
            candidate_info = (
                f"'{top_match.customer_name}' ({top_match.customer_code})"
                if top_match
                else "existing record"
            )
            raise ValueError(
                f"DUPLICATE_WARNING: Potential duplicate detected with score {dup_res.highest_score}% against {candidate_info}. "
                "Confirm match or supply written override justification to proceed."
            )

        if dup_res.has_potential_duplicate and req.override_duplicate_warning:
            if not req.override_justification or len(req.override_justification.strip()) < 5:
                raise ValueError(
                    "DUPLICATE_JUSTIFICATION_REQUIRED: A written justification is mandatory when overriding duplicate customer warnings."
                )

        # 2. Allocate Customer Number Atomically
        allocated = await NumberingService.allocate_next_number(
            db=db,
            tenant_id=tenant_id,
            entity_type=NumberingEntityType.CUSTOMER.value,
        )
        customer_code = allocated.formatted_number

        # 3. Resolve Master Category / Type / Payment Terms
        type_res = await db.execute(
            select(CustomerTypeMaster.id)
            .where(
                CustomerTypeMaster.code == req.customer_type.upper(),
                or_(
                    CustomerTypeMaster.tenant_id.is_(None),
                    CustomerTypeMaster.tenant_id == tenant_id,
                ),
            )
            .limit(1)
        )
        customer_type_id = type_res.scalar_one_or_none()

        cat_res = await db.execute(
            select(CustomerCategoryMaster.id)
            .where(
                CustomerCategoryMaster.code == req.category.upper(),
                or_(
                    CustomerCategoryMaster.tenant_id.is_(None),
                    CustomerCategoryMaster.tenant_id == tenant_id,
                ),
            )
            .limit(1)
        )
        category_id = cat_res.scalar_one_or_none()

        term_code = (req.payment_term_code or "NET_30").upper()
        term_res = await db.execute(
            select(PaymentTermMaster.id)
            .where(
                PaymentTermMaster.code == term_code,
                or_(
                    PaymentTermMaster.tenant_id.is_(None),
                    PaymentTermMaster.tenant_id == tenant_id,
                ),
            )
            .limit(1)
        )
        payment_term_id = term_res.scalar_one_or_none()

        # 4. Encrypt sensitive fields and generate blind indexes
        encrypted_gstin = CustomerCrypto.encrypt_field(req.gstin)
        gstin_bidx = CustomerCrypto.compute_blind_index(req.gstin, "GSTIN")

        encrypted_pan = CustomerCrypto.encrypt_field(req.pan)
        pan_bidx = CustomerCrypto.compute_blind_index(req.pan, "PAN")

        encrypted_email = CustomerCrypto.encrypt_field(req.email)
        email_bidx = CustomerCrypto.compute_blind_index(req.email, "EMAIL")

        encrypted_mobile = CustomerCrypto.encrypt_field(req.mobile)
        mobile_bidx = CustomerCrypto.compute_blind_index(req.mobile, "MOBILE")

        customer = Customer(
            tenant_id=tenant_id,
            customer_code=customer_code,
            name=req.name.strip(),
            organization_name=req.organization_name.strip() if req.organization_name else None,
            billing_name=req.billing_name.strip() if req.billing_name else None,
            customer_type_id=customer_type_id,
            customer_type=req.customer_type.upper(),
            category_id=category_id,
            category=req.category.upper(),
            payment_term_id=payment_term_id,
            credit_limit=req.credit_limit,
            credit_period_days_override=req.credit_period_days_override,
            credit_hold_status=(req.credit_hold_status or "ACTIVE").strip().upper(),
            currency=req.currency.upper(),
            encrypted_gstin=encrypted_gstin,
            gstin_bidx=gstin_bidx,
            encrypted_pan=encrypted_pan,
            pan_bidx=pan_bidx,
            encrypted_email=encrypted_email,
            email_bidx=email_bidx,
            encrypted_mobile=encrypted_mobile,
            mobile_bidx=mobile_bidx,
            billing_address=req.billing_address,
            city=req.city,
            state=req.state,
            state_code=req.state_code.strip() if req.state_code else None,
            postal_code=req.postal_code,
            country=req.country,
            website=req.website,
            status="ACTIVE",
            created_by_id=actor_id,
            is_active=True,
        )
        db.add(customer)
        await db.flush()

        # 5. Add Initial Contacts
        for contact_req in req.contacts:
            c_enc_email = CustomerCrypto.encrypt_field(contact_req.email)
            c_email_bidx = CustomerCrypto.compute_blind_index(contact_req.email, "EMAIL")
            c_enc_mobile = CustomerCrypto.encrypt_field(contact_req.mobile)
            c_mobile_bidx = CustomerCrypto.compute_blind_index(contact_req.mobile, "MOBILE")

            contact = CustomerContact(
                tenant_id=tenant_id,
                customer_id=customer.id,
                name=contact_req.name.strip(),
                designation=contact_req.designation,
                department=contact_req.department,
                encrypted_email=c_enc_email,
                email_bidx=c_email_bidx,
                encrypted_mobile=c_enc_mobile,
                mobile_bidx=c_mobile_bidx,
                telephone=contact_req.telephone,
                is_primary=contact_req.is_primary,
                is_billing_contact=contact_req.is_billing_contact,
                is_active=True,
            )
            db.add(contact)

        # 6. Add Initial Addresses
        for addr_req in req.addresses:
            a_enc_gstin = CustomerCrypto.encrypt_field(addr_req.gstin)
            a_gstin_bidx = CustomerCrypto.compute_blind_index(addr_req.gstin, "GSTIN")

            address = CustomerAddress(
                tenant_id=tenant_id,
                customer_id=customer.id,
                address_type=addr_req.address_type.upper(),
                site_or_branch_name=addr_req.site_or_branch_name,
                address_line1=addr_req.address_line1.strip(),
                address_line2=addr_req.address_line2,
                city=addr_req.city.strip(),
                state=addr_req.state.strip(),
                state_code=addr_req.state_code.strip() if addr_req.state_code else None,
                postal_code=addr_req.postal_code.strip(),
                country=addr_req.country.strip(),
                encrypted_gstin=a_enc_gstin,
                gstin_bidx=a_gstin_bidx,
                is_default=addr_req.is_default,
                is_active=True,
            )
            db.add(address)

        # 7. Audit Log
        activity_details = {
            "customer_code": customer_code,
            "name": customer.name,
            "customer_type": customer.customer_type,
            "category": customer.category,
        }
        if req.override_duplicate_warning:
            activity_details["duplicate_override"] = True
            activity_details["override_justification"] = req.override_justification
            activity_details["duplicate_highest_score"] = dup_res.highest_score

        activity = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=customer.id,
            actor_id=actor_id,
            action="CREATED",
            details=activity_details,
            ip_address=ip_address,
        )
        db.add(activity)
        await db.commit()
        await set_tenant_context(db, tenant_id)

        return await cls.get_customer(db, tenant_id, customer.id, can_view_sensitive=True)

    @classmethod
    async def get_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        can_view_sensitive: bool = False,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> CustomerResponse:
        """Fetches customer detail with decrypted or masked sensitive attributes."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.id == customer_id,
                Customer.deleted_at.is_(None),
            )
            .options(
                selectinload(Customer.contacts),
                selectinload(Customer.addresses),
            )
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        # Assigned Scope Security Check
        if effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            is_mgr = actor_id is not None and customer.created_by_id == actor_id
            has_inward_in_section = False
            if section_uuids:
                from app.modules.catalogues.models import LaboratoryEnabledTest
                from app.modules.inward.models import (
                    InwardEntry,
                    InwardItem,
                    InwardRequestedTest,
                    Sample,
                )

                chk_stmt = (
                    select(InwardEntry.id)
                    .join(InwardItem, InwardItem.inward_entry_id == InwardEntry.id)
                    .join(Sample, Sample.inward_item_id == InwardItem.id)
                    .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        InwardEntry.customer_id == customer.id,
                        InwardEntry.tenant_id == tenant_id,
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        ),
                        InwardEntry.deleted_at.is_(None),
                    )
                )
                if (await db.execute(chk_stmt)).first():
                    has_inward_in_section = True
            if not is_mgr and not has_inward_in_section:
                raise ForbiddenError(
                    "You are not authorized to view customer details outside your assigned sections."
                )

        # Decrypt fields
        dec_gstin = CustomerCrypto.decrypt_field(customer.encrypted_gstin)
        dec_pan = CustomerCrypto.decrypt_field(customer.encrypted_pan)
        dec_email = CustomerCrypto.decrypt_field(customer.encrypted_email)
        dec_mobile = CustomerCrypto.decrypt_field(customer.encrypted_mobile)

        # Build contact responses
        contact_resps = []
        for c in customer.contacts:
            if c.is_active:
                c_dec_email = CustomerCrypto.decrypt_field(c.encrypted_email)
                c_dec_mobile = CustomerCrypto.decrypt_field(c.encrypted_mobile)
                contact_resps.append(
                    CustomerContactResponse(
                        id=c.id,
                        customer_id=c.customer_id,
                        name=c.name,
                        designation=c.designation,
                        department=c.department,
                        masked_email=CustomerCrypto.mask_field(c_dec_email, "EMAIL"),
                        masked_mobile=CustomerCrypto.mask_field(c_dec_mobile, "MOBILE"),
                        email=c_dec_email if can_view_sensitive else None,
                        mobile=c_dec_mobile if can_view_sensitive else None,
                        telephone=c.telephone,
                        is_primary=c.is_primary,
                        is_billing_contact=c.is_billing_contact,
                        is_active=c.is_active,
                        created_at=c.created_at,
                    )
                )

        # Build address responses
        address_resps = []
        for a in customer.addresses:
            if a.is_active:
                a_dec_gstin = CustomerCrypto.decrypt_field(a.encrypted_gstin)
                address_resps.append(
                    CustomerAddressResponse(
                        id=a.id,
                        customer_id=a.customer_id,
                        address_type=a.address_type,
                        site_or_branch_name=a.site_or_branch_name,
                        address_line1=a.address_line1,
                        address_line2=a.address_line2,
                        city=a.city,
                        state=a.state,
                        state_code=a.state_code,
                        postal_code=a.postal_code,
                        country=a.country,
                        masked_gstin=CustomerCrypto.mask_field(a_dec_gstin, "GSTIN"),
                        gstin=a_dec_gstin if can_view_sensitive else None,
                        is_default=a.is_default,
                        is_active=a.is_active,
                        created_at=a.created_at,
                    )
                )

        payment_term_code: str | None = None
        if customer.payment_term_id:
            payment_term_code = await db.scalar(
                select(PaymentTermMaster.code).where(
                    PaymentTermMaster.id == customer.payment_term_id
                )
            )

        return CustomerResponse(
            id=customer.id,
            tenant_id=customer.tenant_id,
            customer_code=customer.customer_code,
            name=customer.name,
            organization_name=customer.organization_name,
            billing_name=customer.billing_name,
            customer_type=customer.customer_type,
            category=customer.category,
            payment_term_id=customer.payment_term_id,
            payment_term_code=payment_term_code,
            credit_limit=customer.credit_limit,
            credit_period_days_override=customer.credit_period_days_override,
            credit_hold_status=customer.credit_hold_status,
            currency=customer.currency,
            billing_address=customer.billing_address,
            city=customer.city,
            state=customer.state,
            state_code=customer.state_code,
            postal_code=customer.postal_code,
            country=customer.country,
            website=customer.website,
            status=customer.status,
            is_active=customer.is_active,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
            masked_gstin=CustomerCrypto.mask_field(dec_gstin, "GSTIN"),
            masked_pan=CustomerCrypto.mask_field(dec_pan, "PAN"),
            masked_email=CustomerCrypto.mask_field(dec_email, "EMAIL"),
            masked_mobile=CustomerCrypto.mask_field(dec_mobile, "MOBILE"),
            gstin=dec_gstin if can_view_sensitive else None,
            pan=dec_pan if can_view_sensitive else None,
            email=dec_email if can_view_sensitive else None,
            mobile=dec_mobile if can_view_sensitive else None,
            contacts=contact_resps,
            addresses=address_resps,
        )

    @classmethod
    async def list_customers(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        search: str | None = None,
        status: str | None = None,
        customer_type: str | None = None,
        category: str | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
        effective_scope: str | None = None,
        assigned_section_ids: list[uuid.UUID] | list[str] | None = None,
        actor_id: uuid.UUID | None = None,
    ) -> CustomerListResponse:
        """Lists customers with filtering, search (including blind index exact lookup), and pagination."""
        await set_tenant_context(db, tenant_id)
        query = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.deleted_at.is_(None),
        )

        if effective_scope in ("assigned", "section"):
            section_uuids = [uuid.UUID(str(s)) for s in (assigned_section_ids or [])]
            from app.modules.catalogues.models import LaboratoryEnabledTest
            from app.modules.inward.models import (
                InwardEntry,
                InwardItem,
                InwardRequestedTest,
                Sample,
            )

            cust_clauses = []
            if actor_id:
                cust_clauses.append(Customer.created_by_id == actor_id)
            if section_uuids:
                cust_subq = (
                    select(InwardEntry.customer_id)
                    .join(InwardItem, InwardItem.inward_entry_id == InwardEntry.id)
                    .join(Sample, Sample.inward_item_id == InwardItem.id)
                    .join(InwardRequestedTest, InwardRequestedTest.sample_id == Sample.id)
                    .outerjoin(
                        LaboratoryEnabledTest,
                        LaboratoryEnabledTest.id == InwardRequestedTest.lab_test_id,
                    )
                    .where(
                        or_(
                            InwardRequestedTest.assigned_section_id.in_(section_uuids),
                            LaboratoryEnabledTest.section_id.in_(section_uuids),
                        ),
                        InwardEntry.deleted_at.is_(None),
                    )
                )
                cust_clauses.append(Customer.id.in_(cust_subq))
            if cust_clauses:
                query = query.where(or_(*cust_clauses))
            else:
                from sqlalchemy import false

                query = query.where(false())

        if status:
            query = query.where(Customer.status == status.upper())
        if customer_type:
            query = query.where(Customer.customer_type == customer_type.upper())
        if category:
            query = query.where(Customer.category == category.upper())
        if is_active is not None:
            query = query.where(Customer.is_active == is_active)

        if search and search.strip():
            s = f"%{search.strip()}%"
            # Blind indexes for exact search term matching
            s_gstin_bidx = CustomerCrypto.compute_blind_index(search, "GSTIN")
            s_email_bidx = CustomerCrypto.compute_blind_index(search, "EMAIL")
            s_mobile_bidx = CustomerCrypto.compute_blind_index(search, "MOBILE")

            search_clauses = [
                Customer.name.ilike(s),
                Customer.organization_name.ilike(s),
                Customer.customer_code.ilike(s),
                Customer.city.ilike(s),
            ]
            if s_gstin_bidx:
                search_clauses.append(Customer.gstin_bidx == s_gstin_bidx)
            if s_email_bidx:
                search_clauses.append(Customer.email_bidx == s_email_bidx)
            if s_mobile_bidx:
                search_clauses.append(Customer.mobile_bidx == s_mobile_bidx)

            query = query.where(or_(*search_clauses))

        # Total count
        count_q = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_q)).scalar_one()

        # Paginated fetch
        items_q = query.order_by(Customer.created_at.desc()).limit(limit).offset(offset)
        items_res = await db.execute(items_q)
        records = items_res.scalars().all()

        # Fetch portal account status map for these customers
        portal_map: dict[uuid.UUID, CustomerPortalAccount] = {}
        if records:
            c_ids = [r.id for r in records]
            p_res = await db.execute(
                select(CustomerPortalAccount)
                .where(
                    CustomerPortalAccount.tenant_id == tenant_id,
                    CustomerPortalAccount.customer_id.in_(c_ids),
                )
                .order_by(CustomerPortalAccount.updated_at.desc())
            )
            for acc in p_res.scalars().all():
                if acc.customer_id not in portal_map or acc.status == "ACTIVE":
                    portal_map[acc.customer_id] = acc

        list_items = []
        for r in records:
            dec_gstin = CustomerCrypto.decrypt_field(r.encrypted_gstin)
            dec_email = CustomerCrypto.decrypt_field(r.encrypted_email)
            dec_mobile = CustomerCrypto.decrypt_field(r.encrypted_mobile)
            portal_acc = portal_map.get(r.id)

            list_items.append(
                CustomerListItemResponse(
                    id=r.id,
                    customer_code=r.customer_code,
                    name=r.name,
                    organization_name=r.organization_name,
                    customer_type=r.customer_type,
                    category=r.category,
                    city=r.city,
                    state=r.state,
                    status=r.status,
                    is_active=r.is_active,
                    masked_gstin=CustomerCrypto.mask_field(dec_gstin, "GSTIN"),
                    masked_email=CustomerCrypto.mask_field(dec_email, "EMAIL"),
                    masked_mobile=CustomerCrypto.mask_field(dec_mobile, "MOBILE"),
                    portal_access_status=portal_acc.status if portal_acc else "NOT_INVITED",
                    portal_account_email=portal_acc.email if portal_acc else None,
                    created_at=r.created_at,
                )
            )

        return CustomerListResponse(
            items=list_items,
            total=total,
            limit=limit,
            offset=offset,
        )

    @classmethod
    async def update_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        req: CustomerUpdateRequest,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> CustomerResponse:
        """Updates customer profile, re-encrypting sensitive values if modified."""
        await set_tenant_context(db, tenant_id)
        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        updated_fields: dict[str, object] = {}

        if req.name is not None and req.name.strip() != customer.name:
            customer.name = req.name.strip()
            updated_fields["name"] = customer.name

        if req.organization_name is not None:
            customer.organization_name = req.organization_name.strip() or None
            updated_fields["organization_name"] = customer.organization_name

        if req.billing_name is not None:
            customer.billing_name = req.billing_name.strip() or None
            updated_fields["billing_name"] = customer.billing_name

        if req.customer_type is not None:
            customer.customer_type = req.customer_type.upper()
            updated_fields["customer_type"] = customer.customer_type

        if req.category is not None:
            customer.category = req.category.upper()
            updated_fields["category"] = customer.category

        if req.payment_term_code is not None:
            term_code = req.payment_term_code.strip().upper()
            term_id = await db.scalar(
                select(PaymentTermMaster.id)
                .where(
                    PaymentTermMaster.code == term_code,
                    or_(
                        PaymentTermMaster.tenant_id.is_(None),
                        PaymentTermMaster.tenant_id == tenant_id,
                    ),
                )
                .limit(1)
            )
            if not term_id:
                raise ValueError(f"Payment term code '{req.payment_term_code}' was not found.")
            customer.payment_term_id = term_id
            updated_fields["payment_term_code"] = term_code

        if req.credit_limit is not None:
            customer.credit_limit = req.credit_limit
            updated_fields["credit_limit"] = str(customer.credit_limit)

        if req.credit_period_days_override is not None:
            customer.credit_period_days_override = req.credit_period_days_override
            updated_fields["credit_period_days_override"] = req.credit_period_days_override

        if req.credit_hold_status is not None:
            customer.credit_hold_status = req.credit_hold_status.strip().upper()
            updated_fields["credit_hold_status"] = customer.credit_hold_status

        if req.currency is not None:
            customer.currency = req.currency.upper()
            updated_fields["currency"] = customer.currency

        if req.billing_address is not None:
            customer.billing_address = req.billing_address

        if req.city is not None:
            customer.city = req.city

        if req.state is not None:
            customer.state = req.state

        if req.state_code is not None:
            customer.state_code = req.state_code.strip() or None
            updated_fields["state_code"] = customer.state_code

        if req.postal_code is not None:
            customer.postal_code = req.postal_code

        if req.country is not None:
            customer.country = req.country

        if req.website is not None:
            customer.website = req.website

        if req.status is not None:
            customer.status = req.status.upper()
            updated_fields["status"] = customer.status

        # Re-encrypt sensitive attributes if explicitly passed
        if req.gstin is not None:
            customer.encrypted_gstin = CustomerCrypto.encrypt_field(req.gstin)
            customer.gstin_bidx = CustomerCrypto.compute_blind_index(req.gstin, "GSTIN")
            updated_fields["gstin_updated"] = True

        if req.pan is not None:
            customer.encrypted_pan = CustomerCrypto.encrypt_field(req.pan)
            customer.pan_bidx = CustomerCrypto.compute_blind_index(req.pan, "PAN")
            updated_fields["pan_updated"] = True

        if req.email is not None:
            customer.encrypted_email = CustomerCrypto.encrypt_field(req.email)
            customer.email_bidx = CustomerCrypto.compute_blind_index(req.email, "EMAIL")
            updated_fields["email_updated"] = True

        if req.mobile is not None:
            customer.encrypted_mobile = CustomerCrypto.encrypt_field(req.mobile)
            customer.mobile_bidx = CustomerCrypto.compute_blind_index(req.mobile, "MOBILE")
            updated_fields["mobile_updated"] = True

        if updated_fields:
            activity = CustomerActivityLog(
                tenant_id=tenant_id,
                customer_id=customer.id,
                actor_id=actor_id,
                action="UPDATED",
                details=updated_fields,
                ip_address=ip_address,
            )
            db.add(activity)

        await db.commit()
        await set_tenant_context(db, tenant_id)
        return await cls.get_customer(db, tenant_id, customer.id, can_view_sensitive=True)

    @classmethod
    async def deactivate_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> None:
        """Soft-deactivates customer. Inward creations will be blocked for this customer, while historical records stay intact."""
        await set_tenant_context(db, tenant_id)
        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        customer.is_active = False
        customer.status = "SUSPENDED"

        activity = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=customer.id,
            actor_id=actor_id,
            action="DEACTIVATED",
            details={"status": "SUSPENDED", "is_active": False},
            ip_address=ip_address,
        )
        db.add(activity)
        await db.commit()

    @classmethod
    async def reactivate_customer(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> None:
        """Reactivates a suspended customer account."""
        await set_tenant_context(db, tenant_id)
        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        customer.is_active = True
        customer.status = "ACTIVE"

        activity = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=customer.id,
            actor_id=actor_id,
            action="REACTIVATED",
            details={"status": "ACTIVE", "is_active": True},
            ip_address=ip_address,
        )
        db.add(activity)
        await db.commit()

    # =========================================================================
    # Document Management Methods (S3 Private Storage)
    # =========================================================================
    @classmethod
    async def upload_document(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        file_bytes: bytes,
        filename: str,
        document_type: str = "OTHER",
        actor_id: uuid.UUID | None = None,
    ) -> CustomerDocumentResponse:
        """Uploads a customer compliance or KYC document into tenant S3 bucket."""
        await set_tenant_context(db, tenant_id)
        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        storage = get_storage_service()
        file_meta = await storage.upload_file(
            data=file_bytes,
            filename=filename,
            tenant_id=str(tenant_id),
            category="customers",
        )

        doc = CustomerDocument(
            tenant_id=tenant_id,
            customer_id=customer_id,
            document_name=filename,
            document_type=document_type.upper(),
            file_key=file_meta.object_key,
            file_size_bytes=file_meta.size_bytes,
            mime_type=file_meta.content_type,
            checksum_sha256=file_meta.sha256,
            uploaded_by_id=actor_id,
        )
        db.add(doc)

        activity = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=customer_id,
            actor_id=actor_id,
            action="DOCUMENT_UPLOADED",
            details={
                "document_name": filename,
                "document_type": document_type.upper(),
                "file_size_bytes": file_meta.size_bytes,
            },
        )
        db.add(activity)
        await db.commit()

        return CustomerDocumentResponse.model_validate(doc)

    @classmethod
    async def list_documents(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> list[CustomerDocumentResponse]:
        """Lists active documents associated with a customer account."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(CustomerDocument)
            .where(
                CustomerDocument.tenant_id == tenant_id,
                CustomerDocument.customer_id == customer_id,
                CustomerDocument.deleted_at.is_(None),
            )
            .order_by(CustomerDocument.created_at.desc())
        )
        res = await db.execute(stmt)
        docs = res.scalars().all()
        return [CustomerDocumentResponse.model_validate(d) for d in docs]

    @classmethod
    async def get_document_download(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> CustomerDocumentDownloadResponse:
        """Generates a secure, short-lived presigned download URL for a customer document."""
        await set_tenant_context(db, tenant_id)
        stmt = select(CustomerDocument).where(
            CustomerDocument.tenant_id == tenant_id,
            CustomerDocument.customer_id == customer_id,
            CustomerDocument.id == document_id,
            CustomerDocument.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        doc = res.scalar_one_or_none()
        if not doc:
            raise ValueError(f"Document with id '{document_id}' not found.")

        storage = get_storage_service()
        download_url = storage.generate_presigned_download_url(
            tenant_id=str(tenant_id),
            object_key=doc.file_key,
            expires_in=900,
        )

        return CustomerDocumentDownloadResponse(
            document_id=doc.id,
            document_name=doc.document_name,
            download_url=download_url,
            mime_type=doc.mime_type,
            expires_in_seconds=900,
        )

    @classmethod
    async def delete_document(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        document_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> None:
        """Soft-deletes a customer document with audit recording."""
        await set_tenant_context(db, tenant_id)
        stmt = select(CustomerDocument).where(
            CustomerDocument.tenant_id == tenant_id,
            CustomerDocument.customer_id == customer_id,
            CustomerDocument.id == document_id,
            CustomerDocument.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        doc = res.scalar_one_or_none()
        if not doc:
            raise ValueError(f"Document with id '{document_id}' not found.")

        doc.deleted_at = datetime.now(UTC)

        activity = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=customer_id,
            actor_id=actor_id,
            action="DOCUMENT_DELETED",
            details={"document_id": str(document_id), "document_name": doc.document_name},
        )
        db.add(activity)
        await db.commit()

    # =========================================================================
    # Controlled Customer Merge
    # =========================================================================
    @classmethod
    async def merge_customers(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        req: CustomerMergeRequest,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> CustomerMergeResponse:
        """Executes a controlled merge of two customer accounts, preserving historical inward records."""
        await set_tenant_context(db, tenant_id)
        if req.source_customer_id == req.survivor_customer_id:
            raise ValueError("Source customer and survivor customer cannot be identical.")

        # Fetch source and survivor
        stmt = (
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.id.in_([req.source_customer_id, req.survivor_customer_id]),
                Customer.deleted_at.is_(None),
            )
            .options(
                selectinload(Customer.contacts),
                selectinload(Customer.addresses),
            )
        )
        res = await db.execute(stmt)
        found_map = {c.id: c for c in res.scalars().all()}

        if req.source_customer_id not in found_map:
            raise ValueError(f"Source customer with id '{req.source_customer_id}' not found.")
        if req.survivor_customer_id not in found_map:
            raise ValueError(f"Survivor customer with id '{req.survivor_customer_id}' not found.")

        source = found_map[req.source_customer_id]
        survivor = found_map[req.survivor_customer_id]

        if source.status == "MERGED_INACTIVE":
            raise ValueError(f"Source customer '{source.customer_code}' is already merged.")
        if survivor.status == "MERGED_INACTIVE":
            raise ValueError(f"Survivor customer '{survivor.customer_code}' is deactivated/merged.")

        # Snapshot source customer data before merge
        source_snapshot = {
            "customer_id": str(source.id),
            "customer_code": source.customer_code,
            "name": source.name,
            "customer_type": source.customer_type,
            "category": source.category,
            "credit_limit": str(source.credit_limit),
            "currency": source.currency,
            "city": source.city,
            "state": source.state,
            "status": source.status,
            "contacts_count": len(source.contacts),
            "addresses_count": len(source.addresses),
        }

        contacts_moved = 0
        if req.merge_contacts:
            survivor_contact_names = {
                c.name.strip().lower() for c in survivor.contacts if c.is_active
            }
            for c in source.contacts:
                if c.is_active and c.name.strip().lower() not in survivor_contact_names:
                    c.customer_id = survivor.id
                    contacts_moved += 1

        addresses_moved = 0
        if req.merge_addresses:
            survivor_addrs = {
                a.address_line1.strip().lower() for a in survivor.addresses if a.is_active
            }
            for a in source.addresses:
                if a.is_active and a.address_line1.strip().lower() not in survivor_addrs:
                    a.customer_id = survivor.id
                    a.is_default = False  # Keep existing survivor default intact
                    addresses_moved += 1

        # Deactivate source customer and point to survivor
        source.status = "MERGED_INACTIVE"
        source.is_active = False
        source.merged_into_customer_id = survivor.id

        # Insert merge history
        merge_rec = CustomerMergeHistory(
            tenant_id=tenant_id,
            source_customer_id=source.id,
            survivor_customer_id=survivor.id,
            merged_by_id=actor_id,
            reason=req.reason.strip(),
            snapshot_data=source_snapshot,
        )
        db.add(merge_rec)

        # Audit logs for both accounts
        source_log = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=source.id,
            actor_id=actor_id,
            action="MERGED_INACTIVE",
            details={
                "merged_into_code": survivor.customer_code,
                "reason": req.reason.strip(),
                "contacts_moved": contacts_moved,
                "addresses_moved": addresses_moved,
            },
            ip_address=ip_address,
        )
        db.add(source_log)

        survivor_log = CustomerActivityLog(
            tenant_id=tenant_id,
            customer_id=survivor.id,
            actor_id=actor_id,
            action="MERGED_SURVIVOR",
            details={
                "absorbed_source_code": source.customer_code,
                "reason": req.reason.strip(),
                "contacts_transferred": contacts_moved,
                "addresses_transferred": addresses_moved,
            },
            ip_address=ip_address,
        )
        db.add(survivor_log)
        await db.commit()

        survivor_resp = await cls.get_customer(db, tenant_id, survivor.id, can_view_sensitive=True)
        return CustomerMergeResponse(
            survivor_customer=survivor_resp,
            merged_customer_code=source.customer_code,
            contacts_transferred=contacts_moved,
            addresses_transferred=addresses_moved,
            merged_at=datetime.now(UTC),
        )

    # =========================================================================
    # Excel / CSV Import & Export with Formula Injection Guard
    # =========================================================================
    @staticmethod
    def sanitize_formula_injection(value: str | None) -> str | None:
        """Neutralizes formula injection by escaping leading dangerous formula prefixes."""
        if not value:
            return value
        v = str(value).strip()
        if v and v[0] in ("=", "+", "-", "@", "\t", "\r"):
            return f"'{v}"
        return v

    @classmethod
    async def dry_run_import(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        file_bytes: bytes,
        filename: str,
    ) -> CustomerImportDryRunResponse:
        """Parses and validates customer batch import file, returning row errors and duplicate warnings."""
        await set_tenant_context(db, tenant_id)
        rows_data: list[dict[str, str]] = []

        is_csv = filename.lower().endswith(".csv")
        is_xlsx = filename.lower().endswith(".xlsx")

        if not (is_csv or is_xlsx):
            raise ValueError("Unsupported file format. Please upload a valid .xlsx or .csv file.")

        if is_csv:
            content = file_bytes.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(io.StringIO(content))
            for r in reader:
                clean_row = {
                    k.strip().lower() if k else "": cls.sanitize_formula_injection(v)
                    for k, v in r.items()
                }
                rows_data.append(clean_row)
        else:
            wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=False)
            ws = wb.active
            header = [
                str(cell.value).strip().lower() if cell.value is not None else ""
                for cell in next(ws.iter_rows(max_row=1))
            ]
            for row in ws.iter_rows(min_row=2, values_only=True):
                if any(row):
                    row_dict = {}
                    for idx, h in enumerate(header):
                        if h and idx < len(row):
                            val = row[idx]
                            row_dict[h] = cls.sanitize_formula_injection(
                                str(val).strip() if val is not None else ""
                            )
                    rows_data.append(row_dict)

        errors: list[CustomerImportRowError] = []
        duplicate_warnings: list[CustomerImportDuplicateWarning] = []
        valid_count = 0
        preview_data = []

        for idx, row in enumerate(rows_data, start=2):  # Excel 1-based, row 2 is first data row
            name = row.get("name") or row.get("company name") or row.get("customer name")
            if not name or len(name.strip()) < 2:
                errors.append(
                    CustomerImportRowError(
                        row_number=idx,
                        column="name",
                        error_message="Customer Name is mandatory (minimum 2 characters).",
                    )
                )
                continue

            gstin = row.get("gstin") or row.get("gst_number") or row.get("tax_id")
            pan = row.get("pan") or row.get("pan_number")
            email = row.get("email") or row.get("official_email")
            mobile = row.get("mobile") or row.get("phone") or row.get("contact_number")

            # Check duplicate against existing records
            dup_res = await cls.check_duplicate(
                db=db,
                tenant_id=tenant_id,
                req=CustomerDuplicateCheckRequest(
                    name=name,
                    gstin=gstin,
                    pan=pan,
                    email=email,
                    mobile=mobile,
                ),
            )

            if dup_res.has_potential_duplicate:
                top = dup_res.candidates[0]
                duplicate_warnings.append(
                    CustomerImportDuplicateWarning(
                        row_number=idx,
                        customer_name=name,
                        match_score=dup_res.highest_score,
                        existing_customer_code=top.customer_code,
                        existing_customer_name=top.customer_name,
                    )
                )

            valid_count += 1
            if len(preview_data) < 10:
                preview_data.append(
                    {
                        "row": idx,
                        "name": name,
                        "customer_type": row.get("customer_type", "COMPANY"),
                        "category": row.get("category", "REGULAR_CLIENT"),
                        "city": row.get("city", ""),
                        "masked_gstin": CustomerCrypto.mask_field(gstin, "GSTIN"),
                    }
                )

        return CustomerImportDryRunResponse(
            total_rows=len(rows_data),
            valid_rows=valid_count,
            error_rows=len(errors),
            errors=errors,
            duplicate_warnings=duplicate_warnings,
            preview_data=preview_data,
        )

    @classmethod
    async def commit_import(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        req: CustomerImportCommitRequest,
        actor_id: uuid.UUID | None = None,
        ip_address: str | None = None,
    ) -> CustomerImportCommitResponse:
        """Executes the validated batch customer creation transaction."""
        await set_tenant_context(db, tenant_id)
        created_codes = []

        for row in req.rows:
            if req.override_all_duplicates:
                row.override_duplicate_warning = True
                row.override_justification = (
                    req.override_justification
                    or "Batch customer import duplicate override approved."
                )

            cust = await cls.create_customer(
                db=db,
                tenant_id=tenant_id,
                req=row,
                actor_id=actor_id,
                ip_address=ip_address,
            )
            created_codes.append(cust.customer_code)

        return CustomerImportCommitResponse(
            created_count=len(created_codes),
            customer_codes=created_codes,
        )

    @classmethod
    async def export_customers(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        export_format: str = "xlsx",
        can_view_sensitive: bool = False,
    ) -> tuple[bytes, str, str]:
        """Generates an Excel or CSV customer directory export with formula injection escaping."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.deleted_at.is_(None),
            )
            .order_by(Customer.customer_code)
        )
        res = await db.execute(stmt)
        customers = res.scalars().all()

        headers = [
            "Customer Code",
            "Customer Name",
            "Customer Type",
            "Category",
            "Credit Limit",
            "Currency",
            "GSTIN",
            "PAN",
            "Email",
            "Mobile",
            "City",
            "State",
            "Country",
            "Status",
        ]

        rows = []
        for c in customers:
            dec_gstin = CustomerCrypto.decrypt_field(c.encrypted_gstin)
            dec_pan = CustomerCrypto.decrypt_field(c.encrypted_pan)
            dec_email = CustomerCrypto.decrypt_field(c.encrypted_email)
            dec_mobile = CustomerCrypto.decrypt_field(c.encrypted_mobile)

            # Mask sensitive values if user does not possess view_sensitive permission
            out_gstin = (
                dec_gstin if can_view_sensitive else CustomerCrypto.mask_field(dec_gstin, "GSTIN")
            )
            out_pan = dec_pan if can_view_sensitive else CustomerCrypto.mask_field(dec_pan, "PAN")
            out_email = (
                dec_email if can_view_sensitive else CustomerCrypto.mask_field(dec_email, "EMAIL")
            )
            out_mobile = (
                dec_mobile
                if can_view_sensitive
                else CustomerCrypto.mask_field(dec_mobile, "MOBILE")
            )

            rows.append(
                [
                    cls.sanitize_formula_injection(c.customer_code),
                    cls.sanitize_formula_injection(c.name),
                    c.customer_type,
                    c.category,
                    str(c.credit_limit),
                    c.currency,
                    cls.sanitize_formula_injection(out_gstin),
                    cls.sanitize_formula_injection(out_pan),
                    cls.sanitize_formula_injection(out_email),
                    cls.sanitize_formula_injection(out_mobile),
                    cls.sanitize_formula_injection(c.city or ""),
                    cls.sanitize_formula_injection(c.state or ""),
                    c.country,
                    c.status,
                ]
            )

        now_str = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")

        if export_format.lower() == "csv":
            out = io.StringIO()
            # UTF-8 BOM for Excel compatibility
            out.write("\ufeff")
            writer = csv.writer(out)
            writer.writerow(headers)
            writer.writerows(rows)
            return out.getvalue().encode("utf-8"), "text/csv", f"customers_{now_str}.csv"
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Customers Directory"
            ws.append(headers)
            for r in rows:
                ws.append(r)
            bio = io.BytesIO()
            wb.save(bio)
            return (
                bio.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"customers_{now_str}.xlsx",
            )
