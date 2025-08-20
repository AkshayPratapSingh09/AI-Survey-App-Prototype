# gemini_logging.py
import os, json, logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from langchain_core.callbacks import BaseCallbackHandler

LOG_PATH = os.getenv("GEMINI_LOG_PATH", "gemini_requests.log")
MAX_BYTES = int(os.getenv("GEMINI_LOG_MAX_BYTES", "1048576"))  # 1 MB
BACKUPS = int(os.getenv("GEMINI_LOG_BACKUPS", "3"))

def _build_logger():
    logger = logging.getLogger("gemini_requests")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(LOG_PATH, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger

LOGGER = _build_logger()

def _now():
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"

def _short(s: str | None, n: int = 160):
    if not s:
        return ""
    s = str(s)
    return s if len(s) <= n else s[:n] + "…"

class GeminiLogHandler(BaseCallbackHandler):
    """Logs each Gemini request (start/end/error) as JSON lines."""
    def __init__(self, context: str = ""):
        super().__init__()
        self.context = context

    def on_llm_start(self, serialized, prompts, **kwargs):
        payload = {
            "ts": _now(),
            "event": "llm_start",
            "provider": "google-genai",
            "model": os.getenv("GEMINI_MODEL_NAME", "gemini"),
            "context": self.context,
            "prompts": [{"chars": len(p or ""), "preview": _short(p)} for p in (prompts or [])],
        }
        LOGGER.info(json.dumps(payload, ensure_ascii=False))

    def on_llm_end(self, response, **kwargs):
        # responses are nested; just log rough sizes
        gens = []
        if response and getattr(response, "generations", None):
            for g in response.generations[0]:
                gens.append({"chars": len(getattr(g, "text", "") or getattr(g, "message", {}).content if hasattr(g, "message") else "")})
        payload = {
            "ts": _now(),
            "event": "llm_end",
            "provider": "google-genai",
            "model": os.getenv("GEMINI_MODEL_NAME", "gemini"),
            "context": self.context,
            "outputs": gens,
        }
        LOGGER.info(json.dumps(payload, ensure_ascii=False))

    def on_llm_error(self, error, **kwargs):
        payload = {
            "ts": _now(),
            "event": "llm_error",
            "provider": "google-genai",
            "model": os.getenv("GEMINI_MODEL_NAME", "gemini"),
            "context": self.context,
            "error": str(error),
        }
        LOGGER.info(json.dumps(payload, ensure_ascii=False))

def get_gemini_callbacks(context: str = ""):
    """Return a fresh callback handler carrying a context label (e.g., 'prompt:s1', 'summary')."""
    return [GeminiLogHandler(context=context)]
