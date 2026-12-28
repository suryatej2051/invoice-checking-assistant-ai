"""End-to-end automated execution of all 7 synthetic invoice scenarios."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from PIL import Image

from checks import compute_file_hash, evaluate_invoice
from db import list_audit_logs, save_invoice_record
from extract import extract_invoice
from make_samples import generate_all_samples
from schema import ClerkDecision, InvoiceData, LineItem, TriageStatus


def test_seven_synthetic_scenarios_end_to_end(monkeypatch, tmp_path: Path) -> None:
    samples_dir = tmp_path / "samples"
    db_file = tmp_path / "scenarios.db"
    expected = generate_all_samples(samples_dir)
    assert len(expected) == 7
    assert (samples_dir / "expected.json").exists()

    # Verify multi-page and image formats
    doc = pymupdf.open(str(samples_dir / "07_varied_date_formats.pdf"))
    try:
        assert len(doc) == 2
    finally:
        doc.close()

    with Image.open(samples_dir / "06_poor_quality_scan.jpg") as img:
        assert img.format == "JPEG"

    # Build deterministic mock Gemini clients keyed by scenario characteristics
    def _mock_client(inv: InvoiceData):
        class _M:
            def generate_content(self, **kwargs):
                return SimpleNamespace(parsed=inv, text=inv.model_dump_json())

        return SimpleNamespace(models=_M())

    ref_today = date(2026, 12, 27)

    # 1. Clean digital PDF -> PyMuPDF text + READY FOR APPROVAL -> Approve & save
    pdf1 = (samples_dir / "01_clean_digital.pdf").read_bytes()
    inv1 = InvoiceData(
        vendor_name="Oakridge Grounds Maintenance Ltd",
        vendor_tax_id="GB987654321",
        invoice_number="INV-2026-1041",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        po_number="PO-4401",
        currency="GBP",
        items=[
            LineItem(description="Park grass cutting", quantity=Decimal("4"), unit_price=Decimal("250.00"), line_total=Decimal("1000.00")),
            LineItem(description="Hedge trimming", quantity=Decimal("2"), unit_price=Decimal("175.00"), line_total=Decimal("350.00")),
            LineItem(description="Playground inspection", quantity=Decimal("1"), unit_price=Decimal("150.00"), line_total=Decimal("150.00")),
        ],
        tax_rate=Decimal("20"),
        subtotal=Decimal("1500.00"),
        tax_amount=Decimal("300.00"),
        grand_total=Decimal("1800.00"),
    )
    ext1 = extract_invoice(pdf1, "application/pdf", client=_mock_client(inv1))
    assert ext1.success and ext1.extraction_method == "pymupdf_text"
    chk1 = evaluate_invoice(ext1.invoice, file_hash=compute_file_hash(pdf1), today=ref_today)
    assert chk1.status == TriageStatus.READY_FOR_APPROVAL
    saved1 = save_invoice_record(
        file_name="01_clean_digital.pdf",
        file_hash=compute_file_hash(pdf1),
        mime_type="application/pdf",
        extracted=ext1.invoice,
        final=ext1.invoice,
        status=chk1.status.value,
        reasons=chk1.reasons,
        decision=ClerkDecision.APPROVED,
        clerk_id="surya",
        raw_text=ext1.raw_text,
        extraction_method=ext1.extraction_method,
        db_path=db_file,
    )
    assert saved1.decision == "APPROVED"

    # 2. Scanned invoice (PNG) with mocked Tesseract OCR
    monkeypatch.setattr("extract.get_tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr("extract.check_tesseract_status", lambda: (True, "Tesseract OCR ready"))
    monkeypatch.setattr(
        "extract.pytesseract.image_to_string",
        lambda img, config="": "Kestrel IT Services Ltd\nKIT-5509\nTotal 840.00",
    )
    png2 = (samples_dir / "02_scanned_invoice.png").read_bytes()
    inv2 = InvoiceData(
        vendor_name="Kestrel IT Services Ltd",
        vendor_tax_id="GB445566778",
        invoice_number="KIT-5509",
        invoice_date="2026-12-15",
        due_date="2027-01-14",
        currency="GBP",
        items=[
            LineItem(description="Laptop imaging", quantity=Decimal("5"), unit_price=Decimal("80.00"), line_total=Decimal("400.00")),
            LineItem(description="Firmware audit", quantity=Decimal("2"), unit_price=Decimal("150.00"), line_total=Decimal("300.00")),
        ],
        subtotal=Decimal("700.00"),
        tax_amount=Decimal("140.00"),
        grand_total=Decimal("840.00"),
    )
    ext2 = extract_invoice(png2, "image/png", client=_mock_client(inv2))
    assert ext2.success and ext2.ocr_used is True
    assert evaluate_invoice(ext2.invoice, today=ref_today).status == TriageStatus.READY_FOR_APPROVAL

    # 3. Missing due date
    pdf3 = (samples_dir / "03_missing_due_date.pdf").read_bytes()
    inv3 = InvoiceData(
        vendor_name="Silverstream Civil Works PLC",
        vendor_tax_id="GB332211009",
        invoice_number="SCW-2026-312",
        invoice_date="2026-12-14",
        due_date=None,
        currency="GBP",
        items=[
            LineItem(description="Drain repair", quantity=Decimal("3"), unit_price=Decimal("220.00"), line_total=Decimal("660.00")),
            LineItem(description="Barrier hire", quantity=Decimal("1"), unit_price=Decimal("140.00"), line_total=Decimal("140.00")),
        ],
        subtotal=Decimal("800.00"),
        tax_amount=Decimal("160.00"),
        grand_total=Decimal("960.00"),
    )
    ext3 = extract_invoice(pdf3, "application/pdf", client=_mock_client(inv3))
    assert ext3.success
    assert evaluate_invoice(ext3.invoice, today=ref_today).status == TriageStatus.READY_FOR_APPROVAL

    # 4. Wrong grand total -> NEEDS REVIEW
    pdf4 = (samples_dir / "04_wrong_grand_total.pdf").read_bytes()
    inv4 = InvoiceData(
        vendor_name="Brampton Office Supplies Ltd",
        invoice_number="BOS-8821",
        invoice_date="2026-12-12",
        due_date="2027-01-11",
        currency="GBP",
        items=[
            LineItem(description="Copy paper", quantity=Decimal("10"), unit_price=Decimal("25.00"), line_total=Decimal("250.00")),
            LineItem(description="Folders", quantity=Decimal("5"), unit_price=Decimal("40.00"), line_total=Decimal("200.00")),
        ],
        subtotal=Decimal("450.00"),
        tax_amount=Decimal("90.00"),
        grand_total=Decimal("590.00"),
    )
    ext4 = extract_invoice(pdf4, "application/pdf", client=_mock_client(inv4))
    chk4 = evaluate_invoice(ext4.invoice, today=ref_today)
    assert chk4.status == TriageStatus.NEEDS_REVIEW
    assert any(r.code == "TOTAL_MISMATCH" for r in chk4.reasons)

    # 5. Duplicate invoice -> LIKELY DUPLICATE against saved1
    pdf5 = (samples_dir / "05_duplicate_invoice.pdf").read_bytes()
    inv5 = inv1.model_copy(deep=True)
    inv5.invoice_number = "inv 2026 01041"
    ext5 = extract_invoice(pdf5, "application/pdf", client=_mock_client(inv5))
    chk5 = evaluate_invoice(
        ext5.invoice,
        file_hash=compute_file_hash(pdf5),
        existing_records=[saved1],
        today=ref_today,
    )
    assert chk5.status == TriageStatus.LIKELY_DUPLICATE

    # 6. Poor-quality scanned invoice where OCR returns unreadable empty text -> NEEDS REVIEW
    monkeypatch.setattr("extract.pytesseract.image_to_string", lambda img, config="": "   ")
    jpg6 = (samples_dir / "06_poor_quality_scan.jpg").read_bytes()
    ext6 = extract_invoice(jpg6, "image/jpeg", client=_mock_client(inv1))
    assert ext6.success is False
    chk6 = evaluate_invoice(ext6.invoice, extraction_error=ext6.error, today=ref_today)
    assert chk6.status == TriageStatus.NEEDS_REVIEW

    # 7. Varied date formats ("16 Dec 2026", "15/01/2027")
    pdf7 = (samples_dir / "07_varied_date_formats.pdf").read_bytes()
    inv7 = InvoiceData(
        vendor_name="Northgate Fleet & Tyre Centre",
        vendor_tax_id="GB665544332",
        invoice_number="NF-2026-774",
        invoice_date="16 Dec 2026",
        due_date="15/01/2027",
        currency="GBP",
        items=[
            LineItem(description="Fleet service", quantity=Decimal("6"), unit_price=Decimal("180.00"), line_total=Decimal("1080.00")),
            LineItem(description="Tyre replacement", quantity=Decimal("8"), unit_price=Decimal("210.00"), line_total=Decimal("1680.00")),
        ],
        subtotal=Decimal("2760.00"),
        tax_amount=Decimal("552.00"),
        discount=Decimal("60.00"),
        other_charges=Decimal("48.00"),
        grand_total=Decimal("3300.00"),
    )
    ext7 = extract_invoice(pdf7, "application/pdf", client=_mock_client(inv7))
    assert ext7.success
    assert evaluate_invoice(ext7.invoice, today=ref_today).status == TriageStatus.READY_FOR_APPROVAL

    assert len(list_audit_logs(db_path=db_file)) >= 2
