"""Service layer for Report Template Definitions, Categories, Inheritance, Placeholder Validation, and Preview (L8.6)."""

import copy
import json
import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, TemplateSyntaxError, meta, select_autoescape
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.catalogues.report_template_schemas import (
    QUALITY_FIELD_ALIASES,
    CreateReportTemplateCategoryRequest,
    CreateReportTemplateRequest,
    CreateReportTemplateVersionRequest,
    FooterConfigSchema,
    HeaderConfigSchema,
    LayoutType,
    MandatoryStatementItem,
    PlaceholderValidationResult,
    ReportSectionConfigResponse,
    ReportTemplateCategoryResponse,
    ReportTemplateListResponse,
    ReportTemplatePreviewRequest,
    ReportTemplatePreviewResponse,
    ReportTemplateResponse,
    ResolvedReportTemplateResponse,
    TemplateMetadataOptionsResponse,
    UpdateReportTemplateCategoryRequest,
    UpdateReportTemplateRequest,
    UpsertReportSectionRequest,
    ValidatePlaceholdersRequest,
    WatermarkConfigSchema,
    normalize_and_validate_quality_fields,
)
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import ReportTemplate, ReportTemplateCategory
from app.modules.laboratories.models import Laboratory, Tenant
from app.modules.reports.models import ReportSection

_SEEDS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "seeds"
_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "reports" / "templates"


@lru_cache(maxsize=1)
def _load_template_config_seed() -> dict[str, Any]:
    """Loads versioned report template configuration metadata from seed JSON."""
    config_file = _SEEDS_DIR / "module8_report_template_config.json"
    if config_file.exists():
        with open(config_file, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data
    return {}


def _dump_submodel(val: Any) -> Any:
    """Normalizes Pydantic submodels or lists of submodels into JSON-serializable structures."""
    if val is None:
        return None
    if hasattr(val, "model_dump"):
        return val.model_dump(mode="json")
    if isinstance(val, list):
        return [_dump_submodel(item) for item in val]
    return val


def _dump_statements(val: Any) -> list[dict[str, Any]] | None:
    """Validates and serializes mandatory statement items into plain JSON dicts."""
    if val is None:
        return None
    return [MandatoryStatementItem.model_validate(item).model_dump(mode="json") for item in val]


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively merges override keys onto a copy of base dictionary."""
    result = copy.deepcopy(base)
    if not override:
        return result
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge_dict(result[k], v)
        elif v is not None:
            result[k] = copy.deepcopy(v)
    return result


def _merge_statements(
    base_statements: list[dict[str, Any]],
    child_statements: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Merges mandatory statements preserving required parent statements."""
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for stmt in base_statements:
        code = str(stmt.get("code", "")).strip()
        if code:
            merged[code] = copy.deepcopy(stmt)
            order.append(code)
    if child_statements:
        for stmt in child_statements:
            code = str(stmt.get("code", "")).strip()
            if not code:
                continue
            if code not in merged:
                order.append(code)
            merged[code] = copy.deepcopy(stmt)
    return [merged[c] for c in order]


class ReportTemplateService:
    """Business logic for test certificate & report templates, categories, inheritance, and preview."""

    @staticmethod
    def _get_jinja_env() -> Environment:
        return Environment(
            loader=FileSystemLoader(str(_TEMPLATES_DIR)),
            autoescape=select_autoescape(["html", "xml"]),
        )

    @staticmethod
    def _to_response(template: ReportTemplate) -> ReportTemplateResponse:
        """Converts ReportTemplate model instance to ReportTemplateResponse."""
        return ReportTemplateResponse(
            id=template.id,
            tenant_id=template.tenant_id,
            code=template.code,
            name=template.name,
            category=template.category,
            parent_template_id=template.parent_template_id,
            version=template.version,
            layout_type=template.layout_type,
            paper_size=template.paper_size,
            orientation=template.orientation,
            header_config=template.header_config,
            footer_config=template.footer_config,
            watermark_config=template.watermark_config,
            mandatory_statements=template.mandatory_statements,
            body_template_html=template.body_template_html,
            styles_css=template.styles_css,
            placeholder_schema=template.placeholder_schema,
            mandatory_quality_fields=template.mandatory_quality_fields,
            status=template.status,
            is_default=template.is_default,
            is_active=template.is_active,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )

    @classmethod
    async def _get_category(
        cls,
        db: AsyncSession,
        category_code: str,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateCategory | None:
        """Fetches active ReportTemplateCategory preferring tenant override over platform default."""
        normalized = category_code.strip().upper()
        stmt = select(ReportTemplateCategory).where(
            ReportTemplateCategory.code == normalized,
            ReportTemplateCategory.is_active.is_(True),
        )
        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    ReportTemplateCategory.tenant_id == tenant_id,
                    ReportTemplateCategory.tenant_id.is_(None),
                )
            ).order_by(ReportTemplateCategory.tenant_id.desc().nullslast())
        else:
            stmt = stmt.where(ReportTemplateCategory.tenant_id.is_(None))
        return (await db.execute(stmt)).scalars().first()

    @classmethod
    async def _require_category(
        cls,
        db: AsyncSession,
        category_code: str,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateCategory:
        cat = await cls._get_category(db, category_code, tenant_id)
        if not cat:
            raise ValidationError(
                f"Report template category '{category_code}' does not exist or is inactive."
            )
        return cat

    @classmethod
    async def _validate_parent_chain(
        cls,
        db: AsyncSession,
        parent_template_id: uuid.UUID | None,
        tenant_id: uuid.UUID | None,
        self_id: uuid.UUID | None = None,
    ) -> list[ReportTemplate]:
        """Loads and validates parent inheritance chain from root ancestor to immediate parent."""
        if parent_template_id is None:
            return []

        chain_reversed: list[ReportTemplate] = []
        visited: set[uuid.UUID] = set()
        if self_id is not None:
            visited.add(self_id)

        curr_id: uuid.UUID | None = parent_template_id
        while curr_id is not None:
            if curr_id in visited:
                raise ValidationError(
                    "Circular template inheritance detected in parent_template_id chain."
                )
            visited.add(curr_id)

            stmt = select(ReportTemplate).where(ReportTemplate.id == curr_id)
            parent = (await db.execute(stmt)).scalar_one_or_none()
            if not parent:
                raise NotFoundError(f"Parent report template '{curr_id}' was not found.")

            if tenant_id is None and parent.tenant_id is not None:
                raise ForbiddenError(
                    "Platform master templates cannot inherit from laboratory-scoped templates."
                )
            if (
                tenant_id is not None
                and parent.tenant_id is not None
                and parent.tenant_id != tenant_id
            ):
                raise ForbiddenError("Cannot inherit from a template owned by another laboratory.")

            chain_reversed.append(parent)
            curr_id = parent.parent_template_id

        chain_reversed.reverse()
        return chain_reversed

    @classmethod
    def _validate_required_statements(
        cls,
        statements: list[dict[str, Any]] | None,
        category_obj: ReportTemplateCategory,
        parent_statements: list[dict[str, Any]] | None = None,
    ) -> None:
        """Ensures mandatory statements from category or parent are not silently stripped."""
        if statements is None:
            return
        provided_codes = {str(s.get("code", "")).strip() for s in statements if s.get("code")}
        required_sources = list(category_obj.default_mandatory_statements or []) + list(
            parent_statements or []
        )
        missing_codes = [
            str(item.get("code"))
            for item in required_sources
            if item.get("is_required") and str(item.get("code")) not in provided_codes
        ]
        if missing_codes:
            raise ValidationError(
                f"Required mandatory statements cannot be removed: {sorted(set(missing_codes))}"
            )

    @classmethod
    async def get_metadata_options(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
    ) -> TemplateMetadataOptionsResponse:
        """Returns dynamic categories (from DB) and configuration options (from seed)."""
        cat_stmt = (
            select(ReportTemplateCategory)
            .where(ReportTemplateCategory.is_active.is_(True))
            .order_by(
                ReportTemplateCategory.display_order.asc(),
                ReportTemplateCategory.code.asc(),
            )
        )
        if tenant_id is not None:
            cat_stmt = cat_stmt.where(
                or_(
                    ReportTemplateCategory.tenant_id.is_(None),
                    ReportTemplateCategory.tenant_id == tenant_id,
                )
            )
        else:
            cat_stmt = cat_stmt.where(ReportTemplateCategory.tenant_id.is_(None))

        cat_rows = (await db.execute(cat_stmt)).scalars().all()
        # Prefer tenant-specific override when both tenant & platform rows share the same code
        by_code: dict[str, ReportTemplateCategory] = {}
        for c in cat_rows:
            existing = by_code.get(c.code)
            if existing is None or (existing.tenant_id is None and c.tenant_id is not None):
                by_code[c.code] = c

        seed_data = _load_template_config_seed()
        categories_resp = [
            ReportTemplateCategoryResponse.model_validate(c)
            for c in sorted(by_code.values(), key=lambda x: (x.display_order, x.code))
        ]
        return TemplateMetadataOptionsResponse(
            categories=categories_resp,
            paper_sizes=seed_data.get("paper_sizes", []),
            orientations=seed_data.get("orientations", []),
            layout_types=seed_data.get("layout_types", []),
            template_statuses=seed_data.get("template_statuses", []),
            section_types=seed_data.get("section_types", []),
        )

    @classmethod
    async def create_category(
        cls,
        db: AsyncSession,
        payload: CreateReportTemplateCategoryRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateCategoryResponse:
        """Creates a new report template category definition."""
        code = payload.code.strip().upper()
        dup_stmt = select(ReportTemplateCategory).where(ReportTemplateCategory.code == code)
        if tenant_id is None:
            dup_stmt = dup_stmt.where(ReportTemplateCategory.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(ReportTemplateCategory.tenant_id == tenant_id)
        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(f"Report template category '{code}' already exists.")

        cat = ReportTemplateCategory(
            tenant_id=tenant_id,
            code=code,
            display_name=payload.display_name.strip(),
            description=payload.description,
            required_placeholders=payload.required_placeholders,
            optional_placeholders=payload.optional_placeholders,
            default_mandatory_statements=payload.default_mandatory_statements,
            sample_preview_data=payload.sample_preview_data,
            display_order=payload.display_order,
            is_active=payload.is_active,
        )
        db.add(cat)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE_CATEGORY",
            entity_id=cat.id,
            action="CREATE",
            after_state={"code": cat.code, "display_name": cat.display_name},
        )
        return ReportTemplateCategoryResponse.model_validate(cat)

    @classmethod
    async def update_category(
        cls,
        db: AsyncSession,
        category_id: uuid.UUID,
        payload: UpdateReportTemplateCategoryRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateCategoryResponse:
        """Updates a report template category definition."""
        cat = (
            await db.execute(
                select(ReportTemplateCategory).where(ReportTemplateCategory.id == category_id)
            )
        ).scalar_one_or_none()
        if not cat:
            raise NotFoundError(f"Report template category '{category_id}' was not found.")
        if tenant_id is not None:
            if cat.tenant_id is None:
                raise ForbiddenError("Laboratories cannot modify platform master categories.")
            if cat.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to category owned by another laboratory.")
        elif cat.tenant_id is not None:
            raise ForbiddenError("Platform admins cannot modify laboratory categories.")

        before_state = {"display_name": cat.display_name, "is_active": cat.is_active}
        for field in (
            "display_name",
            "description",
            "required_placeholders",
            "optional_placeholders",
            "default_mandatory_statements",
            "sample_preview_data",
            "display_order",
            "is_active",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(cat, field, val.strip() if isinstance(val, str) else val)

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE_CATEGORY",
            entity_id=cat.id,
            action="UPDATE",
            before_state=before_state,
            after_state={"display_name": cat.display_name, "is_active": cat.is_active},
        )
        return ReportTemplateCategoryResponse.model_validate(cat)

    @classmethod
    async def validate_placeholders(
        cls,
        db: AsyncSession,
        payload: ValidatePlaceholdersRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> PlaceholderValidationResult:
        """Validates Jinja2 template syntax and category placeholder requirements."""
        cat = await cls._require_category(db, payload.category, tenant_id)
        env = cls._get_jinja_env()

        syntax_errors: list[str] = []
        detected_vars: set[str] = set()
        warnings: list[str] = []

        html_fragments: list[tuple[str, str]] = []
        if payload.body_template_html:
            html_fragments.append(("body_template_html", payload.body_template_html))
        if payload.custom_header_html:
            html_fragments.append(("custom_header_html", payload.custom_header_html))
        if payload.custom_footer_html:
            html_fragments.append(("custom_footer_html", payload.custom_footer_html))
        for idx, sec in enumerate(payload.sections or []):
            sec_html = sec.get("html_template")
            if sec_html:
                html_fragments.append((f"section[{idx}]", sec_html))

        for label, html_src in html_fragments:
            try:
                parsed_ast = env.parse(html_src)
                undeclared = meta.find_undeclared_variables(parsed_ast)
                detected_vars.update(undeclared)
                # Also detect dotted root or attribute paths inside {{ ... }}
                for match in re.findall(r"\{\{\s*([a-zA-Z0-9_\.]+)", html_src):
                    detected_vars.add(match)
                    detected_vars.add(match.split(".")[0])
            except TemplateSyntaxError as exc:
                syntax_errors.append(f"{label} line {exc.lineno}: {exc.message}")

        # Collect canonical quality fields + explicit placeholder bindings
        bound_keys: set[str] = set()
        for f in payload.mandatory_quality_fields:
            raw = f.strip()
            if raw:
                bound_keys.add(QUALITY_FIELD_ALIASES.get(raw.lower(), raw.upper()))
                bound_keys.add(raw.lower())

        if payload.placeholder_schema:
            for k in payload.placeholder_schema:
                bound_keys.add(str(k).upper())
                bound_keys.add(str(k).lower())

        detected_all = detected_vars | bound_keys

        required_defs = cat.required_placeholders or []
        required_keys: list[str] = []
        missing_keys: list[str] = []

        for req_def in required_defs:
            canonical_key = str(req_def.get("key", "")).upper()
            if not canonical_key:
                continue
            required_keys.append(canonical_key)
            aliases = [str(a).lower() for a in req_def.get("aliases", [])]
            source_path = str(req_def.get("source_path", "")).lower()
            candidates = (
                {canonical_key.lower(), canonical_key}
                | set(aliases)
                | ({source_path, source_path.split(".")[0]} if source_path else set())
            )

            if payload.strict_html_placeholders and payload.body_template_html:
                html_tokens = {v.lower() for v in detected_vars}
                if not (candidates & html_tokens):
                    missing_keys.append(canonical_key)
            else:
                all_lower = {v.lower() for v in detected_all}
                if not (candidates & all_lower):
                    missing_keys.append(canonical_key)

        if payload.body_template_html and missing_keys and not payload.strict_html_placeholders:
            warnings.append(
                "Custom body HTML does not explicitly reference all required placeholders directly."
            )

        return PlaceholderValidationResult(
            is_valid=len(syntax_errors) == 0 and len(missing_keys) == 0,
            category=cat.code,
            required_placeholders=required_keys,
            detected_placeholders=sorted(detected_all),
            missing_placeholders=missing_keys,
            syntax_errors=syntax_errors,
            warnings=warnings,
        )

    @classmethod
    async def resolve_effective_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> ResolvedReportTemplateResponse:
        """Resolves effective configuration across parent_template_id inheritance chain."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        if tenant_id is not None:
            stmt = stmt.where(
                or_(ReportTemplate.tenant_id.is_(None), ReportTemplate.tenant_id == tenant_id)
            )
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        ancestors = await cls._validate_parent_chain(
            db=db,
            parent_template_id=template.parent_template_id,
            tenant_id=tenant_id,
            self_id=template.id,
        )
        chain = [*ancestors, template]

        eff_header: dict[str, Any] = {}
        eff_footer: dict[str, Any] = {}
        eff_watermark: dict[str, Any] = {}
        eff_statements: list[dict[str, Any]] = []
        eff_placeholder_schema: dict[str, Any] = {}
        eff_quality_fields: list[str] = []
        eff_body_html: str | None = None
        css_parts: list[str] = []

        for node in chain:
            eff_header = _deep_merge_dict(eff_header, node.header_config)
            eff_footer = _deep_merge_dict(eff_footer, node.footer_config)
            eff_watermark = _deep_merge_dict(eff_watermark, node.watermark_config)
            eff_placeholder_schema = _deep_merge_dict(
                eff_placeholder_schema, node.placeholder_schema
            )
            eff_statements = _merge_statements(eff_statements, node.mandatory_statements)
            if node.mandatory_quality_fields:
                try:
                    eff_quality_fields = normalize_and_validate_quality_fields(
                        list(eff_quality_fields) + list(node.mandatory_quality_fields)
                    )
                except ValueError:
                    merged_set = list(
                        dict.fromkeys(eff_quality_fields + list(node.mandatory_quality_fields))
                    )
                    eff_quality_fields = merged_set
            if node.body_template_html:
                eff_body_html = node.body_template_html
            if node.styles_css:
                css_parts.append(node.styles_css)

        return ResolvedReportTemplateResponse(
            template=cls._to_response(template),
            inheritance_chain=[n.id for n in chain],
            effective_category=template.category,
            effective_layout_type=template.layout_type,
            effective_paper_size=template.paper_size,
            effective_orientation=template.orientation,
            effective_header_config=eff_header,
            effective_footer_config=eff_footer,
            effective_watermark_config=eff_watermark,
            effective_mandatory_statements=eff_statements,
            effective_mandatory_quality_fields=eff_quality_fields
            or template.mandatory_quality_fields,
            effective_body_template_html=eff_body_html,
            effective_styles_css="\n".join(css_parts) if css_parts else None,
            effective_placeholder_schema=eff_placeholder_schema,
        )

    @classmethod
    async def preview_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
        preview_req: ReportTemplatePreviewRequest | None = None,
    ) -> ReportTemplatePreviewResponse:
        """Renders live HTML preview of a template using DB category sample data and inheritance."""
        resolved = await cls.resolve_effective_template(db, template_id, tenant_id)
        tpl = resolved.template

        eff_category = resolved.effective_category
        eff_paper = resolved.effective_paper_size
        eff_orientation = resolved.effective_orientation
        eff_header = copy.deepcopy(resolved.effective_header_config)
        eff_footer = copy.deepcopy(resolved.effective_footer_config)
        eff_watermark = copy.deepcopy(resolved.effective_watermark_config)
        eff_statements = copy.deepcopy(resolved.effective_mandatory_statements)
        eff_body_html = resolved.effective_body_template_html
        eff_styles_css = resolved.effective_styles_css or ""
        eff_quality_fields = list(resolved.effective_mandatory_quality_fields)
        eff_placeholder_schema = copy.deepcopy(resolved.effective_placeholder_schema)

        if preview_req and preview_req.overrides:
            ov = preview_req.overrides
            if ov.category:
                eff_category = ov.category.strip().upper()
            if ov.paper_size:
                eff_paper = ov.paper_size.strip().upper()
            if ov.orientation:
                eff_orientation = ov.orientation.strip().upper()
            if ov.header_config is not None:
                eff_header = _deep_merge_dict(eff_header, _dump_submodel(ov.header_config))
            if ov.footer_config is not None:
                eff_footer = _deep_merge_dict(eff_footer, _dump_submodel(ov.footer_config))
            if ov.watermark_config is not None:
                eff_watermark = _deep_merge_dict(eff_watermark, _dump_submodel(ov.watermark_config))
            if ov.mandatory_statements is not None:
                eff_statements = _merge_statements(
                    eff_statements, _dump_submodel(ov.mandatory_statements)
                )
            if ov.body_template_html is not None:
                eff_body_html = ov.body_template_html
            if ov.styles_css is not None:
                eff_styles_css = f"{eff_styles_css}\n{ov.styles_css}".strip()
            if ov.mandatory_quality_fields is not None:
                eff_quality_fields = ov.mandatory_quality_fields
            if ov.placeholder_schema is not None:
                eff_placeholder_schema = _deep_merge_dict(
                    eff_placeholder_schema, ov.placeholder_schema
                )

        if (
            preview_req
            and preview_req.include_draft_watermark
            and not eff_watermark.get("enabled")
            and tpl.status == "DRAFT"
        ):
            eff_watermark = {
                "enabled": True,
                "text": eff_watermark.get("text") or "PREVIEW",
                "opacity": eff_watermark.get("opacity", 0.1),
                "angle_deg": eff_watermark.get("angle_deg", -35),
            }

        cat_obj = await cls._require_category(db, eff_category, tenant_id)
        sample_data = copy.deepcopy(cat_obj.sample_preview_data or {})

        # Overlay actual laboratory profile if tenant exists
        if tenant_id is not None:
            lab_row = (
                await db.execute(
                    select(Laboratory)
                    .join(Tenant, Tenant.laboratory_id == Laboratory.id)
                    .where(Tenant.id == tenant_id)
                )
            ).scalar_one_or_none()
            if lab_row:
                lab_dict = dict(sample_data.get("laboratory") or {})
                addr_parts = [lab_row.address_line1 or "", lab_row.city or ""]
                lab_dict.update(
                    {
                        "name": lab_row.name,
                        "address": ", ".join(p for p in addr_parts if p)
                        or lab_dict.get("address", ""),
                        "city": lab_row.city or lab_dict.get("city", ""),
                        "state": lab_row.state or lab_dict.get("state", ""),
                        "pincode": lab_row.pincode or lab_dict.get("pincode", ""),
                        "email": lab_row.official_email or lab_dict.get("email", ""),
                        "phone": lab_row.contact_number or lab_dict.get("phone", ""),
                    }
                )
                sample_data["laboratory"] = lab_dict

        if preview_req and preview_req.sample_data:
            sample_data = _deep_merge_dict(sample_data, preview_req.sample_data)

        # Load configured ReportSection entries across inheritance chain
        sec_stmt = (
            select(ReportSection)
            .where(ReportSection.template_id.in_(resolved.inheritance_chain))
            .order_by(ReportSection.sort_order.asc())
        )
        sec_rows = (await db.execute(sec_stmt)).scalars().all()

        validation = await cls.validate_placeholders(
            db=db,
            payload=ValidatePlaceholdersRequest(
                category=eff_category,
                mandatory_quality_fields=eff_quality_fields,
                body_template_html=eff_body_html,
                custom_header_html=eff_header.get("custom_header_html"),
                custom_footer_html=eff_footer.get("custom_footer_html"),
                placeholder_schema=eff_placeholder_schema,
                sections=[{"html_template": s.html_template} for s in sec_rows if s.html_template],
                strict_html_placeholders=bool(eff_body_html),
            ),
            tenant_id=tenant_id,
        )
        if validation.syntax_errors:
            raise ValidationError(
                f"Template syntax errors detected: {'; '.join(validation.syntax_errors)}"
            )

        env = cls._get_jinja_env()
        lab_info = sample_data.get("laboratory") or {}
        customer_info = sample_data.get("customer") or {}

        sec_context: dict[str, Any] = {
            **sample_data,
            "lab_info": lab_info,
            "customer": customer_info,
        }
        rendered_sections: list[dict[str, Any]] = []
        for s in sec_rows:
            sec_html = ""
            if s.html_template:
                sec_tpl = env.from_string(s.html_template)
                sec_html = sec_tpl.render(sec_context)
            rendered_sections.append(
                {
                    "section_key": s.section_key,
                    "display_name": s.display_name,
                    "rendered_html": sec_html,
                }
            )

        context: dict[str, Any] = {
            **sample_data,
            "lab_info": lab_info,
            "customer": customer_info,
            "report_title": cat_obj.display_name,
            "header_config": eff_header,
            "footer_config": eff_footer,
            "watermark_config": eff_watermark,
            "mandatory_statements": eff_statements or cat_obj.default_mandatory_statements,
            "paper_size": eff_paper,
            "orientation": eff_orientation,
            "styles_css": eff_styles_css,
            "custom_sections": rendered_sections,
        }

        if eff_body_html:
            body_tpl = env.from_string(eff_body_html)
            rendered_html = body_tpl.render(context)
        else:
            base_tpl = env.get_template("report_base.html")
            rendered_html = base_tpl.render(context)

        return ReportTemplatePreviewResponse(
            template_id=tpl.id,
            template_code=tpl.code,
            template_version=tpl.version,
            category=eff_category,
            inheritance_chain=resolved.inheritance_chain,
            rendered_html=rendered_html,
            sample_data_used=sample_data,
            validation=validation,
        )

    @classmethod
    async def list_sections(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> list[ReportSectionConfigResponse]:
        """Lists ordered configurable sections for a report template."""
        await cls.get_template_by_id(db, template_id, tenant_id)
        stmt = (
            select(ReportSection)
            .where(ReportSection.template_id == template_id)
            .order_by(ReportSection.sort_order.asc())
        )
        rows = (await db.execute(stmt)).scalars().all()
        return [ReportSectionConfigResponse.model_validate(r) for r in rows]

    @classmethod
    async def upsert_section(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: UpsertReportSectionRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportSectionConfigResponse:
        """Creates or updates a configurable section on a template."""
        tpl = (
            await db.execute(select(ReportTemplate).where(ReportTemplate.id == template_id))
        ).scalar_one_or_none()
        if not tpl:
            raise NotFoundError(f"Report template '{template_id}' was not found.")
        if tenant_id is not None:
            if tpl.tenant_id is None:
                raise ForbiddenError(
                    "Platform master templates cannot be modified by laboratory tenants."
                )
            if tpl.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif tpl.tenant_id is not None:
            raise ForbiddenError("Platform admins cannot modify laboratory-scoped templates.")

        if payload.html_template:
            try:
                cls._get_jinja_env().parse(payload.html_template)
            except TemplateSyntaxError as exc:
                raise ValidationError(
                    f"Section template syntax error at line {exc.lineno}: {exc.message}"
                ) from exc

        key = payload.section_key.strip().upper()
        existing = (
            await db.execute(
                select(ReportSection).where(
                    ReportSection.template_id == template_id,
                    ReportSection.section_key == key,
                )
            )
        ).scalar_one_or_none()

        if existing:
            existing.display_name = payload.display_name.strip()
            existing.section_type = payload.section_type.strip().upper()
            existing.sort_order = payload.sort_order
            existing.is_required = payload.is_required
            existing.config_json = payload.config_json
            existing.html_template = payload.html_template
            sec = existing
            action = "SECTION_UPDATE"
        else:
            sec = ReportSection(
                tenant_id=tpl.tenant_id,
                template_id=tpl.id,
                section_key=key,
                display_name=payload.display_name.strip(),
                section_type=payload.section_type.strip().upper(),
                sort_order=payload.sort_order,
                is_required=payload.is_required,
                config_json=payload.config_json,
                html_template=payload.html_template,
            )
            db.add(sec)
            action = "SECTION_CREATE"

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tpl.tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=tpl.id,
            action=action,
            after_state={"section_key": sec.section_key, "sort_order": sec.sort_order},
        )
        return ReportSectionConfigResponse.model_validate(sec)

    @classmethod
    async def delete_section(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        section_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Removes an optional section from a template."""
        tpl = (
            await db.execute(select(ReportTemplate).where(ReportTemplate.id == template_id))
        ).scalar_one_or_none()
        if not tpl:
            raise NotFoundError(f"Report template '{template_id}' was not found.")
        if tenant_id is not None:
            if tpl.tenant_id is None:
                raise ForbiddenError(
                    "Platform master templates cannot be modified by laboratory tenants."
                )
            if tpl.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")

        sec = (
            await db.execute(
                select(ReportSection).where(
                    ReportSection.id == section_id,
                    ReportSection.template_id == template_id,
                )
            )
        ).scalar_one_or_none()
        if not sec:
            raise NotFoundError("Report section not found.")
        if sec.is_required:
            raise ValidationError(f"Required section '{sec.section_key}' cannot be deleted.")

        await db.delete(sec)
        await db.flush()

    @classmethod
    async def create_template(
        cls,
        db: AsyncSession,
        payload: CreateReportTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Creates a new Version 1 report template enforcing quality invariants and category rules."""
        code = payload.code.strip()
        category_code = payload.category.strip().upper()

        cat_obj = await cls._require_category(db, category_code, tenant_id)
        ancestors = await cls._validate_parent_chain(
            db=db,
            parent_template_id=payload.parent_template_id,
            tenant_id=tenant_id,
        )
        parent_statements = ancestors[-1].mandatory_statements if ancestors else None

        # Check code uniqueness for version 1
        dup_stmt = select(ReportTemplate).where(
            ReportTemplate.code == code, ReportTemplate.version == 1
        )
        if tenant_id is None:
            dup_stmt = dup_stmt.where(ReportTemplate.tenant_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(ReportTemplate.tenant_id == tenant_id)

        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(
                f"A report template with code '{code}' already exists at version 1."
            )

        validated_quality_fields = normalize_and_validate_quality_fields(
            payload.mandatory_quality_fields
        )
        statements_val = _dump_statements(payload.mandatory_statements)
        if statements_val is None:
            statements_val = copy.deepcopy(cat_obj.default_mandatory_statements or [])
        else:
            cls._validate_required_statements(statements_val, cat_obj, parent_statements)

        header_dict = (
            payload.header_config.model_dump(mode="json")
            if isinstance(payload.header_config, HeaderConfigSchema)
            else payload.header_config
        )
        footer_dict = (
            payload.footer_config.model_dump(mode="json")
            if isinstance(payload.footer_config, FooterConfigSchema)
            else payload.footer_config
        )
        watermark_dict = (
            payload.watermark_config.model_dump(mode="json")
            if isinstance(payload.watermark_config, WatermarkConfigSchema)
            else payload.watermark_config
        )

        # Validate Jinja2 syntax and placeholders when custom HTML is supplied
        validation = await cls.validate_placeholders(
            db=db,
            payload=ValidatePlaceholdersRequest(
                category=category_code,
                mandatory_quality_fields=validated_quality_fields,
                body_template_html=payload.body_template_html,
                custom_header_html=(header_dict or {}).get("custom_header_html"),
                custom_footer_html=(footer_dict or {}).get("custom_footer_html"),
                placeholder_schema=payload.placeholder_schema,
                strict_html_placeholders=bool(payload.body_template_html),
            ),
            tenant_id=tenant_id,
        )
        if not validation.is_valid:
            details = "; ".join(
                validation.syntax_errors
                + [f"missing placeholder: {m}" for m in validation.missing_placeholders]
            )
            raise ValidationError(f"Template placeholder validation failed: {details}")

        template = ReportTemplate(
            tenant_id=tenant_id,
            code=code,
            name=payload.name.strip(),
            category=category_code,
            parent_template_id=payload.parent_template_id,
            version=1,
            layout_type=payload.layout_type.value,
            paper_size=payload.paper_size.strip().upper(),
            orientation=payload.orientation.strip().upper(),
            header_config=header_dict,
            footer_config=footer_dict,
            watermark_config=watermark_dict,
            mandatory_statements=statements_val,
            body_template_html=payload.body_template_html,
            styles_css=payload.styles_css,
            placeholder_schema=payload.placeholder_schema,
            mandatory_quality_fields=validated_quality_fields,
            status=payload.status.strip().upper(),
            is_default=payload.is_default,
            is_active=payload.is_active,
        )
        db.add(template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=template.id,
            action="CREATE",
            after_state={
                "code": template.code,
                "version": template.version,
                "name": template.name,
                "category": template.category,
                "parent_template_id": str(template.parent_template_id)
                if template.parent_template_id
                else None,
            },
        )

        return cls._to_response(template)

    @classmethod
    async def get_template_by_id(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Retrieves a single report template respecting tenant boundaries."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        if tenant_id is not None:
            stmt = stmt.where(
                or_(
                    ReportTemplate.tenant_id.is_(None),
                    ReportTemplate.tenant_id == tenant_id,
                )
            )

        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")
        return cls._to_response(template)

    @classmethod
    async def list_templates(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID | None = None,
        layout_type: LayoutType | None = None,
        category: str | None = None,
        search: str | None = None,
        is_active: bool | None = True,
        page: int = 1,
        page_size: int = 50,
    ) -> ReportTemplateListResponse:
        """Lists report templates with pagination and category/search filtering."""
        query = select(ReportTemplate)

        if tenant_id is not None:
            query = query.where(
                or_(
                    ReportTemplate.tenant_id.is_(None),
                    ReportTemplate.tenant_id == tenant_id,
                )
            )

        if layout_type is not None:
            query = query.where(ReportTemplate.layout_type == layout_type.value)

        if category is not None and category.strip():
            query = query.where(ReportTemplate.category == category.strip().upper())

        if is_active is not None:
            query = query.where(ReportTemplate.is_active == is_active)

        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                or_(
                    ReportTemplate.code.ilike(term),
                    ReportTemplate.name.ilike(term),
                )
            )

        count_stmt = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_stmt)).scalar() or 0

        query = query.order_by(ReportTemplate.code.asc(), ReportTemplate.version.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)

        result = (await db.execute(query)).scalars().all()
        return ReportTemplateListResponse(
            items=[cls._to_response(t) for t in result],
            total=total,
        )

    @classmethod
    async def create_new_version(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: CreateReportTemplateVersionRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Creates a new revision version (e.g. v2, v3) from an existing template."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        current = (await db.execute(stmt)).scalar_one_or_none()
        if not current:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        if tenant_id is not None:
            if current.tenant_id is None:
                raise ForbiddenError(
                    "Laboratories cannot directly version platform master templates. "
                    "Use fork_master_template to create a laboratory-customized template."
                )
            if current.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif current.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot modify laboratory-scoped templates.")

        max_ver_stmt = select(func.coalesce(func.max(ReportTemplate.version), 0)).where(
            ReportTemplate.code == current.code
        )
        if tenant_id is None:
            max_ver_stmt = max_ver_stmt.where(ReportTemplate.tenant_id.is_(None))
        else:
            max_ver_stmt = max_ver_stmt.where(ReportTemplate.tenant_id == tenant_id)

        next_version = ((await db.execute(max_ver_stmt)).scalar() or 0) + 1

        category_code = payload.category.strip().upper() if payload.category else current.category
        cat_obj = await cls._require_category(db, category_code, tenant_id)

        parent_id = (
            payload.parent_template_id
            if payload.parent_template_id is not None
            else current.parent_template_id
        )
        await cls._validate_parent_chain(db=db, parent_template_id=parent_id, tenant_id=tenant_id)

        if payload.mandatory_quality_fields is not None:
            validated_quality_fields = normalize_and_validate_quality_fields(
                payload.mandatory_quality_fields
            )
        else:
            validated_quality_fields = current.mandatory_quality_fields

        header_dict = (
            payload.header_config.model_dump(mode="json")
            if isinstance(payload.header_config, HeaderConfigSchema)
            else (
                payload.header_config
                if payload.header_config is not None
                else current.header_config
            )
        )
        footer_dict = (
            payload.footer_config.model_dump(mode="json")
            if isinstance(payload.footer_config, FooterConfigSchema)
            else (
                payload.footer_config
                if payload.footer_config is not None
                else current.footer_config
            )
        )
        watermark_dict = (
            payload.watermark_config.model_dump(mode="json")
            if isinstance(payload.watermark_config, WatermarkConfigSchema)
            else (
                payload.watermark_config
                if payload.watermark_config is not None
                else current.watermark_config
            )
        )
        statements_val = (
            _dump_statements(payload.mandatory_statements)
            if payload.mandatory_statements is not None
            else current.mandatory_statements
        )
        if payload.mandatory_statements is not None:
            cls._validate_required_statements(statements_val, cat_obj)

        body_html = (
            payload.body_template_html
            if payload.body_template_html is not None
            else current.body_template_html
        )
        styles_css = payload.styles_css if payload.styles_css is not None else current.styles_css
        placeholder_schema = (
            payload.placeholder_schema
            if payload.placeholder_schema is not None
            else current.placeholder_schema
        )

        validation = await cls.validate_placeholders(
            db=db,
            payload=ValidatePlaceholdersRequest(
                category=category_code,
                mandatory_quality_fields=validated_quality_fields,
                body_template_html=body_html,
                custom_header_html=(header_dict or {}).get("custom_header_html"),
                custom_footer_html=(footer_dict or {}).get("custom_footer_html"),
                placeholder_schema=placeholder_schema,
                strict_html_placeholders=bool(body_html),
            ),
            tenant_id=tenant_id,
        )
        if not validation.is_valid:
            details = "; ".join(
                validation.syntax_errors
                + [f"missing placeholder: {m}" for m in validation.missing_placeholders]
            )
            raise ValidationError(f"Template placeholder validation failed: {details}")

        new_template = ReportTemplate(
            tenant_id=current.tenant_id,
            code=current.code,
            name=payload.name.strip() if payload.name else current.name,
            category=category_code,
            parent_template_id=parent_id,
            version=next_version,
            layout_type=(payload.layout_type.value if payload.layout_type else current.layout_type),
            paper_size=(
                payload.paper_size.strip().upper() if payload.paper_size else current.paper_size
            ),
            orientation=(
                payload.orientation.strip().upper() if payload.orientation else current.orientation
            ),
            header_config=header_dict,
            footer_config=footer_dict,
            watermark_config=watermark_dict,
            mandatory_statements=statements_val,
            body_template_html=body_html,
            styles_css=styles_css,
            placeholder_schema=placeholder_schema,
            mandatory_quality_fields=validated_quality_fields,
            status=(payload.status.strip().upper() if payload.status else current.status),
            is_default=(payload.is_default if payload.is_default is not None else False),
            is_active=payload.is_active,
        )
        db.add(new_template)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=current.tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=new_template.id,
            action="CREATE_VERSION",
            after_state={
                "code": new_template.code,
                "version": new_template.version,
                "name": new_template.name,
                "category": new_template.category,
            },
        )

        return cls._to_response(new_template)

    @classmethod
    async def fork_master_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID,
        new_code: str | None = None,
    ) -> ReportTemplateResponse:
        """Forks a platform master template into a tenant-scoped custom report template."""
        stmt = select(ReportTemplate).where(
            ReportTemplate.id == template_id,
            ReportTemplate.tenant_id.is_(None),
        )
        master = (await db.execute(stmt)).scalar_one_or_none()
        if not master:
            raise NotFoundError(f"Platform master report template '{template_id}' was not found.")

        target_code = (new_code or master.code).strip()

        dup_stmt = select(ReportTemplate).where(
            ReportTemplate.tenant_id == tenant_id,
            ReportTemplate.code == target_code,
            ReportTemplate.version == 1,
        )
        if (await db.execute(dup_stmt)).scalar_one_or_none():
            raise ConflictError(
                f"Laboratory already has a custom report template with code '{target_code}'."
            )

        forked = ReportTemplate(
            tenant_id=tenant_id,
            code=target_code,
            name=f"{master.name} (Customized)",
            category=master.category,
            parent_template_id=master.id,
            version=1,
            layout_type=master.layout_type,
            paper_size=master.paper_size,
            orientation=master.orientation,
            header_config=master.header_config,
            footer_config=master.footer_config,
            watermark_config=master.watermark_config,
            mandatory_statements=master.mandatory_statements,
            body_template_html=master.body_template_html,
            styles_css=master.styles_css,
            placeholder_schema=master.placeholder_schema,
            mandatory_quality_fields=master.mandatory_quality_fields,
            status="DRAFT",
            is_default=False,
            is_active=True,
        )
        db.add(forked)
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=forked.id,
            action="FORK",
            after_state={
                "code": forked.code,
                "version": forked.version,
                "forked_from": str(master.id),
                "category": forked.category,
            },
        )

        return cls._to_response(forked)

    @classmethod
    async def update_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        payload: UpdateReportTemplateRequest,
        tenant_id: uuid.UUID | None = None,
    ) -> ReportTemplateResponse:
        """Modifies a report template while preserving regulatory quality invariants."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        if tenant_id is not None:
            if template.tenant_id is None:
                raise ForbiddenError(
                    "Platform master templates cannot be modified by laboratory tenants. "
                    "Fork the master template to customize it for your facility."
                )
            if template.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif template.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot modify laboratory-scoped templates.")

        before_state = {
            "name": template.name,
            "category": template.category,
            "layout_type": template.layout_type,
            "paper_size": template.paper_size,
            "orientation": template.orientation,
            "status": template.status,
        }

        target_category = (
            payload.category.strip().upper() if payload.category else template.category
        )
        cat_obj = await cls._require_category(db, target_category, tenant_id)

        if payload.parent_template_id is not None:
            ancestors = await cls._validate_parent_chain(
                db=db,
                parent_template_id=payload.parent_template_id,
                tenant_id=tenant_id,
                self_id=template.id,
            )
            template.parent_template_id = payload.parent_template_id
        else:
            ancestors = await cls._validate_parent_chain(
                db=db,
                parent_template_id=template.parent_template_id,
                tenant_id=tenant_id,
                self_id=template.id,
            )

        if payload.name is not None:
            template.name = payload.name.strip()

        if payload.category is not None:
            template.category = target_category

        if payload.layout_type is not None:
            template.layout_type = payload.layout_type.value

        if payload.paper_size is not None:
            template.paper_size = payload.paper_size.strip().upper()

        if payload.orientation is not None:
            template.orientation = payload.orientation.strip().upper()

        if payload.header_config is not None:
            template.header_config = (
                payload.header_config.model_dump(mode="json")
                if isinstance(payload.header_config, HeaderConfigSchema)
                else payload.header_config
            )

        if payload.footer_config is not None:
            template.footer_config = (
                payload.footer_config.model_dump(mode="json")
                if isinstance(payload.footer_config, FooterConfigSchema)
                else payload.footer_config
            )

        if payload.watermark_config is not None:
            template.watermark_config = (
                payload.watermark_config.model_dump(mode="json")
                if isinstance(payload.watermark_config, WatermarkConfigSchema)
                else payload.watermark_config
            )

        if payload.mandatory_statements is not None:
            new_statements = _dump_statements(payload.mandatory_statements)
            parent_statements = ancestors[-1].mandatory_statements if ancestors else None
            cls._validate_required_statements(new_statements, cat_obj, parent_statements)
            template.mandatory_statements = new_statements

        if payload.body_template_html is not None:
            template.body_template_html = payload.body_template_html

        if payload.styles_css is not None:
            template.styles_css = payload.styles_css

        if payload.placeholder_schema is not None:
            template.placeholder_schema = payload.placeholder_schema

        if payload.mandatory_quality_fields is not None:
            template.mandatory_quality_fields = normalize_and_validate_quality_fields(
                payload.mandatory_quality_fields
            )

        if payload.status is not None:
            template.status = payload.status.strip().upper()

        if payload.is_default is not None:
            template.is_default = payload.is_default

        if payload.is_active is not None:
            template.is_active = payload.is_active

        validation = await cls.validate_placeholders(
            db=db,
            payload=ValidatePlaceholdersRequest(
                category=template.category,
                mandatory_quality_fields=template.mandatory_quality_fields,
                body_template_html=template.body_template_html,
                custom_header_html=(template.header_config or {}).get("custom_header_html"),
                custom_footer_html=(template.footer_config or {}).get("custom_footer_html"),
                placeholder_schema=template.placeholder_schema,
                strict_html_placeholders=bool(template.body_template_html),
            ),
            tenant_id=tenant_id,
        )
        if not validation.is_valid:
            details = "; ".join(
                validation.syntax_errors
                + [f"missing placeholder: {m}" for m in validation.missing_placeholders]
            )
            raise ValidationError(f"Template placeholder validation failed: {details}")

        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=template.id,
            action="UPDATE",
            before_state=before_state,
            after_state={
                "code": template.code,
                "version": template.version,
                "name": template.name,
                "category": template.category,
                "paper_size": template.paper_size,
                "orientation": template.orientation,
                "status": template.status,
            },
        )

        return cls._to_response(template)

    @classmethod
    async def delete_template(
        cls,
        db: AsyncSession,
        template_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> None:
        """Deletes a report template respecting tenant ownership and master immutability."""
        stmt = select(ReportTemplate).where(ReportTemplate.id == template_id)
        template = (await db.execute(stmt)).scalar_one_or_none()
        if not template:
            raise NotFoundError(f"Report template with ID '{template_id}' was not found.")

        if tenant_id is not None:
            if template.tenant_id is None:
                raise ForbiddenError("Laboratories cannot delete platform master templates.")
            if template.tenant_id != tenant_id:
                raise ForbiddenError("Access denied to template belonging to another laboratory.")
        elif template.tenant_id is not None:
            raise ForbiddenError("Platform super admins cannot delete laboratory-scoped templates.")

        await ConfigurationAuditService.log_change(
            db=db,
            tenant_id=tenant_id,
            entity_type="REPORT_TEMPLATE",
            entity_id=template.id,
            action="DELETE",
            before_state={"code": template.code, "version": template.version},
        )
        await db.delete(template)
        await db.flush()
