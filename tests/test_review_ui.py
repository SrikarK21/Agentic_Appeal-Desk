"""Review UI: index renders, bad decision rejected, valid decision redirects."""
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from src.review_ui.app import app

client = TestClient(app, raise_server_exceptions=True)


def _mock_conn(rows=None, updated=None):
    """Return a context-manager mock for _conn() that replays canned query results."""
    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)

    cursor = MagicMock()
    cursor.fetchall.return_value = rows or []
    cursor.fetchone.return_value = updated
    conn.execute.return_value = cursor
    return conn


def test_index_no_pending_reviews():
    with patch("src.review_ui.app._conn", return_value=_mock_conn(rows=[])):
        r = client.get("/")
    assert r.status_code == 200
    assert "No cases awaiting review" in r.text


def test_decide_invalid_decision_rejected():
    # Validation happens before DB access — no conn mock needed
    r = client.post(
        "/review/00000000-0000-0000-0000-000000000001",
        data={"decision": "approve_everything"},
    )
    assert r.status_code == 400


def test_decide_valid_redirects():
    with patch("src.review_ui.app._conn", return_value=_mock_conn(
        updated=("00000000-0000-0000-0000-000000000001",)
    )):
        r = client.post(
            "/review/00000000-0000-0000-0000-000000000001",
            data={"decision": "appeal"},
            follow_redirects=False,
        )
    assert r.status_code == 303
    assert r.headers["location"] == "/"


def test_review_case_not_found():
    with patch("src.review_ui.app._conn", return_value=_mock_conn(rows=None)):
        # fetchone returns None → 404
        r = client.get("/review/00000000-0000-0000-0000-000000000099")
    assert r.status_code == 404
