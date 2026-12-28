"""Stage 2 tests: exact, RapidFuzz fuzzy, Tax ID, and document hash duplicate detection."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from checks import compute_file_hash, evaluate_invoice, normalize_invoice_number
from schema import ClerkDecision, InvoiceData, LineItem, StoredInvoiceRecord, TriageStatus


def _clean_invoice() -> InvoiceData:
    return InvoiceData(
        vendor_name="Oakridge Grounds Maintenance Ltd",
        vendor_tax_id="GB-987654321",
        invoice_number="INV-2026-1041",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        currency="GBP",
        items=[
            LineItem(
                description="Grass cutting",
                quantity=Decimal("4"),
                unit_price=Decimal("250.00"),
                line_total=Decimal("1000.00"),
            )
        ],
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("200.00"),
        grand_total=Decimal("1200.00"),
    )


def _saved(rec_id: int, inv: InvoiceData, file_hash: str = "hash_orig") -> StoredInvoiceRecord:
    return StoredInvoiceRecord(
        id=rec_id,
        file_name="orig.pdf",
        file_hash=file_hash,
        mime_type="application/pdf",
        extracted_invoice=inv,
        final_invoice=inv,
        status=TriageStatus.READY_FOR_APPROVAL.value,
        decision=ClerkDecision.APPROVED.value,
        created_at="2026-12-10T10:00:00+00:00",
        updated_at="2026-12-10T10:00:00+00:00",
    )


def test_normalize_invoice_number() -> None:
    assert normalize_invoice_number("INV-2026-01041") == "inv20261041"
    assert normalize_invoice_number("inv 2026 1041") == "inv20261041"
    assert normalize_invoice_number("00098") == "98"


def test_exact_duplicate_rules_and_status_precedence() -> None:
    existing = [_saved(1, _clean_invoice(), file_hash=compute_file_hash(b"same-bytes"))]

    # 1. File hash match beats NEEDS REVIEW
    bad_math = _clean_invoice()
    bad_math.grand_total = Decimal("9999.00")
    res_hash = evaluate_invoice(
        bad_math,
        file_hash=compute_file_hash(b"same-bytes"),
        existing_records=existing,
        today=date(2026, 12, 27),
    )
    assert res_hash.status == TriageStatus.LIKELY_DUPLICATE
    assert res_hash.duplicate_matches[0].match_kind == "exact"
    assert res_hash.duplicate_matches[0].match_type == "file_hash"

    # 2. Same vendor + normalized number
    varied_num = _clean_invoice()
    varied_num.vendor_tax_id = None
    varied_num.invoice_number = "inv 2026 01041"
    varied_num.grand_total = Decimal("1350.00")
    res_num = evaluate_invoice(
        varied_num, file_hash="other", existing_records=existing, today=date(2026, 12, 27)
    )
    assert res_num.status == TriageStatus.LIKELY_DUPLICATE
    assert res_num.duplicate_matches[0].match_type == "vendor_and_number"

    # 3. Same vendor tax ID + normalized number even if vendor name changed slightly
    diff_name_same_tax = _clean_invoice()
    diff_name_same_tax.vendor_name = "Oakridge Landscaping Trading"
    diff_name_same_tax.vendor_tax_id = "gb 987654321"
    diff_name_same_tax.grand_total = Decimal("1500.00")
    res_tax = evaluate_invoice(
        diff_name_same_tax, file_hash="other", existing_records=existing, today=date(2026, 12, 27)
    )
    assert res_tax.status == TriageStatus.LIKELY_DUPLICATE
    assert res_tax.duplicate_matches[0].match_type == "tax_id_and_number"


def test_fuzzy_duplicate_matching_and_no_amount_only_false_positive() -> None:
    existing = [_saved(1, _clean_invoice(), file_hash="hash_orig")]

    # OCR typo / vendor name variation -> caught by RapidFuzz fuzzy match
    fuzzy_inv = _clean_invoice()
    fuzzy_inv.vendor_name = "Oakridge Grounds Maintenance"  # omitted 'Ltd'
    fuzzy_inv.vendor_tax_id = None
    fuzzy_inv.invoice_number = "INV-2026-1042"  # 1 digit off
    fuzzy_inv.grand_total = Decimal("1500.00")
    res_fuzzy = evaluate_invoice(
        fuzzy_inv, file_hash="other", existing_records=existing, today=date(2026, 12, 27)
    )
    assert res_fuzzy.status == TriageStatus.LIKELY_DUPLICATE
    assert res_fuzzy.duplicate_matches[0].match_kind == "fuzzy"
    assert res_fuzzy.requires_approval_reason is True

    # Completely different vendor with the EXACT same amount -> NOT a duplicate!
    unrelated_same_amt = _clean_invoice()
    unrelated_same_amt.vendor_name = "Totally Different Supplier PLC"
    unrelated_same_amt.vendor_tax_id = "GB111111111"
    unrelated_same_amt.invoice_number = "TDS-500"
    res_unrelated = evaluate_invoice(
        unrelated_same_amt, file_hash="other", existing_records=existing, today=date(2026, 12, 27)
    )
    assert res_unrelated.status == TriageStatus.READY_FOR_APPROVAL
    assert res_unrelated.duplicate_matches == []
