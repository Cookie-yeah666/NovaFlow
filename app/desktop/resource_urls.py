from __future__ import annotations

import hashlib
import hmac
import os
import time
from urllib.parse import urlsplit


SIGNATURE_TTL_SECONDS = 3600


def sign_runtime_resource(path: str, *, now: int | None = None) -> str:
    """Sign a loopback resource URL for header-less image/PDF requests."""
    token = os.environ.get("STUDYFORGE_RUNTIME_TOKEN", "").strip()
    if not token:
        return path
    parsed = urlsplit(path)
    canonical_path = parsed.path
    expires = int(now if now is not None else time.time()) + SIGNATURE_TTL_SECONDS
    message = f"{canonical_path}\n{expires}".encode("utf-8")
    signature = hmac.new(
        token.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    separator = "&" if parsed.query else "?"
    return f"{path}{separator}exp={expires}&sig={signature}"


def valid_runtime_signature(
    path: str,
    token: str,
    expires: str | None,
    signature: str | None,
    *,
    now: int | None = None,
) -> bool:
    if not token or not expires or not signature:
        return False
    try:
        expiry = int(expires)
    except (TypeError, ValueError):
        return False
    current = int(now if now is not None else time.time())
    if expiry < current or expiry > current + SIGNATURE_TTL_SECONDS + 60:
        return False
    message = f"{path}\n{expiry}".encode("utf-8")
    expected = hmac.new(
        token.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
