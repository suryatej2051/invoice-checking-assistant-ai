"""Stage 2 tests: required fields, varied date formats, and Decimal financial checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from checks import check_financials, evaluate_invoice, parse_invoice_date
from schema import InvoiceData, LineItem, TriageStatus


def _clean_invoice() -> InvoiceData:
    return InvoiceData(
        vendor_name="Oakridge Grounds Maintenance Ltd",
        vendor_tax_id="GB987654321",
        invoice_number="INV-2026-1041",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        currency="GBP",
        items=[
            LineItem(
                description="Park grass cutting",
                quantity=Decimal("4"),
                unit_price=Decimal("250.00"),
                line_total=Decimal("1000.00"),
            ),
            LineItem(
                description="Hedge trimming",
                quantity=Decimal("2"),
                unit_price=Decimal("250.00"),
                line_total=Decimal("500.00"),
            ),
        ],
        tax_rate=Decimal("20"),
        subtotal=Decimal("1500.00"),
        tax_amount=Decimal("300.00"),
        discount=Decimal("0.00"),
        other_charges=Decimal("0.00"),
        grand_total=Decimal("1800.00"),
    )


def test_clean_invoice_returns_ready_for_approval() -> None:
    result = evaluate_invoice(_clean_invoice(), today=date(2026, 12, 27))
    assert result.status == TriageStatus.READY_FOR_APPROVAL
    assert result.reasons == []
    assert result.requires_approval_reason is False


def test_missing_due_date_is_allowed_when_otherwise_valid() -> None:
    inv = _clean_invoice()
    inv.due_date = None
    result = evaluate_invoice(inv, today=date(2026, 12, 27))
    assert result.status == TriageStatus.READY_FOR_APPROVAL


@pytest.mark.parametrize(
    "raw_date,expected",
    [
        ("2026-12-10", date(2026, 12, 10)),
        ("10/12/2026", date(2026, 12, 10)),
        ("10-12-2026", date(2026, 12, 10)),
        ("10 Dec 2026", date(2026, 12, 10)),
        ("December 10, 2026", date(2026, 12, 10)),
        ("12/25/2026", date(2026, 12, 25)),
    ],
)
def test_varied_date_formats_parse_correctly(raw_date: str, expected: date) -> None:
    assert parse_invoice_date(raw_date) == expected


def test_invalid_future_and_inverted_dates_flag_review() -> None:
    inv_future = _clean_invoice()
    inv_future.invoice_date = "2027-02-01"
    inv_future.due_date = "2027-01-15"
    res = evaluate_invoice(inv_future, today=date(2026, 12, 27))
    codes = {r.code for r in res.reasons}
    assert res.status == TriageStatus.NEEDS_REVIEW
    assert "FUTURE_INVOICE_DATE" in codes
    assert "DUE_BEFORE_INVOICE_DATE" in codes

    inv_bad_fmt = _clean_invoice()
    inv_bad_fmt.invoice_date = "31-02-2026"
    res_bad = evaluate_invoice(inv_bad_fmt, today=date(2026, 12, 27))
    assert any(r.code == "INVALID_INVOICE_DATE" for r in res_bad.reasons)


def test_decimal_precision_and_rounding_tolerance() -> None:
    # Classic binary float trap: 3 * 0.10 = 0.30000000000000004 in float, exact in Decimal
    inv = _clean_invoice()
    inv.items = [
        LineItem(
            description="Postage stamps",
            quantity=Decimal("3"),
            unit_price=Decimal("0.10"),
            line_total=Decimal("0.30"),
        )
    ]
    inv.tax_rate = None
    inv.subtotal = Decimal("0.30")
    inv.tax_amount = Decimal("0.00")
    inv.grand_total = Decimal("0.30")
    assert check_financials(inv) == []

    # Outside tolerance (1.00) -> flagged
    inv_wrong = _clean_invoice()
    inv_wrong.grand_total = Decimal("1850.00")
    res = evaluate_invoice(inv_wrong, today=date(2026, 12, 27))
    assert res.status == TriageStatus.NEEDS_REVIEW
    assert any(r.code == "TOTAL_MISMATCH" for r in res.reasons)


def test_tax_inclusive_line_items_are_handled_cleanly() -> None:
    inv = InvoiceData(
        vendor_name="Metro Catering Co",
        invoice_number="MC-77",
        invoice_date="2026-12-10",
        currency="GBP",
        items=[
            LineItem(
                description="Council workshop catering",
                quantity=Decimal("10"),
                unit_price=Decimal("10.00"),
                tax_rate=Decimal("20"),
                tax_amount=Decimal("20.00"),
                line_total=Decimal("120.00"),
            )
        ],
        subtotal=Decimal("120.00"),
        tax_amount=Decimal("20.00"),
        grand_total=Decimal("120.00"),
    )
    res = evaluate_invoice(inv, today=date(2026, 12, 27))
    assert res.status == TriageStatus.READY_FOR_APPROVAL


@pytest.mark.parametrize(
    "field,val,code",
    [
        ("vendor_name", None, "MISSING_VENDOR"),
        ("invoice_number", " ", "MISSING_INVOICE_NUMBER"),
        ("invoice_date", "", "MISSING_INVOICE_DATE"),
        ("grand_total", None, "MISSING_TOTAL"),
    ],
)
def test_missing_mandatory_fields_flag_review(field: str, val, code: str) -> None:
    inv = _clean_invoice()
    setattr(inv, field, val)
    res = evaluate_invoice(inv, today=date(2026, 12, 27))
    assert res.status == TriageStatus.NEEDS_REVIEW
    assert any(r.code == code for r in res.reasons)
