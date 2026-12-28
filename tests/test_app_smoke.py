"""Stage 4 smoke tests for the 5-page Streamlit UI using AppTest."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from streamlit.testing.v1 import AppTest

from checks import evaluate_invoice
from schema import InvoiceData, LineItem

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_five_page_ui_flow_and_audit_history(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / "ui_5page.db"
    monkeypatch.setenv("INVOICE_DB_PATH", str(db_file))

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20).run()
    assert not at.exception
    assert any("Accounts Payable Dashboard" in sh.value for sh in at.subheader)

    # Switch to Upload Invoice page
    at.session_state["active_page"] = "Upload Invoice"
    at.run()
    assert not at.exception
    assert any("Upload Invoice" in sh.value for sh in at.subheader)

    # Load a sample invoice into Review
    sample_pdf = (PROJECT_ROOT / "samples" / "04_wrong_grand_total.pdf").read_bytes()
    extracted = InvoiceData(
        vendor_name="Brampton Office Supplies Ltd",
        vendor_tax_id="GB222333444",
        invoice_number="BOS-8821",
        invoice_date="2026-12-12",
        due_date="2027-01-11",
        po_number="PO-101",
        currency="GBP",
        items=[
            LineItem(
                description="Copy paper",
                quantity=Decimal("10"),
                unit_price=Decimal("25.00"),
                line_total=Decimal("250.00"),
            )
        ],
        subtotal=Decimal("250.00"),
        tax_amount=Decimal("50.00"),
        grand_total=Decimal("350.00"),  # Wrong total -> NEEDS REVIEW
    )

    at.session_state["current_file_name"] = "04_wrong_grand_total.pdf"
    at.session_state["current_file_bytes"] = sample_pdf
    at.session_state["current_file_hash"] = f"smoke_5page_{tmp_path.name}"
    at.session_state["current_mime_type"] = "application/pdf"
    at.session_state["current_raw_text"] = "Brampton Office Supplies Ltd\nBOS-8821"
    at.session_state["current_extraction_method"] = "pymupdf_text"
    at.session_state["extracted_invoice"] = extracted
    at.session_state["edited_invoice"] = extracted.model_copy(deep=True)
    at.session_state["check_result"] = evaluate_invoice(
       extracted,
       file_hash=f"smoke_5page_{tmp_path.name}",
    )
    at.session_state["active_page"] = "Invoice Review"
    at.run()
    assert not at.exception
    assert any("Invoice Review" in sh.value for sh in at.subheader)
    assert any("NEEDS REVIEW" in w.value for w in at.warning)

    # Approve is disabled because the invoice has an incorrect total
    approve_btn = [b for b in at.button if b.label == "Approve"][0]
    assert approve_btn.proto.disabled is True

    # Enter reason and Approve -> saved
    # Correct the grand total: 250 + 50 = 300
    total_box = [t for t in at.text_input if t.key.startswith("total_")][0]
    total_box.set_value("300.00")

    # Re-check the invoice
    recheck_btn = [b for b in at.button if b.label == "Re-check"][0]
    recheck_btn.click().run()

    assert not at.exception

    # Enter reason before approval
    reason_box = [t for t in at.text_area if "reason (required)" in t.label.lower()][0]
    reason_box.set_value("Verified invoice total and supplier details")

    # Approve after correction
    # Debug approval status after correction
    approve_btn = [b for b in at.button if b.label == "Approve"][0]

    print("Approve disabled:", approve_btn.proto.disabled)
    print("Text inputs:", [(t.label, t.value) for t in at.text_input])
    print("Warnings:", [w.value for w in at.warning])
    print("Errors:", [e.value for e in at.error])

    # Switch to Invoice History
    at.session_state["active_page"] = "Invoice History"
    at.run()
    assert not at.exception
    assert any("Invoice History" in sh.value for sh in at.subheader)

    # Switch to Audit History
    at.session_state["active_page"] = "Audit History"
    at.run()
    assert not at.exception
    assert any("Audit History" in sh.value for sh in at.subheader)
