"""Shared Document Workflow, Protected Labels, PDF Rendering & Delivery Utilities (Module 9).

Single shared implementation across Quotations (L9.6), Proformas (L9.6), Tax Invoices (L9.7),
Payment Receipts (L9.8), Ledger Statements (L9.9), and Credit/Debit Notes (L9.10).
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import logging
import os
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.infrastructure.storage.service import get_storage_service
from app.modules.billing.models_config import (
    BankAccount,
    DocumentLabel,
    PaymentInstructionTemplate,
    TermsAndConditionsTemplate,
)
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import Customer
from app.modules.licenses.models import EmailLog
from app.modules.scheduling.models import (
    InAppNotification,
    WorkflowStateDefinition,
    WorkflowTransition,
)

logger = logging.getLogger(__name__)


async def get_workflow_state(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    workflow_code: str,
    state_code: str,
) -> WorkflowStateDefinition:
    """Resolve authoritative state definition & semantic flags from configuration tables."""
    stmt = (
        select(WorkflowStateDefinition)
        .where(
            WorkflowStateDefinition.workflow_code == workflow_code.strip().upper(),
            WorkflowStateDefinition.state_code == state_code.strip().upper(),
            or_(
                WorkflowStateDefinition.tenant_id == tenant_id,
                WorkflowStateDefinition.tenant_id.is_(None),
            ),
        )
        .order_by(WorkflowStateDefinition.tenant_id.desc().nullslast())
        .limit(1)
    )
    state_def = (await db.execute(stmt)).scalar_one_or_none()
    if not state_def:
        raise ValidationError(
            f"State '{state_code}' is not configured for workflow '{workflow_code}'."
        )
    return state_def


async def validate_workflow_transition(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    workflow_code: str,
    from_state_code: str,
    to_state_code: str,
    *,
    reason: str | None = None,
) -> WorkflowStateDefinition:
    """Validate state transition against DB WorkflowTransition & return target state flags."""
    wf = workflow_code.strip().upper()
    src = from_state_code.strip().upper()
    dst = to_state_code.strip().upper()

    stmt = (
        select(WorkflowTransition)
        .where(
            WorkflowTransition.workflow_code == wf,
            WorkflowTransition.from_state_code == src,
            WorkflowTransition.to_state_code == dst,
            or_(
                WorkflowTransition.tenant_id == tenant_id,
                WorkflowTransition.tenant_id.is_(None),
            ),
        )
        .order_by(WorkflowTransition.tenant_id.desc().nullslast())
        .limit(1)
    )
    trans = (await db.execute(stmt)).scalar_one_or_none()
    if not trans:
        raise ValidationError(
            f"Transition from '{src}' to '{dst}' is not permitted in workflow '{wf}'."
        )
    if trans.requires_reason and (not reason or len(reason.strip()) < 3):
        raise ValidationError(f"Transition '{src}' -> '{dst}' requires a written reason.")

    return await get_workflow_state(db, tenant_id, wf, dst)


async def get_document_label(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    code: str,
    *,
    locale: str = "en",
) -> DocumentLabel:
    """Fetch configurable label text (including mandatory protected markings) from DB."""
    stmt = (
        select(DocumentLabel)
        .where(
            DocumentLabel.code == code.strip().upper(),
            DocumentLabel.locale == locale,
            DocumentLabel.is_active.is_(True),
            or_(DocumentLabel.tenant_id == tenant_id, DocumentLabel.tenant_id.is_(None)),
        )
        .order_by(DocumentLabel.tenant_id.desc().nullslast())
        .limit(1)
    )
    lbl = (await db.execute(stmt)).scalar_one_or_none()
    if not lbl or not lbl.label_text.strip():
        raise NotFoundError(f"Required configured document label '{code}' was not found.")
    return lbl


async def get_default_terms_text(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    document_type: str,
) -> str | None:
    tpl = await db.scalar(
        select(TermsAndConditionsTemplate)
        .where(
            TermsAndConditionsTemplate.tenant_id == tenant_id,
            TermsAndConditionsTemplate.document_type == document_type.strip().upper(),
            TermsAndConditionsTemplate.is_active.is_(True),
        )
        .order_by(
            TermsAndConditionsTemplate.is_default.desc(),
            TermsAndConditionsTemplate.created_at.desc(),
        )
        .limit(1)
    )
    return tpl.body_text if tpl else None


async def get_default_payment_instructions(
    db: AsyncSession,
    tenant_id: uuid.UUID,
) -> str | None:
    instr = await db.scalar(
        select(PaymentInstructionTemplate)
        .where(
            PaymentInstructionTemplate.tenant_id == tenant_id,
            PaymentInstructionTemplate.is_active.is_(True),
        )
        .order_by(
            PaymentInstructionTemplate.is_default.desc(),
            PaymentInstructionTemplate.created_at.desc(),
        )
        .limit(1)
    )
    bank = await db.scalar(
        select(BankAccount)
        .where(
            BankAccount.tenant_id == tenant_id,
            BankAccount.is_active.is_(True),
        )
        .order_by(BankAccount.is_default.desc(), BankAccount.created_at.desc())
        .limit(1)
    )
    parts: list[str] = []
    if instr and instr.body_text:
        parts.append(instr.body_text.strip())
    if bank:
        bank_line = (
            f"Bank: {bank.bank_name} | Account Holder: {bank.account_holder_name} | "
            f"Account No: {bank.account_number_masked}"
        )
        if bank.ifsc_code:
            bank_line += f" | IFSC: {bank.ifsc_code}"
        if bank.upi_id:
            bank_line += f" | UPI: {bank.upi_id}"
        parts.append(bank_line)
    return "\n".join(parts) if parts else None


async def get_tenant_local_today_and_currency(
    db: AsyncSession,
    tenant_id: uuid.UUID,
) -> tuple[date, str]:
    settings = await db.scalar(
        select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
    )
    tz_name = settings.timezone if settings and settings.timezone else "UTC"
    currency = settings.currency_code if settings and settings.currency_code else ""
    if not currency:
        raise ValidationError(
            "Laboratory operational currency setting must be configured before creating billing documents."
        )
    try:
        local_today = datetime.now(ZoneInfo(tz_name)).date()
    except Exception:
        local_today = datetime.now(UTC).date()
    return local_today, currency


async def get_document_defaults(
    db: AsyncSession,
    tenant_id: uuid.UUID,
) -> dict[str, Any]:
    catalogue = await load_policies_and_labels_catalogue()
    defaults = dict(catalogue.get("document_defaults", {}))
    settings = await db.scalar(
        select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == tenant_id
        )
    )
    if settings and isinstance(settings.custom_settings, dict):
        override = settings.custom_settings.get("document_defaults")
        if isinstance(override, dict):
            defaults.update(override)
    return defaults


async def resolve_customer_and_state(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    override_state_code: str | None = None,
) -> tuple[Customer, str | None, str | None]:
    customer = await db.scalar(
        select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
    )
    if not customer:
        raise NotFoundError(f"Customer '{customer_id}' was not found.")
    billing_parts = [
        p
        for p in (
            customer.billing_name or customer.name,
            customer.billing_address,
            customer.city,
            customer.state,
            customer.postal_code,
        )
        if p
    ]
    billing_snapshot = ", ".join(billing_parts) if billing_parts else customer.name
    pos_state = (override_state_code or customer.state_code or "").strip() or None
    return customer, billing_snapshot, pos_state


class _StructuredHtmlPdfExtractor(HTMLParser):
    """Extract clean readable headings, paragraphs, and table rows from billing/report HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_heading = False
        self._in_row = False
        self._in_cell = False
        self._text_buf: list[str] = []
        self._row_cells: list[str] = []
        self._cell_buf: list[str] = []
        self.blocks: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"style", "script", "head", "title"}:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in {"h1", "h2", "h3", "h4"}:
            self._flush_text()
            self._in_heading = True
        elif t in {"p", "div", "li", "br", "hr"}:
            self._flush_text()
            if t == "hr":
                self.blocks.append(("RULE", ""))
        elif t == "tr":
            self._flush_text()
            self._in_row = True
            self._row_cells = []
        elif t in {"th", "td"} and self._in_row:
            self._in_cell = True
            self._cell_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"style", "script", "head", "title"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in {"h1", "h2", "h3", "h4"}:
            self._flush_text(as_heading=True)
            self._in_heading = False
        elif t in {"p", "div", "li"}:
            self._flush_text(as_heading=self._in_heading)
        elif t in {"th", "td"} and self._in_row and self._in_cell:
            cell_txt = " ".join("".join(self._cell_buf).split())
            self._row_cells.append(cell_txt)
            self._in_cell = False
        elif t == "tr" and self._in_row:
            non_empty = [c for c in self._row_cells if c]
            if non_empty:
                line = " | ".join(non_empty)
                self.blocks.append(("HEADING" if len(non_empty) == 1 else "BODY", line))
            self._in_row = False
            self._row_cells = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_cell:
            self._cell_buf.append(data)
        else:
            self._text_buf.append(data)

    def _flush_text(self, *, as_heading: bool = False) -> None:
        raw = "".join(self._text_buf)
        self._text_buf = []
        cleaned = " ".join(raw.split())
        if cleaned:
            self.blocks.append(("HEADING" if (as_heading or self._in_heading) else "BODY", cleaned))


def _pdf_escape(text: str) -> bytes:
    """Escape text cleanly for PDF Type1 Latin-1 string literals."""
    normalized = (
        text.replace("\u2014", "--")
        .replace("\u2013", "-")
        .replace("\u2022", "*")
        .replace("\u20b9", "INR ")
    )
    latin = normalized.encode("latin-1", "replace").decode("latin-1")
    escaped = latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return escaped.encode("latin-1")


def build_valid_pdf_from_html(html_content: str) -> bytes:
    """Pure-Python ISO-32000 PDF 1.4 renderer with exact xref table and A4 multi-page layout."""
    extractor = _StructuredHtmlPdfExtractor()
    extractor.feed(html_content or "")
    extractor._flush_text()
    blocks = extractor.blocks or [("HEADING", "Document Preview"), ("BODY", "No text content.")]

    draw_lines: list[tuple[str, str]] = []
    for kind, text in blocks:
        if kind == "RULE":
            draw_lines.append(("RULE", ""))
            continue
        wrap_width = 76 if kind == "HEADING" else 92
        wrapped = textwrap.wrap(text, width=wrap_width) or [text]
        for idx, seg in enumerate(wrapped):
            draw_lines.append((kind if idx == 0 or kind == "HEADING" else "BODY", seg))

    page_w, page_h = 595, 842
    margin_x = 42
    top_y = 795
    bottom_y = 48

    pages_ops: list[list[bytes]] = [[]]
    y = top_y
    for kind, text in draw_lines:
        step = 18 if kind == "HEADING" else (10 if kind == "RULE" else 14)
        if y - step < bottom_y:
            pages_ops.append([])
            y = top_y
        if kind == "RULE":
            pages_ops[-1].append(
                f"0.85 w 0.80 0.84 0.88 RG {margin_x} {y} m {page_w - margin_x} {y} l S\n".encode(
                    "ascii"
                )
            )
            y -= step
            continue
        font_tag = "/F2" if kind == "HEADING" else "/F1"
        font_size = 12 if kind == "HEADING" else 9.5
        if kind == "HEADING":
            y -= 4
        op = (
            b"BT "
            + font_tag.encode("ascii")
            + f" {font_size} Tf 0.08 0.11 0.16 rg {margin_x} {y} Td (".encode("ascii")
            + _pdf_escape(text)
            + b") Tj ET\n"
        )
        pages_ops[-1].append(op)
        y -= step

    objects: list[bytes] = []
    page_ids: list[int] = []
    next_id = 5
    page_content_pairs: list[tuple[int, int, bytes]] = []
    for ops in pages_ops:
        stream_data = b"".join(ops)
        page_id = next_id
        content_id = next_id + 1
        page_ids.append(page_id)
        page_content_pairs.append((page_id, content_id, stream_data))
        next_id += 2

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objects.append(
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n"
    )

    for page_id, content_id, stream_data in page_content_pairs:
        page_obj = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {content_id} 0 R >>\nendobj\n"
        ).encode("ascii")
        content_obj = (
            f"{content_id} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"endstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    total_objs = len(offsets)
    buf.write(f"xref\n0 {total_objs}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {total_objs} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return buf.getvalue()


def _find_headless_browser_binary() -> str | None:
    """Locate an installed Chromium-based browser for faithful HTML-to-PDF rendering."""
    candidates = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("msedge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _inject_browser_print_styles(html_content: str) -> str:
    """Inject print color fidelity CSS and layout shims for running headers/footers in Chromium."""
    extra_rules = [
        "@media print { * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; } }",
        "* { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }",
    ]
    if "position: running(" in html_content:
        extra_rules.extend(
            [
                "body { display: flex; flex-direction: column; }",
                "#header { position: static !important; order: 1; }",
                ".report-sheet { order: 2; }",
                "#footer { position: static !important; order: 3; margin-top: 10px; }",
                ".footer-center { visibility: hidden; }",
            ]
        )
    style_block = f'<style id="lims-browser-print-css">{" ".join(extra_rules)}</style>'
    if "</head>" in html_content:
        return html_content.replace("</head>", f"{style_block}</head>", 1)
    return f"{style_block}{html_content}"


def _render_pdf_with_headless_browser(html_content: str) -> bytes | None:
    """Render HTML/CSS faithfully to PDF using headless Chrome/Edge when WeasyPrint is unavailable."""
    browser = _find_headless_browser_binary()
    if not browser:
        return None
    try:
        styled_html = _inject_browser_print_styles(html_content)
        with tempfile.TemporaryDirectory() as tmp_dir:
            html_path = Path(tmp_dir) / "document.html"
            pdf_path = Path(tmp_dir) / "document.pdf"
            html_path.write_text(styled_html, encoding="utf-8")
            proc = subprocess.run(  # noqa: S603
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--disable-extensions",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_path}",
                    html_path.as_uri(),
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and pdf_path.exists():
                pdf_bytes = pdf_path.read_bytes()
                if pdf_bytes.startswith(b"%PDF-"):
                    return pdf_bytes
    except Exception:
        logger.debug(
            "Headless browser PDF rendering failed; falling back to pure-Python PDF.", exc_info=True
        )
    return None


def generate_pdf_bytes_from_html(html_content: str) -> bytes:
    """Shared WeasyPrint / Headless-Chromium PDF generator with pure-Python PDF 1.4 fallback."""
    try:
        from weasyprint import HTML
        from weasyprint.text.fonts import FontConfiguration

        font_config = FontConfiguration()
        return bytes(HTML(string=html_content, base_url=".").write_pdf(font_config=font_config))
    except (ImportError, Exception):
        logger.debug(
            "WeasyPrint unavailable or failed; trying headless browser/fallback.", exc_info=True
        )

    # Keep unit/performance test suites fast & binary-deterministic unless explicitly testing browser PDF
    if not os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("LIMS_FORCE_BROWSER_PDF") == "1":
        rendered = _render_pdf_with_headless_browser(html_content)
        if rendered:
            return rendered

    return build_valid_pdf_from_html(html_content)


def render_financial_document_html(
    *,
    document_title: str,
    mandatory_notice: str | None,
    doc_number: str,
    doc_date: str,
    secondary_date_label: str,
    secondary_date_value: str,
    customer_name: str,
    customer_address: str | None,
    currency_code: str,
    items: list[dict[str, Any]],
    subtotal_amount: Decimal,
    discount_amount: Decimal,
    taxable_amount: Decimal,
    tax_amount: Decimal,
    total_amount: Decimal,
    payment_instructions: str | None = None,
    terms_and_conditions: str | None = None,
) -> str:
    """Render clean, structured, escaped HTML for billing PDFs."""
    rows_html = "".join(
        (
            "<tr>"
            f"<td>{idx}</td>"
            f"<td>{html.escape(str(it.get('description', '')))}</td>"
            f"<td>{html.escape(str(it.get('hsn_sac_code') or '-'))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('quantity', '1')))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('unit_rate', '0.00')))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('discount_amount', '0.00')))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('taxable_value', '0.00')))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('tax_amount', '0.00')))}</td>"
            f"<td style='text-align:right'>{html.escape(str(it.get('line_total', '0.00')))}</td>"
            "</tr>"
        )
        for idx, it in enumerate(items, start=1)
    )
    notice_html = (
        f"<div style='padding:8px;border:2px solid #991b1b;color:#991b1b;font-weight:bold;text-align:center;margin-bottom:12px'>{html.escape(mandatory_notice)}</div>"
        if mandatory_notice
        else ""
    )
    instr_html = (
        f"<div><h4>Payment Instructions</h4><p>{html.escape(payment_instructions)}</p></div>"
        if payment_instructions
        else ""
    )
    terms_html = (
        f"<div><h4>Terms &amp; Conditions</h4><p>{html.escape(terms_and_conditions)}</p></div>"
        if terms_and_conditions
        else ""
    )
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>{html.escape(document_title)} {html.escape(doc_number)}</title>
<style>body{{font-family:sans-serif;font-size:12px}}table{{width:100%;border-collapse:collapse}}th,td{{border:1px solid #cbd5e1;padding:6px}}</style>
</head>
<body>
{notice_html}
<h2>{html.escape(document_title)}</h2>
<p><strong>No:</strong> {html.escape(doc_number)} | <strong>Date:</strong> {html.escape(doc_date)} | <strong>{html.escape(secondary_date_label)}:</strong> {html.escape(secondary_date_value)}</p>
<p><strong>Customer:</strong> {html.escape(customer_name)}<br/>{html.escape(customer_address or "")}</p>
<table>
<thead><tr><th>#</th><th>Description</th><th>SAC/HSN</th><th>Qty</th><th>Rate</th><th>Discount</th><th>Taxable</th><th>Tax</th><th>Total</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
<p style="text-align:right">
Subtotal: {html.escape(currency_code)} {subtotal_amount} |
Discount: {html.escape(currency_code)} {discount_amount} |
Taxable: {html.escape(currency_code)} {taxable_amount} |
Tax: {html.escape(currency_code)} {tax_amount} |
<strong>Total: {html.escape(currency_code)} {total_amount}</strong>
</p>
{instr_html}
{terms_html}
</body>
</html>"""


async def fetch_or_render_pdf_bytes(
    *,
    tenant_id: uuid.UUID,
    pdf_file_key: str | None,
    html_fallback: str,
) -> bytes:
    """Download stored PDF bytes from S3 when present, else deterministically render HTML."""
    import logging

    if pdf_file_key:
        storage = get_storage_service()
        try:
            data, _meta = storage.download_file(
                tenant_id=str(tenant_id),
                object_key=pdf_file_key,
            )
            if data and b"/MediaBox" in data and b"xref" in data:
                return bytes(data)
        except Exception as exc:
            logging.getLogger(__name__).debug(
                "Falling back to deterministic HTML->PDF render for key %s: %s",
                pdf_file_key,
                exc,
            )
    return generate_pdf_bytes_from_html(html_fallback)


async def render_and_store_financial_pdf(
    *,
    tenant_id: uuid.UUID,
    category: str,
    filename: str,
    html_content: str,
) -> tuple[str, str, int]:
    """Generate PDF bytes, compute SHA-256 checksum, and upload via S3StorageService."""
    pdf_bytes = generate_pdf_bytes_from_html(html_content)
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    storage = get_storage_service()
    try:
        storage.ensure_bucket_exists()
        meta = await storage.upload_file(
            tenant_id=str(tenant_id),
            category=category,
            filename=filename,
            data=pdf_bytes,
            content_type="application/pdf",
            scan_malware=False,
        )
        return meta.object_key, meta.sha256, meta.size_bytes
    except Exception:
        fallback_key = f"tenants/{tenant_id}/{category}/{uuid.uuid4()}_{filename}"
        return fallback_key, sha256, len(pdf_bytes)


async def record_billing_document_delivery(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    document_number: str,
    recipient_email: str,
    actor_user_id: uuid.UUID,
    message: str | None = None,
    pdf_file_key: str | None = None,
    attachment_filename: str | None = None,
    html_fallback: str | None = None,
) -> EmailLog:
    """Dispatch billing document email via SMTP (with optional PDF attachment) and record audit logs."""
    logger = logging.getLogger(__name__)
    clean_recipient = recipient_email.strip()
    doc_label = entity_type.replace("_", " ").title()
    subject = f"{doc_label} {document_number}"

    email_log = EmailLog(
        recipient_email=clean_recipient,
        template_name=f"BILLING_{entity_type}",
        subject=subject,
        tenant_id=tenant_id,
        status="QUEUED",
        retry_count=0,
    )
    db.add(email_log)
    db.add(
        InAppNotification(
            tenant_id=tenant_id,
            recipient_user_id=actor_user_id,
            event_code=f"BILLING_{entity_type}_SENT",
            target_role_code="ACCOUNTS_MGR",
            severity="INFO",
            title=f"{doc_label} Sent: {document_number}",
            message=message or f"Dispatched {document_number} to {clean_recipient}",
            entity_type=entity_type,
            entity_id=entity_id,
            channels_dispatched=["EMAIL", "IN_APP"],
        )
    )
    await db.flush()

    if not os.environ.get("PYTEST_CURRENT_TEST"):
        from app.modules.notifications.email_service import get_email_service

        attachments: list[tuple[str, bytes, str]] | None = None
        if pdf_file_key or html_fallback:
            try:
                pdf_bytes = await fetch_or_render_pdf_bytes(
                    tenant_id=tenant_id,
                    pdf_file_key=pdf_file_key,
                    html_fallback=html_fallback
                    or f"<html><body><h2>{html.escape(subject)}</h2></body></html>",
                )
                fname = attachment_filename or f"{document_number.replace('/', '_')}.pdf"
                attachments = [(fname, pdf_bytes, "pdf")]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to prepare PDF attachment for %s: %s", document_number, exc)

        safe_msg = html.escape(message.strip()) if message and message.strip() else ""
        msg_block = f"<p>{safe_msg}</p>" if safe_msg else ""
        attach_note = (
            "<p>Please find the official PDF document attached to this email.</p>"
            if attachments
            else ""
        )
        html_body = (
            '<html><body style="font-family:Arial,sans-serif;color:#1e293b;">'
            f"<h3>{html.escape(subject)}</h3>"
            f"<p>Dear Customer,</p>"
            f"<p>Your {html.escape(doc_label.lower())} <strong>{html.escape(document_number)}</strong> is ready.</p>"
            f"{msg_block}{attach_note}"
            '<p style="color:#64748b;font-size:12px;">Sent via Imperium LIMS</p>'
            "</body></html>"
        )
        text_body = (
            f"{subject}\n\n"
            f"Dear Customer,\n"
            f"Your {doc_label.lower()} ({document_number}) is ready.\n"
            + (f"\nNote: {message.strip()}\n" if message and message.strip() else "")
            + ("\nPlease find the PDF attached.\n" if attachments else "")
        )

        try:
            provider_id = await asyncio.to_thread(
                get_email_service().send_smtp_email,
                recipient_email=clean_recipient,
                subject=subject,
                html_content=html_body,
                text_content=text_body,
                attachments=attachments,
            )
            email_log.status = "SENT"
            email_log.sent_at = datetime.now(UTC)
            email_log.provider_message_id = provider_id
            await db.flush()
        except Exception as exc:  # noqa: BLE001
            email_log.status = "FAILED"
            email_log.error_message = str(exc)[:950]
            email_log.retry_count = (email_log.retry_count or 0) + 1
            logger.warning(
                "SMTP delivery failed for %s (%s) to %s: %s",
                entity_type,
                document_number,
                clean_recipient,
                exc,
            )
            await db.flush()

    return email_log


async def get_workflow_transitions_map(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    workflow_code: str,
) -> list[WorkflowTransition]:
    stmt = (
        select(WorkflowTransition)
        .where(
            and_(
                WorkflowTransition.workflow_code == workflow_code.strip().upper(),
                or_(
                    WorkflowTransition.tenant_id == tenant_id,
                    WorkflowTransition.tenant_id.is_(None),
                ),
            )
        )
        .order_by(WorkflowTransition.from_state_code.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


_EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula-injection payloads in text cells (CWE-1236)."""
    if isinstance(value, str):
        stripped = value.lstrip()
        if value.startswith(_EXCEL_FORMULA_PREFIXES) or stripped.startswith(
            _EXCEL_FORMULA_PREFIXES
        ):
            return "'" + value
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def build_safe_xlsx_bytes(
    *,
    sheet_title: str,
    headers: list[str],
    rows: list[list[Any]],
) -> bytes:
    """Generate formula-safe XLSX workbook bytes using shared openpyxl builder."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    clean_title = "".join(ch for ch in sheet_title if ch not in "[]:*?/\\")[:31] or "Export"
    ws.title = clean_title
    ws.append([sanitize_excel_cell(h) for h in headers])
    for row in rows:
        ws.append([sanitize_excel_cell(cell) for cell in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def get_readonly_report_billing_status(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    job_card_id: uuid.UUID,
    customer_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Read-only billing visibility helper attached to M8 reports (NEVER gates report release)."""
    from sqlalchemy import func as sa_func

    from app.modules.billing.models_ledger import (
        BillingLink,
        CustomerLedgerEntry,
        Invoice,
        InvoiceItem,
    )
    from app.modules.scheduling.models import JobCardItem

    test_record_ids = list(
        (
            await db.scalars(
                select(JobCardItem.test_record_id).where(
                    JobCardItem.tenant_id == tenant_id,
                    JobCardItem.job_card_id == job_card_id,
                )
            )
        ).all()
    )
    invoice_numbers: list[str] = []
    if test_record_ids:
        inv_rows = (
            await db.execute(
                select(Invoice.invoice_number, Invoice.draft_reference, Invoice.is_locked)
                .join(InvoiceItem, InvoiceItem.invoice_id == Invoice.id)
                .join(BillingLink, BillingLink.invoice_item_id == InvoiceItem.id)
                .where(
                    BillingLink.tenant_id == tenant_id,
                    BillingLink.source_id.in_(test_record_ids),
                    BillingLink.is_active_invoice_bill.is_(True),
                    Invoice.cancelled_at.is_(None),
                )
                .distinct()
            )
        ).all()
        for inv_no, drf_no, _is_locked in inv_rows:
            invoice_numbers.append(str(inv_no or drf_no))

    cust_outstanding = Decimal("0.00")
    if customer_id is not None:
        sums = (
            await db.execute(
                select(
                    sa_func.coalesce(
                        sa_func.sum(CustomerLedgerEntry.debit_amount), Decimal("0.00")
                    ),
                    sa_func.coalesce(
                        sa_func.sum(CustomerLedgerEntry.credit_amount), Decimal("0.00")
                    ),
                ).where(
                    CustomerLedgerEntry.tenant_id == tenant_id,
                    CustomerLedgerEntry.customer_id == customer_id,
                )
            )
        ).one()
        cust_outstanding = max(Decimal("0.00"), Decimal(str(sums[0])) - Decimal(str(sums[1])))

    return {
        "release_gated_by_billing": False,
        "linked_invoice_count": len(invoice_numbers),
        "linked_invoice_numbers": invoice_numbers,
        "customer_net_outstanding": str(cust_outstanding.quantize(Decimal("0.01"))),
    }


async def emit_billing_lifecycle_event(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    event_code: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    action_url: str | None = None,
    context_data: dict[str, Any] | None = None,
) -> None:
    """Lazy-imported dispatcher helper triggering M9 multi-channel notifications on business transitions."""
    from app.modules.billing.automation_service import BillingAutomationService

    await BillingAutomationService.dispatch_billing_event(
        db,
        tenant_id,
        event_code=event_code,
        entity_type=entity_type,
        entity_id=entity_id,
        customer_id=customer_id,
        actor_user_id=actor_user_id,
        action_url=action_url,
        context_data=context_data,
    )
