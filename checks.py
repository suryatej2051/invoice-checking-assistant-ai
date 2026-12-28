"""Deterministic validation, Decimal financial checks, date checks, and exact/fuzzy duplicate detection."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from rapidfuzz import fuzz

from config import (
    ARITHMETIC_TOLERANCE,
    FUZZY_INVOICE_NUMBER_THRESHOLD,
    FUZZY_VENDOR_THRESHOLD,
)
from schema import (
    CheckReason,
    CheckResult,
    DuplicateMatch,
    InvoiceData,
    StoredInvoiceRecord,
    TriageStatus,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
TWO_PLACES = Decimal("0.01")

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%m/%d/%Y",
)

TOP_LEVEL_FIELDS = (
    "vendor_name",
    "vendor_address",
    "vendor_tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "po_number",
    "currency",
    "tax_rate",
    "subtotal",
    "tax_amount",
    "discount",
    "other_charges",
    "grand_total",
)


def compute_file_hash(file_bytes: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of raw uploaded file bytes."""
    return hashlib.sha256(file_bytes).hexdigest()


def normalize_vendor(vendor_name: Optional[str]) -> str:
    """Normalize a vendor name for duplicate comparison."""
    if not vendor_name:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", vendor_name.lower()).strip()


def normalize_tax_id(tax_id: Optional[str]) -> str:
    """Normalize a vendor VAT/GST/TIN tax ID by removing spaces/symbols and lowercasing."""
    if not tax_id:
        return ""
    return re.sub(r"[^a-z0-9]", "", tax_id.lower())


def normalize_invoice_number(invoice_number: Optional[str]) -> str:
    """Normalize invoice number ignoring case, spaces, symbols, and leading zeros."""
    if not invoice_number:
        return ""
    stripped_zeros = re.sub(r"(?<!\d)0+(?=\d)", "", invoice_number.lower())
    return re.sub(r"[^a-z0-9]", "", stripped_zeros)


def parse_invoice_date(value: Optional[str]) -> Optional[date]:
    """Parse an invoice date string across common international formats, or return None."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _is_blank(value: Optional[str]) -> bool:
    return value is None or not value.strip()


def _q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def check_required_and_format(invoice: InvoiceData) -> list[CheckReason]:
    """Check mandatory fields (vendor, invoice number, invoice date, total) plus date/item sanity."""
    reasons: list[CheckReason] = []

    if _is_blank(invoice.vendor_name):
        reasons.append(
            CheckReason(
                code="MISSING_VENDOR",
                severity="review",
                message="Vendor name is missing or unreadable.",
            )
        )

    if _is_blank(invoice.invoice_number):
        reasons.append(
            CheckReason(
                code="MISSING_INVOICE_NUMBER",
                severity="review",
                message="Invoice number is missing or unreadable.",
            )
        )

    if _is_blank(invoice.invoice_date):
        reasons.append(
            CheckReason(
                code="MISSING_INVOICE_DATE",
                severity="review",
                message="Invoice date is missing or unreadable.",
            )
        )
    elif parse_invoice_date(invoice.invoice_date) is None:
        reasons.append(
            CheckReason(
                code="INVALID_INVOICE_DATE",
                severity="review",
                message=f"Invoice date '{invoice.invoice_date}' could not be parsed as a valid date.",
            )
        )

    # Due date is optional on some invoices ("Due on receipt"); only flag if present & invalid.
    if not _is_blank(invoice.due_date) and parse_invoice_date(invoice.due_date) is None:
        reasons.append(
            CheckReason(
                code="INVALID_DUE_DATE",
                severity="review",
                message=f"Due date '{invoice.due_date}' could not be parsed as a valid date.",
            )
        )

    if invoice.grand_total is None:
        reasons.append(
            CheckReason(
                code="MISSING_TOTAL",
                severity="review",
                message="Grand total is missing or unreadable.",
            )
        )

    if not invoice.items:
        reasons.append(
            CheckReason(
                code="MISSING_LINE_ITEMS",
                severity="review",
                message="No line items were extracted from the invoice.",
            )
        )
    else:
        for idx, item in enumerate(invoice.items, start=1):
            missing_parts = []
            if _is_blank(item.description):
                missing_parts.append("description")
            if item.quantity is None:
                missing_parts.append("quantity")
            if item.unit_price is None:
                missing_parts.append("unit price")
            if item.line_total is None:
                missing_parts.append("line total")
            if missing_parts:
                reasons.append(
                    CheckReason(
                        code="INCOMPLETE_LINE_ITEM",
                        severity="review",
                        message=f"Line item {idx} is missing: {', '.join(missing_parts)}.",
                    )
                )

    return reasons


def check_dates(invoice: InvoiceData, today: Optional[date] = None) -> list[CheckReason]:
    """Flag future invoice dates and due dates earlier than the invoice date."""
    reasons: list[CheckReason] = []
    ref_today = today or date.today()

    inv_date = parse_invoice_date(invoice.invoice_date)
    due_date = parse_invoice_date(invoice.due_date)

    if inv_date is not None and inv_date > ref_today:
        reasons.append(
            CheckReason(
                code="FUTURE_INVOICE_DATE",
                severity="review",
                message=f"Invoice date ({inv_date.isoformat()}) is in the future (today is {ref_today.isoformat()}).",
            )
        )

    if inv_date is not None and due_date is not None and due_date < inv_date:
        reasons.append(
            CheckReason(
                code="DUE_BEFORE_INVOICE_DATE",
                severity="review",
                message=f"Due date ({due_date.isoformat()}) is earlier than invoice date ({inv_date.isoformat()}).",
            )
        )

    return reasons


def check_financials(
    invoice: InvoiceData, tolerance: Decimal = ARITHMETIC_TOLERANCE
) -> list[CheckReason]:
    """Verify line-item math, tax structures, subtotal, and grand total using Decimal."""
    reasons: list[CheckReason] = []
    tol = Decimal(str(tolerance))

    for idx, item in enumerate(invoice.items, start=1):
        if item.quantity is not None and item.quantity < ZERO:
            reasons.append(
                CheckReason(
                    code="NEGATIVE_LINE_VALUE",
                    severity="review",
                    message=f"Line item {idx} has a negative quantity ({item.quantity}).",
                )
            )
        if item.unit_price is not None and item.unit_price < ZERO:
            reasons.append(
                CheckReason(
                    code="NEGATIVE_LINE_VALUE",
                    severity="review",
                    message=f"Line item {idx} has a negative unit price ({item.unit_price}).",
                )
            )
        if item.line_total is not None and item.line_total < ZERO:
            reasons.append(
                CheckReason(
                    code="NEGATIVE_LINE_VALUE",
                    severity="review",
                    message=f"Line item {idx} has a negative line total ({item.line_total}).",
                )
            )

        if item.quantity is not None and item.unit_price is not None:
            net_expected = _q2(item.quantity * item.unit_price)

            if (
                item.tax_rate is not None
                and item.tax_amount is not None
                and item.tax_rate >= ZERO
            ):
                expected_line_tax = _q2(net_expected * item.tax_rate / HUNDRED)
                if abs(expected_line_tax - item.tax_amount) > tol:
                    reasons.append(
                        CheckReason(
                            code="LINE_ITEM_TAX_MISMATCH",
                            severity="review",
                            message=(
                                f"Line item {idx} tax mismatch: {item.tax_rate:g}% of {net_expected:.2f} "
                                f"= {expected_line_tax:.2f}, but printed line tax is {item.tax_amount:.2f}."
                            ),
                        )
                    )

            if item.line_total is not None:
                matches_net = abs(net_expected - item.line_total) <= tol
                matches_tax_inclusive = False
                if item.tax_amount is not None:
                    matches_tax_inclusive = (
                        abs((net_expected + item.tax_amount) - item.line_total) <= tol
                    )
                elif item.tax_rate is not None:
                    gross_expected = _q2(net_expected * (Decimal("1") + item.tax_rate / HUNDRED))
                    matches_tax_inclusive = abs(gross_expected - item.line_total) <= tol

                if not (matches_net or matches_tax_inclusive):
                    reasons.append(
                        CheckReason(
                            code="LINE_ITEM_MATH_MISMATCH",
                            severity="review",
                            message=(
                                f"Line item {idx} math mismatch: {item.quantity:g} x {item.unit_price:.2f} "
                                f"= {net_expected:.2f}, but printed line total is {item.line_total:.2f} "
                                f"(tolerance {tol:g})."
                            ),
                        )
                    )

    line_totals = [item.line_total for item in invoice.items if item.line_total is not None]
    all_items_have_totals = bool(invoice.items) and len(line_totals) == len(invoice.items)
    items_sum = sum(line_totals, ZERO)

    if invoice.subtotal is not None and line_totals:
        if abs(items_sum - invoice.subtotal) > tol:
            reasons.append(
                CheckReason(
                    code="SUBTOTAL_MISMATCH",
                    severity="review",
                    message=(
                        f"Line items sum to {items_sum:.2f}, which differs from subtotal "
                        f"{invoice.subtotal:.2f} (tolerance {tol:g})."
                    ),
                )
            )

    base_subtotal: Optional[Decimal] = None
    if invoice.subtotal is not None:
        base_subtotal = invoice.subtotal
    elif all_items_have_totals:
        base_subtotal = items_sum

    if (
        invoice.tax_rate is not None
        and invoice.tax_amount is not None
        and base_subtotal is not None
        and invoice.tax_rate >= ZERO
    ):
        expected_tax = _q2(base_subtotal * invoice.tax_rate / HUNDRED)
        if abs(expected_tax - invoice.tax_amount) > tol:
            reasons.append(
                CheckReason(
                    code="TAX_MISMATCH",
                    severity="review",
                    message=(
                        f"Tax mismatch: {invoice.tax_rate:g}% of {base_subtotal:.2f} "
                        f"= {expected_tax:.2f}, but printed tax amount is {invoice.tax_amount:.2f} "
                        f"(tolerance {tol:g})."
                    ),
                )
            )

    if invoice.grand_total is not None and invoice.grand_total < ZERO:
        reasons.append(
            CheckReason(
                code="NEGATIVE_TOTAL",
                severity="review",
                message=f"Grand total is negative ({invoice.grand_total:.2f}); requires human review.",
            )
        )

    if base_subtotal is not None and invoice.grand_total is not None:
        tax = invoice.tax_amount if invoice.tax_amount is not None else ZERO
        discount = invoice.discount if invoice.discount is not None else ZERO
        other = invoice.other_charges if invoice.other_charges is not None else ZERO

        expected_exclusive = base_subtotal + tax - discount + other
        # Support tax-inclusive line-item structures where line totals already include item taxes
        line_tax_sum = sum(
            (i.tax_amount for i in invoice.items if i.tax_amount is not None),
            ZERO,
        )
        items_already_include_tax = (
            line_tax_sum > ZERO
            and abs(expected_exclusive - invoice.grand_total) > tol
            and abs((base_subtotal - discount + other) - invoice.grand_total) <= tol
            and (invoice.tax_amount is None or abs(line_tax_sum - invoice.tax_amount) <= tol)
        )

        if not items_already_include_tax and abs(expected_exclusive - invoice.grand_total) > tol:
            reasons.append(
                CheckReason(
                    code="TOTAL_MISMATCH",
                    severity="review",
                    message=(
                        f"Grand total mismatch: subtotal ({base_subtotal:.2f}) + tax ({tax:.2f}) "
                        f"- discount ({discount:.2f}) + other charges ({other:.2f}) "
                        f"= {expected_exclusive:.2f}, but printed grand total is {invoice.grand_total:.2f} "
                        f"(tolerance {tol:g})."
                    ),
                )
            )

    return reasons


def check_duplicates(
    invoice: InvoiceData,
    file_hash: Optional[str],
    existing_records: list[StoredInvoiceRecord],
    exclude_invoice_id: Optional[int] = None,
) -> tuple[list[CheckReason], list[DuplicateMatch]]:
    """Detect exact duplicates and RapidFuzz fuzzy duplicate candidates (never matching on amount alone)."""
    reasons: list[CheckReason] = []
    matches: list[DuplicateMatch] = []

    norm_vendor = normalize_vendor(invoice.vendor_name)
    norm_tax_id = normalize_tax_id(invoice.vendor_tax_id)
    norm_number = normalize_invoice_number(invoice.invoice_number)
    parsed_date = parse_invoice_date(invoice.invoice_date)
    q_total = _q2(invoice.grand_total) if invoice.grand_total is not None else None

    for rec in existing_records:
        if exclude_invoice_id is not None and rec.id == exclude_invoice_id:
            continue

        rec_inv = rec.final_invoice
        rec_vendor = normalize_vendor(rec_inv.vendor_name)
        rec_tax_id = normalize_tax_id(rec_inv.vendor_tax_id)
        rec_number = normalize_invoice_number(rec_inv.invoice_number)
        rec_date = parse_invoice_date(rec_inv.invoice_date)
        rec_total = _q2(rec_inv.grand_total) if rec_inv.grand_total is not None else None

        exact_rules: list[str] = []

        if file_hash and rec.file_hash and rec.file_hash == file_hash:
            exact_rules.append("file_hash")

        if norm_vendor and norm_number and rec_vendor == norm_vendor and rec_number == norm_number:
            exact_rules.append("vendor_and_number")

        if norm_tax_id and norm_number and rec_tax_id == norm_tax_id and rec_number == norm_number:
            exact_rules.append("tax_id_and_number")

        same_vendor_or_tax_id = (
            (bool(norm_vendor) and rec_vendor == norm_vendor)
            or (bool(norm_tax_id) and rec_tax_id == norm_tax_id)
        )
        if (
            same_vendor_or_tax_id
            and q_total is not None
            and rec_total is not None
            and parsed_date is not None
            and rec_date == parsed_date
            and rec_total == q_total
        ):
            exact_rules.append("vendor_date_and_total")

        if exact_rules:
            rule_labels = {
                "file_hash": "identical document hash",
                "vendor_and_number": "exact normalized vendor + invoice number",
                "tax_id_and_number": "exact vendor tax ID + normalized invoice number",
                "vendor_date_and_total": "same vendor/tax ID + invoice date + grand total",
            }
            label_text = ", ".join(rule_labels[r] for r in exact_rules)
            matches.append(
                DuplicateMatch(
                    existing_id=rec.id,
                    match_kind="exact",
                    match_type=exact_rules[0],
                    similarity_score=100.0,
                    vendor_name=rec_inv.vendor_name,
                    invoice_number=rec_inv.invoice_number,
                    invoice_date=rec_inv.invoice_date,
                    grand_total=rec_inv.grand_total,
                    decision=rec.decision,
                )
            )
            reasons.append(
                CheckReason(
                    code="DUPLICATE_EXACT",
                    severity="duplicate",
                    message=(
                        f"Confirmed duplicate candidate matching saved invoice #{rec.id} "
                        f"({rec_inv.vendor_name or 'Unknown'}, #{rec_inv.invoice_number or 'N/A'}, "
                        f"decision: {rec.decision}) via {label_text}."
                    ),
                )
            )
            continue

        # Fuzzy matching ONLY to identify possible duplicates requiring human review.
        # Never treat similar amounts alone as proof of duplication.
        if norm_vendor and rec_vendor:
            vendor_score = float(fuzz.token_sort_ratio(norm_vendor, rec_vendor))
            if vendor_score >= FUZZY_VENDOR_THRESHOLD:
                if norm_number and rec_number:
                    num_score = float(fuzz.ratio(norm_number, rec_number))
                    if num_score >= FUZZY_INVOICE_NUMBER_THRESHOLD:
                        combined = round((vendor_score + num_score) / 2.0, 1)
                        matches.append(
                            DuplicateMatch(
                                existing_id=rec.id,
                                match_kind="fuzzy",
                                match_type="fuzzy_vendor_and_number",
                                similarity_score=combined,
                                vendor_name=rec_inv.vendor_name,
                                invoice_number=rec_inv.invoice_number,
                                invoice_date=rec_inv.invoice_date,
                                grand_total=rec_inv.grand_total,
                                decision=rec.decision,
                            )
                        )
                        reasons.append(
                            CheckReason(
                                code="DUPLICATE_FUZZY",
                                severity="possible_duplicate",
                                message=(
                                    f"Possible duplicate (fuzzy match {combined:.1f}%) against saved invoice #{rec.id} "
                                    f"({rec_inv.vendor_name or 'Unknown'}, #{rec_inv.invoice_number or 'N/A'}, "
                                    f"decision: {rec.decision}). Human verification required."
                                ),
                            )
                        )
                        continue

                if (
                    q_total is not None
                    and rec_total is not None
                    and parsed_date is not None
                    and rec_date == parsed_date
                    and rec_total == q_total
                ):
                    matches.append(
                        DuplicateMatch(
                            existing_id=rec.id,
                            match_kind="fuzzy",
                            match_type="fuzzy_vendor_date_and_total",
                            similarity_score=round(vendor_score, 1),
                            vendor_name=rec_inv.vendor_name,
                            invoice_number=rec_inv.invoice_number,
                            invoice_date=rec_inv.invoice_date,
                            grand_total=rec_inv.grand_total,
                            decision=rec.decision,
                        )
                    )
                    reasons.append(
                        CheckReason(
                            code="DUPLICATE_FUZZY",
                            severity="possible_duplicate",
                            message=(
                                f"Possible duplicate (similar vendor {vendor_score:.1f}% + identical date & total) "
                                f"against saved invoice #{rec.id} ({rec_inv.vendor_name or 'Unknown'}, "
                                f"decision: {rec.decision}). Human verification required."
                            ),
                        )
                    )

    return reasons, matches


def evaluate_invoice(
    invoice: InvoiceData,
    *,
    file_hash: Optional[str] = None,
    existing_records: Optional[list[StoredInvoiceRecord]] = None,
    extraction_error: Optional[str] = None,
    exclude_invoice_id: Optional[int] = None,
    today: Optional[date] = None,
    tolerance: Decimal = ARITHMETIC_TOLERANCE,
    raw_text: str = "",
    extraction_method: str = "",
) -> CheckResult:
    """Run all deterministic rules and determine triage status (LIKELY DUPLICATE > NEEDS REVIEW > READY FOR APPROVAL)."""
    reasons: list[CheckReason] = []
    duplicate_matches: list[DuplicateMatch] = []

    if extraction_error:
        reasons.append(
            CheckReason(
                code="EXTRACTION_ERROR",
                severity="review",
                message=f"Extraction or AI parsing failed: {extraction_error}",
            )
        )

    if existing_records:
        dup_reasons, duplicate_matches = check_duplicates(
            invoice=invoice,
            file_hash=file_hash,
            existing_records=existing_records,
            exclude_invoice_id=exclude_invoice_id,
        )
        reasons.extend(dup_reasons)

    reasons.extend(check_required_and_format(invoice))
    reasons.extend(check_dates(invoice, today=today))
    reasons.extend(check_financials(invoice, tolerance=tolerance))

    def attention(code: str, message: str) -> None:
        reasons.append(CheckReason(code=code, severity="review", message=message))

    
    month = "(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    pattern = rf"\b(?:\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}|\d{{1,2}} {month} \d{{4}}|{month} \d{{1,2}}, \d{{4}})\b"
    printed = re.findall(pattern, raw_text or "", flags=re.IGNORECASE)
    if printed:
        attention("CHECK_DATES", f"Dates printed as {', '.join(printed)}. Read as invoice "
                  f"{invoice.invoice_date}, due {invoice.due_date}. Please check.")
    if "ocr" in (extraction_method or ""):
        attention("SCANNED_COPY", "Scan or photo: compare with the original. Reject if unreadable.")

    if duplicate_matches:
        status = TriageStatus.LIKELY_DUPLICATE
    elif reasons or extraction_error:
        status = TriageStatus.NEEDS_REVIEW
    else:
        status = TriageStatus.READY_FOR_APPROVAL

    return CheckResult(
        status=status,
        reasons=reasons,
        duplicate_matches=duplicate_matches,
        requires_approval_reason=(status != TriageStatus.READY_FOR_APPROVAL),
    )


def compute_clerk_changes(
    extracted: InvoiceData, final: InvoiceData
) -> list[dict[str, str]]:
    """Compute a field-by-field audit diff between extracted and clerk-edited invoice data."""
    changes: list[dict[str, str]] = []

    for field_name in TOP_LEVEL_FIELDS:
        before = getattr(extracted, field_name)
        after = getattr(final, field_name)
        if before != after:
            changes.append(
                {
                    "field": field_name,
                    "before": "" if before is None else str(before),
                    "after": "" if after is None else str(after),
                }
            )

    if extracted.items != final.items:
        changes.append(
            {
                "field": "items",
                "before": f"{len(extracted.items)} items",
                "after": f"{len(final.items)} items (line items modified)",
            }
        )

    return changes
