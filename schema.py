"""Pydantic schemas and Decimal-safe domain models for invoice extraction and validation."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Annotated, Any, Optional

from pydantic import BaseModel, BeforeValidator, Field, model_validator


def _coerce_optional_decimal(value: Any) -> Optional[Decimal]:
    """Convert numbers or formatted numeric strings into Decimal, rejecting NaN/Inf/garbage."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid financial number.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal is not allowed.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("Non-finite float is not allowed.")
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"null", "none", "n/a", "na", "-"}:
            return None
        # Remove thousands separators and spaces around sign
        cleaned = cleaned.replace(",", "").replace(" ", "")
        try:
            dec = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Could not parse '{value}' as Decimal.") from exc
        if not dec.is_finite():
            raise ValueError("Non-finite Decimal is not allowed.")
        return dec
    raise ValueError(f"Unsupported numeric type: {type(value).__name__}")


OptionalDecimal = Annotated[Optional[Decimal], BeforeValidator(_coerce_optional_decimal)]


class TriageStatus(str, Enum):
    LIKELY_DUPLICATE = "LIKELY DUPLICATE"
    NEEDS_REVIEW = "NEEDS REVIEW"
    READY_FOR_APPROVAL = "READY FOR APPROVAL"


class ClerkDecision(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class LineItem(BaseModel):
    """Single invoice line item extracted as data without calculation."""

    description: Optional[str] = Field(
        default=None, description="Item or service description as printed."
    )
    quantity: OptionalDecimal = Field(
        default=None, description="Quantity billed, or null if unreadable."
    )
    unit_price: OptionalDecimal = Field(
        default=None, description="Unit price, or null if unreadable."
    )
    tax_rate: OptionalDecimal = Field(
        default=None, description="Line-item tax rate percentage (e.g. 20 for 20%), or null."
    )
    tax_amount: OptionalDecimal = Field(
        default=None, description="Line-item tax amount if printed separately, or null."
    )
    line_total: OptionalDecimal = Field(
        default=None, description="Line total amount as printed, or null if unreadable."
    )

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_amount_key(cls, data: Any) -> Any:
        if isinstance(data, dict) and "line_total" not in data and "amount" in data:
            copied = dict(data)
            copied["line_total"] = copied.get("amount")
            return copied
        return data


class InvoiceData(BaseModel):
    """Structured fields extracted from a supplier invoice."""

    vendor_name: Optional[str] = Field(
        default=None, description="Supplier or vendor name as printed."
    )
    vendor_address: Optional[str] = Field(
        default=None, description="Supplier mailing address as printed, or null."
    )
    vendor_tax_id: Optional[str] = Field(
        default=None, description="Supplier VAT/GST/EIN/TIN tax ID as printed, or null."
    )
    invoice_number: Optional[str] = Field(
        default=None, description="Invoice reference or number as printed."
    )
    invoice_date: Optional[str] = Field(
        default=None, description="Invoice issue date (YYYY-MM-DD if clear), or null."
    )
    due_date: Optional[str] = Field(
        default=None, description="Payment due date (YYYY-MM-DD if clear), or null."
    )
    po_number: Optional[str] = Field(
        default=None, description="Purchase order (PO) number if printed, or null."
    )
    currency: Optional[str] = Field(
        default=None, description="Currency code or symbol as printed (e.g. GBP, USD)."
    )
    items: list[LineItem] = Field(
        default_factory=list, description="Extracted line items."
    )
    tax_rate: OptionalDecimal = Field(
        default=None, description="Overall tax rate percentage (e.g. 20 for 20%), or null."
    )
    subtotal: OptionalDecimal = Field(
        default=None, description="Invoice subtotal before tax/charges, or null."
    )
    tax_amount: OptionalDecimal = Field(
        default=None, description="Total tax / VAT / GST amount, or null."
    )
    discount: OptionalDecimal = Field(
        default=None, description="Discount amount (positive number if deducted), or null."
    )
    other_charges: OptionalDecimal = Field(
        default=None, description="Shipping, delivery, or other charges, or null."
    )
    grand_total: OptionalDecimal = Field(
        default=None, description="Final invoice grand total payable, or null."
    )

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_field_names(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        copied = dict(data)
        if "vendor_name" not in copied and "vendor" in copied:
            copied["vendor_name"] = copied.get("vendor")
        if "tax_amount" not in copied and "tax" in copied:
            copied["tax_amount"] = copied.get("tax")
        if "grand_total" not in copied and "total" in copied:
            copied["grand_total"] = copied.get("total")
        return copied


class DocumentTextResult(BaseModel):
    """Result from PyMuPDF or Tesseract OCR text extraction."""

    raw_text: str = ""
    page_count: int = 0
    extraction_method: str = ""  # "pymupdf_text" | "tesseract_ocr" | "failed"
    ocr_used: bool = False
    success: bool = False
    error: Optional[str] = None


class ExtractionResult(BaseModel):
    """Result wrapper combining text extraction/OCR and Gemini JSON structuring."""

    invoice: InvoiceData = Field(default_factory=InvoiceData)
    raw_text: str = ""
    extraction_method: str = ""
    ocr_used: bool = False
    ocr_error: Optional[str] = None
    ai_error: Optional[str] = None
    success: bool = False
    error: Optional[str] = None
    model_name: str = ""
    raw_ai_response: Optional[str] = None


class CheckReason(BaseModel):
    """Single validation finding explaining why an invoice was flagged or marked duplicate."""

    code: str
    severity: str  # "duplicate" | "possible_duplicate" | "review"
    message: str


class DuplicateMatch(BaseModel):
    """Reference to an existing saved invoice that triggered an exact or fuzzy duplicate rule."""

    existing_id: int
    match_kind: str  # "exact" | "fuzzy"
    match_type: str
    similarity_score: Optional[float] = None
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    grand_total: Optional[Decimal] = None
    decision: Optional[str] = None


class CheckResult(BaseModel):
    """Aggregate deterministic evaluation of an invoice."""

    status: TriageStatus
    reasons: list[CheckReason] = Field(default_factory=list)
    duplicate_matches: list[DuplicateMatch] = Field(default_factory=list)
    requires_approval_reason: bool = False


class AuditLogEntry(BaseModel):
    """Single audit trail record for clerk actions and field modifications."""

    id: int
    invoice_id: int
    clerk_id: str
    action: str
    field_name: Optional[str] = None
    previous_value: Optional[str] = None
    updated_value: Optional[str] = None
    note: Optional[str] = None
    created_at: str


class StoredInvoiceRecord(BaseModel):
    """Invoice row hydrated from SQLite along with its relational items and checks."""

    id: int
    file_name: str
    file_hash: str
    mime_type: str
    raw_text: str = ""
    extraction_method: str = ""
    ocr_used: bool = False
    extracted_invoice: InvoiceData
    final_invoice: InvoiceData
    status: str
    reasons: list[CheckReason] = Field(default_factory=list)
    decision: str
    decision_reason: Optional[str] = None
    decided_by: Optional[str] = None
    extraction_error: Optional[str] = None
    model_name: Optional[str] = None
    version: int = 1
    created_at: str
    updated_at: str
    decided_at: Optional[str] = None
