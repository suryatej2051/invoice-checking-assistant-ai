# Questions, Answers, and Assumptions

This document captures the key business, technical, security, and operational questions considered while developing **Invoice Checking Assistant using AI**.

The challenge does not provide the council's complete accounting policies or existing system specifications. Therefore, the following assumptions were made to build a functional prototype while identifying decisions that would need confirmation before production deployment.

---

## 1. Duplicate Definition

### Questions to ask the council

- What constitutes a duplicate invoice when suppliers resend PDFs with different formatting or OCR introduces minor text differences?
- Should invoices with the same supplier and invoice number always be treated as duplicates?
- Should the system distinguish confirmed duplicates from possible duplicates?
- Should duplicate invoices be blocked from approval or sent to a finance manager?
- Should the database enforce uniqueness constraints on document hashes or invoice identifiers?

### Assumptions made

- **Exact duplicate candidates:** The application checks for:
  - Identical SHA-256 document hashes.
  - Exact normalized vendor name and normalized invoice number.
  - Exact normalized vendor tax ID and normalized invoice number.
  - Matching normalized vendor/tax ID, invoice date, and grand total.

- **Possible duplicates:** RapidFuzz is used to identify suspiciously similar records:
  - Vendor-name similarity of at least 85%.
  - Combined with invoice-number similarity of at least 90%, or matching invoice date and grand total.

- Similar amounts alone are never sufficient to identify a duplicate.

- Duplicate candidates receive the `LIKELY DUPLICATE` status. This takes precedence over other triage statuses.

- SQLite intentionally does not enforce a uniqueness constraint on the file hash or vendor/invoice-number combination. This allows duplicate submissions to be retained for investigation and audit purposes.

- The application prevents approval of invoices classified as likely duplicates. A clerk can inspect the original invoice, investigate the existing record, and reject or otherwise resolve the case according to the council's policy.

---

## 2. Data Privacy and Storage

### Questions to ask the council

- Are real supplier invoices permitted to be processed using an external AI API?
- What data-protection and data-residency requirements apply?
- Are supplier bank details, contact details, or other personal information present in uploaded documents?
- How long should invoice documents, extracted text, and audit records be retained?
- Who should have access to uploaded invoices and processing history?
- Are public/free hosting platforms permitted for this application?

### Assumptions made

- The prototype is intended for synthetic/demo data only.
- Real council invoices must not be uploaded to a public demonstration environment without explicit approval.
- Extracted invoice text is sent to the configured Google Gemini API for structured information extraction.
- The Gemini API key is stored in an environment variable or deployment secrets and must never be committed to Git.
- SQLite stores invoice metadata, line items, validation results, audit records, and extracted raw text. Raw uploaded PDF and image binaries are not stored as database document blobs.
- Extracted raw text must also be treated as sensitive information because it may contain supplier or personal details.
- Production deployment would require council-approved data processing, access controls, retention policies, encryption, and hosting arrangements.

---

## 3. Purchase Orders and Supplier Master Data

### Questions to ask the council

- Does the council maintain an approved supplier register?
- Should every invoice be matched against an approved supplier?
- Must the purchase order number be validated against an existing purchase order?
- Should invoices without a valid PO number be automatically routed for review?
- Is two-way or three-way matching required between invoices, purchase orders, and goods received?

### Assumptions made

- The application extracts and preserves `vendor_tax_id` and `po_number` when available.
- These fields are displayed for clerk verification and can support invoice-history searches.
- The prototype does not connect to an external supplier register, purchase-order system, or ERP.
- A missing PO number is not automatically treated as proof of an invalid invoice. Its approval implications depend on the council's actual purchasing policy.
- Production integration should verify supplier and PO details against authoritative council records.

---

## 4. Document Formats, Languages, OCR, and Handwriting

### Questions to ask the council

- Which document formats are commonly received?
- What proportion of invoices are digital PDFs versus scanned documents?
- Which languages and invoice layouts must be supported?
- Are handwritten invoices accepted?
- What should happen when OCR cannot reliably read an invoice?
- Is there a minimum acceptable OCR confidence level?

### Assumptions made

- Supported upload formats are PDF, JPG, JPEG, and PNG.
- Maximum upload size is 10 MB.
- The application validates supported file types, file size, and file content.
- Digital PDFs with sufficient extractable text are processed using PyMuPDF.
- Scanned PDFs are rendered using PyMuPDF and processed with Tesseract OCR.
- JPG and PNG invoices are processed using Tesseract OCR with Pillow image preprocessing.
- If Tesseract is unavailable or extraction produces no usable text, the application displays an appropriate error and routes the invoice for human review.
- The prototype primarily targets English printed invoices.
- Unreadable or uncertain information should not be invented by the AI. Missing information should remain empty or null and be reviewed by a clerk.
- Handwriting and complex multilingual invoice layouts are not guaranteed to be supported.

---

## 5. Approval Authority and Concurrency

### Questions to ask the council

- Can any invoice be automatically approved, or must every invoice receive an explicit human decision?
- Which staff members are authorised to approve or reject invoices?
- Should approval thresholds depend on invoice value?
- Should flagged invoices require a finance manager's approval?
- How should the system prevent two clerks from making conflicting decisions on the same invoice?

### Assumptions made

- **No automatic approval or payment:** The application never initiates payments and never approves invoices without an explicit clerk action.
- The application provides `READY FOR APPROVAL`, `NEEDS REVIEW`, and `LIKELY DUPLICATE` statuses.
- Invoices requiring review can only proceed through the applicable human verification and typed-reason workflow.
- Likely duplicate invoices and invoices with a critical incorrect grand total are prevented from being approved until the underlying issue is resolved and the invoice is rechecked.
- The application records the clerk identifier and the decision in its audit history.
- SQLite transactions and optimistic version checking using a `version` column protect against stale concurrent updates.
- A stale session attempting to update an already-modified invoice should receive a concurrency error rather than silently overwriting the newer record.
- Production use would require council SSO, role-based access control, and formally defined approval permissions.

---

## 6. Financial Validation and Accounting Rules

### Questions to ask the council

- What rounding tolerance is acceptable for tax and invoice totals?
- Should tax-inclusive and tax-exclusive line-item formats both be supported?
- How should discounts, additional charges, and credit notes be handled?
- Are there currency-specific rounding requirements?
- Which fields must be present before an invoice can be approved?

### Assumptions made

- Python `Decimal` is used for financial calculations to avoid common floating-point precision problems.
- The application checks line-item calculations, subtotals, tax amounts, discounts, additional charges, and grand totals.
- Both tax-inclusive and tax-exclusive line-item structures are considered.
- The configured arithmetic tolerance is `Decimal("1.00")` currency units.
- The tolerance is a prototype setting and must be approved by the council before production use.
- Vendor name, invoice number, invoice date, grand total, and valid line-item information are mandatory for the standard validation workflow.
- Missing due dates are permitted by the current prototype policy, while invalid dates and inconsistent invoice/due-date relationships trigger review.
- Financial validation is performed by deterministic Python code rather than trusting AI-generated calculations.

---

## 7. Hosting, Persistence, and Future Integration

### Questions to ask the council

- Where must the application and invoice data be hosted?
- What availability and backup requirements apply?
- Which finance or ERP system should receive approved invoice information?
- What retention and deletion policies apply to invoice records and audit logs?
- Is a public cloud deployment acceptable, or is private infrastructure required?

### Assumptions made

- The prototype uses Streamlit for its web interface and SQLite for local persistence.
- Local SQLite storage on free hosting is not guaranteed to survive container restarts or redeployments.
- Production deployment would require a persistent managed database, such as PostgreSQL, and appropriately secured document storage.
- The prototype supports invoice-history review and CSV export but does not directly integrate with a council payment or ERP system.
- A production implementation would require backups, monitoring, access controls, security reviews, and a documented disaster-recovery approach.

---

## Conclusion

The prototype was developed using the assumptions above to demonstrate an AI-assisted invoice extraction and verification workflow.

The most important design decision was to separate AI-based information extraction from deterministic financial validation and human approval.

The application helps clerks identify missing information, inconsistent calculations, and potential duplicate invoices without treating AI output as automatically trustworthy.

Before production use, the council would need to confirm its accounting rules, supplier and purchase-order requirements, privacy policies, hosting arrangements, and approval authority.