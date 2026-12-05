"""End-to-End Verification for Streamlined Role Portals, Dynamic Formula Parameters,
1-Click Dispatch, Manager Review/Return/Approve, and Lab Admin Ready-for-Report Flow."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.email import normalize_email
from app.core.config import get_settings
from app.core.security.password import PasswordService
from app.infrastructure.db.rls import reset_super_admin_context, set_super_admin_context
from app.main import app
from app.modules.access_control.models import Role, UserRole
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import DatasheetTemplate, LaboratoryOperationalSettings
from app.modules.customers.models import Customer
from app.modules.formulas.models import CalculationFormula, FormulaVersion
from app.modules.formulas.parser import serialize_ast, validate_and_parse_ast
from app.modules.inward.models import (
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    Sample,
    SampleIdentifier,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import TestRecord, TestRequest, TestRequestItem
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
)
from app.modules.testing_execution.models import DatasheetRecord
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserSectionAssignment,
    UserTenantMembership,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
    )
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def portal_env(db_session: AsyncSession) -> dict[str, Any]:
    """Creates isolated tenant with Admin, Technical Manager, Junior Technician, Formulas, Test & Inward."""
    await set_super_admin_context(db_session, True)
    try:
        suffix = uuid.uuid4().hex[:8]
        lab_type_id = (
            await db_session.execute(text("SELECT id FROM laboratory_types LIMIT 1"))
        ).scalar()
        if not lab_type_id:
            lt = LaboratoryType(code=f"LT_{suffix}", name=f"Type {suffix}", is_active=True)
            db_session.add(lt)
            await db_session.flush()
            lab_type_id = lt.id

        lab = Laboratory(
            name=f"RoleFlow Lab {suffix}",
            legal_name=f"RoleFlow Lab {suffix} Pvt Ltd",
            contact_number="+919999999999",
            official_email=f"lab_{suffix}@example.com",
            lab_type_id=lab_type_id,
            address_line1="123 Lab Street",
            city="Pune",
            state="Maharashtra",
            pincode="411001",
            country="India",
            status="ACTIVE",
        )
        db_session.add(lab)
        await db_session.flush()

        tenant = Tenant(
            laboratory_id=lab.id,
            slug=f"roleflow-{suffix}",
            is_active=True,
        )
        db_session.add(tenant)
        await db_session.flush()

        plan = (await db_session.execute(select(SubscriptionPlan))).scalars().first()
        if plan is None:
            plan = SubscriptionPlan(
                code=f"ENT_{suffix}",
                name=f"Enterprise {suffix}",
                base_price_monthly=Decimal("0.00"),
                is_active=True,
                features=[],
            )
            db_session.add(plan)
            await db_session.flush()

        dur = (await db_session.execute(select(SubscriptionDurationOption))).scalars().first()
        if dur is None:
            dur = SubscriptionDurationOption(
                code=f"ANN_{suffix}",
                name=f"Annual {suffix}",
                months=12,
                discount_percentage=Decimal("0.00"),
                is_active=True,
                sort_order=1,
            )
            db_session.add(dur)
            await db_session.flush()

        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        db_session.add(
            Subscription(
                tenant_id=tenant.id,
                laboratory_id=lab.id,
                plan_id=plan.id,
                duration_option_id=dur.id,
                status="ACTIVE",
                start_date=now - timedelta(days=1),
                end_date=now + timedelta(days=365),
                activation_deadline=now + timedelta(days=30),
            )
        )
        db_session.add(
            LaboratoryOperationalSettings(
                tenant_id=tenant.id,
                laboratory_id=lab.id,
                custom_settings={},
            )
        )

        # Ensure standard templates & system roles exist cleanly
        tpl = DatasheetTemplate(
            tenant_id=tenant.id,
            code="STD_OBS_001",
            name="Standard Dynamic Sheet",
            version=1,
            parameters=[],
            is_active=True,
            is_published=True,
        )
        db_session.add(tpl)

        section = LaboratorySection(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            code=f"CHEM_{suffix}",
            name="Water Chemical",
            is_active=True,
        )
        db_session.add(section)
        db_session.add(
            LaboratorySection(
                tenant_id=tenant.id,
                laboratory_id=lab.id,
                code=f"SOIL_{suffix}",
                name="Soil Testing",
                is_active=True,
            )
        )
        await db_session.flush()

        # Fetch or seed system roles
        role_map: dict[str, Role] = {}
        for r_code, r_name in [
            ("LAB_ADMIN", "Laboratory Administrator"),
            ("TECHNICAL_MGR", "Technical Manager"),
            ("JUNIOR_TECH", "Junior Testing Technician"),
        ]:
            role_obj = (
                (await db_session.execute(select(Role).where(Role.code == r_code)))
                .scalars()
                .first()
            )
            if not role_obj:
                role_obj = Role(
                    code=r_code,
                    name=r_name,
                    tenant_id=None,
                    is_system_template=True,
                    is_active=True,
                    can_approve_work=r_code in ("LAB_ADMIN", "TECHNICAL_MGR"),
                )
                db_session.add(role_obj)
                await db_session.flush()
            role_map[r_code] = role_obj

        pw = "TestPass@2026!"
        pw_hash = PasswordService.hash_password(pw)

        async def _create_staff(
            email: str, full_name: str, r_code: str, is_initial: bool = False
        ) -> User:
            u = User(
                email=email,
                normalized_email=normalize_email(email),
                password_hash=pw_hash,
                is_active=True,
            )
            db_session.add(u)
            await db_session.flush()
            mem = UserTenantMembership(
                user_id=u.id,
                tenant_id=tenant.id,
                laboratory_id=lab.id,
                status="ACTIVE",
                is_initial_admin=is_initial,
            )
            db_session.add(mem)
            await db_session.flush()
            db_session.add(
                EmployeeProfile(
                    tenant_id=tenant.id,
                    membership_id=mem.id,
                    employee_id=f"EMP-{uuid.uuid4().hex[:5].upper()}",
                    full_name=full_name,
                    official_email=email,
                    mobile_number="9999999999",
                    designation=role_map[r_code].name,
                )
            )
            db_session.add(
                UserRole(
                    tenant_id=tenant.id,
                    membership_id=mem.id,
                    role_id=role_map[r_code].id,
                    assigned_by_user_id=u.id,
                )
            )
            db_session.add(
                UserSectionAssignment(
                    tenant_id=tenant.id,
                    membership_id=mem.id,
                    section_id=section.id,
                )
            )
            return u

        admin_email = f"admin_{suffix}@example.com"
        mgr_email = f"techmgr_{suffix}@example.com"
        tech_email = f"jtech_{suffix}@example.com"

        admin_user = await _create_staff(admin_email, "Lab Admin", "LAB_ADMIN", is_initial=True)
        mgr_user = await _create_staff(mgr_email, "Tech Manager", "TECHNICAL_MGR")
        tech_user = await _create_staff(tech_email, "Junior Tech", "JUNIOR_TECH")

        # Formulas 1 and 2
        f1 = CalculationFormula(
            tenant_id=tenant.id,
            code=f"STRESS_{suffix}",
            name="Compressive Stress",
            description="Stress from load and area",
            is_active=True,
        )
        db_session.add(f1)
        await db_session.flush()
        fv1 = FormulaVersion(
            tenant_id=tenant.id,
            formula_id=f1.id,
            version_number=1,
            expression="(load_kn * 1000) / area_mm2",
            input_parameters=[
                {"name": "load_kn", "label": "Failure Load", "unit_symbol": "kN", "required": True},
                {"name": "area_mm2", "label": "Cross Area", "unit_symbol": "mm2", "required": True},
            ],
            status="PUBLISHED",
            is_locked=True,
            rounding_places=2,
            ast_representation=serialize_ast(validate_and_parse_ast("(load_kn * 1000) / area_mm2")),
        )
        db_session.add(fv1)
        await db_session.flush()
        f1.current_version_id = fv1.id

        f2 = CalculationFormula(
            tenant_id=tenant.id,
            code=f"MOIST_{suffix}",
            name="Moisture Percentage",
            description="Dry weight percentage",
            is_active=True,
        )
        db_session.add(f2)
        await db_session.flush()
        fv2 = FormulaVersion(
            tenant_id=tenant.id,
            formula_id=f2.id,
            version_number=1,
            expression="((w1 - w2) * 100) / w1",
            input_parameters=[
                {"name": "w1", "label": "Wet Mass", "unit_symbol": "g", "required": True},
            ],  # Deliberately omit w2 so AST variable extraction proves dynamic recovery!
            status="PUBLISHED",
            is_locked=True,
            rounding_places=2,
            ast_representation=serialize_ast(validate_and_parse_ast("((w1 - w2) * 100) / w1")),
        )
        db_session.add(fv2)
        await db_session.flush()
        f2.current_version_id = fv2.id

        # MasterTest WITHOUT datasheet_template_id -> tests formula-only datasheet parameters!
        mt = MasterTest(
            tenant_id=None,
            code=f"T-{suffix}",
            name=f"Dynamic Parameter Test {suffix}",
            discipline="CHEMICAL",
            formula_id=f1.id,
            turnaround_time_hours=24,
            is_active=True,
        )
        db_session.add(mt)
        await db_session.flush()

        enabled_test = LaboratoryEnabledTest(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            master_test_id=mt.id,
            section_id=section.id,
            standard_price=Decimal("500.00"),
            minimum_price=Decimal("300.00"),
            is_enabled=True,
        )
        db_session.add(enabled_test)
        await db_session.flush()

        cust = Customer(
            tenant_id=tenant.id,
            customer_code=f"C-{suffix}",
            name=f"Acme Builders {suffix}",
            organization_name=f"Acme Builders {suffix}",
            customer_type="COMPANY",
            status="ACTIVE",
        )
        db_session.add(cust)
        await db_session.flush()

        inward = InwardEntry(
            tenant_id=tenant.id,
            inward_number=f"INW-{suffix}",
            customer_id=cust.id,
            received_by_id=admin_user.id,
            status="RECEIVED",
            delivery_mode="HAND_DELIVERY",
            total_items_count=1,
            total_samples_count=1,
        )
        db_session.add(inward)
        await db_session.flush()

        item = InwardItem(
            tenant_id=tenant.id,
            inward_entry_id=inward.id,
            item_index=1,
            sample_name="Soil Specimen",
            quantity=Decimal("1.000"),
        )
        db_session.add(item)
        await db_session.flush()

        sample = Sample(
            tenant_id=tenant.id,
            inward_entry_id=inward.id,
            inward_item_id=item.id,
            sample_number=f"INW-{suffix}-01",
            sample_sub_index=1,
            is_acceptance_approved=True,
        )
        db_session.add(sample)
        await db_session.flush()

        db_session.add(
            SampleIdentifier(
                tenant_id=tenant.id,
                sample_id=sample.id,
                barcode_value=f"INW-{suffix}-01",
                qr_token=f"QR-{suffix}",
            )
        )
        req_test = InwardRequestedTest(
            tenant_id=tenant.id,
            sample_id=sample.id,
            lab_test_id=enabled_test.id,
            assigned_section_id=section.id,
            status="PENDING_SCHEDULING",
            quoted_price=Decimal("500.00"),
            priority="NORMAL",
        )
        db_session.add(req_test)
        await db_session.flush()

        test_req = TestRequest(
            tenant_id=tenant.id,
            inward_entry_id=inward.id,
            request_number=f"REQ-{suffix}",
            status="PENDING",
        )
        db_session.add(test_req)
        await db_session.flush()

        db_session.add(
            TestRequestItem(
                tenant_id=tenant.id,
                test_request_id=test_req.id,
                inward_item_id=item.id,
                sample_id=sample.id,
                inward_requested_test_id=req_test.id,
                lab_test_id=enabled_test.id,
                confirmed_section_id=section.id,
                is_sample_suitable=True,
                is_confirmed=False,
            )
        )
        await db_session.commit()

        return {
            "password": pw,
            "admin_email": admin_email,
            "mgr_email": mgr_email,
            "tech_email": tech_email,
            "admin_id": admin_user.id,
            "mgr_id": mgr_user.id,
            "tech_id": tech_user.id,
            "tenant_id": tenant.id,
            "lab_id": lab.id,
            "enabled_test_id": enabled_test.id,
            "test_request_id": test_req.id,
            "f1_id": f1.id,
            "f2_id": f2.id,
        }
    finally:
        await reset_super_admin_context(db_session)


@pytest.mark.asyncio
async def test_unified_employee_me_role_dispatch_formula_and_approval_flow(
    portal_env: dict[str, Any],
) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Authenticate Admin, Technical Manager, and Junior Technician
        async def login(email: str) -> tuple[str, dict[str, Any]]:
            r = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": portal_env["password"]},
            )
            assert r.status_code == 200, r.text
            data = r.json()
            assert data["portal"] == "lab"
            return data["access_token"], data

        admin_tok, _ = await login(portal_env["admin_email"])
        mgr_tok, _ = await login(portal_env["mgr_email"])
        tech_tok, _ = await login(portal_env["tech_email"])

        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
        mgr_hdr = {"Authorization": f"Bearer {mgr_tok}"}
        tech_hdr = {"Authorization": f"Bearer {tech_tok}"}

        # 2. Verify /api/v1/lab/me succeeds for non-lab_users employees & exposes exact role!
        me_tech = await client.get("/api/v1/lab/me", headers=tech_hdr)
        assert me_tech.status_code == 200, me_tech.text
        assert me_tech.json()["user"]["role"] == "JUNIOR_TECH"

        me_mgr = await client.get("/api/v1/lab/me", headers=mgr_hdr)
        assert me_mgr.status_code == 200, me_mgr.text
        assert me_mgr.json()["user"]["role"] == "TECHNICAL_MGR"

        # 3. Technician CANNOT call admin dispatch endpoint
        forb_dispatch = await client.post(
            f"/api/v1/lab/test-requests/{portal_env['test_request_id']}/dispatch",
            json={"technician_id": str(portal_env["tech_id"])},
            headers=tech_hdr,
        )
        assert forb_dispatch.status_code == 403

        # 4. Lab Admin performs 1-click Accept, Schedule & Assign Job Card
        dispatch_res = await client.post(
            f"/api/v1/lab/test-requests/{portal_env['test_request_id']}/dispatch",
            json={"technician_id": str(portal_env["tech_id"])},
            headers=admin_hdr,
        )
        assert dispatch_res.status_code == 200, dispatch_res.text
        d_body = dispatch_res.json()
        assert d_body["test_request"]["status"] == "CONFIRMED"
        assert d_body["test_request"]["execution_stage"] == "SCHEDULED"
        assert d_body["test_request"]["scheduled_items_count"] == 1
        assert d_body["test_request"]["confirmed_items_count"] == 1
        assert d_body["test_request"]["is_fully_scheduled"] is True
        assert d_body["test_records_count"] == 1
        assert d_body["schedules_count"] == 1
        assert d_body["job_cards_count"] == 1
        assert d_body["handovers_created"] == 1

        # Calling dispatch a second time on an already-scheduled request must be rejected
        dup_dispatch = await client.post(
            f"/api/v1/lab/test-requests/{portal_env['test_request_id']}/dispatch",
            json={"technician_id": str(portal_env["tech_id"])},
            headers=admin_hdr,
        )
        assert dup_dispatch.status_code == 409, dup_dispatch.text

        job_card_id = d_body["job_card_ids"][0]
        test_record_id = d_body["test_record_ids"][0]

        # 5. Technician starts execution & initially gets Formula 1 params (load_kn, area_mm2)
        start_res = await client.post(
            "/api/v1/lab/executions/start",
            json={
                "job_card_id": job_card_id,
                "test_record_id": test_record_id,
                "verification": {
                    "overall_passed": True,
                    "checks": [
                        {"check_code": code, "passed": True}
                        for code in ["IDENTITY", "CONDITION", "CONTAINER", "SEAL", "QUANTITY"]
                    ],
                },
            },
            headers=tech_hdr,
        )
        assert start_res.status_code in (200, 201), start_res.text
        exec_id = start_res.json()["id"]

        ds_res1 = await client.get(
            f"/api/v1/lab/datasheets/by-execution/{exec_id}", headers=tech_hdr
        )
        assert ds_res1.status_code == 200, ds_res1.text
        ds1 = ds_res1.json()
        p_ids1 = [p["id"] for p in ds1["parameters"]]
        assert "load_kn" in p_ids1
        assert "area_mm2" in p_ids1

        # 6. Technical Manager switches test formula to Formula 2 -> unsubmitted datasheet dynamically updates!
        link_res = await client.put(
            f"/api/v1/lab/catalogue/tests/{portal_env['enabled_test_id']}/formula",
            json={"formula_id": str(portal_env["f2_id"]), "sync_active_drafts": True},
            headers=mgr_hdr,
        )
        assert link_res.status_code == 200, link_res.text
        assert link_res.json()["formula_id"] == str(portal_env["f2_id"])

        ds_res2 = await client.get(
            f"/api/v1/lab/datasheets/by-execution/{exec_id}", headers=tech_hdr
        )
        assert ds_res2.status_code == 200, ds_res2.text
        ds2 = ds_res2.json()
        p_ids2 = [p["id"] for p in ds2["parameters"]]
        assert "w1" in p_ids2
        assert (
            "w2" in p_ids2
        )  # Dynamically extracted from AST even though omitted from input_parameters!

        # 7. Technician saves measurements (w1=100, w2=85), calculates AST formula (15.0), and submits
        ds_id = ds2["datasheet_id"]
        save_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/draft",
            json={
                "version": ds2["version"],
                "field_values": [
                    {"parameter_id": "w1", "numeric_value": "100"},
                    {"parameter_id": "w2", "numeric_value": "85"},
                ],
                "observations": [],
            },
            headers=tech_hdr,
        )
        assert save_res.status_code == 200, save_res.text

        calc_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/calculate", json={}, headers=tech_hdr
        )
        assert calc_res.status_code == 200, calc_res.text
        assert calc_res.json()["status"] == "SUCCESS"
        assert float(list(calc_res.json()["outputs"].values())[0]) == pytest.approx(15.0)

        sub_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/submit",
            json={"remarks": "Ready for verification", "auto_validate": True},
            headers=tech_hdr,
        )
        assert sub_res.status_code in (200, 201), sub_res.text

        # 8. Technician CANNOT access review queue, approve, or return
        assert (
            await client.get("/api/v1/lab/datasheets/module8/review-queue", headers=tech_hdr)
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/lab/datasheets/{ds_id}/approve", json={}, headers=tech_hdr)
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/lab/datasheets/{ds_id}/return",
                json={"remarks": "Attempt by tech"},
                headers=tech_hdr,
            )
        ).status_code == 403

        # 9. Technical Manager inspects review queue & detail, then returns to Technician
        q_res = await client.get(
            "/api/v1/lab/datasheets/module8/review-queue?status=SUBMITTED", headers=mgr_hdr
        )
        assert q_res.status_code == 200, q_res.text
        matching = [it for it in q_res.json()["items"] if it["datasheet_id"] == ds_id]
        assert len(matching) == 1
        assert float(matching[0]["calculated_result"]) == pytest.approx(15.0)

        det_res = await client.get(f"/api/v1/lab/datasheets/{ds_id}/review-detail", headers=mgr_hdr)
        assert det_res.status_code == 200, det_res.text
        assert float(det_res.json()["calculated_result"]) == pytest.approx(15.0)

        ret_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/return",
            json={"remarks": "Re-test w2 sample weighing"},
            headers=mgr_hdr,
        )
        assert ret_res.status_code == 200, ret_res.text
        assert ret_res.json()["status"] == "RETURNED_FOR_CORRECTION"

        # 10. Technician sees returned datasheet feedback on Workbench, updates w2=80 -> 20.0, resubmits
        wb_res = await client.get("/api/v1/lab/technician/dashboard", headers=tech_hdr)
        assert wb_res.status_code == 200, wb_res.text
        execs = [e for e in wb_res.json()["active_executions"] if e["id"] == exec_id]
        assert len(execs) == 1
        assert execs[0]["datasheet_status"] == "RETURNED_FOR_CORRECTION"
        assert "Re-test w2" in (execs[0]["return_remarks"] or "")

        ds_res3 = await client.get(
            f"/api/v1/lab/datasheets/by-execution/{exec_id}", headers=tech_hdr
        )
        assert ds_res3.status_code == 200
        ds3 = ds_res3.json()
        assert "Re-test w2" in (ds3["return_remarks"] or "")

        save2 = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/draft",
            json={
                "version": ds3["version"],
                "field_values": [
                    {"parameter_id": "w1", "numeric_value": "100"},
                    {"parameter_id": "w2", "numeric_value": "80"},
                ],
                "observations": [],
            },
            headers=tech_hdr,
        )
        assert save2.status_code == 200, save2.text

        sub2 = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/submit",
            json={"remarks": "Re-measured w2=80", "auto_validate": True},
            headers=tech_hdr,
        )
        assert sub2.status_code in (200, 201), sub2.text

        # 11. Technical Manager Approves & Forwards to Lab Admin Ready-for-Report Queue
        app_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/approve",
            json={"remarks": "Verified readings, ready for certificate"},
            headers=mgr_hdr,
        )
        assert app_res.status_code == 200, app_res.text
        assert app_res.json()["status"] == "APPROVED"

        # 12. Lab Admin sees approved datasheet with final result (20.0) ready for Report Generation
        admin_q = await client.get(
            "/api/v1/lab/datasheets/module8/review-queue?status=APPROVED", headers=admin_hdr
        )
        assert admin_q.status_code == 200, admin_q.text
        approved_items = [it for it in admin_q.json()["items"] if it["datasheet_id"] == ds_id]
        assert len(approved_items) == 1
        assert approved_items[0]["status"] == "APPROVED"
        assert float(approved_items[0]["calculated_result"]) == pytest.approx(20.0)

        # 13. Lab Admin also has full access across every testing/scheduling/workload workflow API
        admin_wb = await client.get("/api/v1/lab/technician/dashboard", headers=admin_hdr)
        assert admin_wb.status_code == 200, admin_wb.text
        assert (
            await client.get(
                f"/api/v1/lab/job-cards/{job_card_id}/execution-context", headers=admin_hdr
            )
        ).status_code == 200
        assert (
            await client.get(f"/api/v1/lab/datasheets/by-execution/{exec_id}", headers=admin_hdr)
        ).status_code == 200


@pytest.mark.asyncio
async def test_unversioned_pinned_formula_graceful_calculation_and_submission(
    portal_env: dict[str, Any],
    db_session: AsyncSession,
) -> None:
    """Unlocked draft pinned to a formula without versions returns NOT_CONFIGURED and submits."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin_tok = (
            await client.post(
                "/api/v1/auth/login",
                json={"email": portal_env["admin_email"], "password": portal_env["password"]},
            )
        ).json()["access_token"]
        tech_tok = (
            await client.post(
                "/api/v1/auth/login",
                json={"email": portal_env["tech_email"], "password": portal_env["password"]},
            )
        ).json()["access_token"]
        mgr_tok = (
            await client.post(
                "/api/v1/auth/login",
                json={"email": portal_env["mgr_email"], "password": portal_env["password"]},
            )
        ).json()["access_token"]

        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
        tech_hdr = {"Authorization": f"Bearer {tech_tok}"}
        mgr_hdr = {"Authorization": f"Bearer {mgr_tok}"}

        dispatch_res = await client.post(
            f"/api/v1/lab/test-requests/{portal_env['test_request_id']}/dispatch",
            json={"technician_id": str(portal_env["tech_id"])},
            headers=admin_hdr,
        )
        assert dispatch_res.status_code == 200, dispatch_res.text
        d_body = dispatch_res.json()

        start_res = await client.post(
            "/api/v1/lab/executions/start",
            json={
                "job_card_id": d_body["job_card_ids"][0],
                "test_record_id": d_body["test_record_ids"][0],
                "verification": {
                    "overall_passed": True,
                    "checks": [
                        {"check_code": code, "passed": True}
                        for code in ["IDENTITY", "CONDITION", "CONTAINER", "SEAL", "QUANTITY"]
                    ],
                },
            },
            headers=tech_hdr,
        )
        assert start_res.status_code in (200, 201), start_res.text
        exec_id = start_res.json()["id"]

        ds_res = await client.get(
            f"/api/v1/lab/datasheets/by-execution/{exec_id}", headers=tech_hdr
        )
        assert ds_res.status_code == 200, ds_res.text
        ds_id = uuid.UUID(ds_res.json()["datasheet_id"])

        await set_super_admin_context(db_session, True)
        try:
            unv = CalculationFormula(
                tenant_id=portal_env["tenant_id"],
                code=f"UNVER_{uuid.uuid4().hex[:6]}",
                name="Unversioned Formula",
                is_active=True,
            )
            db_session.add(unv)
            await db_session.flush()

            tr = (
                await db_session.execute(
                    select(TestRecord).where(
                        TestRecord.id == uuid.UUID(d_body["test_record_ids"][0])
                    )
                )
            ).scalar_one()
            let_obj = (
                await db_session.execute(
                    select(LaboratoryEnabledTest).where(
                        LaboratoryEnabledTest.id == portal_env["enabled_test_id"]
                    )
                )
            ).scalar_one()
            mt = (
                await db_session.execute(
                    select(MasterTest).where(MasterTest.id == let_obj.master_test_id)
                )
            ).scalar_one()
            mt.formula_id = unv.id
            tr.pinned_formula_id = unv.id
            tr.pinned_formula_version = 1

            ds_obj = (
                await db_session.execute(select(DatasheetRecord).where(DatasheetRecord.id == ds_id))
            ).scalar_one()
            assert ds_obj.is_locked is False
            await db_session.commit()
        finally:
            await reset_super_admin_context(db_session)

        calc_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/calculate", json={}, headers=tech_hdr
        )
        assert calc_res.status_code == 200, calc_res.text
        assert calc_res.json()["status"] == "NOT_CONFIGURED"

        sub_res = await client.post(
            f"/api/v1/lab/datasheets/{ds_id}/submit",
            json={"remarks": "Submit without formula version", "auto_validate": True},
            headers=tech_hdr,
        )
        assert sub_res.status_code in (200, 201), sub_res.text

        q_res = await client.get(
            "/api/v1/lab/datasheets/module8/review-queue?status=SUBMITTED", headers=mgr_hdr
        )
        assert q_res.status_code == 200, q_res.text
        assert any(it["datasheet_id"] == str(ds_id) for it in q_res.json()["items"])
