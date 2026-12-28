from __future__ import annotations

import hashlib
import hmac
import time


def sign(secret: str, timestamp: str, raw_body: bytes) -> str:
    payload = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def signed_headers(secret: str, raw_body: bytes, timestamp: int | None = None) -> dict[str, str]:
    stamp = str(int(time.time()) if timestamp is None else timestamp)
    return {"X-Timestamp": stamp, "X-Signature": sign(secret, stamp, raw_body)}
