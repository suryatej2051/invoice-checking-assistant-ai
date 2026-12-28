"""Stage 3 tests: relational SQLite storage, audit logs, search/filter, concurrency, and CSV export."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from pathlib import Path

import pytest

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
from schema import CheckReason, ClerkDecision, InvoiceData, LineItem, TriageStatus


def _sample_invoice() -> InvoiceData:
    return InvoiceData(
        vendor_name="Alpha Roads Ltd",
        vendor_address="1 Quarry Lane",
        vendor_tax_id="GB555111222",
        invoice_number="AR-100",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        po_number="PO-2026-88",
        currency="GBP",
        items=[
            LineItem(
                description="Asphalt patch",
                quantity=Decimal("2"),
                unit_price=Decimal("300.00"),
                tax_rate=Decimal("20"),
                tax_amount=Decimal("120.00"),
                line_total=Decimal("600.00"),
            )
        ],
        tax_rate=Decimal("20"),
        subtotal=Decimal("600.00"),
        tax_amount=Decimal("120.00"),
        grand_total=Decimal("750.00"),
    )


def test_relational_save_audit_trail_and_duplicate_allowed(tmp_path: Path) -> None:
    db_file = tmp_path / "relational.db"
    init_db(db_file)

    extracted = _sample_invoice()
    edited = extracted.model_copy(deep=True)
    edited.grand_total = Decimal("720.00")

    saved = save_invoice_record(
        file_name="alpha.pdf",
        file_hash="hash_same",
        mime_type="application/pdf",
        extracted=extracted,
        final=edited,
        status=TriageStatus.NEEDS_REVIEW.value,
        reasons=[CheckReason(code="TOTAL_MISMATCH", severity="review", message="Total off by 30")],
        decision=ClerkDecision.PENDING,
        clerk_id="surya.clerk",
        raw_text="Alpha Roads Ltd\nAR-100",
        extraction_method="pymupdf_text",
        model_name="gemini-2.5-flash",
        db_path=db_file,
    )
    assert saved.id == 1
    assert saved.version == 1
    assert saved.final_invoice.items[0].line_total == Decimal("600.00")

    # Save an exact duplicate hash record -> DB must allow storing duplicate candidates for review!
    dup_saved = save_invoice_record(
        file_name="alpha_copy.pdf",
        file_hash="hash_same",
        mime_type="application/pdf",
        extracted=extracted,
        final=extracted,
        status=TriageStatus.LIKELY_DUPLICATE.value,
        reasons=[CheckReason(code="DUPLICATE_EXACT", severity="duplicate", message="Same file hash")],
        decision=ClerkDecision.REJECTED,
        decision_reason="Duplicate upload",
        clerk_id="surya.clerk",
        db_path=db_file,
    )
    assert dup_saved.id == 2

    logs = list_audit_logs(invoice_id=saved.id, db_path=db_file)
    actions = {log.action for log in logs}
    assert "CREATED" in actions
    assert "EDITED" in actions
    edit_log = next(log for log in logs if log.action == "EDITED")
    assert edit_log.field_name == "grand_total"
    assert edit_log.previous_value == "750.00"
    assert edit_log.updated_value == "720.00"
    assert edit_log.clerk_id == "surya.clerk"


def test_optimistic_concurrency_prevents_stale_double_approval(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrency.db"
    inv = _sample_invoice()
    inv.grand_total = Decimal("720.00")

    rec = save_invoice_record(
        file_name="alpha.pdf",
        file_hash="h1",
        mime_type="application/pdf",
        extracted=inv,
        final=inv,
        status=TriageStatus.READY_FOR_APPROVAL.value,
        reasons=[],
        decision=ClerkDecision.PENDING,
        clerk_id="clerk-a",
        db_path=db_file,
    )

    # Clerk A approves with version=1 -> succeeds and bumps version to 2
    approved = save_invoice_record(
        file_name="alpha.pdf",
        file_hash="h1",
        mime_type="application/pdf",
        extracted=inv,
        final=inv,
        status=TriageStatus.READY_FOR_APPROVAL.value,
        reasons=[],
        decision=ClerkDecision.APPROVED,
        decision_reason="Verified",
        clerk_id="clerk-a",
        invoice_id=rec.id,
        expected_version=1,
        db_path=db_file,
    )
    assert approved.version == 2
    assert approved.decision == ClerkDecision.APPROVED.value

    # Stale Clerk B session with version=1 tries to approve -> blocked by ConcurrencyError
    with pytest.raises(ConcurrencyError):
        save_invoice_record(
            file_name="alpha.pdf",
            file_hash="h1",
            mime_type="application/pdf",
            extracted=inv,
            final=inv,
            status=TriageStatus.READY_FOR_APPROVAL.value,
            reasons=[],
            decision=ClerkDecision.APPROVED,
            decision_reason="Second approval attempt",
            clerk_id="clerk-b",
            invoice_id=rec.id,
            expected_version=1,
            db_path=db_file,
        )


def test_search_filter_metrics_and_csv_export(tmp_path: Path) -> None:
    db_file = tmp_path / "search.db"
    inv = _sample_invoice()
    inv.grand_total = Decimal("720.00")
    save_invoice_record(
        file_name="alpha.pdf",
        file_hash="h1",
        mime_type="application/pdf",
        extracted=inv,
        final=inv,
        status=TriageStatus.READY_FOR_APPROVAL.value,
        reasons=[],
        decision=ClerkDecision.APPROVED,
        clerk_id="clerk-1",
        db_path=db_file,
    )

    metrics = get_dashboard_metrics(db_file)
    assert metrics["total"] == 1
    assert metrics["ready_for_approval"] == 1
    assert metrics["approved"] == 1

    assert len(list_invoices(db_file, search_query="PO-2026-88")) == 1
    assert len(list_invoices(db_file, status_filter=TriageStatus.NEEDS_REVIEW.value)) == 0
    assert get_invoice(1, db_file) is not None

    csv_text = export_invoices_csv(list_invoices(db_file))
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 1
    assert rows[0]["vendor_name"] == "Alpha Roads Ltd"
    assert rows[0]["po_number"] == "PO-2026-88"
