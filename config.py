"""Application configuration for Invoice Checking Assistant using AI."""

from __future__ import annotations

import os
import shutil
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

APP_TITLE = "Invoice Checking Assistant using AI"
DB_PATH = Path(os.getenv("INVOICE_DB_PATH", str(BASE_DIR / "invoice_triage.db")))
SAMPLES_DIR = BASE_DIR / "samples"

# Gemini configuration: model name configurable via environment variable or Streamlit secrets.
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

# Upload limits and allowed file types.
MAX_UPLOAD_MB = 10
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
ALLOWED_MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}

# Financial calculation tolerance in invoice currency units (handles rounding differences).
ARITHMETIC_TOLERANCE = Decimal("1.00")

# Fuzzy duplicate detection thresholds (0-100 RapidFuzz similarity score).
FUZZY_VENDOR_THRESHOLD = 85
FUZZY_INVOICE_NUMBER_THRESHOLD = 90

# Default clerk identifier shown in the UI when authentication is not enabled.
DEFAULT_CLERK_ID = "clerk-1"

TESSERACT_SETUP_INSTRUCTIONS = (
    "Install Tesseract OCR to process scanned PDFs and images: "
    "on Windows, install from UB-Mannheim Tesseract (https://github.com/UB-Mannheim/tesseract/wiki) "
    "and add it to PATH or set TESSERACT_CMD; "
    "on Ubuntu/Debian or Streamlit Community Cloud, add 'tesseract-ocr' to packages.txt."
)


_PLACEHOLDER_KEYS = {
    "your-google-ai-studio-api-key",
    "your-api-key",
    "replace-me",
    "changeme",
}


def _clean_secret(value: str | None) -> str | None:
    if not value:
        return None
    stripped = value.strip()
    if not stripped or stripped.lower() in _PLACEHOLDER_KEYS:
        return None
    return stripped


def get_gemini_api_key() -> str | None:
    """Resolve the Gemini API key from environment variables or Streamlit secrets."""
    env_key = _clean_secret(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    if env_key:
        return env_key

    try:
        import streamlit as st

        if "GEMINI_API_KEY" in st.secrets:
            secret_key = _clean_secret(str(st.secrets["GEMINI_API_KEY"]))
            if secret_key:
                return secret_key
        if "GOOGLE_API_KEY" in st.secrets:
            secret_key = _clean_secret(str(st.secrets["GOOGLE_API_KEY"]))
            if secret_key:
                return secret_key
    except Exception:
        pass

    return None


def get_gemini_model() -> str:
    """Resolve the Gemini Flash model name from env, Streamlit secrets, or default."""
    env_model = os.getenv("GEMINI_MODEL")
    if env_model:
        return env_model.strip()

    try:
        import streamlit as st

        if "GEMINI_MODEL" in st.secrets:
            return str(st.secrets["GEMINI_MODEL"]).strip()
    except Exception:
        pass

    return DEFAULT_GEMINI_MODEL


def get_tesseract_cmd() -> str | None:
    """Locate the Tesseract executable from env, PATH, or standard install paths."""
    env_cmd = os.getenv("TESSERACT_CMD")
    if env_cmd and Path(env_cmd).is_file():
        return env_cmd

    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    candidates = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
        Path("/usr/bin/tesseract"),
        Path("/usr/local/bin/tesseract"),
    ]
    for candidate in candidates:
        if str(candidate) and candidate.is_file():
            return str(candidate)

    return None


def check_tesseract_status() -> tuple[bool, str]:
    """Return (is_available, human_readable_status_or_setup_message)."""
    cmd = get_tesseract_cmd()
    if not cmd:
        return False, f"Tesseract OCR executable not found. {TESSERACT_SETUP_INSTRUCTIONS}"
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = cmd
        version = pytesseract.get_tesseract_version()
        return True, f"Tesseract OCR ready (v{version}) at {cmd}"
    except Exception as exc:
        return False, f"Tesseract OCR found at {cmd} but failed health check: {exc}"
