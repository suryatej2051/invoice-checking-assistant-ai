"""Five-page Streamlit UI for Invoice Checking Assistant using AI."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import pymupdf
import streamlit as st

from checks import compute_file_hash, evaluate_invoice
from config import (
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    APP_TITLE,
    DB_PATH,
    DEFAULT_CLERK_ID,
    MAX_UPLOAD_BYTES,
    MAX_UPLOAD_MB,
    SAMPLES_DIR,
    check_tesseract_status,
    get_gemini_api_key,
    get_gemini_model,
)
from db import (
    ConcurrencyError,
    export_invoices_csv,
    get_dashboard_metrics,
    get_invoice,
    init_db,
    list_audit_logs,
    list_invoices,
    save_invoice_record,
)
from extract import extract_invoice
from schema import (
    CheckResult,
    ClerkDecision,
    InvoiceData,
    LineItem,
    StoredInvoiceRecord,
    TriageStatus,
)

PAGES = [
    "Dashboard",
    "Upload Invoice",
    "Invoice Review",
    "Invoice History",
    "Audit History",
]


def validate_uploaded_file(file_name: str, file_bytes: bytes) -> tuple[bool, str, str]:
    """Validate file extension, size limit, and magic bytes."""
    ext = Path(file_name).suffix.lower().lstrip(".")
    if ext not in ALLOWED_EXTENSIONS:
        return (
            False,
            "",
            f"Unsupported file type '.{ext or 'unknown'}'. Upload a PDF, JPG, or PNG invoice.",
        )

    if not file_bytes:
        return False, "", "The uploaded file is empty (0 bytes)."

    if len(file_bytes) > MAX_UPLOAD_BYTES:
        size_mb = len(file_bytes) / (1024 * 1024)
        return (
            False,
            "",
            f"File size ({size_mb:.2f} MB) exceeds the {MAX_UPLOAD_MB} MB upload limit.",
        )

    if ext == "pdf" and not file_bytes.startswith(b"%PDF-"):
        return False, "", "File does not look like a valid PDF (missing %PDF- header)."

    if ext in {"jpg", "jpeg"} and not file_bytes.startswith(b"\xff\xd8\xff"):
        return False, "", "File does not look like a valid JPEG image."

    if ext == "png" and not file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return False, "", "File does not look like a valid PNG image."

    return True, ALLOWED_MIME_TYPES[ext], ""


@st.cache_data(show_spinner=False)
def render_pdf_pages(file_bytes: bytes, file_hash: str) -> list[bytes]:
    """Render every page of a PDF as PNG bytes using PyMuPDF for side-by-side preview."""
    del file_hash
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    rendered: list[bytes] = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=180)
            rendered.append(pix.tobytes("png"))
    finally:
        doc.close()
    return rendered


def _dec_to_str(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    return f"{value:.2f}"


def _parse_optional_decimal(raw: str, label: str) -> tuple[Optional[Decimal], Optional[str]]:
    text = raw.strip()
    if not text:
        return None, None
    cleaned = text.replace(",", "")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None, f"{label} ('{text}') is not a valid decimal number."
    if not dec.is_finite():
        return None, f"{label} ('{text}') must be a finite number."
    return dec, None


def _coerce_cell_decimal(val: object) -> Optional[Decimal]:
    if val is None or val == "":
        return None
    if isinstance(val, Decimal):
        return val if val.is_finite() else None
    if isinstance(val, (int, float)):
        if val != val:  # NaN
            return None
        return Decimal(str(val))
    text = str(val).strip().replace(",", "")
    if not text:
        return None
    try:
        dec = Decimal(text)
        return dec if dec.is_finite() else None
    except InvalidOperation:
        return None


def _clean_text(raw: str) -> Optional[str]:
    stripped = raw.strip()
    return stripped if stripped else None


def _items_to_rows(items: list[LineItem]) -> list[dict[str, object]]:
    return [
        {
            "description": item.description or "",
            "quantity": float(item.quantity) if item.quantity is not None else None,
            "unit_price": float(item.unit_price) if item.unit_price is not None else None,
            "tax_rate": float(item.tax_rate) if item.tax_rate is not None else None,
            "tax_amount": float(item.tax_amount) if item.tax_amount is not None else None,
            "line_total": float(item.line_total) if item.line_total is not None else None,
        }
        for item in items
    ]


def _rows_to_items(rows: list[dict[str, object]]) -> list[LineItem]:
    items: list[LineItem] = []
    for row in rows:
        desc = str(row.get("description") or "").strip() or None
        qty = _coerce_cell_decimal(row.get("quantity"))
        price = _coerce_cell_decimal(row.get("unit_price"))
        tax_rate = _coerce_cell_decimal(row.get("tax_rate"))
        tax_amt = _coerce_cell_decimal(row.get("tax_amount"))
        line_total = _coerce_cell_decimal(row.get("line_total"))
        if (
            desc is None
            and qty is None
            and price is None
            and tax_rate is None
            and tax_amt is None
            and line_total is None
        ):
            continue
        items.append(
            LineItem(
                description=desc,
                quantity=qty,
                unit_price=price,
                tax_rate=tax_rate,
                tax_amount=tax_amt,
                line_total=line_total,
            )
        )
    return items


def _init_session_state() -> None:
    defaults = {
        "active_page": "Dashboard",
        "clerk_id": DEFAULT_CLERK_ID,
        "current_file_name": None,
        "current_file_bytes": None,
        "current_file_hash": None,
        "current_mime_type": None,
        "current_raw_text": "",
        "current_extraction_method": "",
        "current_ocr_used": False,
        "extracted_invoice": None,
        "edited_invoice": None,
        "extraction_error": None,
        "model_name": None,
        "check_result": None,
        "saved_invoice_id": None,
        "saved_version": None,
        "review_notice": None,
        "editor_version": 0,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _process_uploaded_document(file_name: str, file_bytes: bytes, mime_type: str) -> None:
    """Run PyMuPDF/Tesseract OCR + Gemini extraction + deterministic checks."""
    file_hash = compute_file_hash(file_bytes)
    Path("uploads").mkdir(exist_ok=True)
    (Path("uploads") / file_hash).write_bytes(file_bytes)
    with st.spinner("Extracting text (PyMuPDF / Tesseract OCR) and validating with Gemini..."):
        extraction = extract_invoice(file_bytes, mime_type)

    existing = _active_records()
    extraction_err = None if extraction.success else (extraction.error or "Extraction failed.")
    check_result = evaluate_invoice(
        extraction.invoice,
        file_hash=file_hash,
        existing_records=existing,
        extraction_error=extraction_err,
        raw_text=extraction.raw_text,
        extraction_method=extraction.extraction_method,
    )

    st.session_state["current_file_name"] = file_name
    st.session_state["current_file_bytes"] = file_bytes
    st.session_state["current_file_hash"] = file_hash
    st.session_state["current_mime_type"] = mime_type
    st.session_state["current_raw_text"] = extraction.raw_text
    st.session_state["current_extraction_method"] = extraction.extraction_method
    st.session_state["current_ocr_used"] = extraction.ocr_used
    st.session_state["extracted_invoice"] = extraction.invoice
    st.session_state["edited_invoice"] = extraction.invoice.model_copy(deep=True)
    st.session_state["extraction_error"] = extraction_err
    st.session_state["model_name"] = extraction.model_name
    st.session_state["check_result"] = check_result
    st.session_state["saved_invoice_id"] = None
    st.session_state["saved_version"] = None
    st.session_state["review_notice"] = None
    st.session_state["editor_version"] += 1


def _load_saved_record_into_review(record: StoredInvoiceRecord) -> None:
    """Open a previously saved SQLite invoice record in the Invoice Review page."""
    check_result = evaluate_invoice(
        record.final_invoice,
        file_hash=record.file_hash,
        existing_records=_active_records(),
        extraction_error=record.extraction_error,
        raw_text=record.raw_text,
        extraction_method=record.extraction_method,
        exclude_invoice_id=record.id,
    )
    st.session_state["current_file_name"] = record.file_name
    stored = Path("uploads") / record.file_hash
    st.session_state["current_file_bytes"] = stored.read_bytes() if stored.exists() else None
    st.session_state["current_file_hash"] = record.file_hash
    st.session_state["current_mime_type"] = record.mime_type
    st.session_state["current_raw_text"] = record.raw_text
    st.session_state["current_extraction_method"] = record.extraction_method
    st.session_state["current_ocr_used"] = record.ocr_used
    st.session_state["extracted_invoice"] = record.extracted_invoice
    st.session_state["edited_invoice"] = record.final_invoice.model_copy(deep=True)
    st.session_state["extraction_error"] = record.extraction_error
    st.session_state["model_name"] = record.model_name
    st.session_state["check_result"] = check_result
    st.session_state["saved_invoice_id"] = record.id
    st.session_state["saved_version"] = record.version
    st.session_state["review_notice"] = (
        f"Loaded saved invoice #{record.id} (decision: {record.decision}, version: {record.version})."
    )
    st.session_state["editor_version"] += 1
    st.session_state["active_page"] = "Invoice Review"


def _active_records():
    return [r for r in list_invoices(DB_PATH)
            if getattr(r.decision, "value", r.decision) == "APPROVED"]


def _render_status_banner(check_result: CheckResult) -> None:
    status = check_result.status
    if status == TriageStatus.LIKELY_DUPLICATE:
        st.error(
            "**STATUS: LIKELY DUPLICATE** — Confirmed or suspicious match found in SQLite. "
            "Human review and a typed reason are mandatory before approval."
        )
    elif status == TriageStatus.NEEDS_REVIEW:
        
        st.warning(
            "**STATUS: NEEDS REVIEW** — Missing fields, date issues, math mismatches, or OCR/AI errors detected. "
            "Human verification and a typed reason are mandatory before approval."
       )
    else:
        st.success(
            "**STATUS: READY FOR APPROVAL** — All mandatory fields and deterministic checks passed. "
            "Explicit clerk approval is still required (never auto-approved or paid)."
        )

    if check_result.reasons:
        st.markdown("**Validation & Duplicate Findings:**")
        for reason in check_result.reasons:
            st.markdown(f"- `{reason.code}` — {reason.message}")
    else:
        st.caption("No issues flagged by automated validation.")


def _render_document_preview(
    file_bytes: Optional[bytes],
    file_name: Optional[str],
    file_hash: Optional[str],
    mime_type: Optional[str],
    raw_text: str,
) -> None:
    st.markdown("#### Original Document & Extracted Text")
    st.caption(
        f"File: `{file_name or 'N/A'}` | Hash: `{(file_hash or '')[:12]}...` | "
        f"Method: `{st.session_state.get('current_extraction_method') or 'N/A'}` | "
        f"Model: `{st.session_state.get('model_name') or get_gemini_model()}`"
    )

    if file_bytes:
        if mime_type == "application/pdf":
            try:
                pages = render_pdf_pages(file_bytes, file_hash or "")
                for idx, page_png in enumerate(pages, start=1):
                    st.image(
                        page_png,
                        caption=f"Page {idx} of {len(pages)}",
                        width="stretch",
                    )
            except Exception as exc:
                st.error(f"Could not render PDF preview: {exc}")
        else:
            try:
                st.image(file_bytes, caption=file_name, width="stretch")
            except Exception as exc:
                st.error(f"Could not render image preview: {exc}")
    else:
        st.info(
            "Loaded from SQLite history (raw binary file is not stored in SQLite). "
            "Preserved extracted text is shown below."
        )

    with st.expander("Original Extracted Text (PyMuPDF / OCR)", expanded=not bool(file_bytes)):
        if raw_text:
            st.text_area(
                "Preserved text",
                value=raw_text,
                height=240,
                disabled=True,
                label_visibility="collapsed",
            )
        else:
            st.caption("No text was extracted from this document.")


def _render_dashboard_page() -> None:
    st.subheader("1. Accounts Payable Dashboard")
    metrics = get_dashboard_metrics(DB_PATH)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Invoices", metrics["total"])
    c2.metric("Ready for Approval", metrics["ready_for_approval"])
    c3.metric("Attention", metrics["needs_review"])
    c4.metric("Likely Duplicates", metrics["likely_duplicate"])

    d1, d2 = st.columns(2)
    d1.metric("Approved", metrics["approved"])
    d2.metric("Rejected", metrics["rejected"])

    st.divider()
    st.markdown("#### Recently Processed Invoices")
    records = list_invoices(DB_PATH)[:10]
    if not records:
        st.info("No invoices saved yet. Go to **Upload Invoice** to process your first supplier invoice.")
        if st.button("Upload an Invoice", type="primary"):
            st.session_state["active_page"] = "Upload Invoice"
            st.rerun()
        return

    rows = []
    for rec in records:
        inv = rec.final_invoice
        rows.append(
            {
                "ID": rec.id,
                "File": rec.file_name,
                "Vendor": inv.vendor_name or "",
                "Invoice #": inv.invoice_number or "",
                "Date": inv.invoice_date or "",
                "Total": f"{inv.currency or ''} {inv.grand_total:.2f}".strip()
                if inv.grand_total is not None
                else "",
                "Status": rec.status,
                "Decision": rec.decision,
                "Updated (UTC)": rec.updated_at,
            }
        )
    st.dataframe(rows, width="stretch", hide_index=True)

    selected_id = st.selectbox(
        "Open recent invoice in Review",
        options=[r.id for r in records],
        format_func=lambda rid: f"#{rid}",
        key="dash_open_id",
    )
    if st.button("Review Selected Invoice"):
        target = get_invoice(selected_id, DB_PATH)
        if target:
            _load_saved_record_into_review(target)
            st.rerun()


def _render_upload_page() -> None:
    st.subheader("2. Upload Invoice")
    st.info(
        f"Upload a supplier invoice (`PDF`, `JPG`, or `PNG`, max {MAX_UPLOAD_MB} MB). "
        "Digital PDFs are parsed with PyMuPDF; scanned PDFs and images use Tesseract OCR; "
        "Gemini extracts structured JSON for human review. No payment is ever triggered."
    )

    uploaded = st.file_uploader(
        "Choose an invoice PDF or image",
        type=sorted(ALLOWED_EXTENSIONS),
        help=f"Accepted: PDF, JPG, PNG (max {MAX_UPLOAD_MB} MB).",
    )

    if uploaded is not None:
        raw_bytes = uploaded.getvalue()
        valid, mime_type, error_msg = validate_uploaded_file(uploaded.name, raw_bytes)
        if not valid:
            st.error(error_msg)
        else:
            file_hash = compute_file_hash(raw_bytes)
            existing_same_hash = [
                r for r in _active_records() if r.file_hash == file_hash
            ]
            if existing_same_hash:
                st.warning(
                    f"Notice: An identical file hash already exists in SQLite (Record #{existing_same_hash[0].id}, "
                    f"decision: {existing_same_hash[0].decision}). Submitting will flag it as a duplicate for review."
                )

            st.caption(
                f"Selected: **{uploaded.name}** ({len(raw_bytes) / 1024:.1f} KB, `{mime_type}`)"
            )
            if st.button("Extract & Check Invoice", type="primary"):
                _process_uploaded_document(uploaded.name, raw_bytes, mime_type)
                st.rerun()

    sample_files = sorted(
        p for p in SAMPLES_DIR.glob("*") if p.suffix.lower().lstrip(".") in ALLOWED_EXTENSIONS
    )
    if sample_files:
        with st.expander("Or load a synthetic sample invoice from samples/"):
            chosen_sample = st.selectbox(
                "Sample invoice",
                options=sample_files,
                format_func=lambda p: p.name,
            )
            if st.button("Extract & Check Selected Sample"):
                sample_bytes = chosen_sample.read_bytes()
                valid, mime_type, error_msg = validate_uploaded_file(
                    chosen_sample.name, sample_bytes
                )
                if not valid:
                    st.error(error_msg)
                else:
                    _process_uploaded_document(chosen_sample.name, sample_bytes, mime_type)
                    st.rerun()

    # Show extracted preview right on the Upload page after processing
    if st.session_state.get("edited_invoice") is not None and st.session_state.get("current_file_bytes"):
        st.divider()
        check_result: CheckResult = st.session_state["check_result"]
        _render_status_banner(check_result)

        if st.button("Open in Invoice Review", type="primary"):
            st.session_state["active_page"] = "Invoice Review"
            st.rerun()

        col_prev, col_det = st.columns(2, gap="large")
        with col_prev:
            _render_document_preview(
                st.session_state.get("current_file_bytes"),
                st.session_state.get("current_file_name"),
                st.session_state.get("current_file_hash"),
                st.session_state.get("current_mime_type"),
                st.session_state.get("current_raw_text", ""),
            )
        with col_det:
            inv: InvoiceData = st.session_state["edited_invoice"]
            st.markdown("#### Extracted Invoice Summary")
            for label, value in [
                ("Vendor", inv.vendor_name),
                ("Invoice number", inv.invoice_number),
                ("Invoice date", inv.invoice_date),
                ("Due date", inv.due_date),
                ("Currency", inv.currency),
                ("Subtotal", _dec_to_str(inv.subtotal)),
                ("Tax", _dec_to_str(inv.tax_amount)),
                ("Grand total", _dec_to_str(inv.grand_total)),
            ]:
                st.write(f"**{label}:** {value or 'Not found'}")
            st.dataframe(
                [{"Description": i.description,
                  "Qty": _dec_to_str(i.quantity),
                  "Unit price": _dec_to_str(i.unit_price),
                  "Amount": _dec_to_str(i.line_total)} for i in inv.items],
                hide_index=True, width="stretch",
            )


def _render_review_page() -> None:
    st.subheader("3. Invoice Review")

    file_bytes: Optional[bytes] = st.session_state.get("current_file_bytes")
    file_name: Optional[str] = st.session_state.get("current_file_name")
    file_hash: Optional[str] = st.session_state.get("current_file_hash")
    mime_type: Optional[str] = st.session_state.get("current_mime_type")
    raw_text: str = st.session_state.get("current_raw_text", "")
    extracted: Optional[InvoiceData] = st.session_state.get("extracted_invoice")
    edited: Optional[InvoiceData] = st.session_state.get("edited_invoice")
    check_result: Optional[CheckResult] = st.session_state.get("check_result")

    if not edited or not extracted or not check_result:
        st.info("No invoice is loaded for review. Upload an invoice or open one from History.")
        return

    if st.session_state.get("review_notice"):
        st.success(st.session_state["review_notice"])

    _render_status_banner(check_result)
    st.divider()

    col_doc, col_form = st.columns([1.0, 1.2], gap="large")

    with col_doc:
        _render_document_preview(file_bytes, file_name, file_hash, mime_type, raw_text)

    with col_form:
        st.markdown("#### Editable Invoice Details")
        saved_id = st.session_state.get("saved_invoice_id")
        record = get_invoice(saved_id, DB_PATH) if saved_id else None
        decision = str(getattr(record.decision, "value", record.decision)) if record else ""
        if decision in ("APPROVED", "REJECTED"):
            (st.success if decision == "APPROVED" else st.error)(f"{decision}: view only. Reason: {record.decision_reason}")
            for label, value in [
                ("Vendor", edited.vendor_name),
                ("Invoice number", edited.invoice_number),
                ("Invoice date", edited.invoice_date),
                ("Grand total", _dec_to_str(edited.grand_total)),
            ]:
                st.write(f"**{label}:** {value or 'Not found'}")
            st.dataframe(_items_to_rows(edited.items), hide_index=True, width="stretch")
            return

        ver = st.session_state["editor_version"]

        c1, c2 = st.columns(2)
        with c1:
            vendor_name_val = st.text_input(
                "Vendor Name", value=edited.vendor_name or "", key=f"vendor_name_{ver}"
            )
            vendor_tax_val = st.text_input(
                "Vendor Tax ID", value=edited.vendor_tax_id or "", key=f"vendor_tax_{ver}"
            )
            vendor_addr_val = st.text_input(
                "Vendor Address", value=edited.vendor_address or "", key=f"vendor_addr_{ver}"
            )
            currency_val = st.text_input(
                "Currency", value=edited.currency or "", key=f"currency_{ver}"
            )
        with c2:
            inv_num_val = st.text_input(
                "Invoice Number", value=edited.invoice_number or "", key=f"inv_num_{ver}"
            )
            po_num_val = st.text_input(
                "PO Number", value=edited.po_number or "", key=f"po_num_{ver}"
            )
            inv_date_val = st.text_input(
                "Invoice Date", value=edited.invoice_date or "", key=f"inv_date_{ver}"
            )
            due_date_val = st.text_input(
                "Due Date", value=edited.due_date or "", key=f"due_date_{ver}"
            )

        st.markdown("**Editable Line Items**")
        edited_rows = st.data_editor(
            _items_to_rows(edited.items),
            num_rows="dynamic",
            width="stretch",
            key=f"items_editor_{ver}",
            column_config={
                "description": st.column_config.TextColumn("Description", width="large"),
                "quantity": st.column_config.NumberColumn("Qty", step=1.0, format="%.2f"),
                "unit_price": st.column_config.NumberColumn("Unit Price", step=0.01, format="%.2f"),
                "tax_rate": st.column_config.NumberColumn("Tax %", step=0.5, format="%.2f"),
                "tax_amount": st.column_config.NumberColumn("Line Tax", step=0.01, format="%.2f"),
                "line_total": st.column_config.NumberColumn("Line Total", step=0.01, format="%.2f"),
            },
        )

        f1, f2, f3 = st.columns(3)
        with f1:
            tax_rate_raw = st.text_input(
                "Tax Rate (%)", value=_dec_to_str(edited.tax_rate), key=f"tax_rate_{ver}"
            )
            subtotal_raw = st.text_input(
                "Subtotal", value=_dec_to_str(edited.subtotal), key=f"subtotal_{ver}"
            )
        with f2:
            tax_amt_raw = st.text_input(
                "Tax Amount", value=_dec_to_str(edited.tax_amount), key=f"tax_amt_{ver}"
            )
            discount_raw = st.text_input(
                "Discount", value=_dec_to_str(edited.discount), key=f"discount_{ver}"
            )
        with f3:
            other_raw = st.text_input(
                "Other Charges", value=_dec_to_str(edited.other_charges), key=f"other_{ver}"
            )
            total_raw = st.text_input(
                "Grand Total", value=_dec_to_str(edited.grand_total), key=f"total_{ver}"
            )

        decision_reason = st.text_area(
            "Reason (required)",
            placeholder="Why are you approving, rejecting?",
            key=f"decision_reason_{ver}",
        )

        def _build_edited_invoice() -> tuple[Optional[InvoiceData], list[str]]:
            errors: list[str] = []
            parsed: dict[str, Optional[Decimal]] = {}
            for key, raw, label in [
                ("tax_rate", tax_rate_raw, "Tax Rate"),
                ("subtotal", subtotal_raw, "Subtotal"),
                ("tax_amount", tax_amt_raw, "Tax Amount"),
                ("discount", discount_raw, "Discount"),
                ("other_charges", other_raw, "Other Charges"),
                ("grand_total", total_raw, "Grand Total"),
            ]:
                val, err = _parse_optional_decimal(raw, label)
                if err:
                    errors.append(err)
                parsed[key] = val

            if errors:
                return None, errors

            rows_list = (
                edited_rows.to_dict("records")
                if hasattr(edited_rows, "to_dict")
                else list(edited_rows)
            )
            inv = InvoiceData(
                vendor_name=_clean_text(vendor_name_val),
                vendor_address=_clean_text(vendor_addr_val),
                vendor_tax_id=_clean_text(vendor_tax_val),
                invoice_number=_clean_text(inv_num_val),
                invoice_date=_clean_text(inv_date_val),
                due_date=_clean_text(due_date_val),
                po_number=_clean_text(po_num_val),
                currency=_clean_text(currency_val),
                items=_rows_to_items(rows_list),
                tax_rate=parsed["tax_rate"],
                subtotal=parsed["subtotal"],
                tax_amount=parsed["tax_amount"],
                discount=parsed["discount"],
                other_charges=parsed["other_charges"],
                grand_total=parsed["grand_total"],
            )
            return inv, []

        b1, b3, b4 = st.columns(3)
        recheck_clicked = b1.button("Re-check", width="stretch")
        draft_clicked = False
        blocked = check_result.status == TriageStatus.LIKELY_DUPLICATE or any(
            r.code == "TOTAL_MISMATCH" for r in check_result.reasons
        )
        approve_clicked = b3.button(
            "Approve", type="primary", width="stretch", disabled=blocked
        )
        if blocked:
            st.caption("Approval blocked: duplicate or wrong total. Reject, or fix a misread and Re-check.")
        reject_clicked = b4.button("Reject", width="stretch")

        if recheck_clicked or draft_clicked or approve_clicked or reject_clicked:
            current_inv, parse_errors = _build_edited_invoice()
            if parse_errors or current_inv is None:
                for msg in parse_errors:
                    st.error(msg)
                return

            existing = _active_records()
            fresh_check = evaluate_invoice(
                current_inv,
                file_hash=file_hash,
                existing_records=existing,
                extraction_error=st.session_state.get("extraction_error"),
                raw_text=raw_text,
                extraction_method=st.session_state.get("current_extraction_method", ""),
                exclude_invoice_id=st.session_state.get("saved_invoice_id"),
            )
            st.session_state["edited_invoice"] = current_inv
            st.session_state["check_result"] = fresh_check

            if recheck_clicked:
                st.session_state["review_notice"] = (
                    f"Re-checked invoice. Current status: {fresh_check.status.value}."
                )
                st.rerun()

            if approve_clicked and (
                fresh_check.status == TriageStatus.LIKELY_DUPLICATE
                or any(r.code == "TOTAL_MISMATCH" for r in fresh_check.reasons)
            ):
                st.error("Cannot approve a duplicate or a wrong total.")
                return

            if approve_clicked and fresh_check.requires_approval_reason and not decision_reason.strip():
                st.error(
                    f"Cannot approve: status is {fresh_check.status.value}. "
                    "Please enter a typed reason explaining the override or verification."
                )
                return

            if (approve_clicked or reject_clicked or draft_clicked) and not decision_reason.strip():
                st.error("Please write a reason first.")
                return

            target_decision = (
                ClerkDecision.APPROVED
                if approve_clicked
                else (ClerkDecision.REJECTED if reject_clicked else ClerkDecision.PENDING)
            )
            clerk_id = (st.session_state.get("clerk_id") or DEFAULT_CLERK_ID).strip() or DEFAULT_CLERK_ID

            try:
                saved = save_invoice_record(
                    file_name=file_name or "unknown",
                    file_hash=file_hash or "",
                    mime_type=mime_type or "application/octet-stream",
                    extracted=extracted,
                    final=current_inv,
                    status=fresh_check.status.value,
                    reasons=fresh_check.reasons,
                    decision=target_decision,
                    decision_reason=decision_reason.strip() or None,
                    clerk_id=clerk_id,
                    raw_text=raw_text,
                    extraction_method=st.session_state.get("current_extraction_method", ""),
                    ocr_used=bool(st.session_state.get("current_ocr_used", False)),
                    extraction_error=st.session_state.get("extraction_error"),
                    model_name=st.session_state.get("model_name"),
                    invoice_id=st.session_state.get("saved_invoice_id"),
                    expected_version=st.session_state.get("saved_version"),
                    db_path=DB_PATH,
                )
            except ConcurrencyError as exc:
                st.error(str(exc))
                return

            st.session_state["saved_invoice_id"] = saved.id
            st.session_state["saved_version"] = saved.version
            st.session_state["review_notice"] = (
                f"Invoice #{saved.id} {'approved' if approve_clicked else 'rejected' if reject_clicked else 'kept pending'}. Reason: {decision_reason.strip()}"
            )
            st.rerun()


def _render_history_page() -> None:
    st.subheader("4. Invoice History")

    f1, f2 = st.columns([2, 1])
    search_query = f1.text_input(
        "Search invoices",
        placeholder="Search by vendor, tax ID, invoice #, PO #, or file name...",
    )
    status_filter = f2.selectbox(
        "Filter by status",
        options=[
            "ALL",
            TriageStatus.READY_FOR_APPROVAL.value,
            TriageStatus.NEEDS_REVIEW.value,
            TriageStatus.LIKELY_DUPLICATE.value,
        ],
    )

    records = list_invoices(
        DB_PATH,
        status_filter=status_filter,
        search_query=search_query,
    )

    if not records:
        st.info("No matching invoices found.")
        return

    st.download_button(
        "Download Filtered History CSV",
        data=export_invoices_csv(records),
        file_name="invoice_checking_history.csv",
        mime="text/csv",
    )

    rows = []
    for rec in records:
        inv = rec.final_invoice
        rows.append(
            {
                "ID": rec.id,
                "File": rec.file_name,
                "Vendor": inv.vendor_name or "",
                "Tax ID": inv.vendor_tax_id or "",
                "Invoice #": inv.invoice_number or "",
                "PO #": inv.po_number or "",
                "Invoice Date": inv.invoice_date or "",
                "Grand Total": f"{inv.currency or ''} {inv.grand_total:.2f}".strip()
                if inv.grand_total is not None
                else "",
                "Status": rec.status,
                "Decision": rec.decision,
                "Decided By": rec.decided_by or "",
                "Version": rec.version,
                "Updated (UTC)": rec.updated_at,
            }
        )
    st.dataframe(rows, width="stretch", hide_index=True)

    st.markdown("#### Inspect Invoice Details")
    selected_id = st.selectbox(
        "Select invoice ID",
        options=[r.id for r in records],
        format_func=lambda rid: f"#{rid}",
    )
    rec = next((r for r in records if r.id == selected_id), None)
    if rec is not None:
        inv = rec.final_invoice
        with st.expander(f"Record #{rec.id} — {rec.file_name}", expanded=True):
            st.write(
                f"**Status:** {rec.status} | **Decision:** {rec.decision} "
                f"| **By:** {rec.decided_by or 'N/A'} | **Version:** {rec.version}"
            )
            if rec.decision_reason:
                st.write(f"**Decision Reason:** {rec.decision_reason}")
            if rec.extraction_error:
                st.error(f"**Extraction Error:** {rec.extraction_error}")

            st.write("**Validation Findings:**")
            if rec.reasons:
                for reason in rec.reasons:
                    st.markdown(f"- `{reason.code}` — {reason.message}")
            else:
                st.caption("None")

            st.write("**Line Items:**")
            if inv.items:
                st.dataframe(_items_to_rows(inv.items), width="stretch", hide_index=True)
            else:
                st.caption("No line items.")

            if st.button("Open in Invoice Review", key=f"hist_open_{rec.id}"):
                _load_saved_record_into_review(rec)
                st.rerun()


def _render_audit_history_page() -> None:
    st.subheader("5. Audit History")

    all_logs = list_audit_logs(db_path=DB_PATH)
    if not all_logs:
        st.info("No audit history events recorded yet.")
        return

    c1, c2 = st.columns(2)
    invoice_ids = sorted({log.invoice_id for log in all_logs}, reverse=True)
    selected_inv = c1.selectbox(
        "Filter by Invoice ID",
        options=["ALL", *invoice_ids],
        format_func=lambda v: "All Invoices" if v == "ALL" else f"Invoice #{v}",
    )
    clerk_filter = c2.text_input("Filter by Clerk Identifier", placeholder="e.g. clerk-1")

    filtered = all_logs
    if selected_inv != "ALL":
        filtered = [log for log in filtered if log.invoice_id == selected_inv]
    if clerk_filter.strip():
        needle = clerk_filter.strip().lower()
        filtered = [log for log in filtered if needle in log.clerk_id.lower()]

    rows = [
        {
            "Log ID": log.id,
            "Invoice ID": log.invoice_id,
            "Clerk": log.clerk_id,
            "Action": log.action,
            "Field": log.field_name or "",
            "Previous Value": log.previous_value or "",
            "Updated Value": log.updated_value or "",
            "Note": log.note or "",
            "Timestamp (UTC)": log.created_at,
        }
        for log in filtered
    ]
    st.dataframe(rows, width="stretch", hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="🧾",
        layout="wide",
    )
    init_db(DB_PATH)
    _init_session_state()

    with st.sidebar:
        st.title(APP_TITLE)
        st.caption("City Council Accounts Payable Triage Prototype")

        current_idx = PAGES.index(st.session_state["active_page"])
        selected_page = st.radio("Navigation", options=PAGES, index=current_idx)
        if selected_page != st.session_state["active_page"]:
            st.session_state["active_page"] = selected_page
            st.rerun()

        st.divider()
        st.text_input("Your name", key="clerk_id", help="Recorded in SQLite audit logs.")

        api_ready = bool(get_gemini_api_key())
        st.caption(
            f"Gemini Model: `{get_gemini_model()}` ({'API key detected' if api_ready else 'API key missing'})"
        )

        tess_ok, tess_msg = check_tesseract_status()
        if tess_ok:
            st.caption(f"OCR: {tess_msg}")
        else:
            st.warning(f"OCR Notice: {tess_msg}")

        st.caption("Limit: Demo data only. SQLite resets on ephemeral hosting. Never initiates payments.")

    page = st.session_state["active_page"]
    if page == "Dashboard":
        _render_dashboard_page()
    elif page == "Upload Invoice":
        _render_upload_page()
    elif page == "Invoice Review":
        _render_review_page()
    elif page == "Invoice History":
        _render_history_page()
    else:
        _render_audit_history_page()


if __name__ == "__main__":
    main()
