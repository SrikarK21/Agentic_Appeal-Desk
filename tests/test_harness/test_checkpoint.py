"""Checkpoint: round-trip save/load, HMAC tamper detection."""
import pytest

from src.harness import checkpoint
from src.harness.errors import CheckpointIntegrityError
from src.harness.types import Message


def _messages() -> list[Message]:
    return [
        Message(role="system", content="You are a test agent."),
        Message(role="user", content="Hello."),
    ]


def test_save_and_load(conn):
    case_id = checkpoint.new_case_id()
    msgs = _messages()
    checkpoint.save(conn, case_id, None, msgs)
    conn.commit()

    loaded, extra = checkpoint.load(conn, case_id)
    assert len(loaded) == len(msgs)
    assert loaded[0].content == "You are a test agent."
    assert extra == {}


def test_load_missing_case_raises(conn):
    with pytest.raises(CheckpointIntegrityError, match="No checkpoint"):
        checkpoint.load(conn, "00000000-0000-0000-0000-000000000000")


def test_tampered_hmac_raises(conn):
    case_id = checkpoint.new_case_id()
    checkpoint.save(conn, case_id, None, _messages())
    conn.commit()

    # Corrupt the HMAC directly
    conn.execute(
        "UPDATE cases SET state_hmac = 'bad-hmac' WHERE id = %s",
        (case_id,),
    )

    with pytest.raises(CheckpointIntegrityError, match="HMAC mismatch"):
        checkpoint.load(conn, case_id)


def test_extra_data_survives_roundtrip(conn):
    case_id = checkpoint.new_case_id()
    extra = {"step": 3, "agent": "intake"}
    checkpoint.save(conn, case_id, None, _messages(), extra=extra)
    conn.commit()

    _, loaded_extra = checkpoint.load(conn, case_id)
    assert loaded_extra == extra
