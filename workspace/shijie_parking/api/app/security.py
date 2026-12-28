from __future__ import annotations

import hashlib
import hmac
import secrets


def hash_password(username: str, password: str) -> str:
    salt = hashlib.sha256(("shijie:" + username).encode("utf-8")).digest()[:16]
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 60000)
    return "pbkdf2$60000$" + salt.hex() + "$" + derived.hex()


def verify_password(username: str, password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, hash_hex = stored.split("$")
        if scheme != "pbkdf2":
            return False
        derived = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(derived.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)
