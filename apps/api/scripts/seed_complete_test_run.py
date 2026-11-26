"""Complete Realistic End-to-End Test Run Seeder for Imperium LIMS.

Executes all 7 stages of the laboratory workflow for Apex Diagnostic Central Laboratory:
1. Counter Inward Intake: Consignment INW-2026-0002 for customer 'rajeev chouhan' with specimen INW-2026-0002-01.
2. Test Requests Feasibility & Section Assignment: Request REQ/26-27/0002 (ID: 024d3bc2-2cf2-4bb2-9e50-0073607155b2) verified and assigned to Water Chemical.
3. Test Scheduling & Job Card: Scheduled slot with technician Rajeev Chouhan and instrument EQ-CHEM-002, creating Job Card JC/26-27/0001 (ID: 91258248-1dd8-4531-a8a1-bd39f4149b07).
4. Sample Handover & Chain of Custody: Custody transferred from Central Storage to Rajeev Chouhan and acknowledged.
5. Testing Execution Workbench: Test Execution fde9b2e3-c204-4b4b-a882-b277d211bdea started with physical sample verification passed.
6. Dynamic Datasheet & Observations: Observations and parameter values (pH, Temperature, Conductivity) recorded and submitted.
7. Technical Review Queue: Submitted datasheet available in Review Queue for Section Head / Quality Manager approval.
"""

import asyncio
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.infrastructure.db.engine import close_engine, get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import DatasheetTemplate
from app.modules.customers.models import Customer
from app.modules.equipment.models import Instrument
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.scheduling.models import (
    JobCard,
    JobCardItem,
    SampleCustodyHistory,
    SampleHandoverRecord,
    TestRecord,
    TestRecordSample,
    TestRequest,
    TestRequestItem,
    TestSchedule,
)
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetObservation,
    DatasheetRecord,
    TestExecution,
)
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    UserSectionAssignment,
    UserTenantMembership,
)

# Canonical UUIDs matching user browser tabs and workflows
TEST_REQUEST_UUID = uuid.UUID("024d3bc2-2cf2-4bb2-9e50-0073607155b2")
JOB_CARD_UUID = uuid.UUID("91258248-1dd8-4531-a8a1-bd39f4149b07")
EXECUTION_UUID = uuid.UUID("fde9b2e3-c204-4b4b-a882-b277d211bdea")


async def run_end_to_end_test_workflow():
    session_factory = get_session_factory()
    async with session_factory() as session:
        # Enable Super Admin context to bypass tenant-isolation during relational seeding
        await set_super_admin_context(session, True)

        print("================================================================================")
        print("IMPERIUM LIMS — END-TO-END WORKFLOW TEST EXECUTION")
        print("================================================================================")

        # ----------------------------------------------------------------------
        # 0. Resolve Apex Diagnostics Laboratory, Tenant, Users & Roster
        # ----------------------------------------------------------------------
        lab_res = await session.execute(
            select(Laboratory).where(Laboratory.official_email == "labadmin@apexlabs.com")
        )
        lab = lab_res.scalar_one_or_none()
        if not lab:
            print("Apex Laboratory not found! Please run seed_demo_accounts.py first.")
            return

        tenant_res = await session.execute(select(Tenant).where(Tenant.laboratory_id == lab.id))
        tenant = tenant_res.scalar_one_or_none()
        if not tenant:
            print("Apex Tenant not found!")
            return

        tenant_id = tenant.id
        print(f"[Lab Setup] Active Lab: {lab.name} (Tenant ID: {tenant_id})")

        # Resolve Users
        admin_res = await session.execute(
            select(UserTenantMembership).where(
                UserTenantMembership.tenant_id == tenant_id,
                UserTenantMembership.is_initial_admin.is_(True),
            )
        )
        admin_membership = admin_res.scalar_one_or_none()

        tech_res = await session.execute(
            select(EmployeeProfile).where(
                EmployeeProfile.tenant_id == tenant_id,
                EmployeeProfile.official_email == "crajeev351@gmail.com",
            )
        )
        tech_profile = tech_res.scalar_one_or_none()
        if not tech_profile:
            print("Technician profile for crajeev351@gmail.com not found!")
            return

        tech_membership_id = tech_profile.membership_id
        tech_user_res = await session.execute(
            select(UserTenantMembership).where(UserTenantMembership.id == tech_membership_id)
        )
        tech_membership = tech_user_res.scalar_one_or_none()
        tech_user_id = tech_membership.user_id if tech_membership else None

        print(f"[Roster] Admin User ID: {admin_membership.user_id if admin_membership else 'N/A'}")
        print(f"[Roster] Technician: {tech_profile.full_name} ({tech_profile.official_email})")
        print(f"         Membership ID: {tech_membership_id}, User ID: {tech_user_id}")

        # Resolve Customer
        cust_res = await session.execute(
            select(Customer).where(
                Customer.tenant_id == tenant_id,
                Customer.name.ilike("%rajeev chouhan%"),
            )
        )
        customer = cust_res.scalar_one_or_none()
        if not customer:
            customer = Customer(
                tenant_id=tenant_id,
                customer_code="CUST-0001",
                name="rajeev chouhan",
                organization_name="Apex Healthcare Client Services",
                customer_type="CORPORATE",
                credit_limit=Decimal("50000.00"),
                currency="INR",
                city="Mumbai",
                state="Maharashtra",
                country="India",
                status="ACTIVE",
                is_active=True,
            )
            session.add(customer)
            await session.flush()
        print(f"[Customer] Customer Code: {customer.customer_code}, Name: {customer.name}")

        # Resolve Section: Water Chemical
        sec_res = await session.execute(
            select(LaboratorySection).where(
                LaboratorySection.tenant_id == tenant_id,
                LaboratorySection.code == "WATER_CHEMICAL",
            )
        )
        section = sec_res.scalar_one_or_none()
        if not section:
            sec_res = await session.execute(
                select(LaboratorySection).where(
                    LaboratorySection.tenant_id == tenant_id,
                    LaboratorySection.name.ilike("%water%"),
                )
            )
            section = sec_res.scalar_one_or_none()
        print(
            f"[Section] Assigned Section: {section.name} (Code: {section.code}, ID: {section.id})"
        )

        # Ensure technician section assignment
        usa_res = await session.execute(
            select(UserSectionAssignment).where(
                UserSectionAssignment.tenant_id == tenant_id,
                UserSectionAssignment.membership_id == tech_membership_id,
                UserSectionAssignment.section_id == section.id,
            )
        )
        if not usa_res.scalar_one_or_none():
            usa = UserSectionAssignment(
                tenant_id=tenant_id,
                membership_id=tech_membership_id,
                section_id=section.id,
                assigned_by_user_id=admin_membership.user_id if admin_membership else None,
            )
            session.add(usa)
            await session.flush()
            print(f"[Section Assignment] Assigned {tech_profile.full_name} to {section.name}")

        # Resolve Enabled Test: T-101 (TEST 1) or TEST-WATER-PH
        test_res = await session.execute(
            select(LaboratoryEnabledTest, MasterTest)
            .join(MasterTest, LaboratoryEnabledTest.master_test_id == MasterTest.id)
            .where(
                LaboratoryEnabledTest.tenant_id == tenant_id,
                MasterTest.code.in_(["T-101", "TEST-WATER-PH", "TEST-CONC-CUBE"]),
            )
        )
        test_row = test_res.first()
        if not test_row:
            print("No enabled test found for Apex Lab!")
            return
        enabled_test, master_test = test_row
        print(
            f"[Catalogue Test] Test: {master_test.name} (Code: {master_test.code}, ID: {enabled_test.id})"
        )

        # Resolve Instrument: EQ-CHEM-002
        inst_res = await session.execute(
            select(Instrument).where(
                Instrument.tenant_id == tenant_id,
                Instrument.instrument_id == "EQ-CHEM-002",
            )
        )
        instrument = inst_res.scalar_one_or_none()
        if not instrument:
            inst_res = await session.execute(
                select(Instrument).where(
                    Instrument.tenant_id == tenant_id,
                    Instrument.status == "ACTIVE",
                )
            )
            instrument = inst_res.scalar_one_or_none()
        print(f"[Instrument] Equipment: {instrument.name} ({instrument.instrument_id})")

        # ======================================================================
        # STAGE 1: Counter Inward Intake (/lab/inward)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 1: Counter Inward Intake (/lab/inward)")
        print("--------------------------------------------------------------------------------")
        now = datetime.now(UTC)

        inw_res = await session.execute(
            select(InwardEntry).where(
                InwardEntry.tenant_id == tenant_id,
                InwardEntry.inward_number == "INW-2026-0002",
            )
        )
        inward_entry = inw_res.scalar_one_or_none()
        if not inward_entry:
            inward_entry = InwardEntry(
                tenant_id=tenant_id,
                inward_number="INW-2026-0002",
                customer_id=customer.id,
                received_date=now,
                received_by_id=admin_membership.user_id if admin_membership else None,
                delivery_mode="HAND_DELIVERY",
                courier_name="Client Direct Intake",
                tracking_number="INTAKE-DIR-0002",
                customer_ref_number="REF/CL-2026/891",
                customer_ref_date=date.today(),
                sample_condition_on_receipt="INTACT",
                temperature_celsius=Decimal("24.5"),
                seal_intact=True,
                special_instructions="Standard chemical & physical determination required. Priority handling.",
                status="ACCEPTED",
                total_items_count=1,
                total_samples_count=1,
                is_downstream_locked=False,
            )
            session.add(inward_entry)
            await session.flush()
        else:
            inward_entry.status = "ACCEPTED"
            inward_entry.customer_id = customer.id
            await session.flush()

        inw_item_res = await session.execute(
            select(InwardItem).where(
                InwardItem.tenant_id == tenant_id,
                InwardItem.inward_entry_id == inward_entry.id,
            )
        )
        inward_item = inw_item_res.scalars().first()
        if not inward_item:
            inward_item = InwardItem(
                tenant_id=tenant_id,
                inward_entry_id=inward_entry.id,
                item_index=1,
                sample_name="soil sample core",
                grade_or_specification="Environmental Soil & Mineral Water Core Specimen",
                batch_number="BH-01-CORE",
                lot_number="LOT-2026-02",
                sampling_date=date.today() - timedelta(days=1),
                sampling_location="Site Borehole BH-01, Plot 42",
                sampled_by="Field Geologist / Client Team",
                quantity=Decimal("1.0000"),
            )
            session.add(inward_item)
            await session.flush()

        sample_res = await session.execute(
            select(Sample).where(
                Sample.tenant_id == tenant_id,
                Sample.inward_entry_id == inward_entry.id,
            )
        )
        sample = sample_res.scalars().first()
        if not sample:
            sample = Sample(
                tenant_id=tenant_id,
                inward_entry_id=inward_entry.id,
                inward_item_id=inward_item.id,
                sample_number="INW-2026-0002-01",
                sample_sub_index=1,
                operational_status="ACCEPTED",
                retention_period_days=60,
                retention_expiry_date=date.today() + timedelta(days=60),
                is_acceptance_approved=True,
            )
            session.add(sample)
            await session.flush()

        irt_res = await session.execute(
            select(InwardRequestedTest).where(
                InwardRequestedTest.tenant_id == tenant_id,
                InwardRequestedTest.sample_id == sample.id,
            )
        )
        inward_requested_test = irt_res.scalars().first()
        if not inward_requested_test:
            inward_requested_test = InwardRequestedTest(
                tenant_id=tenant_id,
                sample_id=sample.id,
                lab_test_id=enabled_test.id,
                test_standard_id=master_test.standard_id,
                test_method_id=master_test.method_id,
                status="CONFIRMED",
                quoted_price=enabled_test.standard_price,
                priority="NORMAL",
                assigned_section_id=section.id,
            )
            session.add(inward_requested_test)
            await session.flush()

        print(
            f"[Stage 1 Done] Inward Consignment: {inward_entry.inward_number} (ID: {inward_entry.id})"
        )
        print(f"               Specimen Identifier: {sample.sample_number} (ID: {sample.id})")
        print(
            f"               Requested Test: {master_test.name} (Quoted: INR {inward_requested_test.quoted_price})"
        )

        # ======================================================================
        # STAGE 2: Test Requests Feasibility & Section Assignment (/lab/test-requests)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 2: Test Requests Feasibility & Section Assignment (/lab/test-requests)")
        print("--------------------------------------------------------------------------------")
        tr_res = await session.execute(
            select(TestRequest).where(
                TestRequest.tenant_id == tenant_id,
                TestRequest.id == TEST_REQUEST_UUID,
            )
        )
        test_request = tr_res.scalar_one_or_none()
        if not test_request:
            test_request = TestRequest(
                id=TEST_REQUEST_UUID,
                tenant_id=tenant_id,
                inward_entry_id=inward_entry.id,
                request_number="REQ/26-27/0002",
                status="CONFIRMED",
                verification_notes="Sample condition intact and verified. Suitable for chemical determination in Water Chemical section.",
                verified_by_user_id=admin_membership.user_id if admin_membership else None,
                verified_at=now,
                required_completion_date=date.today() + timedelta(days=3),
                amendment_count=0,
            )
            session.add(test_request)
            await session.flush()
        else:
            test_request.status = "CONFIRMED"
            test_request.verification_notes = "Sample condition intact and verified. Suitable for chemical determination in Water Chemical section."
            test_request.verified_by_user_id = (
                admin_membership.user_id if admin_membership else None
            )
            test_request.verified_at = now
            await session.flush()

        tri_res = await session.execute(
            select(TestRequestItem).where(
                TestRequestItem.tenant_id == tenant_id,
                TestRequestItem.test_request_id == test_request.id,
            )
        )
        test_request_item = tri_res.scalars().first()
        if not test_request_item:
            test_request_item = TestRequestItem(
                tenant_id=tenant_id,
                test_request_id=test_request.id,
                inward_item_id=inward_item.id,
                sample_id=sample.id,
                inward_requested_test_id=inward_requested_test.id,
                lab_test_id=enabled_test.id,
                test_method_id=master_test.method_id,
                test_standard_id=master_test.standard_id,
                confirmed_section_id=section.id,
                is_confirmed=True,
                is_sample_suitable=True,
                quantity_confirmed=1,
            )
            session.add(test_request_item)
            await session.flush()
        else:
            test_request_item.confirmed_section_id = section.id
            test_request_item.is_confirmed = True
            test_request_item.is_sample_suitable = True
            await session.flush()

        # Generate Unscheduled / Scheduled Test Record
        rec_res = await session.execute(
            select(TestRecord).where(
                TestRecord.tenant_id == tenant_id,
                TestRecord.test_request_item_id == test_request_item.id,
            )
        )
        test_record = rec_res.scalar_one_or_none()
        if not test_record:
            test_record = TestRecord(
                tenant_id=tenant_id,
                test_id_number="TST/26-27/0001",
                test_request_item_id=test_request_item.id,
                inward_entry_id=inward_entry.id,
                lab_test_id=enabled_test.id,
                section_id=section.id,
                pinned_catalogue_version=1,
                pinned_method_id=master_test.method_id,
                pinned_standard_id=master_test.standard_id,
                status="SCHEDULED",
                priority="NORMAL",
                is_retest=False,
            )
            session.add(test_record)
            await session.flush()
        else:
            test_record.status = "SCHEDULED"
            test_record.section_id = section.id
            await session.flush()

        print(
            f"[Stage 2 Done] Test Request Number: {test_request.request_number} (ID: {test_request.id})"
        )
        print(f"               Verification Status: {test_request.status} by Section Reviewer")
        print(f"               Test Record: {test_record.test_id_number} (ID: {test_record.id})")

        # ======================================================================
        # STAGE 3: Test Scheduling & Job Cards (/lab/scheduling)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 3: Test Scheduling & Job Cards (/lab/scheduling)")
        print("--------------------------------------------------------------------------------")
        sched_res = await session.execute(
            select(TestSchedule).where(
                TestSchedule.tenant_id == tenant_id,
                TestSchedule.test_record_id == test_record.id,
            )
        )
        test_schedule = sched_res.scalar_one_or_none()
        if not test_schedule:
            test_schedule = TestSchedule(
                tenant_id=tenant_id,
                test_record_id=test_record.id,
                section_id=section.id,
                scheduled_date=date.today(),
                start_time=time(9, 0),
                end_time=time(11, 0),
                expected_duration_minutes=120,
                priority="NORMAL",
                status="CONFIRMED",
                assigned_technician_id=tech_user_id,
                assigned_reviewer_id=admin_membership.user_id if admin_membership else None,
                assigned_equipment_id=instrument.id,
                schedule_remarks="Slot booked for INW-2026-0002 chemical determination.",
                is_active=True,
            )
            session.add(test_schedule)
            await session.flush()
        else:
            test_schedule.assigned_technician_id = tech_user_id
            test_schedule.assigned_equipment_id = instrument.id
            test_schedule.status = "CONFIRMED"
            test_schedule.is_active = True
            await session.flush()

        jc_res = await session.execute(
            select(JobCard).where(
                JobCard.tenant_id == tenant_id,
                JobCard.id == JOB_CARD_UUID,
            )
        )
        job_card = jc_res.scalar_one_or_none()
        if not job_card:
            job_card = JobCard(
                id=JOB_CARD_UUID,
                tenant_id=tenant_id,
                job_card_number="JC/26-27/0001",
                grouping_mode="INDIVIDUAL",
                scheduled_date=date.today(),
                section_id=section.id,
                technician_id=tech_user_id,
                status="IN_PROGRESS",
                special_instructions="Verify sample container seal integrity prior to commencing test run.",
                acknowledged_at=now,
                is_active=True,
            )
            session.add(job_card)
            await session.flush()
        else:
            job_card.status = "IN_PROGRESS"
            job_card.technician_id = tech_user_id
            job_card.section_id = section.id
            await session.flush()

        jci_res = await session.execute(
            select(JobCardItem).where(
                JobCardItem.tenant_id == tenant_id,
                JobCardItem.job_card_id == job_card.id,
            )
        )
        job_card_item = jci_res.scalars().first()
        if not job_card_item:
            job_card_item = JobCardItem(
                tenant_id=tenant_id,
                job_card_id=job_card.id,
                line_number=1,
                test_record_id=test_record.id,
                test_schedule_id=test_schedule.id,
                sample_id=sample.id,
                item_instructions="Measure replicate pH readings and log ambient laboratory temperature.",
                status="IN_PROGRESS",
            )
            session.add(job_card_item)
            await session.flush()
        else:
            job_card_item.status = "IN_PROGRESS"
            await session.flush()

        print(
            f"[Stage 3 Done] Scheduled Slot: {test_schedule.scheduled_date} {test_schedule.start_time}-{test_schedule.end_time}"
        )
        print(
            f"               Assigned Technician: {tech_profile.full_name} ({tech_profile.official_email})"
        )
        print(f"               Assigned Instrument: {instrument.name} ({instrument.instrument_id})")
        print(f"               Job Card: {job_card.job_card_number} (ID: {job_card.id})")

        # ======================================================================
        # STAGE 4: Sample Handover & Chain of Custody (/lab/sample-handovers)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 4: Sample Handover & Custody (/lab/sample-handovers)")
        print("--------------------------------------------------------------------------------")
        ho_res = await session.execute(
            select(SampleHandoverRecord).where(
                SampleHandoverRecord.tenant_id == tenant_id,
                SampleHandoverRecord.job_card_id == job_card.id,
            )
        )
        handover = ho_res.scalars().first()
        if not handover:
            handover = SampleHandoverRecord(
                tenant_id=tenant_id,
                job_card_id=job_card.id,
                sample_id=sample.id,
                handed_over_by_user_id=admin_membership.user_id if admin_membership else None,
                received_by_user_id=tech_user_id,
                quantity_handed_over=Decimal("1.0000"),
                unit_of_measure="specimen",
                sample_condition_at_handover="INTACT",
                remarks="Transferred specimen from Central Storage to Testing Workbench for JC/26-27/0001.",
                handover_timestamp=now - timedelta(minutes=45),
                is_acknowledged=True,
                acknowledged_at=now - timedelta(minutes=40),
            )
            session.add(handover)
            await session.flush()
        else:
            handover.is_acknowledged = True
            handover.received_by_user_id = tech_user_id
            await session.flush()

        cust_res = await session.execute(
            select(SampleCustodyHistory).where(
                SampleCustodyHistory.tenant_id == tenant_id,
                SampleCustodyHistory.sample_id == sample.id,
            )
        )
        if not cust_res.first():
            custody_1 = SampleCustodyHistory(
                tenant_id=tenant_id,
                sample_id=sample.id,
                from_custody_status="CENTRAL_STORAGE",
                to_custody_status="TRANSFERRED",
                location_or_holder="Sample Receipt & Dispatch Bay",
                quantity_transferred=Decimal("1.0000"),
                action_by_user_id=admin_membership.user_id if admin_membership else None,
                handover_record_id=handover.id,
                remarks="Sample INW-2026-0002-01 dispatched to testing workbench for JC/26-27/0001.",
                recorded_at=now - timedelta(minutes=45),
            )
            session.add(custody_1)

            custody_2 = SampleCustodyHistory(
                tenant_id=tenant_id,
                sample_id=sample.id,
                from_custody_status="TRANSFERRED",
                to_custody_status="ANALYST_CUSTODY",
                location_or_holder=f"Testing Workbench ({tech_profile.full_name})",
                quantity_transferred=Decimal("1.0000"),
                action_by_user_id=tech_user_id or admin_membership.user_id,
                handover_record_id=handover.id,
                remarks="Custody accepted by technician. Seal integrity and container condition verified intact.",
                recorded_at=now - timedelta(minutes=40),
            )
            session.add(custody_2)
            await session.flush()

        print(f"[Stage 4 Done] Handover Record ID: {handover.id}")
        print(f"               From: Central Storage -> To: {tech_profile.full_name}")
        print(
            "               Custody Status: ANALYST_CUSTODY (Chain of Custody audit logs recorded)"
        )

        # ======================================================================
        # STAGE 5: Testing Execution Workbench (/lab/testing)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 5: Testing Execution Workbench (/lab/testing)")
        print("--------------------------------------------------------------------------------")
        exec_res = await session.execute(
            select(TestExecution).where(
                TestExecution.tenant_id == tenant_id,
                TestExecution.id == EXECUTION_UUID,
            )
        )
        execution = exec_res.scalar_one_or_none()
        if not execution:
            execution = TestExecution(
                id=EXECUTION_UUID,
                tenant_id=tenant_id,
                test_record_id=test_record.id,
                job_card_id=job_card.id,
                technician_id=tech_user_id,
                status="IN_PROGRESS",
                started_at=now - timedelta(minutes=30),
                sample_verified=True,
                sample_verification_details={
                    "seal_intact": True,
                    "container_condition": "Acceptable",
                    "quantity_confirmed": True,
                    "verification_time": (now - timedelta(minutes=30)).isoformat(),
                },
                sample_verification_mismatch=False,
                remarks="Physical specimen checks passed. Commenced standard chemical determination.",
                is_active=True,
            )
            session.add(execution)
            await session.flush()
        else:
            execution.status = "IN_PROGRESS"
            execution.sample_verified = True
            execution.technician_id = tech_user_id
            execution.is_active = True
            await session.flush()

        print(f"[Stage 5 Done] Test Execution ID: {execution.id}")
        print(f"               Execution Status: {execution.status}")
        print(
            "               Sample Integrity Verification: PASSED (seal intact, quantity confirmed)"
        )

        # ======================================================================
        # STAGE 6: Dynamic Datasheet & Observations (/lab/testing/executions/{id}/datasheet)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 6: Dynamic Datasheet & Observations (/lab/testing/executions/{id}/datasheet)")
        print("--------------------------------------------------------------------------------")
        tpl_res = await session.execute(
            select(DatasheetTemplate).where(
                DatasheetTemplate.tenant_id == tenant_id,
                DatasheetTemplate.code == "TPL-WATER-CHEM",
            )
        )
        template = tpl_res.scalar_one_or_none()
        if not template:
            template = DatasheetTemplate(
                tenant_id=tenant_id,
                code="TPL-WATER-CHEM",
                name="Water Chemical & Potability Test Template",
                version=1,
                is_published=True,
                parameters=[
                    {
                        "parameter_id": "PARAM-TEMP",
                        "field_type": "NUMERIC",
                        "name": "Ambient Laboratory Temperature",
                        "unit_symbol": "°C",
                        "min_value": 15.0,
                        "max_value": 35.0,
                        "required": True,
                    },
                    {
                        "parameter_id": "PARAM-PH",
                        "field_type": "NUMERIC",
                        "name": "Determined pH Value (at 25°C)",
                        "unit_symbol": "pH",
                        "min_value": 0.0,
                        "max_value": 14.0,
                        "required": True,
                    },
                    {
                        "parameter_id": "PARAM-COND",
                        "field_type": "NUMERIC",
                        "name": "Electrical Conductivity",
                        "unit_symbol": "µS/cm",
                        "min_value": 10.0,
                        "max_value": 2500.0,
                        "required": True,
                    },
                ],
            )
            session.add(template)
            await session.flush()

        ds_res = await session.execute(
            select(DatasheetRecord).where(
                DatasheetRecord.tenant_id == tenant_id,
                DatasheetRecord.execution_id == execution.id,
            )
        )
        datasheet = ds_res.scalar_one_or_none()
        if not datasheet:
            datasheet = DatasheetRecord(
                tenant_id=tenant_id,
                test_record_id=test_record.id,
                execution_id=execution.id,
                template_id=template.id,
                template_version=template.version,
                status="SUBMITTED",
                current_version_number=1,
                is_locked=True,
                submitted_at=now - timedelta(minutes=5),
                submitted_by_user_id=tech_user_id or admin_membership.user_id,
            )
            session.add(datasheet)
            await session.flush()
        else:
            datasheet.status = "SUBMITTED"
            datasheet.template_id = template.id
            datasheet.template_version = template.version
            datasheet.submitted_at = now - timedelta(minutes=5)
            datasheet.submitted_by_user_id = tech_user_id or admin_membership.user_id
            await session.flush()

        # Ensure TestRecordSample junction exists for this specimen
        trs_res = await session.execute(
            select(TestRecordSample).where(
                TestRecordSample.tenant_id == tenant_id,
                TestRecordSample.test_record_id == test_record.id,
                TestRecordSample.sample_id == sample.id,
            )
        )
        test_record_sample = trs_res.scalar_one_or_none()
        if not test_record_sample:
            test_record_sample = TestRecordSample(
                tenant_id=tenant_id,
                test_record_id=test_record.id,
                sample_id=sample.id,
                specimen_sub_index=1,
                contribution_role="PRIMARY",
            )
            session.add(test_record_sample)
            await session.flush()

        # Update or add observation row
        obs_res = await session.execute(
            select(DatasheetObservation).where(
                DatasheetObservation.datasheet_record_id == datasheet.id,
                DatasheetObservation.row_index == 1,
            )
        )
        obs_1 = obs_res.scalar_one_or_none()
        if not obs_1:
            obs_1 = DatasheetObservation(
                tenant_id=tenant_id,
                datasheet_record_id=datasheet.id,
                row_index=1,
                specimen_id=test_record_sample.id,
                specimen_identifier="INW-2026-0002-01",
                observation_data={
                    "beaker_tare_weight_g": 45.22,
                    "gross_weight_g": 145.85,
                    "net_sample_weight_g": 100.63,
                    "meter_calibration_buffer_ph": "7.00 & 4.01",
                    "instrument_reading_ph": 7.42,
                    "temperature_compensated": True,
                },
                is_retest=False,
                entered_by_user_id=tech_user_id or admin_membership.user_id,
            )
            session.add(obs_1)
            await session.flush()
        else:
            obs_1.specimen_id = test_record_sample.id
            obs_1.specimen_identifier = "INW-2026-0002-01"
            obs_1.observation_data = {
                "beaker_tare_weight_g": 45.22,
                "gross_weight_g": 145.85,
                "net_sample_weight_g": 100.63,
                "meter_calibration_buffer_ph": "7.00 & 4.01",
                "instrument_reading_ph": 7.42,
                "temperature_compensated": True,
            }
            await session.flush()

        # Update or add parameter field values
        for p_id, val, unit in [
            ("PARAM-TEMP", Decimal("25.10"), "°C"),
            ("PARAM-PH", Decimal("7.42"), "pH"),
            ("PARAM-COND", Decimal("485.00"), "µS/cm"),
        ]:
            val_res = await session.execute(
                select(DatasheetFieldValue).where(
                    DatasheetFieldValue.tenant_id == tenant_id,
                    DatasheetFieldValue.datasheet_record_id == datasheet.id,
                    DatasheetFieldValue.parameter_id == p_id,
                )
            )
            field_val = val_res.scalar_one_or_none()
            if not field_val:
                field_val = DatasheetFieldValue(
                    tenant_id=tenant_id,
                    datasheet_record_id=datasheet.id,
                    parameter_id=p_id,
                    field_type="NUMERIC",
                    numeric_value=val,
                    text_value=str(val),
                    unit_symbol=unit,
                    is_calculated=False,
                    is_out_of_range=False,
                    entered_by_user_id=tech_user_id or admin_membership.user_id,
                )
                session.add(field_val)
            else:
                field_val.numeric_value = val
                field_val.text_value = str(val)
                field_val.unit_symbol = unit
        await session.flush()

        print(f"[Stage 6 Done] Datasheet Record ID: {datasheet.id} (Template: {template.name})")
        print("               Recorded Parameters:")
        print("                 - Ambient Temperature: 25.10 °C")
        print("                 - pH Value (at 25°C): 7.42 pH")
        print("                 - Electrical Conductivity: 485.00 µS/cm")
        print(
            f"               Specimen Observations: Replicate 1 recorded for {sample.sample_number}"
        )
        print(
            f"               Submission Status: {datasheet.status} at {datasheet.submitted_at.isoformat()}"
        )

        # ======================================================================
        # STAGE 7: Datasheet Review & Approval Queue (/lab/testing/review-queue)
        # ======================================================================
        print("\n--------------------------------------------------------------------------------")
        print("STAGE 7: Datasheet Review & Approval Queue (/lab/testing/review-queue)")
        print("--------------------------------------------------------------------------------")
        print(f"[Stage 7 Ready] Datasheet {datasheet.id} is queued in Review Queue!")
        print(
            "                Visible at /lab/testing/review-queue for Section Head / Quality Manager approval."
        )

        # Commit entire multi-stage transaction to PostgreSQL
        await session.commit()

        print("\n================================================================================")
        print("TEST RUN CREATED AND PERSISTED SUCCESSFULLY!")
        print("================================================================================")
        print("Summary of Generated Workflow Entities:")
        print("  1. Inward Consignment:       INW-2026-0002 (/lab/inward)")
        print(f"  2. Customer:                 {customer.name} ({customer.customer_code})")
        print(f"  3. Specimen ID:              {sample.sample_number}")
        print(
            f"  4. Test Request Number:      REQ/26-27/0002 (/lab/test-requests/{TEST_REQUEST_UUID})"
        )
        print(f"  5. Test Record:              {test_record.test_id_number} (/lab/scheduling)")
        print(
            f"  6. Assigned Technician:      {tech_profile.full_name} ({tech_profile.official_email})"
        )
        print(f"  7. Assigned Instrument:      {instrument.name} ({instrument.instrument_id})")
        print(
            f"  8. Job Card:                 {job_card.job_card_number} (/lab/testing/job-cards/{JOB_CARD_UUID})"
        )
        print(
            f"  9. Sample Handover:          Handover Record {handover.id} (/lab/sample-handovers)"
        )
        print(f" 10. Test Execution:           Execution ID {execution.id} (/lab/testing)")
        print(
            f" 11. Dynamic Datasheet:        Datasheet ID {datasheet.id} (/lab/testing/executions/{EXECUTION_UUID}/datasheet)"
        )
        print(" 12. Review Queue:             Waiting for Approval (/lab/testing/review-queue)")
        print("================================================================================\n")

    await close_engine()


if __name__ == "__main__":
    asyncio.run(run_end_to_end_test_workflow())
