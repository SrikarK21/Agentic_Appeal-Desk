"""Checkpoint: encrypt + HMAC-sign agent state; verify on resume.

Security layers (in order):
  1. Serialise state to JSON.
  2. Encrypt with AES-256-GCM (ENCRYPTION_KEY).  Content is ciphertext.
  3. HMAC-SHA256 the ciphertext (CHECKPOINT_SECRET).  Detects tampering.

On resume:
  1. Verify HMAC — reject immediately if mismatch (tamper detected).
  2. Decrypt ciphertext — reject if key wrong or ciphertext corrupt.
  3. Deserialise JSON — reject on schema mismatch.

A failed verification causes CheckpointIntegrityError; the case restarts
from scratch rather than resuming from corrupted or tampered state.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from datetime import datetime, timezone

import psycopg

from src.harness.errors import CheckpointIntegrityError
from src.harness.types import Message
from src.security import crypto


def _hmac_secret() -> bytes:
    s = os.environ.get("CHECKPOINT_SECRET", "")
    if not s:
        raise RuntimeError("CHECKPOINT_SECRET not set")
    return s.encode()


def _sign(ciphertext: str) -> str:
    return hmac.digest(_hmac_secret(), ciphertext.encode(), hashlib.sha256).hex()


def save(
    conn: psycopg.Connection,
    case_id: str,
    patient_id: str | None,
    messages: list[Message],
    extra: dict | None = None,
) -> None:
    state = {
        "messages": [m.model_dump() for m in messages],
        "extra": extra or {},
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    plaintext = json.dumps(state, sort_keys=True)
    ciphertext = crypto.encrypt(plaintext)   # AES-256-GCM
    sig = _sign(ciphertext)                  # HMAC over ciphertext

    conn.execute(
        """
        INSERT INTO cases (id, patient_id, state, state_hmac)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE
            SET state = EXCLUDED.state,
                state_hmac = EXCLUDED.state_hmac,
                updated_at = NOW()
        """,
        (case_id, patient_id, ciphertext, sig),
    )


def load(conn: psycopg.Connection, case_id: str) -> tuple[list[Message], dict]:
    row = conn.execute(
        "SELECT state, state_hmac FROM cases WHERE id = %s",
        (case_id,),
    ).fetchone()
    if row is None:
        raise CheckpointIntegrityError(f"No checkpoint found for case {case_id!r}")

    ciphertext, stored_sig = row[0], row[1]

    # 1. Verify HMAC
    expected = _sign(ciphertext)
    if not hmac.compare_digest(expected, stored_sig):
        raise CheckpointIntegrityError(
            f"HMAC mismatch for case {case_id!r} — checkpoint may be tampered"
        )

    # 2. Decrypt
    try:
        plaintext = crypto.decrypt(ciphertext)
    except ValueError as e:
        raise CheckpointIntegrityError(
            f"Decryption failed for case {case_id!r}: {e}"
        ) from e

    # 3. Deserialise
    state = json.loads(plaintext)
    messages = [Message(**m) for m in state["messages"]]
    return messages, state.get("extra", {})


def new_case_id() -> str:
    return str(uuid.uuid4())
