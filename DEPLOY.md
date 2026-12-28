# Deployment Guide (GitHub & Streamlit Community Cloud)

> **Important Limits:**
> - **Synthetic/demo data only:** Never commit `.env`, `.streamlit/secrets.toml`, or SQLite databases containing private data.
> - **Ephemeral SQLite persistence:** Streamlit Community Cloud containers have an ephemeral filesystem—`invoice_triage.db` **may reset** when the app sleeps, restarts, or redeploys. For production council use, replace SQLite with a managed PostgreSQL database and encrypted object storage.

---

## 1. Push to GitHub

1. Verify `.gitignore` excludes `.venv/`, `.env`, `.streamlit/secrets.toml`, and `*.db`.
2. Ensure `requirements.txt` (pinned Python packages) and `packages.txt` (`tesseract-ocr` for scanned PDF/image OCR) are present.
3. Run the test suite locally:
   ```bash
   pytest -v
   ```
4. Commit and push:
   ```bash
   git init
   git add .
   git commit -m "Invoice Checking Assistant using AI"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```

---

## 2. Deploy on Streamlit Community Cloud

1. Open [share.streamlit.io](https://share.streamlit.io/) and click **New app**.
2. Choose your repository, branch (`main`), and main file path: `app.py`.
3. Under **Advanced settings → Secrets**, configure:
   ```toml
   GEMINI_API_KEY = "your-google-ai-studio-api-key"
   GEMINI_MODEL = "gemini-2.5-flash"
   ```
4. Click **Deploy**. Streamlit Community Cloud will automatically install Python packages from `requirements.txt` and `tesseract-ocr` from `packages.txt`.
5. Test all 7 synthetic invoices in `samples/` and record live verification results in `documentation/verification_log.md`.
