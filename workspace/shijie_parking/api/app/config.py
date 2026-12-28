from __future__ import annotations

import os
import socket
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[1]
PACKAGE_DIR = API_DIR.parent
WEB_DIR = PACKAGE_DIR / "web"


def data_dir() -> Path:
    raw = os.environ.get("SHIJIE_DATA_DIR")
    path = Path(raw) if raw else PACKAGE_DIR / "runtime"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "shijie.db"


def gateway_base_url() -> str:
    configured = os.environ.get("SHIJIE_GATEWAY_BASE_URL")
    if configured:
        return configured.rstrip("/")
    loopback = socket.inet_ntop(socket.AF_INET6, b"\x00" * 15 + b"\x01")
    return "http://[" + loopback + "]:8010"


def gateway_api_key() -> str:
    return os.environ.get("SHIJIE_GATEWAY_API_KEY", "xiqiao-local-key")


def webhook_secret() -> str:
    return os.environ.get("SHIJIE_WEBHOOK_SECRET", "xiqiao-local-webhook-secret")


WEBHOOK_TOLERANCE_SECONDS = 300
