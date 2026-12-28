"""Generate 7 synthetic council invoice test scenarios and expected outcomes in samples/."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"


def _draw_pdf_invoice(
    output_path: Path,
    *,
    vendor_name: str,
    vendor_address: str,
    vendor_tax_id: str,
    invoice_number: str | None,
    po_number: str | None,
    invoice_date: str,
    due_date: str | None,
    currency: str,
    items: list[dict],
    subtotal: float,
    tax_rate: float,
    tax_amount: float,
    discount: float,
    other_charges: float,
    grand_total: float,
    note: str = "",
    items_per_page: int = 8,
) -> None:
    """Render a clean digital single- or multi-page PDF invoice via ReportLab."""
    c = canvas.Canvas(str(output_path), pagesize=A4)
    width, height = A4
    total_pages = max(1, math.ceil(len(items) / items_per_page))

    for page_idx in range(total_pages):
        y = height - 22 * mm

        c.setFont("Helvetica-Bold", 16)
        c.drawString(20 * mm, y, vendor_name)
        c.setFont("Helvetica", 9)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawString(20 * mm, y - 5 * mm, vendor_address)
        c.drawString(20 * mm, y - 9.5 * mm, f"Tax ID: {vendor_tax_id}")

        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 18)
        c.drawRightString(width - 20 * mm, y, "INVOICE")
        c.setFont("Helvetica", 9)
        c.drawRightString(width - 20 * mm, y - 6 * mm, f"Page {page_idx + 1} of {total_pages}")

        y -= 17 * mm
        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.line(20 * mm, y, width - 20 * mm, y)
        y -= 8 * mm

        c.setFont("Helvetica-Bold", 10)
        c.drawString(20 * mm, y, "Bill To:")
        c.setFont("Helvetica", 10)
        c.drawString(20 * mm, y - 5 * mm, "Alderford City Council - Accounts Payable")
        c.drawString(20 * mm, y - 10 * mm, "Civic Centre, High Street, Alderford AL1 2BC")

        meta_x = width - 88 * mm
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(meta_x, y, "Invoice Number:")
        c.drawString(meta_x, y - 5.5 * mm, "PO Number:")
        c.drawString(meta_x, y - 11 * mm, "Invoice Date:")
        c.drawString(meta_x, y - 16.5 * mm, "Due Date:")
        c.drawString(meta_x, y - 22 * mm, "Currency:")

        c.setFont("Helvetica", 9.5)
        c.drawRightString(width - 20 * mm, y, invoice_number or "")
        c.drawRightString(width - 20 * mm, y - 5.5 * mm, po_number or "N/A")
        c.drawRightString(width - 20 * mm, y - 11 * mm, invoice_date)
        c.drawRightString(width - 20 * mm, y - 16.5 * mm, due_date or "")
        c.drawRightString(width - 20 * mm, y - 22 * mm, currency)

        y -= 31 * mm

        c.setFillColor(colors.HexColor("#F2F4F7"))
        c.rect(20 * mm, y - 2 * mm, width - 40 * mm, 8 * mm, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(22 * mm, y, "Description")
        c.drawRightString(125 * mm, y, "Qty")
        c.drawRightString(155 * mm, y, "Unit Price")
        c.drawRightString(width - 22 * mm, y, "Line Total")
        y -= 9 * mm

        page_items = items[page_idx * items_per_page : (page_idx + 1) * items_per_page]
        c.setFont("Helvetica", 9.5)
        for item in page_items:
            c.drawString(22 * mm, y, str(item["description"]))
            c.drawRightString(125 * mm, y, f"{item['quantity']:g}")
            c.drawRightString(155 * mm, y, f"{item['unit_price']:,.2f}")
            c.drawRightString(width - 22 * mm, y, f"{item['line_total']:,.2f}")
            y -= 7 * mm

        if page_idx == total_pages - 1:
            y -= 6 * mm
            c.setStrokeColor(colors.HexColor("#CCCCCC"))
            c.line(115 * mm, y + 4 * mm, width - 20 * mm, y + 4 * mm)

            totals_x = 120 * mm
            c.setFont("Helvetica", 10)
            c.drawString(totals_x, y, "Subtotal:")
            c.drawRightString(width - 22 * mm, y, f"{currency} {subtotal:,.2f}")
            y -= 6 * mm

            c.drawString(totals_x, y, f"Tax ({tax_rate:g}%):")
            c.drawRightString(width - 22 * mm, y, f"{currency} {tax_amount:,.2f}")
            y -= 6 * mm

            if discount:
                c.drawString(totals_x, y, "Discount:")
                c.drawRightString(width - 22 * mm, y, f"-{currency} {discount:,.2f}")
                y -= 6 * mm

            if other_charges:
                c.drawString(totals_x, y, "Other Charges:")
                c.drawRightString(width - 22 * mm, y, f"{currency} {other_charges:,.2f}")
                y -= 6 * mm

            c.setFont("Helvetica-Bold", 11)
            c.drawString(totals_x, y - 2 * mm, "GRAND TOTAL:")
            c.drawRightString(width - 22 * mm, y - 2 * mm, f"{currency} {grand_total:,.2f}")

            if note:
                c.setFont("Helvetica-Oblique", 8.5)
                c.setFillColor(colors.HexColor("#555555"))
                c.drawString(20 * mm, 24 * mm, note)

        c.showPage()

    c.save()


def _draw_scanned_invoice_image(
    output_path: Path,
    *,
    vendor_name: str,
    vendor_tax_id: str,
    invoice_number: str,
    invoice_date: str,
    due_date: str,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    tax_amount: str,
    grand_total: str,
    poor_quality: bool,
) -> None:
    """Create either a clean scanned PNG or a poor-quality crooked/blurry JPEG scan."""
    w, h = 1240, 1754
    bg = (242, 238, 228) if poor_quality else (252, 252, 250)
    img = Image.new("RGB", (w, h), color=bg)
    draw = ImageDraw.Draw(img)

    try:
        font_title = ImageFont.truetype("arial.ttf", 38)
        font_bold = ImageFont.truetype("arialbd.ttf", 25)
        font_body = ImageFont.truetype("arial.ttf", 23)
    except OSError:
        font_title = ImageFont.load_default()
        font_bold = ImageFont.load_default()
        font_body = ImageFont.load_default()

    ink = (75, 75, 80) if poor_quality else (25, 25, 30)
    draw.text((80, 90), vendor_name, fill=ink, font=font_title)
    draw.text((80, 142), f"Tax ID: {vendor_tax_id}", fill=ink, font=font_body)
    draw.text((920, 95), "INVOICE", fill=ink, font=font_title)
    draw.line([(80, 195), (1160, 195)], fill=(120, 120, 120), width=3)

    draw.text((80, 230), "Bill To: Alderford City Council", fill=ink, font=font_bold)
    draw.text((710, 230), f"Invoice No: {invoice_number}", fill=ink, font=font_body)
    draw.text((710, 270), f"Invoice Date: {invoice_date}", fill=ink, font=font_body)
    draw.text((710, 310), f"Due Date: {due_date}", fill=ink, font=font_body)
    draw.text((710, 350), "Currency: GBP", fill=ink, font=font_body)

    draw.rectangle([(80, 430), (1160, 485)], fill=(228, 228, 225))
    draw.text((95, 442), "Description", fill=ink, font=font_bold)
    draw.text((660, 442), "Qty", fill=ink, font=font_bold)
    draw.text((810, 442), "Unit Price", fill=ink, font=font_bold)
    draw.text((1000, 442), "Line Total", fill=ink, font=font_bold)

    y = 515
    for desc, qty, price, amt in items:
        draw.text((95, y), desc, fill=ink, font=font_body)
        draw.text((670, y), qty, fill=ink, font=font_body)
        draw.text((825, y), price, fill=ink, font=font_body)
        draw.text((1020, y), amt, fill=ink, font=font_body)
        y += 55

    draw.line([(700, 680), (1160, 680)], fill=(120, 120, 120), width=2)
    draw.text((720, 705), f"Subtotal:      GBP {subtotal}", fill=ink, font=font_body)
    draw.text((720, 745), f"Tax (VAT 20%): GBP {tax_amount}", fill=ink, font=font_body)
    draw.text((720, 795), f"GRAND TOTAL:   GBP {grand_total}", fill=ink, font=font_bold)

    if poor_quality:
        rng = random.Random(42)
        for _ in range(1800):
            nx = rng.randint(0, w - 1)
            ny = rng.randint(0, h - 1)
            img.putpixel((nx, ny), (195, 190, 180))
        img = img.rotate(-8.0, expand=True, fillcolor=(230, 226, 218))
        img = img.filter(ImageFilter.GaussianBlur(radius=2.1))
        img.save(output_path, format="JPEG", quality=55)
    else:
        img.save(output_path, format="PNG")


def generate_all_samples(output_dir: Path = SAMPLES_DIR) -> list[dict]:
    """Generate the 7 synthetic invoice scenarios and write samples/expected.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale in output_dir.glob("*"):
        if stale.is_file() and stale.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png", ".json"}:
            stale.unlink()

    clean_items = [
        {"description": "Park grass cutting - North Ward", "quantity": 4.0, "unit_price": 250.0, "line_total": 1000.0},
        {"description": "Hedge trimming & green waste removal", "quantity": 2.0, "unit_price": 175.0, "line_total": 350.0},
        {"description": "Playground safety surface inspection", "quantity": 1.0, "unit_price": 150.0, "line_total": 150.0},
    ]

    # Scenario 1: Clean digital PDF invoice
    _draw_pdf_invoice(
        output_dir / "01_clean_digital.pdf",
        vendor_name="Oakridge Grounds Maintenance Ltd",
        vendor_address="14 Willow Way, Alderford AL3 8PQ",
        vendor_tax_id="GB987654321",
        invoice_number="INV-2026-1041",
        po_number="PO-4401",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        currency="GBP",
        items=clean_items,
        subtotal=1500.0,
        tax_rate=20.0,
        tax_amount=300.0,
        discount=0.0,
        other_charges=0.0,
        grand_total=1800.0,
        note="Payment terms: 30 days net.",
    )

    # Scenario 2: Scanned invoice (PNG)
    _draw_scanned_invoice_image(
        output_dir / "02_scanned_invoice.png",
        vendor_name="Kestrel IT Services Ltd",
        vendor_tax_id="GB445566778",
        invoice_number="KIT-5509",
        invoice_date="2026-12-15",
        due_date="2027-01-14",
        items=[
            ("Council helpdesk laptop imaging", "5", "80.00", "400.00"),
            ("Network switch firmware audit", "2", "150.00", "300.00"),
        ],
        subtotal="700.00",
        tax_amount="140.00",
        grand_total="840.00",
        poor_quality=False,
    )

    # Scenario 3: Invoice with missing due date
    _draw_pdf_invoice(
        output_dir / "03_missing_due_date.pdf",
        vendor_name="Silverstream Civil Works PLC",
        vendor_address="29 Canal Wharf, Alderford AL5 1NN",
        vendor_tax_id="GB332211009",
        invoice_number="SCW-2026-312",
        po_number="PO-4510",
        invoice_date="2026-12-14",
        due_date=None,
        currency="GBP",
        items=[
            {"description": "Storm drain grating repair - Elm Avenue", "quantity": 3.0, "unit_price": 220.0, "line_total": 660.0},
            {"description": "Traffic cone & barrier hire (3 days)", "quantity": 1.0, "unit_price": 140.0, "line_total": 140.0},
        ],
        subtotal=800.0,
        tax_rate=20.0,
        tax_amount=160.0,
        discount=0.0,
        other_charges=0.0,
        grand_total=960.0,
        note="Due date intentionally omitted on invoice.",
    )

    # Scenario 4: Invoice with incorrect grand total
    _draw_pdf_invoice(
        output_dir / "04_wrong_grand_total.pdf",
        vendor_name="Brampton Office Supplies Ltd",
        vendor_address="8 Station Road, Alderford AL1 4TR",
        vendor_tax_id="GB112233445",
        invoice_number="BOS-8821",
        po_number="PO-4490",
        invoice_date="2026-12-12",
        due_date="2027-01-11",
        currency="GBP",
        items=[
            {"description": "Recycled A4 copy paper (boxes of 5)", "quantity": 10.0, "unit_price": 25.0, "line_total": 250.0},
            {"description": "Archival lever-arch folders (pack of 20)", "quantity": 5.0, "unit_price": 40.0, "line_total": 200.0},
        ],
        subtotal=450.0,
        tax_rate=20.0,
        tax_amount=90.0,
        discount=0.0,
        other_charges=0.0,
        grand_total=590.0,  # Intentional arithmetic discrepancy (expected 540.00)
        note="Intentional error: printed grand total is 50.00 too high.",
    )

    # Scenario 5: Duplicate invoice (re-formatted number of Scenario 1)
    _draw_pdf_invoice(
        output_dir / "05_duplicate_invoice.pdf",
        vendor_name="Oakridge Grounds Maintenance Ltd",
        vendor_address="14 Willow Way, Alderford AL3 8PQ",
        vendor_tax_id="GB987654321",
        invoice_number="inv 2026 01041",
        po_number="PO-4401",
        invoice_date="2026-12-10",
        due_date="2027-01-09",
        currency="GBP",
        items=clean_items,
        subtotal=1500.0,
        tax_rate=20.0,
        tax_amount=300.0,
        discount=0.0,
        other_charges=0.0,
        grand_total=1800.0,
        note="Duplicate copy of INV-2026-1041 with varied number formatting.",
    )

    # Scenario 6: Poor-quality scanned invoice (tilted, noisy, blurred JPEG)
    _draw_scanned_invoice_image(
        output_dir / "06_poor_quality_scan.jpg",
        vendor_name="Meadowbrook Stationery Co",
        vendor_tax_id="GB778899001",
        invoice_number="MSC-774",
        invoice_date="2026-12-15",
        due_date="2027-01-14",
        items=[
            ("Thermal receipt rolls (carton)", "4", "35.00", "140.00"),
            ("Archive storage boxes", "6", "15.00", "90.00"),
        ],
        subtotal="230.00",
        tax_amount="46.00",
        grand_total="276.00",
        poor_quality=True,
    )

    # Scenario 7: Invoice with different date formats (multi-page PDF)
    multipage_items = [
        {"description": f"Refuse lorry preventative service - Unit {i}", "quantity": 1.0, "unit_price": 180.0, "line_total": 180.0}
        for i in range(1, 7)
    ] + [
        {"description": f"Heavy commercial tyre replacement - Axle {j}", "quantity": 2.0, "unit_price": 210.0, "line_total": 420.0}
        for j in range(1, 5)
    ]
    _draw_pdf_invoice(
        output_dir / "07_varied_date_formats.pdf",
        vendor_name="Northgate Fleet & Tyre Centre",
        vendor_address="102 Ring Road East, Alderford AL2 9DF",
        vendor_tax_id="GB665544332",
        invoice_number="NF-2026-774",
        po_number="PO-4602",
        invoice_date="16 Dec 2026",
        due_date="15/01/2027",
        currency="GBP",
        items=multipage_items,
        subtotal=2760.0,
        tax_rate=20.0,
        tax_amount=552.0,
        discount=60.0,
        other_charges=48.0,
        grand_total=3300.0,
        note="Uses 'DD Mon YYYY' and 'DD/MM/YYYY' date formats across 2 pages.",
        items_per_page=6,
    )

    expected = [
        {
            "scenario": 1,
            "file": "01_clean_digital.pdf",
            "description": "Clean digital PDF invoice",
            "expected_status": "READY FOR APPROVAL",
        },
        {
            "scenario": 2,
            "file": "02_scanned_invoice.png",
            "description": "Scanned invoice (PNG via Tesseract OCR)",
            "expected_status": "READY FOR APPROVAL (or NEEDS REVIEW if Tesseract is not installed)",
        },
        {
            "scenario": 3,
            "file": "03_missing_due_date.pdf",
            "description": "Invoice with missing due date",
            "expected_status": "READY FOR APPROVAL",
        },
        {
            "scenario": 4,
            "file": "04_wrong_grand_total.pdf",
            "description": "Invoice with incorrect grand total",
            "expected_status": "NEEDS REVIEW",
        },
        {
            "scenario": 5,
            "file": "05_duplicate_invoice.pdf",
            "description": "Duplicate invoice (of 01_clean_digital.pdf)",
            "expected_status": "LIKELY DUPLICATE",
        },
        {
            "scenario": 6,
            "file": "06_poor_quality_scan.jpg",
            "description": "Poor-quality crooked/blurred JPEG scan",
            "expected_status": "NEEDS REVIEW (if OCR fails or fields are unreadable)",
        },
        {
            "scenario": 7,
            "file": "07_varied_date_formats.pdf",
            "description": "Multi-page invoice with varied date formats ('16 Dec 2026', '15/01/2027')",
            "expected_status": "READY FOR APPROVAL",
        },
    ]
    (output_dir / "expected.json").write_text(
        json.dumps(expected, indent=2), encoding="utf-8"
    )
    return expected


if __name__ == "__main__":
    generated = generate_all_samples()
    print(f"Generated {len(generated)} synthetic sample invoices in {SAMPLES_DIR}")
