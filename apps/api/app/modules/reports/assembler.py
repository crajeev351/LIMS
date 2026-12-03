"""Report Data Assembler for collecting all data needed for test report generation.

Collects datasheets, equipment, deviations, formulas, samples, and quality invariants
for a job card to build the complete data snapshot for report generation.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.infrastructure.db.rls import set_tenant_context
from app.modules.configuration.models import DatasheetTemplate, ReportTemplate
from app.modules.customers.models import Customer
from app.modules.equipment.models import Instrument
from app.modules.formulas.models import CalculationRecord, FormulaVersion
from app.modules.inward.models import InwardEntry, InwardItem, Sample
from app.modules.laboratories.models import Laboratory
from app.modules.reports.models import AuthorizedSignatory
from app.modules.scheduling.models import (
    JobCard,
    JobCardItem,
    TestRecord,
    TestRecordSample,
    TestSchedule,
    TestScheduleHistory,
)
from app.modules.testing_execution.models import (
    DatasheetFieldValue,
    DatasheetRecord,
    TestExecution,
)
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership


class ReportDataAssembler:
    """Assembles complete data snapshot for test report generation."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def assemble(
        self,
        job_card_id: uuid.UUID,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Alias for assemble_for_job_card."""
        return await self.assemble_for_job_card(
            job_card_id=job_card_id,
            template_id=template_id,
            tenant_id=tenant_id,
        )

    async def assemble_for_job_card(
        self,
        job_card_id: uuid.UUID,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Assemble complete data snapshot for a job card report.

        Returns dict with all data needed for template rendering including
        quality invariants: ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY.
        """
        await set_tenant_context(self.session, tenant_id)

        # 1. Load job card with items
        job_card = await self._load_job_card(job_card_id, tenant_id)
        if not job_card:
            raise NotFoundError(f"JobCard {job_card_id} not found for tenant {tenant_id}")

        # 2. Load template
        template = await self._load_template(template_id, tenant_id)
        if not template:
            raise NotFoundError(f"ReportTemplate {template_id} not found")

        # 3. Collect all test records from job card items
        test_records = await self._load_test_records(job_card, tenant_id)

        # 4. Collect samples list from job card items
        sample_ids = [item.sample_id for item in job_card.items if item.sample_id]
        samples_map = {}
        if sample_ids:
            s_stmt = select(Sample).where(Sample.id.in_(sample_ids), Sample.tenant_id == tenant_id)
            for s in (await self.session.execute(s_stmt)).scalars().all():
                samples_map[s.id] = s

        samples_list = []
        all_samples_set = set()
        for item in job_card.items:
            if item.sample_id:
                s_id_str = str(item.sample_id)
                if s_id_str not in all_samples_set:
                    all_samples_set.add(s_id_str)
                    sample_obj = samples_map.get(item.sample_id)
                    sample_number = (
                        sample_obj.sample_number if sample_obj else f"SMP_{s_id_str[:6]}"
                    )
                    samples_list.append(
                        {
                            "sample_id": s_id_str,
                            "sample_number": sample_number,
                            "sample_code": sample_number,
                            "specimen_sub_index": getattr(sample_obj, "sample_sub_index", 1)
                            if sample_obj
                            else 1,
                        }
                    )

        # 5. Build data for each test record
        lab_test_ids = [tr.lab_test_id for tr in test_records if tr.lab_test_id]
        lab_test_names: dict[uuid.UUID, str] = {}
        lab_test_methods: dict[uuid.UUID, str] = {}
        if lab_test_ids:
            from app.modules.catalogues.models import (
                LaboratoryEnabledTest,
                MasterTest,
                TestMethod,
                TestStandard,
            )

            mt_stmt = (
                select(
                    LaboratoryEnabledTest.id,
                    MasterTest.name,
                    MasterTest.method_id,
                    MasterTest.standard_id,
                )
                .join(MasterTest, MasterTest.id == LaboratoryEnabledTest.master_test_id)
                .where(LaboratoryEnabledTest.id.in_(lab_test_ids))
            )
            mt_rows = (await self.session.execute(mt_stmt)).all()
            method_ids: set[uuid.UUID] = {
                tr.pinned_method_id for tr in test_records if tr.pinned_method_id
            }
            standard_ids: set[uuid.UUID] = {
                tr.pinned_standard_id for tr in test_records if tr.pinned_standard_id
            }
            tr_master_meta: dict[uuid.UUID, tuple[uuid.UUID | None, uuid.UUID | None]] = {}
            for lt_id, name, def_m_id, def_s_id in mt_rows:
                lab_test_names[lt_id] = name
                tr_master_meta[lt_id] = (def_m_id, def_s_id)
                if def_m_id:
                    method_ids.add(def_m_id)
                if def_s_id:
                    standard_ids.add(def_s_id)

            method_map: dict[uuid.UUID, str] = {}
            if method_ids:
                m_rows = (
                    await self.session.execute(
                        select(TestMethod.id, TestMethod.code, TestMethod.name).where(
                            TestMethod.id.in_(method_ids)
                        )
                    )
                ).all()
                for mid, mcode, mname in m_rows:
                    method_map[mid] = mcode or mname or ""

            std_map: dict[uuid.UUID, str] = {}
            if standard_ids:
                s_rows = (
                    await self.session.execute(
                        select(TestStandard.id, TestStandard.code, TestStandard.year).where(
                            TestStandard.id.in_(standard_ids)
                        )
                    )
                ).all()
                for sid, scode, syear in s_rows:
                    std_map[sid] = f"{scode} ({syear})" if scode and syear else (scode or "")

            for tr in test_records:
                m_id = tr.pinned_method_id or (
                    tr_master_meta.get(tr.lab_test_id, (None, None))[0] if tr.lab_test_id else None
                )
                s_id = tr.pinned_standard_id or (
                    tr_master_meta.get(tr.lab_test_id, (None, None))[1] if tr.lab_test_id else None
                )
                parts = [
                    p
                    for p in (
                        std_map.get(s_id) if s_id else None,
                        method_map.get(m_id) if m_id else None,
                    )
                    if p
                ]
                lab_test_methods[tr.id] = " / ".join(dict.fromkeys(parts))

        # Execution & inward context for tabular metadata
        inward_meta = await self._get_inward_context(job_card, test_records, tenant_id)
        exec_meta = await self._get_execution_context(job_card.id, tenant_id)

        test_results = []
        result_rows: list[dict[str, Any]] = []
        all_equipment = set()
        all_deviations = []
        all_formula_calculations = []

        for test_record in test_records:
            # Get latest datasheet record
            datasheet = await self._get_latest_datasheet(test_record.id, tenant_id)

            # Get field values & template parameter schema
            field_values: dict[str, str] = {}
            field_units: dict[str, str] = {}
            param_schemas: list[dict[str, Any]] = []
            if datasheet:
                if datasheet.template_id:
                    ds_tpl = await self.session.get(DatasheetTemplate, datasheet.template_id)
                    if ds_tpl and isinstance(ds_tpl.parameters, list):
                        param_schemas = [p for p in ds_tpl.parameters if isinstance(p, dict)]

                fv_stmt = select(DatasheetFieldValue).where(
                    DatasheetFieldValue.datasheet_record_id == datasheet.id,
                    DatasheetFieldValue.tenant_id == tenant_id,
                )
                fvs = (await self.session.execute(fv_stmt)).scalars().all()
                for fv in fvs:
                    if fv.numeric_value is not None:
                        val_str = self._format_number(fv.numeric_value)
                    elif fv.text_value is not None:
                        val_str = str(fv.text_value)
                    elif fv.boolean_value is not None:
                        val_str = "Yes" if fv.boolean_value else "No"
                    else:
                        val_str = ""
                    field_values[fv.parameter_id] = val_str
                    if fv.unit_symbol:
                        field_units[fv.parameter_id] = fv.unit_symbol

            # Get equipment used
            equipment = await self._get_equipment_for_test_record(test_record.id, tenant_id)
            all_equipment.update(equipment)

            # Get formula calculations
            calculations, calculated_values = await self._get_formula_calculations(
                test_record.id, datasheet.id if datasheet else None, tenant_id
            )
            all_formula_calculations.extend(calculations)

            # Get deviations
            deviations = await self._get_deviations(test_record.id, datasheet, tenant_id)
            all_deviations.extend(deviations)

            # Get sample info for this test record
            samples_for_tr = await self._get_samples_for_test_record(test_record.id, tenant_id)

            test_method_label = lab_test_methods.get(test_record.id, "") or "--"
            schema_by_id = {
                str(p.get("id") or p.get("parameter_id") or p.get("code") or ""): p
                for p in param_schemas
            }
            formula_name_by_output: dict[str, str] = {}
            for c in calculations:
                outs = c.get("outputs") or {}
                if isinstance(outs, dict):
                    for ok in outs:
                        formula_name_by_output[str(ok)] = str(c.get("formula_name") or ok)

            emitted_keys: set[str] = set()
            for ps in param_schemas:
                pid = str(ps.get("id") or ps.get("parameter_id") or ps.get("code") or "")
                if not pid:
                    continue
                emitted_keys.add(pid)
                particular = str(ps.get("label") or ps.get("name") or self._humanize_key(pid))
                val_display = field_values.get(pid)
                if (val_display is None or val_display == "") and pid in calculated_values:
                    val_display = str(calculated_values[pid])
                unit_str = str(
                    ps.get("unit") or ps.get("unit_symbol") or field_units.get(pid) or "--"
                )
                spec_str = self._format_spec_limit(ps)
                result_rows.append(
                    {
                        "particular": particular,
                        "value": val_display if val_display not in (None, "") else "--",
                        "test_method": str(
                            ps.get("method") or ps.get("standard") or test_method_label
                        ),
                        "unit": unit_str,
                        "specified_limits": spec_str,
                    }
                )

            for pid, val_display in field_values.items():
                if pid in emitted_keys:
                    continue
                emitted_keys.add(pid)
                ps = schema_by_id.get(pid, {})
                particular = formula_name_by_output.get(pid) or self._humanize_key(pid)
                result_rows.append(
                    {
                        "particular": particular,
                        "value": val_display if val_display not in (None, "") else "--",
                        "test_method": test_method_label,
                        "unit": field_units.get(pid) or ("%" if "pct" in pid.lower() else "--"),
                        "specified_limits": self._format_spec_limit(ps),
                    }
                )

            test_name_label = lab_test_names.get(test_record.lab_test_id, "Test")
            test_result = {
                "datasheet_id": str(datasheet.id) if datasheet else None,
                "test_record_id": str(test_record.id),
                "test_id_number": test_record.test_id_number,
                "test_name": test_name_label,
                "test_method": test_method_label,
                "field_values": field_values,
                "calculated_values": calculated_values,
                "calculations": calculations,
                "equipment": list(equipment),
                "deviations": deviations,
                "sample_info": samples_for_tr,
                "status": test_record.status,
            }
            test_results.append(test_result)

        # 6. Load authorized signatory for template / tenant
        signatory = await self._get_authorized_signatory(tenant_id, template_id=template.id)
        signatory_name: str | None = None
        if signatory is not None:
            from app.modules.reports.signatory_service import SignatoryService

            emp_map = await SignatoryService._get_employee_info_map(
                self.session, tenant_id, [signatory.employee_id]
            )
            signatory_name = emp_map.get(signatory.employee_id, (None, None))[0]

        # 7. Build quality invariants
        quality_invariants = self._build_quality_invariants(
            job_card=job_card,
            test_records=test_records,
            samples_list=samples_list,
            signatory=signatory,
            signatory_name=signatory_name,
        )

        # 8. Laboratory and Customer Info
        lab_info = await self._get_laboratory_info(tenant_id)
        customer_info = await self._get_customer_info(job_card, tenant_id)
        sample_numbers = [str(s["sample_number"]) for s in samples_list if s.get("sample_number")]
        test_names_uniq = list(
            dict.fromkeys(str(tr["test_name"]) for tr in test_results if tr.get("test_name"))
        )
        test_ids_uniq = list(
            dict.fromkeys(
                str(tr["test_id_number"]) for tr in test_results if tr.get("test_id_number")
            )
        )
        subject_heading = " / ".join(test_names_uniq) if test_names_uniq else "Test Results"
        report_meta = {
            "sample_no": ", ".join(sample_numbers) or inward_meta.get("inward_number") or "--",
            "date_of_receipt": inward_meta.get("received_date") or "--",
            "testing_from": exec_meta.get("testing_from") or "--",
            "testing_to": exec_meta.get("testing_to") or "--",
            "report_date": datetime.now(UTC).strftime("%d-%b-%Y"),
            "source_site": inward_meta.get("source_site") or "--",
            "sample_description": inward_meta.get("sample_description") or "--",
            "sample_condition": inward_meta.get("sample_condition") or "--",
            "id_no": inward_meta.get("id_no") or ", ".join(sample_numbers) or "--",
            "temperature": inward_meta.get("temperature") or "--",
            "test_name": ", ".join(test_names_uniq) or "--",
            "test_id_number": ", ".join(test_ids_uniq) or "--",
            "subject_heading": subject_heading,
            "tested_by": exec_meta.get("tested_by") or "--",
            "limits_subtitle": "(Permissible / Specified Acceptance Criteria)",
        }

        snapshot = {
            "generated_at": datetime.now(UTC).isoformat(),
            "job_card": self._serialize_job_card(job_card),
            "template": self._serialize_template(template),
            "test_results": test_results,
            "result_rows": result_rows,
            "datasheets": test_results,
            "samples": samples_list,
            "equipment_used": list(all_equipment),
            "deviations": all_deviations,
            "formula_calculations": all_formula_calculations,
            "quality_invariants": quality_invariants,
            "signatory": self._serialize_signatory(signatory, signatory_name=signatory_name)
            if signatory
            else None,
            "laboratory": lab_info,
            "laboratory_info": lab_info,
            "lab_info": lab_info,
            "customer": customer_info,
            "customer_info": customer_info,
            "customer_id": customer_info.get("id") if customer_info else None,
            "inward": inward_meta,
            "report_meta": report_meta,
            "remarks": exec_meta.get("remarks"),
        }

        return snapshot

    async def _load_job_card(self, job_card_id: uuid.UUID, tenant_id: uuid.UUID) -> JobCard | None:
        """Load job card with items."""
        stmt = (
            select(JobCard)
            .options(selectinload(JobCard.items))
            .where(and_(JobCard.id == job_card_id, JobCard.tenant_id == tenant_id))
        )
        result = await self.session.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def _load_template(
        self, template_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> ReportTemplate | None:
        """Load report template."""
        from sqlalchemy import or_

        stmt = select(ReportTemplate).where(
            ReportTemplate.id == template_id,
            or_(ReportTemplate.tenant_id.is_(None), ReportTemplate.tenant_id == tenant_id),
            ReportTemplate.is_active.is_(True),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def _load_test_records(self, job_card: JobCard, tenant_id: uuid.UUID) -> list[TestRecord]:
        """Load all test records associated with job card items."""
        test_record_ids = [item.test_record_id for item in job_card.items if item.test_record_id]
        if not test_record_ids:
            return []

        stmt = (
            select(TestRecord)
            .options(
                selectinload(TestRecord.schedule),
            )
            .where(and_(TestRecord.id.in_(test_record_ids), TestRecord.tenant_id == tenant_id))
        )
        result = await self.session.execute(stmt)
        return list(result.unique().scalars().all())

    async def _get_samples_for_test_record(
        self, test_record_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> list[dict[str, Any]]:
        """Get sample info linked to test record."""
        stmt = select(TestRecordSample).where(
            and_(
                TestRecordSample.test_record_id == test_record_id,
                TestRecordSample.tenant_id == tenant_id,
            )
        )
        result = await self.session.execute(stmt)
        trs_list = list(result.unique().scalars().all())

        sample_ids = [trs.sample_id for trs in trs_list if trs.sample_id]
        samples_map = {}
        if sample_ids:
            s_stmt = select(Sample).where(Sample.id.in_(sample_ids), Sample.tenant_id == tenant_id)
            for s in (await self.session.execute(s_stmt)).scalars().all():
                samples_map[s.id] = s

        samples = []
        for trs in trs_list:
            sample_obj = samples_map.get(trs.sample_id)
            samples.append(
                {
                    "sample_id": str(trs.sample_id),
                    "sample_code": sample_obj.sample_number if sample_obj else "UNKNOWN",
                    "specimen_sub_index": trs.specimen_sub_index,
                    "contribution_role": trs.contribution_role,
                }
            )
        return samples

    async def _get_latest_datasheet(
        self, test_record_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> DatasheetRecord | None:
        """Get the latest datasheet record for a test record."""
        stmt = (
            select(DatasheetRecord)
            .where(
                DatasheetRecord.test_record_id == test_record_id,
                DatasheetRecord.tenant_id == tenant_id,
            )
            .order_by(DatasheetRecord.current_version_number.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def _get_equipment_for_test_record(
        self, test_record_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> set[str]:
        """Get equipment/instruments used for a test record."""
        stmt = (
            select(Instrument.name, Instrument.instrument_id)
            .join(TestSchedule, TestSchedule.assigned_equipment_id == Instrument.id)
            .where(
                and_(
                    TestSchedule.test_record_id == test_record_id, Instrument.tenant_id == tenant_id
                )
            )
        )
        result = await self.session.execute(stmt)
        equipment = set()
        for row in result.all():
            equipment.add(f"{row.name} ({row.instrument_id})")
        return equipment

    async def _get_formula_calculations(
        self, test_record_id: uuid.UUID, datasheet_id: uuid.UUID | None, tenant_id: uuid.UUID
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Get all formula calculations for a test record."""
        conditions = [CalculationRecord.tenant_id == tenant_id]
        if datasheet_id:
            conditions.append(
                (CalculationRecord.test_id == test_record_id)
                | (CalculationRecord.datasheet_record_id == datasheet_id)
            )
        else:
            conditions.append(CalculationRecord.test_id == test_record_id)

        stmt = (
            select(CalculationRecord)
            .where(and_(*conditions))
            .order_by(CalculationRecord.calculated_at)
        )
        result = await self.session.execute(stmt)
        calc_records = result.scalars().all()

        fv_ids = list({c.formula_version_id for c in calc_records if c.formula_version_id})
        fv_map = {}
        if fv_ids:
            fv_stmt = (
                select(FormulaVersion)
                .options(selectinload(FormulaVersion.formula))
                .where(FormulaVersion.id.in_(fv_ids))
            )
            for fv in (await self.session.execute(fv_stmt)).scalars().all():
                fv_map[fv.id] = fv

        calculations = []
        calculated_values = {}

        for calc in calc_records:
            fv_obj = fv_map.get(calc.formula_version_id)
            formula_obj = fv_obj.formula if fv_obj else None
            formula_id_hex = (
                formula_obj.id.hex
                if formula_obj
                else (fv_obj.formula_id.hex if fv_obj and fv_obj.formula_id else "unknown")
            )
            calc_data = {
                "formula_id": formula_id_hex,
                "formula_code": formula_obj.code if formula_obj else "UNKNOWN",
                "formula_name": formula_obj.name if formula_obj else "UNKNOWN",
                "formula_version": fv_obj.version_number if fv_obj else 1,
                "inputs": calc.inputs,
                "outputs": calc.outputs,
                "calculated_at": calc.calculated_at.isoformat() if calc.calculated_at else None,
                "status": calc.status,
            }
            calculations.append(calc_data)
            if calc.outputs:
                calculated_values.update(calc.outputs)
                calculated_values[formula_id_hex] = calc.outputs

        return calculations, calculated_values

    async def _get_deviations(
        self, test_record_id: uuid.UUID, datasheet: DatasheetRecord | None, tenant_id: uuid.UUID
    ) -> list[dict[str, Any]]:
        """Get deviations/remarks for a test record."""
        deviations = []

        stmt = (
            select(TestScheduleHistory)
            .join(TestSchedule, TestScheduleHistory.test_schedule_id == TestSchedule.id)
            .where(
                and_(
                    TestSchedule.test_record_id == test_record_id,
                    TestScheduleHistory.tenant_id == tenant_id,
                    TestScheduleHistory.change_type.in_(["RESCHEDULE", "DELAY", "HOLD"]),
                )
            )
        )
        result = await self.session.execute(stmt)
        for hist in result.scalars().all():
            deviations.append(
                {
                    "source": "SCHEDULE",
                    "description": f"Schedule {hist.change_type.lower()}: {hist.remarks or 'No reason'}",
                    "severity": "MINOR",
                }
            )

        return deviations

    async def _get_authorized_signatory(
        self,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID | None = None,
    ) -> AuthorizedSignatory | None:
        """Get active authorized signatory, preferring template-bound signatories."""
        from app.modules.reports.signatory_service import SignatoryService

        return await SignatoryService.resolve_effective_signatory(
            db=self.session,
            tenant_id=tenant_id,
            template_id=template_id,
        )

    def _build_quality_invariants(
        self,
        job_card: JobCard,
        test_records: list[TestRecord],
        samples_list: list[dict[str, Any]],
        signatory: AuthorizedSignatory | None,
        signatory_name: str | None = None,
    ) -> dict[str, Any]:
        """Build quality invariants validation data."""
        sample_ids = [s["sample_id"] for s in samples_list]

        test_dates = []
        for tr in test_records:
            if tr.schedule and tr.schedule.actual_completion_date:
                test_dates.append(tr.schedule.actual_completion_date.isoformat())
            elif tr.schedule and tr.schedule.scheduled_date:
                test_dates.append(tr.schedule.scheduled_date.isoformat())
            else:
                test_dates.append(date.today().isoformat())

        ulr_number = f"PENDING-ULR-{job_card.job_card_number}"
        serialized_signatory = (
            self._serialize_signatory(signatory, signatory_name=signatory_name)
            if signatory
            else None
        )

        return {
            "ulr_number": ulr_number,
            "job_card_number": job_card.job_card_number,
            "job_card_id": str(job_card.id),
            "sample_ids": sample_ids,
            "test_dates": test_dates,
            "authorized_signatory": serialized_signatory,
            "signatory": serialized_signatory,
            "validation": {
                "ulr_present": False,
                "job_card_no_present": bool(job_card.job_card_number),
                "sample_ids_present": len(sample_ids) > 0,
                "test_dates_present": len(test_dates) > 0,
                "signatory_present": signatory is not None,
                "signatory_valid": signatory is not None
                and (signatory.valid_until is None or signatory.valid_until >= date.today()),
            },
        }

    def _serialize_job_card(self, job_card: JobCard) -> dict[str, Any]:
        """Serialize job card for snapshot."""
        return {
            "id": str(job_card.id),
            "job_card_number": job_card.job_card_number,
            "scheduled_date": job_card.scheduled_date.isoformat()
            if job_card.scheduled_date
            else None,
            "section": str(job_card.section_id) if job_card.section_id else None,
            "section_id": str(job_card.section_id) if job_card.section_id else None,
            "status": job_card.status,
        }

    def _serialize_template(self, template: ReportTemplate) -> dict[str, Any]:
        """Serialize template for snapshot."""
        return {
            "id": str(template.id),
            "code": template.code,
            "name": template.name,
            "version": template.version,
            "layout_type": template.layout_type,
            "header_config": template.header_config,
            "footer_config": template.footer_config,
        }

    def _serialize_signatory(
        self,
        signatory: AuthorizedSignatory,
        signatory_name: str | None = None,
    ) -> dict[str, Any]:
        """Serialize signatory for snapshot without triggering lazy relationship loads."""
        employee_name = signatory_name or "Authorized Signatory"
        return {
            "id": str(signatory.id),
            "employee_id": str(signatory.employee_id),
            "name": employee_name,
            "employee_name": employee_name,
            "designation": signatory.designation,
            "qualification": signatory.qualification,
            "scope_category": signatory.scope_category,
            "signature_method": signatory.signature_method,
            "digital_signature_url": signatory.digital_signature_url,
            "digital_signature_base64": signatory.digital_signature_base64,
            "stamp_image_url": signatory.stamp_image_url,
            "valid_from": signatory.valid_from.isoformat() if signatory.valid_from else None,
            "valid_until": signatory.valid_until.isoformat() if signatory.valid_until else None,
        }

    @staticmethod
    def _humanize_key(key: str) -> str:
        cleaned = key.replace("_", " ").strip()
        return cleaned.title() if cleaned else "--"

    @staticmethod
    def _format_number(num: Any) -> str:
        try:
            text_val = f"{float(num):.4f}".rstrip("0").rstrip(".")
            return text_val or "0"
        except (TypeError, ValueError):
            return str(num)

    @staticmethod
    def _format_spec_limit(ps: dict[str, Any]) -> str:
        explicit = (
            ps.get("specified_limits") or ps.get("acceptance_criteria") or ps.get("spec_limit")
        )
        if explicit:
            return str(explicit)
        smin = ps.get("spec_min") or ps.get("min_limit") or ps.get("min_value")
        smax = ps.get("spec_max") or ps.get("max_limit") or ps.get("max_value")
        unit = ps.get("unit") or ps.get("unit_symbol") or ""
        suffix = f" {unit}" if unit else ""
        if smin is not None and smax is not None:
            return f"{smin} to {smax}{suffix}"
        if smax is not None:
            return f"<= {smax}{suffix}"
        if smin is not None:
            return f">= {smin}{suffix}"
        return "--"

    async def _get_inward_context(
        self,
        job_card: JobCard,
        test_records: list[TestRecord],
        tenant_id: uuid.UUID,
    ) -> dict[str, Any]:
        inward_ids = [
            tr.inward_entry_id for tr in test_records if getattr(tr, "inward_entry_id", None)
        ]
        inward: InwardEntry | None = None
        if inward_ids:
            inward = await self.session.scalar(
                select(InwardEntry).where(
                    InwardEntry.id == inward_ids[0],
                    InwardEntry.tenant_id == tenant_id,
                )
            )
        if not inward:
            sample_ids = [item.sample_id for item in job_card.items if item.sample_id]
            if sample_ids:
                inward = await self.session.scalar(
                    select(InwardEntry)
                    .join(Sample, Sample.inward_entry_id == InwardEntry.id)
                    .where(Sample.id == sample_ids[0], InwardEntry.tenant_id == tenant_id)
                )
        if not inward:
            return {}

        items = list(
            (
                await self.session.scalars(
                    select(InwardItem)
                    .where(
                        InwardItem.inward_entry_id == inward.id,
                        InwardItem.tenant_id == tenant_id,
                    )
                    .order_by(InwardItem.item_index.asc())
                )
            ).all()
        )
        descs = [
            f"{it.sample_name}"
            + (f" ({it.grade_or_specification})" if it.grade_or_specification else "")
            for it in items
            if it.sample_name
        ]
        locs = [it.sampling_location for it in items if it.sampling_location]
        temp_val = (
            f"{inward.temperature_celsius} °C" if inward.temperature_celsius is not None else "--"
        )
        return {
            "id": str(inward.id),
            "inward_number": inward.inward_number,
            "received_date": inward.received_date.strftime("%d-%b-%Y")
            if inward.received_date
            else "--",
            "sample_condition": inward.sample_condition_on_receipt or "--",
            "temperature": temp_val,
            "id_no": inward.customer_ref_number or inward.inward_number,
            "sample_description": "; ".join(dict.fromkeys(descs)) or "--",
            "source_site": "; ".join(dict.fromkeys(locs)) or "--",
        }

    async def _get_execution_context(
        self, job_card_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> dict[str, Any]:
        execs = list(
            (
                await self.session.scalars(
                    select(TestExecution).where(
                        TestExecution.job_card_id == job_card_id,
                        TestExecution.tenant_id == tenant_id,
                    )
                )
            ).all()
        )
        if not execs:
            return {}

        starts = [e.started_at for e in execs if e.started_at]
        ends = [e.completed_at for e in execs if e.completed_at]
        tech_ids = list({e.technician_id for e in execs if e.technician_id})
        tech_names: list[str] = []
        if tech_ids:
            ep_rows = (
                await self.session.execute(
                    select(UserTenantMembership.user_id, EmployeeProfile.full_name, User.email)
                    .join(User, User.id == UserTenantMembership.user_id)
                    .outerjoin(
                        EmployeeProfile,
                        EmployeeProfile.membership_id == UserTenantMembership.id,
                    )
                    .where(
                        UserTenantMembership.tenant_id == tenant_id,
                        UserTenantMembership.user_id.in_(tech_ids),
                    )
                )
            ).all()
            name_by_uid = {uid: (fname or uemail) for uid, fname, uemail in ep_rows}
            tech_names = [name_by_uid[tid] for tid in tech_ids if name_by_uid.get(tid)]

        remarks_list = [e.remarks.strip() for e in execs if e.remarks and e.remarks.strip()]
        return {
            "testing_from": min(starts).strftime("%d-%b-%Y") if starts else "--",
            "testing_to": max(ends).strftime("%d-%b-%Y") if ends else "--",
            "tested_by": ", ".join(dict.fromkeys(tech_names)) or "--",
            "remarks": "; ".join(dict.fromkeys(remarks_list)) if remarks_list else None,
        }

    async def _get_laboratory_info(self, tenant_id: uuid.UUID) -> dict[str, Any]:
        """Get laboratory info for report header."""
        from app.modules.laboratories.models import Tenant

        stmt = (
            select(Laboratory)
            .join(Tenant, Tenant.laboratory_id == Laboratory.id)
            .where(Tenant.id == tenant_id)
        )
        result = await self.session.execute(stmt)
        lab = result.scalar_one_or_none()

        lab_code = f"TC{tenant_id.hex[:4].upper()}"
        if not lab:
            return {
                "name": "Testing Laboratory",
                "code": lab_code,
                "address": "",
                "city": "",
                "phone": "",
                "email": "",
                "accreditation": "NABL ISO/IEC 17025",
            }

        address_parts = [
            lab.address_line1 or "",
            lab.address_line2 or "",
            lab.city or "",
            lab.state or "",
            lab.pincode or "",
        ]
        address = ", ".join(p for p in address_parts if p)

        return {
            "id": str(lab.id),
            "name": lab.legal_name or lab.name,
            "code": lab_code,
            "address": address,
            "city": lab.city or "",
            "state": lab.state or "",
            "pincode": lab.pincode or "",
            "phone": lab.contact_number or "",
            "email": lab.official_email or "",
            "accreditation": "NABL ISO/IEC 17025",
            "accreditation_number": lab_code,
        }

    async def _get_customer_info(
        self, job_card: JobCard, tenant_id: uuid.UUID
    ) -> dict[str, Any] | None:
        """Get customer info from job card's inward entry."""
        stmt = (
            select(Customer)
            .join(InwardEntry, InwardEntry.customer_id == Customer.id)
            .join(TestRecord, TestRecord.inward_entry_id == InwardEntry.id)
            .join(JobCardItem, JobCardItem.test_record_id == TestRecord.id)
            .where(JobCardItem.job_card_id == job_card.id, Customer.tenant_id == tenant_id)
        )
        result = await self.session.execute(stmt)
        customer = result.scalars().first()

        if not customer:
            stmt2 = (
                select(Customer)
                .join(InwardEntry, InwardEntry.customer_id == Customer.id)
                .join(Sample, Sample.inward_entry_id == InwardEntry.id)
                .join(JobCardItem, JobCardItem.sample_id == Sample.id)
                .where(JobCardItem.job_card_id == job_card.id, Customer.tenant_id == tenant_id)
            )
            result2 = await self.session.execute(stmt2)
            customer = result2.scalars().first()

        if not customer:
            stmt3 = select(Customer).where(Customer.tenant_id == tenant_id)
            result3 = await self.session.execute(stmt3)
            customer = result3.scalars().first()

        if customer:
            addr_parts = [
                getattr(customer, "billing_address", None) or "",
                getattr(customer, "city", None) or "",
                getattr(customer, "state", None) or "",
                getattr(customer, "postal_code", None) or "",
            ]
            full_addr = ", ".join(p for p in addr_parts if p)
            return {
                "id": str(customer.id),
                "customer_id": str(customer.id),
                "name": customer.billing_name
                or customer.name
                or getattr(customer, "organization_name", None)
                or "",
                "customer_code": getattr(customer, "customer_code", None) or "",
                "address": full_addr,
                "city": getattr(customer, "city", "") or "",
            }
        return None
