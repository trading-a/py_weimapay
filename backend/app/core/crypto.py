from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _key() -> bytes:
    return hashlib.sha256(get_settings().effective_master_key.encode("utf-8")).digest()


def encrypt_secret(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    nonce = os.urandom(12)
    encrypted = AESGCM(_key()).encrypt(nonce, value.encode("utf-8"), b"weimapay-secret-v1")
    return "v1:" + base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def decrypt_secret(value: str | None) -> str:
    if not value:
        return ""
    if not value.startswith("v1:"):
        raise ValueError("unsupported secret format")
    packed = base64.urlsafe_b64decode(value[3:].encode("ascii"))
    nonce, encrypted = packed[:12], packed[12:]
    return AESGCM(_key()).decrypt(nonce, encrypted, b"weimapay-secret-v1").decode("utf-8")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token(prefix: str = "", nbytes: int = 32) -> str:
    return prefix + secrets.token_urlsafe(nbytes)


def generate_legacy_key() -> str:
    return secrets.token_hex(16)


def generate_mid() -> str:
    return str(secrets.randbelow(9_000_000) + 1_000_000)


def checkout_token(payment_public_id: str) -> str:
    sig = hmac.new(
        get_settings().secret_key.encode("utf-8"),
        ("checkout:" + payment_public_id).encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return payment_public_id + "." + base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")


def verify_checkout_token(token: str) -> str | None:
    if "." not in token:
        return None
    public_id, supplied = token.rsplit(".", 1)
    sig = hmac.new(
        get_settings().secret_key.encode("utf-8"),
        ("checkout:" + public_id).encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return public_id if hmac.compare_digest(supplied, expected) else None

