"""Session-bound CSRF tokens for the browser-facing API."""

import hashlib
import hmac
import time


def issue_csrf_token(key: str, binding: str, purpose: str) -> str:
    """Sign a timestamp bound to a browser-only cookie value."""
    timestamp = str(int(time.time()))
    message = f"{purpose}\0{binding}\0{timestamp}".encode()
    signature = hmac.new(key.encode(), message, hashlib.sha256).hexdigest()
    return f"{timestamp}.{signature}"


def validate_csrf_token(key: str, binding: str, purpose: str, token: str, *, lifetime: int | None = None) -> str:
    """Return valid, expired or invalid without disclosing the signing material."""
    timestamp, separator, signature = token.partition(".")
    if (
        not separator
        or not timestamp.isascii()
        or not timestamp.isdigit()
        or len(timestamp) > 12
        or not signature.isascii()
    ):
        return "invalid"
    message = f"{purpose}\0{binding}\0{timestamp}".encode()
    expected = hmac.new(key.encode(), message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return "invalid"
    age = int(time.time()) - int(timestamp)
    if age < 0:
        return "invalid"
    if lifetime is not None and age > lifetime:
        return "expired"
    return "valid"
