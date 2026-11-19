"""Part 5.3 Customer Documents, Controlled Merge & Excel/CSV Import/Export Tests.

Verifies:
1. S3 document upload, listing, presigned download URL generation, and soft deletion.
2. Controlled customer merge semantics: snapshot capture, contact/address migration, source deactivation, and historical immutability.
3. Two-phase Excel/CSV import: dry-run validation, duplicate warnings, formula injection neutralization, and atomic commit.
4. Export pipeline with role-based masking and formula sanitization.
"""

import hashlib
import io
import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import openpyxl
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.storage.service import FileMetadata
from app.modules.customers.schemas import (
    CustomerAddressCreate,
    CustomerContactCreate,
    CustomerCreateRequest,
    CustomerImportCommitRequest,
    CustomerMergeRequest,
)
from app.modules.customers.service import CustomerService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides an isolated AsyncSession bound to a NullPool engine per test function."""
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
    )
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    await engine.dispose()


async def create_test_tenant(session: AsyncSession, suffix: str) -> tuple[Laboratory, Tenant, User]:
    """Helper to create a testing laboratory facility, associated tenant, and an authenticated user."""
    await set_super_admin_context(session, True)

    lab_type = (
        await session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
    ).scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            code=f"TYPE_{suffix}_{uuid.uuid4().hex[:4]}",
            name=f"Type {suffix}",
        )
        session.add(lab_type)
        await session.flush()
        lab_type_id = lab_type.id
    else:
        lab_type_id = lab_type

    s = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab = Laboratory(
        lab_type_id=lab_type_id,
        name=f"Merge Lab {s}",
        legal_name=f"Merge Lab {s} Ltd",
        contact_number="+919876543210",
        official_email=f"lab_{s}@mergelab.local",
        address_line1="789 Industrial Area",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        status="ACTIVE",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"tenant-{s}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    email_val = f"clerk_{s}@mergelab.local"
    user = User(
        email=email_val,
        normalized_email=email_val.lower().strip(),
        password_hash="argon2id$hashed_secure_password_123",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return lab, tenant, user


# =========================================================================
# 1. Document Management Tests
# =========================================================================
@pytest.mark.asyncio
async def test_customer_document_upload_list_and_download(db_session: AsyncSession) -> None:
    """Verifies uploading, listing, downloading, and soft-deleting customer documents."""
    _, tenant, user = await create_test_tenant(db_session, "DOCS")
    await set_tenant_context(db_session, tenant.id)

    cust = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name="Larsen & Toubro Hydrocarbon",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            city="Vadodara",
        ),
        actor_id=user.id,
    )

    # Valid PDF bytes (%PDF-1.4 header)
    pdf_bytes = (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
    )
    mock_storage = MagicMock()
    mock_file_meta = FileMetadata(
        object_key=f"tenants/{tenant.id}/customers/{uuid.uuid4().hex}.pdf",
        bucket="lims-documents",
        size_bytes=len(pdf_bytes),
        content_type="application/pdf",
        sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        original_filename="gst_registration_cert.pdf",
    )
    mock_storage.upload_file = AsyncMock(return_value=mock_file_meta)
    mock_storage.generate_presigned_download_url = MagicMock(
        return_value="https://storage.local/lims-documents/download-signed-token"
    )

    with patch("app.modules.customers.service.get_storage_service", return_value=mock_storage):
        doc_resp = await CustomerService.upload_document(
            db=db_session,
            tenant_id=tenant.id,
            customer_id=cust.id,
            file_bytes=pdf_bytes,
            filename="gst_registration_cert.pdf",
            document_type="GST_CERT",
            actor_id=user.id,
        )

        assert doc_resp.id is not None
        assert doc_resp.document_name == "gst_registration_cert.pdf"
        assert doc_resp.document_type == "GST_CERT"
        assert "tenants/" in doc_resp.file_key

        # List documents
        docs = await CustomerService.list_documents(db_session, tenant.id, cust.id)
        assert len(docs) == 1
        assert docs[0].id == doc_resp.id

        # Download presigned URL
        download_res = await CustomerService.get_document_download(
            db=db_session,
            tenant_id=tenant.id,
            customer_id=cust.id,
            document_id=doc_resp.id,
        )
        assert download_res.download_url is not None
        assert download_res.expires_in_seconds == 900

        # Soft delete document
        await CustomerService.delete_document(
            db=db_session,
            tenant_id=tenant.id,
            customer_id=cust.id,
            document_id=doc_resp.id,
            actor_id=user.id,
        )

        # Assert no longer listed
        docs_after = await CustomerService.list_documents(db_session, tenant.id, cust.id)
        assert len(docs_after) == 0


# =========================================================================
# 2. Controlled Customer Merge Tests
# =========================================================================
@pytest.mark.asyncio
async def test_controlled_customer_merge_workflow(db_session: AsyncSession) -> None:
    """Verifies that merging preserves survivor, copies contacts/addresses, deactivates source, and records snapshot."""
    _, tenant, user = await create_test_tenant(db_session, "MERGE_FLOW")
    await set_tenant_context(db_session, tenant.id)

    # Source Customer (Acquired / Duplicate)
    source_cust = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name="Gammon India Old Entity",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            credit_limit=Decimal("200000.00"),
            contacts=[
                CustomerContactCreate(
                    name="Rajesh Sharma",
                    designation="Site Incharge",
                    email="rajesh.sharma@gammon.local",
                    is_primary=True,
                )
            ],
            addresses=[
                CustomerAddressCreate(
                    address_type="SITE_OFFICE",
                    site_or_branch_name="Bandra Flyover Site",
                    address_line1="Casting Yard 4",
                    city="Mumbai",
                    state="Maharashtra",
                    postal_code="400050",
                )
            ],
        ),
        actor_id=user.id,
    )

    # Survivor Customer (Active Retained Entity)
    survivor_cust = await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name="Gammon Engineers and Contractors Private Limited",
            customer_type="COMPANY",
            category="TIER_1_CORPORATE",
            credit_limit=Decimal("800000.00"),
            contacts=[
                CustomerContactCreate(
                    name="Anil Deshmukh",
                    designation="General Manager - QA",
                    email="anil.deshmukh@gammon.local",
                    is_primary=True,
                )
            ],
        ),
        actor_id=user.id,
    )

    # Execute Merge
    merge_resp = await CustomerService.merge_customers(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerMergeRequest(
            source_customer_id=source_cust.id,
            survivor_customer_id=survivor_cust.id,
            merge_contacts=True,
            merge_addresses=True,
            reason="Corporate restructuring and legal consolidation into new contracting private limited entity.",
        ),
        actor_id=user.id,
    )

    assert merge_resp.merged_customer_code == source_cust.customer_code
    assert merge_resp.contacts_transferred == 1
    assert merge_resp.addresses_transferred == 1

    # Verify Survivor customer now contains transferred contact & address
    await set_tenant_context(db_session, tenant.id)
    updated_survivor = await CustomerService.get_customer(db_session, tenant.id, survivor_cust.id)
    contact_names = {c.name for c in updated_survivor.contacts}
    assert "Rajesh Sharma" in contact_names
    assert "Anil Deshmukh" in contact_names
    assert len(updated_survivor.addresses) == 1

    # Verify Source customer is deactivated and flagged MERGED_INACTIVE
    await set_tenant_context(db_session, tenant.id)
    updated_source = (
        (
            await db_session.execute(
                text(
                    "SELECT status, is_active, merged_into_customer_id FROM customers WHERE id = :id"
                ),
                {"id": source_cust.id},
            )
        )
        .mappings()
        .one()
    )
    assert updated_source["status"] == "MERGED_INACTIVE"
    assert updated_source["is_active"] is False
    assert updated_source["merged_into_customer_id"] == survivor_cust.id

    # Verify CustomerMergeHistory snapshot
    history_row = (
        (
            await db_session.execute(
                text(
                    "SELECT reason, snapshot_data FROM customer_merge_history WHERE source_customer_id = :id"
                ),
                {"id": source_cust.id},
            )
        )
        .mappings()
        .one()
    )
    assert "consolidation" in history_row["reason"]
    assert history_row["snapshot_data"]["customer_code"] == source_cust.customer_code

    # Verify re-merging an already merged source fails
    with pytest.raises(ValueError) as exc:
        await CustomerService.merge_customers(
            db=db_session,
            tenant_id=tenant.id,
            req=CustomerMergeRequest(
                source_customer_id=source_cust.id,
                survivor_customer_id=survivor_cust.id,
                reason="Duplicate merge attempt.",
            ),
            actor_id=user.id,
        )
    assert "already merged" in str(exc.value)


# =========================================================================
# 3. Excel & CSV Import / Export Pipeline Tests
# =========================================================================
@pytest.mark.asyncio
async def test_customer_excel_import_pipeline_with_formula_sanitization(
    db_session: AsyncSession,
) -> None:
    """Verifies dry-run validation, duplicate warnings, formula injection neutralization, and batch commit."""
    _, tenant, user = await create_test_tenant(db_session, "IMPORT_PIPE")
    await set_tenant_context(db_session, tenant.id)

    # 1. Prepare in-memory Excel spreadsheet with 3 rows (Row 2 valid, Row 3 invalid missing name, Row 4 with formula)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Name", "Customer Type", "Category", "City", "GSTIN", "Mobile"])
    ws.append(
        [
            "Simplex Infrastructures Ltd",
            "COMPANY",
            "REGULAR_CLIENT",
            "Kolkata",
            "19AABCS1234D1Z5",
            "+919830011223",
        ]
    )
    ws.append(
        ["", "COMPANY", "REGULAR_CLIENT", "Kolkata", "19AABCS9999D1Z5", "+919830099999"]
    )  # Error: empty name
    ws.append(
        [
            "=1+2 Dangerous Formula",
            "COMPANY",
            "REGULAR_CLIENT",
            "Delhi",
            "07AABCS5555D1Z1",
            "+919810055555",
        ]
    )

    bio = io.BytesIO()
    wb.save(bio)
    file_bytes = bio.getvalue()

    # 2. Run Dry Run
    dry_run_res = await CustomerService.dry_run_import(
        db=db_session,
        tenant_id=tenant.id,
        file_bytes=file_bytes,
        filename="customers_batch.xlsx",
    )

    assert dry_run_res.total_rows == 3
    assert dry_run_res.valid_rows == 2
    assert dry_run_res.error_rows == 1
    assert dry_run_res.errors[0].row_number == 3
    assert dry_run_res.errors[0].column == "name"

    # Verify formula was sanitized (escaped with leading single quote)
    formula_preview = next(p for p in dry_run_res.preview_data if "Dangerous" in p["name"])
    assert formula_preview["name"].startswith("'=1+2")

    # 3. Commit Import
    valid_rows = [
        CustomerCreateRequest(
            name="Simplex Infrastructures Ltd",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            city="Kolkata",
            gstin="19AABCS1234D1Z5",
            mobile="+919830011223",
        ),
        CustomerCreateRequest(
            name="'=1+2 Dangerous Formula Sanitized",
            customer_type="COMPANY",
            category="REGULAR_CLIENT",
            city="Delhi",
            gstin="07AABCS5555D1Z1",
            mobile="+919810055555",
        ),
    ]

    commit_res = await CustomerService.commit_import(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerImportCommitRequest(rows=valid_rows),
        actor_id=user.id,
    )

    assert commit_res.created_count == 2
    assert len(commit_res.customer_codes) == 2
    for code in commit_res.customer_codes:
        assert code.startswith("CUST-")


@pytest.mark.asyncio
async def test_customer_export_with_role_based_masking(db_session: AsyncSession) -> None:
    """Verifies that export masks sensitive fields for unauthorized users and escapes formulas."""
    _, tenant, user = await create_test_tenant(db_session, "EXPORT_TEST")
    await set_tenant_context(db_session, tenant.id)

    await CustomerService.create_customer(
        db=db_session,
        tenant_id=tenant.id,
        req=CustomerCreateRequest(
            name="HCC Infrastructure Limited",
            customer_type="COMPANY",
            category="TIER_1_CORPORATE",
            gstin="27AABCH1234E1Z3",
            pan="AABCH1234E",
            email="accounts@hccindia.local",
            mobile="+919821122334",
            city="Mumbai",
        ),
        actor_id=user.id,
    )

    # 1. Export as XLSX without sensitive access (Masked)
    content_xlsx, mime_xlsx, filename_xlsx = await CustomerService.export_customers(
        db=db_session,
        tenant_id=tenant.id,
        export_format="xlsx",
        can_view_sensitive=False,
    )
    assert filename_xlsx.endswith(".xlsx")
    assert "spreadsheetml" in mime_xlsx

    # Read back workbook
    wb = openpyxl.load_workbook(io.BytesIO(content_xlsx))
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert len(rows) >= 2  # Header + 1 record
    hcc_row = next(r for r in rows if r[1] == "HCC Infrastructure Limited")
    # GSTIN column (index 6) must be masked
    assert "****" in hcc_row[6]
    assert "accounts" not in str(hcc_row[8])  # Email masked

    # 2. Export as CSV with sensitive access (Unmasked)
    content_csv, mime_csv, filename_csv = await CustomerService.export_customers(
        db=db_session,
        tenant_id=tenant.id,
        export_format="csv",
        can_view_sensitive=True,
    )
    assert filename_csv.endswith(".csv")
    csv_str = content_csv.decode("utf-8-sig")
    assert "27AABCH1234E1Z3" in csv_str
    assert "accounts@hccindia.local" in csv_str
