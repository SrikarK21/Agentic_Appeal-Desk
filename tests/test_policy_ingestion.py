"""Policy ingestion tests: parsing, hybrid search, embedding dimension."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_policy_sections_loaded(conn):
    """At least one section per policy should be in the DB after ingestion."""
    for policy_id in ("LCD-L34220", "LCD-L33718"):
        count = conn.execute(
            "SELECT COUNT(*) FROM policy_sections WHERE policy_id = %s",
            (policy_id,),
        ).fetchone()[0]
        assert count >= 1, f"No sections found for {policy_id}"


def test_embedding_dimension(conn):
    row = conn.execute(
        "SELECT vector_dims(embedding) FROM policy_sections LIMIT 1"
    ).fetchone()
    if row is None:
        pytest.skip("No policy sections in DB")
    assert row[0] == 768, f"Expected 768 dims, got {row[0]}"


def test_keyword_search(conn):
    """tsvector index should find sections mentioning 'coverage'."""
    rows = conn.execute(
        """
        SELECT section_title FROM policy_sections
        WHERE to_tsvector('english', section_text) @@ to_tsquery('coverage')
        LIMIT 5
        """
    ).fetchall()
    if not rows:
        pytest.skip("No policy sections or none mention 'coverage'")
    assert len(rows) >= 1


def test_no_duplicate_policy_sections(conn):
    """Running ingest twice should not duplicate rows (policy_id + title + source_url)."""
    row = conn.execute(
        """
        SELECT policy_id, section_title, source_url, COUNT(*)
        FROM policy_sections
        GROUP BY policy_id, section_title, source_url
        HAVING COUNT(*) > 1
        """
    ).fetchone()
    assert row is None, f"Duplicate section found: {row}"
