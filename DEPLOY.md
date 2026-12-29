# Deployment Guide – GitHub and Streamlit Community Cloud

This guide explains how to publish the Invoice Checking Assistant source code to GitHub and how to deploy the application using Streamlit Community Cloud.

## Important Limitations

- **Synthetic data only:** Use fictional invoice information for demonstrations. Never commit private supplier invoices or confidential financial information.
- **API credentials:** Never commit `.env` or `.streamlit/secrets.toml`. Configure secrets through the deployment platform.
- **SQLite persistence:** Streamlit Community Cloud does not provide durable local filesystem storage. SQLite records may be lost when the application restarts, sleeps, or redeploys.
- **Production requirements:** A production accounts payable system should use managed PostgreSQL, encrypted document storage, authentication, access controls, and appropriate backups.

---

## 1. Prepare the Project for GitHub

Before pushing the project, verify the following:

1. `.gitignore` excludes:
   - `.venv/`
   - `.env`
   - `.streamlit/secrets.toml`
   - `*.db`
   - Uploaded private documents and temporary files.

2. Confirm that the repository contains:
   - `app.py`
   - `requirements.txt`
   - `packages.txt`, if required for system-level dependencies such as Tesseract OCR.
   - `.streamlit/config.toml`
   - `.streamlit/secrets.toml.example`
   - `.env.example`
   - `samples/`
   - `documentation/`

3. Run the automated test suite locally:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

4. Review the Git changes:

```powershell
git status
```

5. Stage and commit the approved changes:

```powershell
git add .
git commit -m "Update project documentation and verification"
```

6. Push the changes to GitHub:

```powershell
git push
```

**Existing GitHub repository:**

https://github.com/suryatej2051/invoice-checking-assistant-ai

---

## 2. Deploy Using Streamlit Community Cloud

Deployment should only be performed after checking the project's dependencies and configuration.

1. Open [Streamlit Community Cloud](https://share.streamlit.io/).
2. Sign in using your GitHub account.
3. Select **Create app** or **New app**.
4. Choose the repository:

   `suryatej2051/invoice-checking-assistant-ai`

5. Select the `main` branch.
6. Set the application entry point to:

   `app.py`

7. Open **Advanced settings → Secrets**.
8. Add the required configuration using the format supported by the application:

```toml
GEMINI_API_KEY = "your-google-ai-studio-api-key"
GEMINI_MODEL = "gemini-2.5-flash"
```

9. Click **Deploy** and wait for the build to finish.

The API key must be entered privately in the deployment platform. Never add a real API key to a committed file.

---

## 3. System Dependencies and OCR

The application uses Tesseract OCR for scanned invoice processing.

For Streamlit Community Cloud, system-level dependencies may be specified in `packages.txt`.

Example:

```text
tesseract-ocr
```

Python dependencies should be listed in `requirements.txt`.

Confirm that the deployment environment successfully installs and detects Tesseract before claiming that scanned invoice processing works in the cloud.

---

## 4. Post-Deployment Verification

After deployment, perform the following checks:

- Confirm that the application opens successfully.
- Check that the Gemini API configuration is detected.
- Upload a synthetic digital PDF invoice.
- Test a synthetic scanned invoice.
- Verify financial validation results.
- Test duplicate invoice detection.
- Check invoice history and audit history.
- Confirm that the application handles extraction or configuration errors appropriately.

Record the actual results in:

`documentation/verification_log.md`

Do not mark a scenario as successfully verified unless it has been tested in the deployed environment.

---

## 5. Production Considerations

The current project is a demonstration prototype, not a production-ready accounts payable platform.

Before production use, consider:

- Managed PostgreSQL for durable invoice and audit records.
- Encrypted object storage for uploaded invoice documents.
- Authentication and role-based access control.
- Secure API credential management.
- Database backups and recovery procedures.
- Supplier master-data and purchase-order integration.
- Monitoring, logging, and error handling.
- Data-retention and privacy policies.

---

## Final Note

The purpose of this deployment guide is to document the GitHub publishing process and the possible Streamlit Community Cloud deployment procedure.

A deployment guide does not mean that cloud deployment has already been completed. Deployment and post-deployment verification should be recorded only after those steps have actually been performed.