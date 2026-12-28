# Verification Log

This log records only **actually executed** checks and observed outputs. Checks requiring external credentials (`GEMINI_API_KEY`) or local system binaries (`tesseract`) that are not configured in this environment are explicitly marked as **NOT RUN**—no results are fabricated.

---

## 1. Environment Status Observed

| Dependency / Check | Observed Status | Notes |
| --- | --- | --- |
| Python Virtual Environment | Verified (`Python 3.14.10`) | Located at `.venv/` |
| `PyMuPDF` (`pymupdf==2.3`) | Verified | Extracts digital PDF text & renders PDF pages cleanly |
| `RapidFuzz` (`rapidfuzz==4.0.1`) | Verified | Fuzzy vendor & invoice-number duplicate scoring |
| `Tesseract OCR` binary | **NOT INSTALLED on host PATH** | `tesseract` executable not found on this machine; missing-Tesseract fallback tested and handled gracefully |
| `GEMINI_API_KEY` | **NOT CONFIGURED in environment** | Live Gemini 2.5 Flash API calls not run here; tested via mocked `google-genai` clients |

---

## 2. Automated Test Suite Results (`pytest -v`)

Executed after Stage 5 updates (`28 passed in 11.19s`):

| Test Module | Scope Verified | Result | Notes |
| --- | --- | --- | --- |
| `tests/test_extraction.py` | PyMuPDF digital PDF text extraction & preservation, scanned PDF OCR trigger, missing Tesseract fallback, mocked `pytesseract` OCR, Gemini JSON/Pydantic `Decimal` validation, empty doc / bad JSON / unexpected schema / `429` rate-limit handling | **PASSED (5/5)** | Mocked Gemini client & mocked `pytesseract` |
| `tests/test_checks.py` | Required fields, missing due date allowed, 6 date formats, future/inverted/invalid dates, `Decimal` precision, rounding tolerance, tax-inclusive line items | **PASSED (15/15)** | Deterministic Python |
| `tests/test_duplicates.py` | Normalized invoice number, file hash, vendor+number, tax ID+number, `RapidFuzz` fuzzy vendor+number, no amount-only false positives, status precedence | **PASSED (3/3)** | Deterministic Python |
| `tests/test_database.py` | Relational SQLite (`invoices`, `line_items`, `validation_results`, `audit_logs`), duplicate storage allowed, `ConcurrencyError` on stale version, search/filter/metrics, CSV export | **PASSED (3/3)** | Uses `tmp_path` SQLite DB |
| `tests/test_samples.py` | Generates all 7 synthetic scenarios (`samples/`), verifies 2-page PDF and JPEG image, runs end-to-end mocked extraction + checks + SQLite save across all 7 scenarios | **PASSED (1/1)** | Mocked Gemini & `pytesseract` |
| `tests/test_app_smoke.py` | Streamlit `AppTest` rendering all 5 pages (`Dashboard`, `Upload Invoice`, `Invoice Review`, `Invoice History`, `Audit History`), blocks flagged approval without reason, saves with reason | **PASSED (1/1)** | Headless Streamlit `AppTest` |

---

## 3. Seven Synthetic Scenarios — Live API & OCR Verification Matrix

Populate the **Observed Status (Live)** and **Notes / Discrepancies** columns after running `streamlit run app.py` with a real `GEMINI_API_KEY` and local Tesseract OCR installed.

| # | Sample File | Scenario | Expected Triage Status | Automated Mocked Test | Live Gemini + OCR Run | Notes / Incorrect Extractions |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `samples/01_clean_digital.pdf` | Clean digital PDF | `READY FOR APPROVAL` | Passed | *Not yet run* | |
| 2 | `samples/02_scanned_invoice.png` | Scanned PNG invoice | `READY FOR APPROVAL` (with OCR) | Passed (mocked OCR) | *Not yet run* | Requires Tesseract installed |
| 3 | `samples/03_missing_due_date.pdf` | Missing due date | `READY FOR APPROVAL` | Passed | *Not yet run* | |
| 4 | `samples/04_wrong_grand_total.pdf` | Incorrect grand total (590 vs 540) | `NEEDS REVIEW` | Passed | *Not yet run* | |
| 5 | `samples/05_duplicate_invoice.pdf` | Duplicate of #1 (`inv 2026 01041`) | `LIKELY DUPLICATE` | Passed | *Not yet run* | Run after saving #1 |
| 6 | `samples/06_poor_quality_scan.jpg` | Crooked/blurred JPEG scan | `NEEDS REVIEW` | Passed (OCR failure -> Review) | *Not yet run* | Requires Tesseract installed |
| 7 | `samples/07_varied_date_formats.pdf` | Multi-page PDF (`16 Dec 2026`, `15/01/2027`) | `READY FOR APPROVAL` | Passed | *Not yet run* | |
