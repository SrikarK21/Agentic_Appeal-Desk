"""Policy search: returns sections for known policy, handles unknown gracefully."""
import pytest
from src.tools.policy_search import PolicySearchArgs, make_search_fn


def test_returns_sections_for_known_policy(conn, ollama_up):
    if not ollama_up:
        pytest.skip("Ollama not running")
    fn = make_search_fn(conn)
    result = fn(PolicySearchArgs(policy_id="LCD-L34220", query="conservative treatment lumbar"))
    assert isinstance(result["sections"], list)
    assert len(result["sections"]) > 0
    assert "title" in result["sections"][0]
    assert "text" in result["sections"][0]


def test_returns_empty_for_unknown_policy(conn):
    fn = make_search_fn(conn)
    result = fn(PolicySearchArgs(policy_id="LCD-UNKNOWN", query="anything"))
    assert result["sections"] == []


def test_section_text_truncated(conn, ollama_up):
    if not ollama_up:
        pytest.skip("Ollama not running")
    fn = make_search_fn(conn)
    result = fn(PolicySearchArgs(policy_id="LCD-L34220", query="medical necessity"))
    for s in result["sections"]:
        assert len(s["text"]) <= 600
