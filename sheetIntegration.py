# sheets_writer_env.py
import os
import json
import base64
import uuid
from datetime import datetime
from typing import Dict, Any, List

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import WorksheetNotFound

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

SHEET_COLUMNS: List[str] = [
    "Unique ID",
    "Timestamp",
    "Name",
    "Email",
    "Service",
    "Product",
    "Product Quality (1-10)",
    "Customer Support (1-10)",
    "Manual Instruction Clarity (1-10)",
    "Network/Connectivity (1-10)",
    "Camera Performance (1-10)",
    "Average Rating",
    "Comments",
    "Summary",
]

# in sheets_writer_env.py
import re
import base64
import json
import os

def _load_service_account_info() -> dict:
    raw_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    b64 = os.getenv("GOOGLE_SERVICE_ACCOUNT_BASE64") or os.getenv("GOODLE_SERVICE_ACCOUNT_BASE64")  # tolerate typo

    # Prefer base64 if both are set (to avoid partial/escaped JSON issues)
    if b64 and raw_json:
        raw_json = None

    if b64:
        s = b64.strip()
        # unwrap accidental quotes
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            s = s[1:-1]
        # remove whitespace/newlines that sometimes get introduced in env UIs
        s = re.sub(r"\s+", "", s)
        try:
            decoded_bytes = base64.b64decode(s, validate=True)
        except Exception as e:
            raise RuntimeError(f"GOOGLE_SERVICE_ACCOUNT_BASE64 decode failed: {e}")
        try:
            decoded = decoded_bytes.decode("utf-8")
        except UnicodeDecodeError as e:
            raise RuntimeError(
                "Decoded base64 is not UTF-8 JSON. Regenerate with a *byte* read, e.g. "
                "`[IO.File]::ReadAllBytes('credentials.json') | ConvertTo-Base64` in PowerShell."
            ) from e
        try:
            info = json.loads(decoded)
        except Exception as e:
            raise RuntimeError(f"Decoded base64 is not valid JSON: {e}")
    elif raw_json:
        s = raw_json.strip()
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            s = s[1:-1]
        try:
            info = json.loads(s)
        except Exception as e:
            raise RuntimeError(
                "GOOGLE_SERVICE_ACCOUNT_JSON must be a single line of JSON (private_key uses \\n). "
                f"Invalid JSON: {e}"
            )
    else:
        raise RuntimeError("Missing GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_BASE64 in environment.")

    # Normalize private_key escapes
    pk = info.get("private_key", "")
    if not pk:
        raise RuntimeError("Service account JSON missing 'private_key'.")

    # collapse quadruple -> double, then to real newlines
    pk = pk.replace("\\\\n", "\\n")          # \\\\n -> \\n
    pk = pk.replace("\\r\\n", "\n").replace("\\n", "\n")
    info["private_key"] = pk

    if not pk.startswith("-----BEGIN PRIVATE KEY-----") or not pk.strip().endswith("-----END PRIVATE KEY-----"):
        raise RuntimeError(
            "Service account 'private_key' is malformed. Ensure PEM header/footer and newlines are preserved. "
            "Prefer GOOGLE_SERVICE_ACCOUNT_BASE64 generated from raw bytes."
        )

    for field in ("type", "client_email", "token_uri"):
        if not info.get(field):
            raise RuntimeError(f"Service account JSON missing '{field}'.")
    return info

def _authorize() -> gspread.Client:
    info = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)

def _ensure_worksheet(client: gspread.Client, spreadsheet_id: str, title: str):
    sh = client.open_by_key(spreadsheet_id)
    try:
        ws = sh.worksheet(title)
    except WorksheetNotFound:
        ws = sh.add_worksheet(title=title, rows=100, cols=len(SHEET_COLUMNS))
        ws.update("1:1", [SHEET_COLUMNS])
        return ws
    header = ws.row_values(1)
    if header != SHEET_COLUMNS:
        ws.resize(rows=max(ws.row_count, 100), cols=max(len(SHEET_COLUMNS), ws.col_count))
        ws.update("1:1", [SHEET_COLUMNS])
    return ws

def append_survey_row_env(answers: Dict[str, Any], summary: str) -> Dict[str, Any]:
    spreadsheet_id = os.getenv("SPREADSHEET_ID")
    worksheet_title = os.getenv("WORKSHEET_TITLE", "Sheet1")
    if not spreadsheet_id:
        raise RuntimeError("SPREADSHEET_ID not set.")

    ratings = answers.get("ratings", {}) or {}
    avg = round(
        sum(int(ratings.get(k, 0)) for k in ["quality", "customer_support", "manual_clarity", "networking", "camera"])
        / 5.0, 2
    )

    row = {
        "Unique ID": answers.get("unique_id") or str(uuid.uuid4()),
        "Timestamp": answers.get("timestamp") or datetime.utcnow().isoformat(timespec="seconds"),
        "Name": answers.get("name") or "",
        "Email": answers.get("email") or "",
        "Service": answers.get("service") or "",
        "Product": answers.get("product") or "",
        "Product Quality (1-10)": ratings.get("quality"),
        "Customer Support (1-10)": ratings.get("customer_support"),
        "Manual Instruction Clarity (1-10)": ratings.get("manual_clarity"),
        "Network/Connectivity (1-10)": ratings.get("networking"),
        "Camera Performance (1-10)": ratings.get("camera"),
        "Average Rating": avg,
        "Comments": answers.get("comments") or "",
        "Summary": (summary or "").strip(),
    }

    client = _authorize()
    ws = _ensure_worksheet(client, spreadsheet_id, worksheet_title)
    ws.append_row([row[c] for c in SHEET_COLUMNS], value_input_option="USER_ENTERED")
    return row
