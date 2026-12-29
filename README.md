# Invoice Checking Assistant using AI

**Author:** Gedda Surya Teja

An AI-assisted invoice extraction and accounts payable triage prototype built for a city council finance team.

The application allows a clerk to upload supplier invoices in PDF or image format, extract structured invoice information using AI, verify financial calculations using deterministic Python checks, identify potential duplicate invoices, and record human approval or rejection decisions with an audit trail.

**Core principle: AI extracts. Python verifies. The database remembers. A human decides.**

---

## 1. The Problem

A city council's accounts payable team receives hundreds of supplier invoices every week in the form of digital PDFs and scanned documents.

Manually entering invoice information into a payment system is time-consuming and creates opportunities for mistakes. Important details can be missed, incorrect totals can go unnoticed, and duplicate invoices may result in the same supplier being paid twice.

The main problem is not simply reading an invoice. It is helping the accounts team determine whether the extracted information is complete, financially consistent, and potentially duplicated before a clerk makes an approval decision.

I built this prototype to reduce manual data-entry effort and provide an additional verification step before invoices move forward.

The application does not make payment decisions automatically. It highlights potential problems and keeps the final decision with the human clerk.

## 2. Questions and Assumptions

Before deploying this tool for a real council, I would clarify the following requirements with its finance and accounts payable teams.

| Area | Question to ask | Current assumption |
|---|---|---|
| Duplicate detection | What exactly makes two invoices duplicates? | Use document hashes, normalized vendor and invoice numbers, tax IDs, and supporting date/amount comparisons. |
| Supplier information | Is there an approved supplier register? | Supplier master-data integration is not currently available. |
| Purchase orders | Must every invoice contain a valid PO number? | PO number is extracted when available; matching against an official PO system is not implemented. |
| Missing information | Which fields are mandatory for approval? | Vendor name, invoice number, invoice date, grand total, and valid line-item information are required. |
| Due dates | Can an invoice be payable immediately without a due date? | A missing due date is permitted; an invalid due date is flagged. |
| Currency | Which currencies and exchange-rate rules are supported? | Invoice currency is extracted and retained. Currency conversion is not performed. |
| Financial tolerance | What rounding differences are acceptable? | A configured arithmetic tolerance of 1.00 currency unit is currently used and must be confirmed by the council. |
| Privacy | Can invoice text be processed by an external AI service? | Extracted text is sent to the Google Gemini API for structuring. Only synthetic data should be used in this public prototype. |
| Approval authority | Who can approve invoices, and what amounts require escalation? | A clerk identifier is recorded, but production authentication and role-based permissions are not implemented. |
| Credit notes | How should negative totals and credit notes be handled? | These require an agreed business rule before production use. |
| Integration | Which finance or ERP system receives approved invoices? | The prototype provides invoice history and CSV export; direct ERP integration is not implemented. |

The detailed questions and assumptions are documented in `documentation/questions_and_assumptions.md`.

## 3. Key Assumptions and Business Rules

Since the council's complete business rules and internal systems were not provided, I made the following assumptions to build a working prototype.

### Human approval is mandatory

The application never automatically approves invoices or initiates payments.

### Three triage statuses

- **READY FOR APPROVAL:** Mandatory information and deterministic checks have passed. A clerk must still approve it.
- **NEEDS REVIEW:** Required information is missing, dates or financial calculations are inconsistent, or extraction needs human verification.
- **LIKELY DUPLICATE:** A matching or suspiciously similar invoice has been detected.

### Duplicate detection

The application uses multiple signals:

- Exact SHA-256 document hash.
- Normalized vendor name and invoice number.
- Vendor tax ID and normalized invoice number.
- Supporting vendor/tax ID, invoice date, and grand-total comparisons.
- RapidFuzz similarity checks for suspiciously similar records.

Similar amounts alone are never sufficient to identify a duplicate.

### Missing due dates

A missing due date is permitted and does not automatically trigger review. Missing mandatory fields and invalid date relationships are flagged.

### Deterministic financial verification

Python's `Decimal` is used for financial calculations instead of relying on AI-generated arithmetic.

A configured tolerance of `Decimal("1.00")` is currently used. This is a prototype assumption, not an approved council accounting policy.

### Human review for exceptions

A typed reason is required for applicable review decisions. Duplicate and incorrect-total cases are protected by approval restrictions until the issue is resolved and rechecked.

### Prototype data

Synthetic invoices are used for testing. The application does not include production authentication, supplier-register integration, or persistent cloud database infrastructure.

## 4. What I Built and How It Works

### Application Features

The application contains five main pages.

| Page | Functionality |
|---|---|
| Accounts Payable Dashboard | Displays invoice counts, approval statuses, rejected invoices, and recently processed records. |
| Upload Invoice | Accepts PDF and image invoices for processing. |
| Invoice Review | Displays extracted invoice information, validation results, and approval/rejection controls. |
| Invoice History | Allows clerks to review previously processed invoices. |
| Audit History | Displays recorded invoice decisions and changes. |

### Processing Workflow

1. A clerk uploads a PDF, JPG, JPEG, or PNG invoice.
2. PyMuPDF extracts text from digital PDFs.
3. Tesseract OCR processes scanned PDFs and images when required.
4. Gemini 2.5 Flash converts extracted text into structured invoice information.
5. Pydantic validates the structured data.
6. Python performs deterministic checks on mandatory fields, dates, line items, tax, subtotal, and grand total.
7. SQLite and RapidFuzz help identify exact and suspicious duplicate invoices.
8. The application assigns a triage status and displays the reasons for review.
9. The clerk can inspect and correct extracted information, re-run checks, and record an appropriate decision.
10. Invoice information and decision history are stored in SQLite.

### Architecture and Technology Stack

| Component | Technology | Responsibility |
|---|---|---|
| User interface | Streamlit | Five-page web application |
| Digital PDF extraction | PyMuPDF | Extract text from digital PDFs |
| Scanned document extraction | Tesseract OCR, pytesseract, Pillow | OCR and image preprocessing |
| AI structuring | Gemini 2.5 Flash, google-genai | Convert extracted text into structured invoice JSON |
| Data validation | Pydantic v2 | Validate structured invoice fields |
| Financial verification | Python Decimal | Check invoice calculations and totals |
| Duplicate detection | RapidFuzz, SHA-256 | Identify exact and suspicious duplicates |
| Database | SQLite | Store invoices, line items, validation results, and audit records |
| Testing | pytest, Streamlit AppTest | Automated functional and UI tests |

### Project Structure

```text
invoice-checking-assistant-ai/
│
├── app.py
├── extract.py
├── schema.py
├── checks.py
├── db.py
├── config.py
├── make_samples.py
│
├── samples/
│   ├── 01_clean_digital.pdf
│   ├── 02_scanned_invoice.png
│   ├── 03_missing_due_date.pdf
│   ├── 04_wrong_grand_total.pdf
│   ├── 05_duplicate_invoice.pdf
│   ├── 06_poor_quality_scan.jpg
│   ├── 07_varied_date_formats.pdf
│   └── expected.json
│
├── tests/
│   ├── test_app_smoke.py
│   ├── test_checks.py
│   ├── test_database.py
│   ├── test_duplicates.py
│   ├── test_extraction.py
│   └── test_samples.py
│
├── documentation/
│   ├── questions_and_assumptions.md
│   └── verification_log.md
│
├── .streamlit/
│   ├── config.toml
│   └── secrets.toml.example
│
├── requirements.txt
├── packages.txt
├── .env.example
├── .gitignore
├── README.md
├── DEMO.md
└── DEPLOY.md
```

## 5. How to Run the Application

### Prerequisites

- Python 3.11 or later.
- Google AI Studio API key for Gemini.
- Tesseract OCR for scanned invoices and image processing.

### Tesseract Installation

- **Windows:** Install Tesseract using the UB Mannheim installer.
- **macOS:** `brew install tesseract`
- **Ubuntu/Debian:** `sudo apt-get install tesseract-ocr`

On Windows, ensure Tesseract is available through PATH or configure `TESSERACT_CMD` in the environment.

The application can process digital PDFs without Tesseract. Scanned documents require OCR support.

### Step 1: Clone the Repository

```bash
git clone https://github.com/suryatej2051/invoice-checking-assistant-ai.git
cd invoice-checking-assistant-ai
```

### Step 2: Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Configure Gemini API Key

The application supports environment-based configuration.

Create a local `.env` file from the example:

```powershell
copy .env.example .env
```

Add your Gemini API key:

```env
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

Alternatively, configure Streamlit secrets in `.streamlit/secrets.toml`:

```toml
GEMINI_API_KEY = "your_api_key_here"
GEMINI_MODEL = "gemini-2.5-flash"
```

Use either supported configuration method. Do not commit `.env` or `.streamlit/secrets.toml`, and never expose your API key in the repository.

### Step 5: Generate Synthetic Sample Invoices

```bash
python make_samples.py
```

### Step 6: Run Automated Tests

```bash
pytest -v
```

### Step 7: Launch the Application

```bash
streamlit run app.py
```

The application will open locally in the browser, normally at:

```text
http://localhost:8501
```

## 6. Testing and Verification

I used automated tests and synthetic invoice scenarios to verify extraction, validation, duplicate detection, database operations, and the user interface.

### Automated Test Results

**Latest verified test run: 29 passed.**

Test environment:

- Python 3.14.10
- pytest
- Streamlit AppTest
- Tesseract OCR 5.5.0

The tests cover:

- Digital PDF text extraction.
- Scanned PDF OCR processing and missing-Tesseract handling.
- Image OCR handling.
- Gemini structured-output handling, including mocked responses and error cases.
- Pydantic and Decimal validation.
- Multiple invoice date formats.
- Missing mandatory fields and invalid dates.
- Financial arithmetic and rounding tolerance.
- Tax-inclusive line-item calculations.
- Exact and fuzzy duplicate detection.
- SQLite persistence and audit records.
- Concurrent update protection.
- Search, filtering, and CSV export.
- Seven synthetic invoice scenarios.
- Five-page Streamlit UI navigation and approval/audit workflow.

Run the suite again with:

```bash
pytest -v
```

### Synthetic Invoice Verification

Seven synthetic scenarios are included.

| Test | Scenario | Expected application behaviour |
|---|---|---|
| 01 | Clean digital invoice | Ready for approval after all checks pass |
| 02 | Scanned invoice | Extract using OCR; missing information requires human review |
| 03 | Missing due date | Missing due date alone does not trigger review |
| 04 | Incorrect grand total | Flag the arithmetic mismatch and restrict approval |
| 05 | Duplicate invoice | Identify the duplicate and prevent unsafe approval |
| 06 | Poor-quality scan | Flag incomplete or unreliable extraction for human review |
| 07 | Varied date formats | Test date parsing and flag invalid or inconsistent dates |

The detailed verification evidence, including test observations and limitations, is recorded in `documentation/verification_log.md`.

### Important Verification Distinction

The automated test suite includes mocked Gemini responses and controlled OCR test cases. Passing these tests does not mean every possible real-world invoice has been accurately extracted.

Live extraction quality depends on document readability, OCR quality, Gemini API availability, and the invoice's layout. Human verification remains necessary.

## 7. How I Used AI Tools

AI was used in two separate ways.

### Runtime AI

Gemini 2.5 Flash is used to structure invoice text into fields such as:

- Vendor name and tax ID.
- Invoice number and dates.
- Purchase order number.
- Currency.
- Line-item descriptions, quantities, and prices.
- Subtotal, tax, discounts, additional charges, and grand total.

The AI is used for information extraction, not as the authority for financial validation or approval.

### Development Assistance

I used an AI coding assistant during development to help structure the application, scaffold modules, generate synthetic invoice scenarios, and develop automated tests.

I reviewed the implementation, investigated test failures, corrected issues, and ran the application and test suite locally.

The final design keeps financial calculations, validation rules, duplicate checks, and approval restrictions in application code rather than trusting AI-generated conclusions.

## 8. Known Limitations

This is a working prototype, not a production-ready council payment system.

1. **External AI processing:** Extracted invoice text is sent to Google's Gemini API. Production use requires council approval of data-processing, privacy, and data-residency arrangements.
2. **OCR limitations:** Poor-quality scans, unusual layouts, handwriting, and low-resolution documents can lead to incomplete extraction.
3. **Supplier verification:** There is no connection to an official approved-supplier database.
4. **Purchase-order matching:** PO numbers can be extracted, but the application does not verify them against an ERP or purchase-order system.
5. **Authentication:** The prototype uses a clerk identifier rather than production SSO or role-based access control.
6. **Cloud database persistence:** Local SQLite storage on free Streamlit hosting is not guaranteed to persist across container restarts or redeployments.
7. **Currency handling:** Currency is extracted, but foreign-exchange conversion and currency-specific accounting policies are not implemented.
8. **Duplicate detection:** Fuzzy matching can identify suspicious records but cannot conclusively establish fraud or duplicate liability without human verification.
9. **Accounting policy:** The current arithmetic tolerance and approval rules are prototype assumptions that require finance-team confirmation.

## 9. Future Improvements

If the council wanted to move beyond this prototype, I would prioritise:

- **Supplier and purchase-order integration:** Match invoices against approved suppliers and purchase orders before approval.
- **Production authentication:** Introduce council SSO, role-based access control, and approval permissions.
- **Persistent infrastructure:** Replace local SQLite with managed PostgreSQL and encrypted document storage.
- **Approval escalation:** Introduce finance-manager approval for invoices above council-defined thresholds.
- **Improved extraction:** Add confidence indicators, better OCR handling, and more robust support for varied invoice layouts.
- **ERP integration:** Connect approved invoice records to the council's existing finance system using its agreed API or import format.

## 10. Demo

**Demo video:** [https://drive.google.com/file/d/1gmgNox1ElavpdbF2itcXxfWKuwpoA5sP/view?usp=drivesdk]

The walkthrough will demonstrate:

1. Opening the Accounts Payable Dashboard.
2. Uploading a synthetic invoice.
3. Extracting invoice information from a PDF or scanned image.
4. Reviewing missing fields and financial validation results.
5. Identifying a duplicate or incorrect total.
6. Correcting an extraction error and rechecking the invoice.
7. Recording a human approval or rejection.
8. Reviewing invoice history and the audit trail.

If a public deployment is available, its link can also be added here.

---

**Project:** Invoice Checking Assistant using AI  
**Author:** Gedda Surya Teja  
**GitHub:** https://github.com/suryatej2051/invoice-checking-assistant-ai  
**Technology:** Python, Streamlit, Gemini 2.5 Flash, PyMuPDF, Tesseract OCR, Pydantic, SQLite, RapidFuzz, pytest

This prototype supports invoice review and triage. It does not replace the council's financial controls, authorised approval process, or payment system.