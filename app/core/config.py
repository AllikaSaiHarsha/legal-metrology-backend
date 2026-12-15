import os
import re
from urllib.parse import urlsplit
from typing import List
from dotenv import load_dotenv

load_dotenv()


class Settings:
    PROJECT_NAME: str = "Legal Metrology Vision API"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    
    # Uploads storage
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "uploads")
    
    # Candidate Gemini multimodal vision models in priority order
    CANDIDATE_MODELS: List[str] = [
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash"
    ]
    
    # CORS
    ALLOWED_ORIGINS: List[str] = ["*"]


settings = Settings()


def get_api_keys() -> List[str]:
    """
    Fetch configured Gemini API keys from environment variables.
    Supports single GEMINI_API_KEY or comma-separated GEMINI_API_KEYS with dynamic reloading.
    """
    load_dotenv(override=True)
    raw = os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY") or ""
    keys = [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]
    return keys


def web_origin():
    """Resolve the web service once for both worker modes, without leaking the token."""
    raw = os.getenv("ROUNDS_WEB_ORIGIN", "").strip().removesuffix("/")
    try:
        url = urlsplit(raw)
        host = url.hostname or ""
        port = url.port
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]+)?", raw) or not host or port == 0:
            raise ValueError
        if os.getenv("ROUNDS_ENV") == "production":
            private = re.fullmatch(r"[a-z][a-z0-9-]*(?:\.internal|\.svc\.cluster\.local)?", host)
            if os.getenv("ROUNDS_SINGLE_CONTAINER") == "1":
                if host != "127.0.0.1" or not port or url.scheme != "http":
                    raise ValueError
            elif host == "localhost" or not private:
                raise ValueError
    except ValueError:
        raise ValueError("Set ROUNDS_WEB_ORIGIN to a private web origin without a path or credentials") from None
    return raw
