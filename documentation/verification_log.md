# Verification Log

This log records the checks actually executed during development of the Invoice Checking Assistant. It distinguishes automated test results, environment verification, and live integration checks.

Checks that were not independently executed are explicitly identified as not verified. Automated tests using mocked services do not establish that the corresponding external service works correctly for every real invoice.

---

## 1. Environment Status Observed

| Dependency / Check | Observed Status | Notes |
|---|---|---|
| Python Virtual Environment | Verified | Python 3.14.10 |
| PyMuPDF | Installed and tested | Used for PDF text extraction and rendering |
| RapidFuzz | Installed and tested | Used for fuzzy duplicate matching |
| Tesseract OCR | Installed and verified | Version 5.5.0 |
| pytesseract | Installed | Python interface for Tesseract OCR |
| Pillow | Installed | Image processing and preprocessing |
| Gemini API Configuration | Configured | API key stored in `.streamlit/secrets.toml`; application detects the configuration |
| SQLite | Tested | Invoice records, validation results, and audit history |
| pytest | Verified | Latest full test run: 29 passed |
| Streamlit AppTest | Verified | Application page and workflow tests |

**Important verification distinction:** Detecting a configured Gemini API key confirms that the application can read its configuration. It does not, by itself, prove that live Gemini extraction succeeds for every invoice.

---

## 2. Automated Test Results

**Latest full test execution:**

```text
29 passed in 7.20s
```

The automated test suite covers the following areas:

| Test Area | Verification Scope |
|---|---|
| Invoice Extraction | Extraction logic and controlled test responses |
| Invoice Validation | Required fields, date checks, arithmetic, and financial calculations |
| Duplicate Detection | File hash, normalized identifiers, and fuzzy matching |
| Database | Invoice persistence and audit records |
| Sample Invoices | Synthetic sample data and expected test cases |
| Application Workflow | Streamlit application smoke and workflow checks |

The test suite uses controlled or mocked responses where external services are involved. Therefore, passing automated tests verifies the tested application logic, not the accuracy of every live AI extraction.

---

## 3. Synthetic Invoice Test Scenarios

Seven synthetic invoice samples are included in the project for demonstrating and testing different conditions.

| Sample File | Intended Scenario | Expected Behaviour |
|---|---|---|
| `01_clean_digital.pdf` | Clean digital invoice | Extract fields and validate invoice calculations |
| `02_scanned_invoice.png` | Scanned invoice | Use OCR to extract readable invoice information |
| `03_missing_due_date.pdf` | Missing due date | Allow the missing due date if other mandatory checks pass |
| `04_wrong_grand_total.pdf` | Incorrect grand total | Flag the calculation discrepancy for review |
| `05_duplicate_invoice.pdf` | Duplicate invoice | Identify a potential duplicate and prevent approval until resolved |
| `06_poor_quality_scan.jpg` | Poor-quality scan | Flag incomplete or unreliable extraction for human review |
| `07_varied_date_formats.pdf` | Different date formats | Parse supported date formats and validate date relationships |

**Testing status:**

- Automated test coverage for extraction, validation, duplicate detection, database operations, sample data, and application workflow: passed as part of the 29-test suite.
- Tesseract OCR installation: verified.
- Gemini API configuration: detected by the application.
- Live Gemini extraction for all seven samples: not independently verified as a complete test matrix.
- Individual live extraction accuracy should not be inferred from mocked automated test results.

---

## 4. Application Workflow Verification

The Streamlit application contains five main pages:

1. Accounts Payable Dashboard
2. Upload Invoice
3. Invoice Review
4. Invoice History
5. Audit History

The application workflow includes:

- Uploading supported invoice files.
- Extracting invoice information.
- Validating required fields and financial calculations.
- Checking for possible duplicate invoices.
- Displaying validation issues for human review.
- Recording invoice review decisions.
- Maintaining invoice and audit history.

The application was exercised through Streamlit during development, and automated application smoke/workflow tests passed.

---

## 5. Duplicate Detection Verification

The application uses multiple checks to identify potential duplicate invoices:

- SHA-256 file hashing for identical files.
- Normalized vendor name and invoice number comparison.
- Tax ID and invoice number comparison.
- Vendor or tax ID combined with invoice date and invoice total.
- Fuzzy matching using RapidFuzz for approximate vendor and invoice number matches.

A matching amount alone is not treated as sufficient evidence of a duplicate.

Potential duplicates are flagged for investigation rather than automatically treated as confirmed fraud. Human review is required before a final decision.

---

## 6. Financial Validation Verification

Financial validation uses Python's `Decimal` type to avoid common floating-point arithmetic issues.

The application checks:

- Line-item calculations.
- Subtotal calculations.
- Tax calculations where applicable.
- Grand-total consistency.
- Configured tolerance for rounding differences.

The current prototype uses a configured tolerance of `Decimal("1.00")`. This is a development assumption and should be confirmed against the organisation's accounting policy before production use.

A discrepancy within the configured tolerance does not remove the need for appropriate human review where other issues exist.

---

## 7. Database and Audit Verification

SQLite is used to maintain:

- Invoice metadata.
- Extracted invoice fields.
- Invoice line items.
- Validation results.
- Duplicate-check information.
- Human review decisions.
- Audit history.

Database tests passed as part of the automated test suite.

The application records review actions to support traceability. Uploaded PDF and image files are not stored as database binary objects.

---

## 8. Security and Configuration Checks

The project uses environment-based configuration for sensitive API credentials.

The following files and directories are excluded from Git using `.gitignore`:

- `.env`
- `.streamlit/secrets.toml`
- `uploads/`
- Local SQLite database files
- `.venv/`

Example configuration files are provided without real credentials.

The actual Gemini API key must remain private and must never be committed to the public repository.

---

## 9. Known Limitations and Unverified Areas

The following items are not claimed as fully verified:

- Live Gemini extraction accuracy across all seven synthetic samples.
- OCR accuracy for every scan quality, handwriting style, or language.
- Production deployment and cloud database persistence.
- Integration with a supplier master database, purchase-order system, or ERP.
- Production authentication and role-based access control.
- Performance under concurrent production workloads.

The prototype is intended to demonstrate invoice extraction, deterministic validation, duplicate detection, human review, and auditability. It is not presented as a production-ready accounts payable platform.

---

## 10. Final Verification Summary

| Area | Result |
|---|---|
| Python environment | Verified |
| Required Python dependencies | Installed |
| Tesseract OCR 5.5.0 | Installed and verified |
| Gemini API configuration | Configured and detected |
| Automated test suite | 29 passed |
| SQLite operations | Tested |
| Streamlit application workflow | Tested |
| Live Gemini extraction across all samples | Not fully verified |
| Production deployment | Not performed |

**Conclusion**

The project passed its latest automated test run with 29 passing tests. The Python validation logic, duplicate-detection logic, database operations, and application workflow were tested during development.

The Gemini API configuration and Tesseract OCR installation were verified. However, successful configuration and automated tests should not be interpreted as proof of live AI extraction accuracy for every invoice scenario.

This verification log reports observed development results and clearly identifies areas that require further integration or production testing.