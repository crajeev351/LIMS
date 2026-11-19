"""Service Layer for Customer Management, Duplicate Detection Scoring, and Blind Index Queries."""

import difflib
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import (
    Customer,
    CustomerActivityLog,
    CustomerAddress,
    CustomerCategoryMaster,
    CustomerContact,
    CustomerTypeMaster,
    PaymentTermMaster,
)
from app.modules.customers.schemas import (
    CustomerAddressCreate,
    CustomerAddressResponse,
    CustomerCategoryResponse,
    CustomerContactCreate,
    CustomerContactResponse,
    CustomerCreateRequest,
    CustomerDuplicateCandidate,
    CustomerDuplicateCheckRequest,
    CustomerDuplicateCheckResponse,
    CustomerListItemResponse,
    CustomerListResponse,
    CustomerResponse,
    CustomerTypeResponse,
    CustomerUpdateRequest,
    PaymentTermResponse,
)


class CustomerService:
    """Enterprise Customer Management Domain Service."""

    @classmethod
    async def get_master_data(
        cls, db: AsyncSession, tenant_id: uuid.UUID
    ) -> dict[str, list]:
        """Fetches dynamic master dropdown options for customer creation and editing."""
        await set_tenant_context(db, tenant_id)
        types_q = await db.execute(
            select(CustomerTypeMaster)
            .where(
                CustomerTypeMaster.is_active == True,
                or_(
                    CustomerTypeMaster.tenant_id == None,
                    CustomerTypeMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(CustomerTypeMaster.display_name)
        )
        c_types = [CustomerTypeResponse.model_validate(t) for t in types_q.scalars().all()]

        cats_q = await db.execute(
            select(CustomerCategoryMaster)
            .where(
                CustomerCategoryMaster.is_active == True,
                or_(
                    CustomerCategoryMaster.tenant_id == None,
                    CustomerCategoryMaster.tenant_id == tenant_id,
                ),
            )
            .order_by(CustomerCategoryMaster.display_name)
        )
        c_cats = [CustomerCategoryResponse.model_validate(c) for c in cats_q.scalars().all()]

        terms_q = await db.execute(
            select(PaymentTermMaster)
            .where(
                PaymentTermMaster.is_active == True,
                or_(
                    PaymentTermMaster.tenant_id == None,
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
                Customer.deleted_at == None,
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
                Customer.deleted_at == None,
            )
            all_res = await db.execute(all_cust_stmt)
            for row in all_res.all():
                cid, ccode, cname = row[0], row[1], row[2]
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
            candidate_info = f"'{top_match.customer_name}' ({top_match.customer_code})" if top_match else "existing record"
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
            select(CustomerTypeMaster.id).where(
                CustomerTypeMaster.code == req.customer_type.upper(),
                or_(CustomerTypeMaster.tenant_id == None, CustomerTypeMaster.tenant_id == tenant_id),
            ).limit(1)
        )
        customer_type_id = type_res.scalar_one_or_none()

        cat_res = await db.execute(
            select(CustomerCategoryMaster.id).where(
                CustomerCategoryMaster.code == req.category.upper(),
                or_(CustomerCategoryMaster.tenant_id == None, CustomerCategoryMaster.tenant_id == tenant_id),
            ).limit(1)
        )
        category_id = cat_res.scalar_one_or_none()

        term_code = (req.payment_term_code or "NET_30").upper()
        term_res = await db.execute(
            select(PaymentTermMaster.id).where(
                PaymentTermMaster.code == term_code,
                or_(PaymentTermMaster.tenant_id == None, PaymentTermMaster.tenant_id == tenant_id),
            ).limit(1)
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
            customer_type_id=customer_type_id,
            customer_type=req.customer_type.upper(),
            category_id=category_id,
            category=req.category.upper(),
            payment_term_id=payment_term_id,
            credit_limit=req.credit_limit,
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
    ) -> CustomerResponse:
        """Fetches customer detail with decrypted or masked sensitive attributes."""
        await set_tenant_context(db, tenant_id)
        stmt = (
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.id == customer_id,
                Customer.deleted_at == None,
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
                        postal_code=a.postal_code,
                        country=a.country,
                        masked_gstin=CustomerCrypto.mask_field(a_dec_gstin, "GSTIN"),
                        gstin=a_dec_gstin if can_view_sensitive else None,
                        is_default=a.is_default,
                        is_active=a.is_active,
                        created_at=a.created_at,
                    )
                )

        return CustomerResponse(
            id=customer.id,
            tenant_id=customer.tenant_id,
            customer_code=customer.customer_code,
            name=customer.name,
            customer_type=customer.customer_type,
            category=customer.category,
            credit_limit=customer.credit_limit,
            currency=customer.currency,
            billing_address=customer.billing_address,
            city=customer.city,
            state=customer.state,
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
    ) -> CustomerListResponse:
        """Lists customers with filtering, search (including blind index exact lookup), and pagination."""
        await set_tenant_context(db, tenant_id)
        query = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.deleted_at == None,
        )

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

        list_items = []
        for r in records:
            dec_gstin = CustomerCrypto.decrypt_field(r.encrypted_gstin)
            dec_email = CustomerCrypto.decrypt_field(r.encrypted_email)
            dec_mobile = CustomerCrypto.decrypt_field(r.encrypted_mobile)

            list_items.append(
                CustomerListItemResponse(
                    id=r.id,
                    customer_code=r.customer_code,
                    name=r.name,
                    customer_type=r.customer_type,
                    category=r.category,
                    city=r.city,
                    state=r.state,
                    status=r.status,
                    is_active=r.is_active,
                    masked_gstin=CustomerCrypto.mask_field(dec_gstin, "GSTIN"),
                    masked_email=CustomerCrypto.mask_field(dec_email, "EMAIL"),
                    masked_mobile=CustomerCrypto.mask_field(dec_mobile, "MOBILE"),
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
            Customer.deleted_at == None,
        )
        res = await db.execute(stmt)
        customer = res.scalar_one_or_none()
        if not customer:
            raise ValueError(f"Customer with id '{customer_id}' not found.")

        updated_fields = {}

        if req.name is not None and req.name.strip() != customer.name:
            customer.name = req.name.strip()
            updated_fields["name"] = customer.name

        if req.customer_type is not None:
            customer.customer_type = req.customer_type.upper()
            updated_fields["customer_type"] = customer.customer_type

        if req.category is not None:
            customer.category = req.category.upper()
            updated_fields["category"] = customer.category

        if req.credit_limit is not None:
            customer.credit_limit = req.credit_limit
            updated_fields["credit_limit"] = str(customer.credit_limit)

        if req.currency is not None:
            customer.currency = req.currency.upper()
            updated_fields["currency"] = customer.currency

        if req.billing_address is not None:
            customer.billing_address = req.billing_address

        if req.city is not None:
            customer.city = req.city

        if req.state is not None:
            customer.state = req.state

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
            Customer.deleted_at == None,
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
            Customer.deleted_at == None,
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
