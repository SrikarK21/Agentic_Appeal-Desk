"""Policy search tool — hybrid keyword + vector search over CMS LCDs.

Uses Reciprocal Rank Fusion (RRF) to combine tsvector and pgvector rankings.
Both indexes were built during policy ingestion (Phase 1).
"""
from __future__ import annotations

import os

import httpx
import psycopg
from pydantic import BaseModel, Field

_RRF_K = 60   # standard smoothing constant for RRF
_TOP_N = 3    # sections returned per query


class PolicySearchArgs(BaseModel):
    policy_id: str = Field(
        description="Which policy to search. Use 'LCD-L34220' for lumbar MRI or 'LCD-L33718' for CPAP/PAP."
    )
    query: str = Field(
        description="Natural language query describing what coverage criterion to look up.",
        min_length=3,
        max_length=500,
    )


def make_search_fn(conn: psycopg.Connection):
    def search(args: PolicySearchArgs) -> dict:
        embedding = _embed(args.query)
        vec_str = "[" + ",".join(map(str, embedding)) + "]"

        rows = conn.execute(
            """
            WITH kw AS (
                SELECT id,
                       ROW_NUMBER() OVER (ORDER BY ts_rank(
                           to_tsvector('english', section_text),
                           plainto_tsquery('english', %s)
                       ) DESC) AS rk
                FROM policy_sections
                WHERE policy_id = %s
                  AND to_tsvector('english', section_text)
                      @@ plainto_tsquery('english', %s)
                LIMIT 20
            ),
            vec AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           ORDER BY embedding <=> %s::vector
                       ) AS rk
                FROM policy_sections
                WHERE policy_id = %s
                ORDER BY embedding <=> %s::vector
                LIMIT 20
            ),
            rrf AS (
                SELECT
                    COALESCE(k.id, v.id) AS id,
                    COALESCE(1.0 / (%s + k.rk), 0) +
                    COALESCE(1.0 / (%s + v.rk), 0) AS score
                FROM kw k FULL OUTER JOIN vec v ON k.id = v.id
            )
            SELECT ps.section_title, ps.section_text, ps.source_url
            FROM rrf
            JOIN policy_sections ps ON ps.id = rrf.id
            ORDER BY rrf.score DESC
            LIMIT %s
            """,
            (
                args.query, args.policy_id, args.query,  # kw CTE
                vec_str, args.policy_id, vec_str,         # vec CTE
                _RRF_K, _RRF_K,                           # rrf CTE
                _TOP_N,
            ),
        ).fetchall()

        return {
            "sections": [
                {"title": r[0], "text": r[1][:600], "source": r[2]}
                for r in rows
            ]
        }

    return search


def _embed(text: str) -> list[float]:
    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    model = os.environ.get("OLLAMA_EMBED_MODEL", "nomic-embed-text")
    r = httpx.post(
        f"{ollama_url}/api/embed",
        json={"model": model, "input": text[:1500]},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    emb = (data.get("embeddings") or [data.get("embedding")])[0]
    if emb is None:
        raise ValueError(f"No embedding in Ollama response: {list(data.keys())}")
    return emb
