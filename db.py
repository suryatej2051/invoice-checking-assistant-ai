"""Relational SQLite persistence, audit logging, transaction safety, and CSV export."""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from checks import compute_clerk_changes
from config import DB_PATH, DEFAULT_CLERK_ID
from schema import (
    AuditLogEntry,
    CheckReason,
    ClerkDecision,
    InvoiceData,
    LineItem,
    StoredInvoiceRecord,
    TriageStatus,
)


class ConcurrencyError(RuntimeError):
    """Raised when an invoice was modified or decided concurrently by another session."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _dec_str(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else str(value)


def _str_dec(value: Optional[str]) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    return Decimal(value)


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def _create_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_name TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            raw_text TEXT NOT NULL DEFAULT '',
            extraction_method TEXT NOT NULL DEFAULT '',
            ocr_used INTEGER NOT NULL DEFAULT 0,
            vendor_name TEXT,
            vendor_address TEXT,
            vendor_tax_id TEXT,
            invoice_number TEXT,
            invoice_date TEXT,
            due_date TEXT,
            po_number TEXT,
            currency TEXT,
            tax_rate TEXT,
            subtotal TEXT,
            tax_amount TEXT,
            discount TEXT,
            other_charges TEXT,
            grand_total TEXT,
            extracted_json TEXT NOT NULL,
            status TEXT NOT NULL,
            decision TEXT NOT NULL,
            decision_reason TEXT,
            decided_by TEXT,
            extraction_error TEXT,
            model_name TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            decided_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_invoices_file_hash ON invoices(file_hash);
        CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);

        CREATE TABLE IF NOT EXISTS line_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
            line_order INTEGER NOT NULL,
            description TEXT,
            quantity TEXT,
            unit_price TEXT,
            tax_rate TEXT,
            tax_amount TEXT,
            line_total TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_line_items_invoice_id ON line_items(invoice_id);

        CREATE TABLE IF NOT EXISTS validation_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
            code TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_validation_invoice_id ON validation_results(invoice_id);

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
            clerk_id TEXT NOT NULL,
            action TEXT NOT NULL,
            field_name TEXT,
            previous_value TEXT,
            updated_value TEXT,
            note TEXT,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_audit_logs_invoice_id ON audit_logs(invoice_id);
        """
    )


def init_db(db_path: Path = DB_PATH) -> None:
    """Initialize relational SQLite tables, safely replacing an empty legacy prototype table."""
    with _connect(db_path) as conn:
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(invoices)").fetchall()
        }
        if existing_cols and "version" not in existing_cols:
            row_count = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
            if row_count == 0:
                conn.execute("DROP TABLE IF EXISTS invoices")
            else:
                conn.execute("ALTER TABLE invoices RENAME TO invoices_legacy")
        _create_tables(conn)


def _hydrate_record(conn: sqlite3.Connection, row: sqlite3.Row) -> StoredInvoiceRecord:
    inv_id = int(row["id"])
    item_rows = conn.execute(
        "SELECT * FROM line_items WHERE invoice_id = ? ORDER BY line_order ASC",
        (inv_id,),
    ).fetchall()
    items = [
        LineItem(
            description=ir["description"],
            quantity=_str_dec(ir["quantity"]),
            unit_price=_str_dec(ir["unit_price"]),
            tax_rate=_str_dec(ir["tax_rate"]),
            tax_amount=_str_dec(ir["tax_amount"]),
            line_total=_str_dec(ir["line_total"]),
        )
        for ir in item_rows
    ]

    val_rows = conn.execute(
        "SELECT code, severity, message FROM validation_results WHERE invoice_id = ? ORDER BY id ASC",
        (inv_id,),
    ).fetchall()
    reasons = [
        CheckReason(code=vr["code"], severity=vr["severity"], message=vr["message"])
        for vr in val_rows
    ]

    final_invoice = InvoiceData(
        vendor_name=row["vendor_name"],
        vendor_address=row["vendor_address"],
        vendor_tax_id=row["vendor_tax_id"],
        invoice_number=row["invoice_number"],
        invoice_date=row["invoice_date"],
        due_date=row["due_date"],
        po_number=row["po_number"],
        currency=row["currency"],
        items=items,
        tax_rate=_str_dec(row["tax_rate"]),
        subtotal=_str_dec(row["subtotal"]),
        tax_amount=_str_dec(row["tax_amount"]),
        discount=_str_dec(row["discount"]),
        other_charges=_str_dec(row["other_charges"]),
        grand_total=_str_dec(row["grand_total"]),
    )

    extracted_invoice = InvoiceData.model_validate_json(row["extracted_json"])

    return StoredInvoiceRecord(
        id=inv_id,
        file_name=row["file_name"],
        file_hash=row["file_hash"],
        mime_type=row["mime_type"],
        raw_text=row["raw_text"],
        extraction_method=row["extraction_method"],
        ocr_used=bool(row["ocr_used"]),
        extracted_invoice=extracted_invoice,
        final_invoice=final_invoice,
        status=row["status"],
        reasons=reasons,
        decision=row["decision"],
        decision_reason=row["decision_reason"],
        decided_by=row["decided_by"],
        extraction_error=row["extraction_error"],
        model_name=row["model_name"],
        version=int(row["version"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        decided_at=row["decided_at"],
    )


def list_invoices(
    db_path: Path = DB_PATH,
    *,
    status_filter: Optional[str] = None,
    search_query: Optional[str] = None,
) -> list[StoredInvoiceRecord]:
    """Return saved invoices ordered newest first, with optional status and text filters."""
    init_db(db_path)
    clauses: list[str] = []
    params: list[object] = []

    if status_filter and status_filter != "ALL":
        clauses.append("status = ?")
        params.append(status_filter)

    if search_query and search_query.strip():
        like = f"%{search_query.strip()}%"
        clauses.append(
            "(COALESCE(vendor_name, '') LIKE ? "
            "OR COALESCE(vendor_tax_id, '') LIKE ? "
            "OR COALESCE(invoice_number, '') LIKE ? "
            "OR COALESCE(po_number, '') LIKE ? "
            "OR file_name LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM invoices {where_sql} ORDER BY id DESC",
            tuple(params),
        ).fetchall()
        return [_hydrate_record(conn, row) for row in rows]


def get_invoice(invoice_id: int, db_path: Path = DB_PATH) -> Optional[StoredInvoiceRecord]:
    """Fetch a single invoice record with its line items and validation results."""
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        if row is None:
            return None
        return _hydrate_record(conn, row)


def list_audit_logs(
    invoice_id: Optional[int] = None, db_path: Path = DB_PATH
) -> list[AuditLogEntry]:
    """Return audit trail entries (newest first), optionally scoped to one invoice."""
    init_db(db_path)
    with _connect(db_path) as conn:
        if invoice_id is not None:
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE invoice_id = ? ORDER BY id DESC",
                (invoice_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC").fetchall()

    return [
        AuditLogEntry(
            id=int(r["id"]),
            invoice_id=int(r["invoice_id"]),
            clerk_id=r["clerk_id"],
            action=r["action"],
            field_name=r["field_name"],
            previous_value=r["previous_value"],
            updated_value=r["updated_value"],
            note=r["note"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def get_dashboard_metrics(db_path: Path = DB_PATH) -> dict[str, int]:
    """Compute summary counts for the Dashboard screen directly from SQLite."""
    init_db(db_path)
    with _connect(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        ready = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE status = ?",
            (TriageStatus.READY_FOR_APPROVAL.value,),
        ).fetchone()[0]
        review = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE status = ?",
            (TriageStatus.NEEDS_REVIEW.value,),
        ).fetchone()[0]
        duplicate = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE status = ?",
            (TriageStatus.LIKELY_DUPLICATE.value,),
        ).fetchone()[0]
        approved = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE decision = ?",
            (ClerkDecision.APPROVED.value,),
        ).fetchone()[0]
        rejected = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE decision = ?",
            (ClerkDecision.REJECTED.value,),
        ).fetchone()[0]
    return {
        "total": int(total),
        "ready_for_approval": int(ready),
        "needs_review": int(review),
        "likely_duplicate": int(duplicate),
        "approved": int(approved),
        "rejected": int(rejected),
    }


def _insert_line_items(
    conn: sqlite3.Connection, invoice_id: int, items: list[LineItem]
) -> None:
    conn.execute("DELETE FROM line_items WHERE invoice_id = ?", (invoice_id,))
    for idx, item in enumerate(items, start=1):
        conn.execute(
            """
            INSERT INTO line_items (
                invoice_id, line_order, description, quantity, unit_price,
                tax_rate, tax_amount, line_total
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                invoice_id,
                idx,
                item.description,
                _dec_str(item.quantity),
                _dec_str(item.unit_price),
                _dec_str(item.tax_rate),
                _dec_str(item.tax_amount),
                _dec_str(item.line_total),
            ),
        )


def _insert_validation_results(
    conn: sqlite3.Connection,
    invoice_id: int,
    reasons: list[CheckReason],
    now_iso: str,
) -> None:
    conn.execute("DELETE FROM validation_results WHERE invoice_id = ?", (invoice_id,))
    for reason in reasons:
        conn.execute(
            """
            INSERT INTO validation_results (invoice_id, code, severity, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (invoice_id, reason.code, reason.severity, reason.message, now_iso),
        )


def _insert_audit_log(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    clerk_id: str,
    action: str,
    now_iso: str,
    field_name: Optional[str] = None,
    previous_value: Optional[str] = None,
    updated_value: Optional[str] = None,
    note: Optional[str] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (
            invoice_id, clerk_id, action, field_name, previous_value,
            updated_value, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            invoice_id,
            clerk_id,
            action,
            field_name,
            previous_value,
            updated_value,
            note,
            now_iso,
        ),
    )


def save_invoice_record(
    *,
    file_name: str,
    file_hash: str,
    mime_type: str,
    extracted: InvoiceData,
    final: InvoiceData,
    status: str,
    reasons: list[CheckReason],
    decision: ClerkDecision,
    decision_reason: Optional[str] = None,
    clerk_id: str = DEFAULT_CLERK_ID,
    raw_text: str = "",
    extraction_method: str = "",
    ocr_used: bool = False,
    extraction_error: Optional[str] = None,
    model_name: Optional[str] = None,
    invoice_id: Optional[int] = None,
    expected_version: Optional[int] = None,
    action_label: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> StoredInvoiceRecord:
    """Persist an invoice, line items, validation findings, and audit trail in one transaction."""
    init_db(db_path)
    now_iso = _utc_now_iso()
    decided_at = now_iso if decision != ClerkDecision.PENDING else None
    decided_by = clerk_id if decision != ClerkDecision.PENDING else None
    extracted_json = extracted.model_dump_json()

    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if invoice_id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO invoices (
                        file_name, file_hash, mime_type, raw_text, extraction_method, ocr_used,
                        vendor_name, vendor_address, vendor_tax_id, invoice_number,
                        invoice_date, due_date, po_number, currency, tax_rate,
                        subtotal, tax_amount, discount, other_charges, grand_total,
                        extracted_json, status, decision, decision_reason, decided_by,
                        extraction_error, model_name, version, created_at, updated_at, decided_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        file_name,
                        file_hash,
                        mime_type,
                        raw_text,
                        extraction_method,
                        1 if ocr_used else 0,
                        final.vendor_name,
                        final.vendor_address,
                        final.vendor_tax_id,
                        final.invoice_number,
                        final.invoice_date,
                        final.due_date,
                        final.po_number,
                        final.currency,
                        _dec_str(final.tax_rate),
                        _dec_str(final.subtotal),
                        _dec_str(final.tax_amount),
                        _dec_str(final.discount),
                        _dec_str(final.other_charges),
                        _dec_str(final.grand_total),
                        extracted_json,
                        status,
                        decision.value,
                        decision_reason,
                        decided_by,
                        extraction_error,
                        model_name,
                        now_iso,
                        now_iso,
                        decided_at,
                    ),
                )
                target_id = int(cursor.lastrowid)
                _insert_line_items(conn, target_id, final.items)
                _insert_validation_results(conn, target_id, reasons, now_iso)

                _insert_audit_log(
                    conn,
                    invoice_id=target_id,
                    clerk_id=clerk_id,
                    action="CREATED",
                    field_name="status",
                    previous_value=None,
                    updated_value=status,
                    note=f"Uploaded '{file_name}' ({extraction_method or 'manual'})",
                    now_iso=now_iso,
                )

                for ch in compute_clerk_changes(extracted, final):
                    _insert_audit_log(
                        conn,
                        invoice_id=target_id,
                        clerk_id=clerk_id,
                        action="EDITED",
                        field_name=ch["field"],
                        previous_value=ch["before"],
                        updated_value=ch["after"],
                        note="Edited before initial save",
                        now_iso=now_iso,
                    )

                if decision != ClerkDecision.PENDING:
                    _insert_audit_log(
                        conn,
                        invoice_id=target_id,
                        clerk_id=clerk_id,
                        action=decision.value,
                        field_name="decision",
                        previous_value=ClerkDecision.PENDING.value,
                        updated_value=decision.value,
                        note=decision_reason,
                        now_iso=now_iso,
                    )
            else:
                prev_row = conn.execute(
                    "SELECT * FROM invoices WHERE id = ?", (invoice_id,)
                ).fetchone()
                if prev_row is None:
                    raise ValueError(f"Invoice #{invoice_id} does not exist.")

                prev_rec = _hydrate_record(conn, prev_row)
                check_version = (
                    expected_version if expected_version is not None else prev_rec.version
                )
                if prev_rec.version != check_version:
                    raise ConcurrencyError(
                        f"Invoice #{invoice_id} was already modified by another session "
                        f"(expected version {check_version}, current version {prev_rec.version}). "
                        "Reload the invoice from History before saving."
                    )

                cur = conn.execute(
                    """
                    UPDATE invoices
                    SET vendor_name = ?,
                        vendor_address = ?,
                        vendor_tax_id = ?,
                        invoice_number = ?,
                        invoice_date = ?,
                        due_date = ?,
                        po_number = ?,
                        currency = ?,
                        tax_rate = ?,
                        subtotal = ?,
                        tax_amount = ?,
                        discount = ?,
                        other_charges = ?,
                        grand_total = ?,
                        status = ?,
                        decision = ?,
                        decision_reason = ?,
                        decided_by = ?,
                        version = version + 1,
                        updated_at = ?,
                        decided_at = ?
                    WHERE id = ? AND version = ?
                    """,
                    (
                        final.vendor_name,
                        final.vendor_address,
                        final.vendor_tax_id,
                        final.invoice_number,
                        final.invoice_date,
                        final.due_date,
                        final.po_number,
                        final.currency,
                        _dec_str(final.tax_rate),
                        _dec_str(final.subtotal),
                        _dec_str(final.tax_amount),
                        _dec_str(final.discount),
                        _dec_str(final.other_charges),
                        _dec_str(final.grand_total),
                        status,
                        decision.value,
                        decision_reason,
                        decided_by,
                        now_iso,
                        decided_at,
                        invoice_id,
                        check_version,
                    ),
                )
                if cur.rowcount == 0:
                    raise ConcurrencyError(
                        f"Concurrent update detected on invoice #{invoice_id}. Please reload."
                    )

                target_id = invoice_id
                _insert_line_items(conn, target_id, final.items)
                _insert_validation_results(conn, target_id, reasons, now_iso)

                for ch in compute_clerk_changes(prev_rec.final_invoice, final):
                    _insert_audit_log(
                        conn,
                        invoice_id=target_id,
                        clerk_id=clerk_id,
                        action="EDITED",
                        field_name=ch["field"],
                        previous_value=ch["before"],
                        updated_value=ch["after"],
                        now_iso=now_iso,
                    )

                if prev_rec.status != status:
                    _insert_audit_log(
                        conn,
                        invoice_id=target_id,
                        clerk_id=clerk_id,
                        action=action_label or "RECHECKED",
                        field_name="status",
                        previous_value=prev_rec.status,
                        updated_value=status,
                        now_iso=now_iso,
                    )

                if prev_rec.decision != decision.value or (
                    decision != ClerkDecision.PENDING and decision_reason != prev_rec.decision_reason
                ):
                    _insert_audit_log(
                        conn,
                        invoice_id=target_id,
                        clerk_id=clerk_id,
                        action=decision.value,
                        field_name="decision",
                        previous_value=prev_rec.decision,
                        updated_value=decision.value,
                        note=decision_reason,
                        now_iso=now_iso,
                    )

            conn.execute("COMMIT")
            saved_row = conn.execute(
                "SELECT * FROM invoices WHERE id = ?", (target_id,)
            ).fetchone()
            return _hydrate_record(conn, saved_row)
        except Exception:
            conn.execute("ROLLBACK")
            raise


def export_invoices_csv(records: list[StoredInvoiceRecord]) -> str:
    """Serialize stored invoice records to CSV for download."""
    fieldnames = [
        "id",
        "file_name",
        "status",
        "decision",
        "decided_by",
        "decision_reason",
        "vendor_name",
        "vendor_tax_id",
        "invoice_number",
        "po_number",
        "invoice_date",
        "due_date",
        "currency",
        "tax_rate",
        "subtotal",
        "tax_amount",
        "discount",
        "other_charges",
        "grand_total",
        "line_item_count",
        "reasons",
        "extraction_method",
        "ocr_used",
        "extraction_error",
        "model_name",
        "file_hash",
        "version",
        "created_at",
        "decided_at",
    ]

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    for rec in records:
        inv = rec.final_invoice
        reasons_text = (
            " | ".join(r.message for r in rec.reasons) if rec.reasons else "None"
        )
        writer.writerow(
            {
                "id": rec.id,
                "file_name": rec.file_name,
                "status": rec.status,
                "decision": rec.decision,
                "decided_by": rec.decided_by or "",
                "decision_reason": rec.decision_reason or "",
                "vendor_name": inv.vendor_name or "",
                "vendor_tax_id": inv.vendor_tax_id or "",
                "invoice_number": inv.invoice_number or "",
                "po_number": inv.po_number or "",
                "invoice_date": inv.invoice_date or "",
                "due_date": inv.due_date or "",
                "currency": inv.currency or "",
                "tax_rate": _dec_str(inv.tax_rate) or "",
                "subtotal": _dec_str(inv.subtotal) or "",
                "tax_amount": _dec_str(inv.tax_amount) or "",
                "discount": _dec_str(inv.discount) or "",
                "other_charges": _dec_str(inv.other_charges) or "",
                "grand_total": _dec_str(inv.grand_total) or "",
                "line_item_count": len(inv.items),
                "reasons": reasons_text,
                "extraction_method": rec.extraction_method,
                "ocr_used": rec.ocr_used,
                "extraction_error": rec.extraction_error or "",
                "model_name": rec.model_name or "",
                "file_hash": rec.file_hash,
                "version": rec.version,
                "created_at": rec.created_at,
                "decided_at": rec.decided_at or "",
            }
        )

    return output.getvalue()
