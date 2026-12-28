# Demo Script (3–5 Minutes): The Invoice That Almost Got Paid

**Target length:** ~4 minutes  
**Setup before recording:**
- Run `python make_samples.py` so `samples/` contains all 6 fictional invoices.
- Start with a clean database (delete `invoice_triage.db` if needed) and `streamlit run app.py` open in your browser.
- Have `GEMINI_API_KEY` configured in `.streamlit/secrets.toml` (or environment).

---

## 0:00 – 0:40 | The Problem & Architecture
- **Show:** `README.md` / `Upload` screen.
- **Say:**
  "A city council accounts team gets hundreds of supplier invoices every week as PDFs and scans. Staff retype them manually, math errors slip through, and last month an invoice was paid twice. I built a triage prototype using Streamlit, Gemini Flash via the `google-genai` SDK, Pydantic, deterministic Python validation rules, and SQLite. Crucially, the AI only transcribes what's printed—it never guesses missing numbers, never runs the math checks, and the app never auto-approves or pays an invoice."

## 0:40 – 1:30 | Clean Invoice & Side-by-Side Review
- **Action:** On **Upload**, select or upload `samples/01_clean.pdf` and click **Extract & Review Invoice**.
- **Show:** The **Review** screen with the rendered PDF on the left and editable fields + line items on the right.
- **Say:**
  "Gemini Flash extracts the vendor, invoice number, dates, currency, line items, and totals into a strict Pydantic schema. Our deterministic rules check required fields, dates, line-item math, subtotal, grand total within a tolerance of 1, and duplicate history. Here everything passes, so the status banner shows **Ready to approve**. Even when clean, a clerk must still click **Approve**."
- **Action:** Click **Approve**, then switch briefly to **History** to show record #1 saved.

## 1:30 – 2:15 | Catching "The Invoice That Almost Got Paid" (Duplicate)
- **Action:** Go back to **Upload**, load `samples/03_duplicate.pdf`, and click **Extract & Review Invoice**.
- **Show:** Red **Likely duplicate** banner listing the matched invoice ID and rule.
- **Say:**
  "Now a supplier re-sends the same bill as a slightly re-formatted PDF with `inv 2026 01041` instead of `INV-2026-1041`. Even though the file hash is different and the casing, spaces, hyphens, and leading zeros changed, our normalization catches it immediately and flags **Likely duplicate**. If I click **Approve** without typing a reason, the app blocks it. I can **Reject** it straight into the audit log."
- **Action:** Click **Approve** with empty note to show the validation guard, type `"Confirmed duplicate of INV-2026-1041"`, and click **Reject**.

## 2:15 – 3:15 | Wrong Total, Missing Fields & Live Re-check
- **Action:** Upload `samples/02_wrong_total.pdf`.
- **Show:** Amber **Needs review** banner showing the `TOTAL_MISMATCH` explanation (expected 540.00 vs printed 590.00).
- **Say:**
  "Here the supplier printed a total of £590 when subtotal £450 plus £90 VAT equals £540. The clerk sees the original invoice right beside the editable fields. Suppose the clerk verifies with the supplier or corrects a transcription typo—editing the field and clicking **Re-check** reruns all deterministic rules live. If a flagged invoice is ever approved, a typed reason is mandatory."
- **Action:** Optionally show `05_rotated_blurry_scan.jpg` or `06_multipage.pdf` (showing multi-page PDF rendering on the left!).

## 3:15 – 4:00 | History, Audit Diff & Limits
- **Action:** Open **History**, expand a record with clerk edits, and click **Download History CSV**.
- **Say:**
  "Finally, **History** shows every reviewed invoice, its status, the clerk's decision and reason, and the exact field-level diff between what AI extracted and what the clerk saved, all exportable as CSV. Before wrapping up: this is a demo prototype using fictional data and local SQLite—on free hosting like Streamlit Cloud, SQLite resets on container restarts, so production would move to managed Postgres, encrypted file storage, and council PO/supplier matching. Thank you!"
