"""Settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
import secrets


def _list(name, default):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


class Settings:
    VERSION = "1.0.0"
    DATA_DIR = os.environ.get("ZES_DATA_DIR", "/data/zes")
    ALLOWED_ORIGINS = _list("ZES_ALLOWED_ORIGINS", "https://www.zaahistudios.com,https://zaahistudios.com")
    SECRET_KEY = os.environ.get("ZES_SECRET_KEY") or secrets.token_hex(32)

    MAX_UPLOAD_MB = float(os.environ.get("ZES_MAX_UPLOAD_MB", "15"))
    RETENTION_HOURS = float(os.environ.get("ZES_RETENTION_HOURS", "24"))
    SAVED_RETENTION_DAYS = float(os.environ.get("ZES_SAVED_RETENTION_DAYS", "30"))
    MAX_CONCURRENT_JOBS = int(os.environ.get("ZES_MAX_CONCURRENT_JOBS", "2"))
    TRUST_PROXY = os.environ.get("ZES_TRUST_PROXY", "1") == "1"

    # Rate limits per client IP per hour (customer tier; other tiers multiply).
    RATE_UPLOADS = int(os.environ.get("ZES_RATE_UPLOADS_PER_HOUR", "12"))
    RATE_DIGITIZE = int(os.environ.get("ZES_RATE_DIGITIZE_PER_HOUR", "80"))
    RATE_EXPORT = int(os.environ.get("ZES_RATE_EXPORTS_PER_HOUR", "60"))

    # Engine: auto (Ink/Stitch if installed, else native) | inkstitch | native
    ENGINE = os.environ.get("ZES_ENGINE", "auto")
    INKSTITCH_CMD = os.environ.get("ZES_INKSTITCH_CMD", "/opt/inkstitch/bin/inkstitch")
    INKSTITCH_TIMEOUT = int(os.environ.get("ZES_INKSTITCH_TIMEOUT", "180"))

    # "tier:code" pairs, e.g. "professional:abc123,personal:xyz789". Never sent to browsers.
    ACCESS_CODES = _list("ZES_ACCESS_CODES", "")


TIERS = {
    "customer": {"label": "Customer", "max_colors": 8, "rate_multiplier": 1, "applique": False,
                 "advanced": False, "saved_projects": True},
    "personal": {"label": "Personal", "max_colors": 15, "rate_multiplier": 5, "applique": True,
                 "advanced": True, "saved_projects": True},
    "professional": {"label": "Professional", "max_colors": 15, "rate_multiplier": 10, "applique": True,
                     "advanced": True, "saved_projects": True},
}

settings = Settings()
