import os, json, base64
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

load_dotenv()
b = os.getenv("GOOGLE_SERVICE_ACCOUNT_BASE64")
j = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")

if b:
    info = json.loads(base64.b64decode(b).decode("utf-8"))
else:
    info = json.loads(j)

pk = info["private_key"]
print("BEGIN:", pk.startswith("-----BEGIN PRIVATE KEY-----"))
print("END:", pk.strip().endswith("-----END PRIVATE KEY-----"))
Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
print("Credentials OK ✅")
