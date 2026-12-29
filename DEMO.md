# Demo Script (3–5 Minutes): Invoice Checking Assistant

**Target duration:** Approximately 4 minutes

## Setup Before Recording

1. Open the project folder in VS Code.
2. Activate the existing Python virtual environment.
3. Confirm that Tesseract OCR is installed.
4. Ensure the Gemini API key is configured in `.streamlit/secrets.toml`.
5. Start the application:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

6. Open the application in your browser.
7. Use the synthetic sample invoices provided in the `samples/` folder.

**Important:** Use a fresh database only if you want a clean demonstration. Back up any existing records before deleting a database file.

---

## 0:00–0:40 | Problem and Solution

**Show:** Accounts Payable Dashboard.

**Say:**

"Accounts payable teams receive invoices in different formats, including digital PDFs and scanned documents. Manually checking every invoice can lead to data-entry mistakes, incorrect totals, and duplicate payments.

I developed an Invoice Checking Assistant using Python and Streamlit, with Gemini AI for information extraction, deterministic Python validation, duplicate detection, and SQLite for record management.

The key idea is simple: AI extracts the information, Python verifies the calculations and business rules, the database maintains records, and a human makes the final decision. The application never automatically approves or pays invoices."

---

## 0:40–1:30 | Upload and Invoice Extraction

**Action:**

1. Open Upload Invoice.
2. Select `01_clean_digital.pdf`.
3. Start the invoice extraction and review process.

**Show:** Extracted invoice information and validation results.

**Say:**

"Here I am uploading a sample digital invoice. The application extracts important information such as the vendor name, invoice number, dates, line items, and invoice totals.

The extracted information is then checked using Python validation rules. These checks include mandatory fields, date consistency, line-item calculations, subtotal, tax, and grand-total verification.

If all required checks pass, the invoice can be marked READY FOR APPROVAL. However, the final decision still belongs to the human reviewer."

---

## 1:30–2:15 | Duplicate Invoice Detection

**Action:**

1. Upload `05_duplicate_invoice.pdf`.
2. Review the duplicate detection result.

**Show:** Duplicate warning and the associated invoice information.

**Say:**

"Duplicate invoices are another important problem in accounts payable. A supplier might submit an invoice more than once, sometimes with a slightly different file format.

The application checks file hashes, invoice identifiers, vendor information, and fuzzy matching rules to identify potential duplicates.

When a possible duplicate is detected, the application flags it for human investigation instead of treating it as an automatically confirmed fraud case."

---

## 2:15–3:10 | Financial Validation and Human Review

**Action:**

1. Upload `04_wrong_grand_total.pdf`.
2. Open the invoice review screen.
3. Examine the validation results.

**Show:** Financial discrepancy and review information.

**Say:**

"Now let's look at an invoice containing an incorrect grand total.

The application independently calculates the expected financial values using Python's Decimal arithmetic and compares them with the extracted invoice values.

If a discrepancy is detected, the invoice is flagged for review. The reviewer can examine the original document, inspect the extracted information, and take an appropriate decision.

This separation between AI extraction and deterministic validation is important because an AI-generated result should not automatically be trusted for financial processing."

---

## 3:10–4:00 | Invoice History, Audit Trail, and Conclusion

**Action:**

1. Open Invoice History.
2. Show previously processed invoices.
3. Open Audit History.
4. Demonstrate available review and audit information.

**Say:**

"The application also maintains invoice history and audit records. This helps the accounts team track previously processed invoices, validation outcomes, and human review decisions.

The prototype uses SQLite for local data persistence. It demonstrates the core invoice-processing workflow, but production deployment would require additional infrastructure, authentication, secure persistent storage, and integration with supplier and purchase-order systems.

The main objective of this project is to reduce manual invoice checking while maintaining financial validation, duplicate detection, transparency, and human control.

Thank you."

---

**Demonstration Note**

Use fictional invoice data only. Show actual application results during recording. Do not claim successful live extraction, validation, or approval for a scenario unless you have personally demonstrated it.