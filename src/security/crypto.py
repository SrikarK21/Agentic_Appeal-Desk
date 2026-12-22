"""AES-256-GCM encryption for sensitive data at rest.

Used for:
  - Checkpoint state (cases.state) — full conversation with PHI
  - Denial letters stored in eval_cases
  - Any other text field that must be recoverable but protected at rest

Key management:
  ENCRYPTION_KEY env var — 32 bytes hex-encoded (64 hex chars).
  Generate: python -c "import secrets; print(secrets.token_hex(32))"

NEVER use on data passed to observability tools; use pii.mask() there instead.
"""
from __future__ import annotations

import base64
import os
import secrets
import warnings

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12   # 96-bit nonce for AES-GCM (NIST recommended)
_KEY_BYTES = 32     # AES-256


def _load_key() -> bytes:
    raw = os.environ.get("ENCRYPTION_KEY", "")
    if not raw:
        raise RuntimeError(
            "ENCRYPTION_KEY not set. "
            "Generate one: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    if raw == "0" * 64:
        warnings.warn(
            "ENCRYPTION_KEY is the all-zeros placeholder — set a real key before storing real data.",
            stacklevel=3,
        )
    key = bytes.fromhex(raw)
    if len(key) != _KEY_BYTES:
        raise ValueError(
            f"ENCRYPTION_KEY must be {_KEY_BYTES} bytes ({_KEY_BYTES * 2} hex chars); "
            f"got {len(key)} bytes."
        )
    return key


def encrypt(plaintext: str) -> str:
    """Encrypt text. Returns base64url-encoded nonce‖ciphertext‖tag."""
    key = _load_key()
    nonce = secrets.token_bytes(_NONCE_BYTES)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt(token: str) -> str:
    """Decrypt a token produced by encrypt(). Raises ValueError on auth failure."""
    key = _load_key()
    data = base64.urlsafe_b64decode(token)
    nonce, ct = data[:_NONCE_BYTES], data[_NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ct, None).decode("utf-8")
    except Exception as exc:
        raise ValueError("Decryption failed — wrong key or corrupted ciphertext") from exc


def is_encrypted(value: str) -> bool:
    """Heuristic: a value produced by encrypt() is base64url with no spaces."""
    try:
        data = base64.urlsafe_b64decode(value)
        return len(data) > _NONCE_BYTES
    except Exception:
        return False
