"""Stage 1 tests: PyMuPDF text extraction, Tesseract OCR handling, and Gemini Pydantic validation."""

from __future__ import annotations

import io
from decimal import Decimal
from types import SimpleNamespace

import pymupdf
from PIL import Image, ImageDraw

from extract import (
    SYSTEM_INSTRUCTION,
    extract_document_text,
    extract_invoice,
    extract_structured_invoice_from_text,
)
from schema import InvoiceData, LineItem


class _FakeModels:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self._response = response
        self._error = error
        self.last_call = None

    def generate_content(self, **kwargs):
        self.last_call = kwargs
        if self._error is not None:
            raise self._error
        return self._response


class _FakeClient:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.models = _FakeModels(response=response, error=error)


def _make_digital_pdf_bytes(text_lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in text_lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 18
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_image_only_pdf_bytes() -> bytes:
    img = Image.new("RGB", (400, 200), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "Scanned Invoice INV-99", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_image(page.rect, stream=buf.getvalue())
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_pymupdf_extracts_digital_pdf_text_and_preserves_it() -> None:
    pdf_bytes = _make_digital_pdf_bytes(
        [
            "Oakridge Grounds Maintenance Ltd",
            "Invoice Number: INV-2026-1041",
            "Total: GBP 1800.00",
        ]
    )
    res = extract_document_text(pdf_bytes, "application/pdf")
    assert res.success is True
    assert res.extraction_method == "pymupdf_text"
    assert res.ocr_used is False
    assert "Oakridge Grounds Maintenance Ltd" in res.raw_text
    assert "INV-2026-1041" in res.raw_text


def test_scanned_pdf_triggers_ocr_path_and_handles_missing_tesseract(monkeypatch) -> None:
    monkeypatch.setattr("extract.get_tesseract_cmd", lambda: None)
    scanned_pdf = _make_image_only_pdf_bytes()
    res = extract_document_text(scanned_pdf, "application/pdf")
    assert res.success is False
    assert res.ocr_used is True
    assert "Tesseract OCR is not installed" in (res.error or "")


def test_image_ocr_success_with_mocked_pytesseract(monkeypatch) -> None:
    monkeypatch.setattr("extract.get_tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr("extract.check_tesseract_status", lambda: (True, "Tesseract OCR ready"))
    monkeypatch.setattr(
        "extract.pytesseract.image_to_string",
        lambda img, config="": "Vendor: Kestrel IT Services Ltd\nInvoice No: KIT-5509\nTotal: 840.00",
    )

    img = Image.new("RGB", (300, 150), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    payload = InvoiceData(
        vendor_name="Kestrel IT Services Ltd",
        invoice_number="KIT-5509",
        invoice_date="2026-12-15",
        currency="GBP",
        items=[LineItem(description="Laptop imaging", quantity=Decimal("5"), unit_price=Decimal("140"), line_total=Decimal("700"))],
        subtotal=Decimal("700.00"),
        tax_amount=Decimal("140.00"),
        grand_total=Decimal("840.00"),
    )
    client = _FakeClient(response=SimpleNamespace(parsed=payload, text=payload.model_dump_json()))

    res = extract_invoice(buf.getvalue(), "image/png", model_name="gemini-2.5-flash", client=client)
    assert res.success is True
    assert res.ocr_used is True
    assert res.extraction_method == "tesseract_ocr"
    assert "KIT-5509" in res.raw_text
    assert res.invoice.grand_total == Decimal("840.00")


def test_extract_structured_invoice_decimal_and_extended_fields() -> None:
    raw_json = """
    {
      "vendor_name": "Civic Works PLC",
      "vendor_address": "12 High St, Alderford",
      "vendor_tax_id": "GB123456789",
      "invoice_number": "CW-440",
      "invoice_date": "2026-12-14",
      "due_date": "2027-01-13",
      "po_number": "PO-9912",
      "currency": "GBP",
      "items": [
        {"description": "Drain repair", "quantity": "3", "unit_price": "220.00", "tax_rate": "20", "tax_amount": "132.00", "line_total": "660.00"}
      ],
      "tax_rate": "20",
      "subtotal": "660.00",
      "tax_amount": "132.00",
      "discount": null,
      "other_charges": null,
      "grand_total": "792.00"
    }
    """
    client = _FakeClient(response=SimpleNamespace(parsed=None, text=raw_json))
    res = extract_structured_invoice_from_text("Civic Works PLC\nCW-440", client=client)
    assert res.success is True
    assert res.invoice.vendor_tax_id == "GB123456789"
    assert res.invoice.po_number == "PO-9912"
    assert res.invoice.tax_rate == Decimal("20")
    assert res.invoice.items[0].line_total == Decimal("660.00")
    assert res.invoice.grand_total == Decimal("792.00")


def test_extract_handles_empty_doc_invalid_json_unexpected_format_and_rate_limit() -> None:
    assert "untrusted data" in SYSTEM_INSTRUCTION.lower()

    empty_res = extract_invoice(b"", "application/pdf")
    assert empty_res.success is False
    assert "empty" in (empty_res.error or "").lower()

    bad_json_client = _FakeClient(response=SimpleNamespace(parsed=None, text="{broken"))
    bad_json_res = extract_structured_invoice_from_text("Invoice 1", client=bad_json_client)
    assert bad_json_res.success is False
    assert "Invalid or unexpected" in (bad_json_res.error or "")

    unexpected_client = _FakeClient(response=SimpleNamespace(parsed=None, text='{"grand_total": "not-a-number"}'))
    unexpected_res = extract_structured_invoice_from_text("Invoice 2", client=unexpected_client)
    assert unexpected_res.success is False

    rate_limit_client = _FakeClient(error=RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded"))
    rate_res = extract_structured_invoice_from_text("Invoice 3", client=rate_limit_client, retry_delays=())
    assert rate_res.success is False
    assert "rate limit" in (rate_res.error or "").lower()


def test_placeholder_api_key_is_rejected(monkeypatch) -> None:
    from config import get_gemini_api_key

    monkeypatch.setenv("GEMINI_API_KEY", "your-google-ai-studio-api-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    # Ensure placeholder env var does not count as valid when secrets fallback isn't checked
    import config as cfg
    assert cfg._clean_secret("your-google-ai-studio-api-key") is None
    assert cfg._clean_secret("AIzaSyDummyValidLookingKey12345") == "AIzaSyDummyValidLookingKey12345"
    assert callable(get_gemini_api_key)
