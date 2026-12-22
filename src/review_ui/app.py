"""Human approval gate review UI.

Minimal FastAPI app — no frontend build toolchain.
Reviewers open http://localhost:8080 to see pending cases and submit decisions.

Security:
  - Decisions are constrained to the allowed set in the DB CHECK constraint.
  - All HTML output is escaped before rendering.
  - Only exposes localhost (127.0.0.1) via docker-compose.
"""
from __future__ import annotations

import html
import json
import os

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

load_dotenv()

app = FastAPI(title="Appeal Desk — Review UI")

_VALID_DECISIONS = {"appeal", "request_docs", "decline"}


def _conn() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL not set")
    return psycopg.connect(url)


# ── Page helpers ───────────────────────────────────────────────────────────────

def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; }}
    pre  {{ background: #f4f4f4; padding: 1rem; overflow-x: auto; white-space: pre-wrap; }}
    .btn {{ padding: 0.5rem 1.2rem; margin: 0.4rem; border: none; border-radius: 4px;
            font-size: 1rem; cursor: pointer; color: #fff; }}
    .btn-appeal   {{ background: #2d7d2d; }}
    .btn-docs     {{ background: #b06000; }}
    .btn-decline  {{ background: #b02020; }}
    .pending      {{ color: #666; font-size: 0.9rem; }}
  </style>
</head>
<body>{body}</body>
</html>"""


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def index() -> str:
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT hr.case_id::text, hr.created_at
            FROM human_reviews hr
            WHERE hr.decision IS NULL
            ORDER BY hr.created_at
            """
        ).fetchall()

    if rows:
        items = "".join(
            f'<li><a href="/review/{html.escape(str(r[0]))}">'
            f'{html.escape(str(r[0]))}</a>'
            f' <span class="pending">— pending since {r[1].strftime("%Y-%m-%d %H:%M")} UTC</span>'
            f"</li>"
            for r in rows
        )
        body = f"<h1>Pending Reviews ({len(rows)})</h1><ul>{items}</ul>"
    else:
        body = "<h1>Pending Reviews</h1><p>No cases awaiting review.</p>"

    return _page("Appeal Desk — Pending Reviews", body)


@app.get("/review/{case_id}", response_class=HTMLResponse)
def review_case(case_id: str) -> str:
    with _conn() as conn:
        row = conn.execute(
            "SELECT draft, critic_verdict FROM human_reviews WHERE case_id = %s::uuid",
            (case_id,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Case not found or already decided")

    draft = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    verdict = row[1] if isinstance(row[1], dict) else json.loads(row[1])

    draft_html = html.escape(json.dumps(draft, indent=2))
    verdict_html = html.escape(json.dumps(verdict, indent=2))
    cid = html.escape(case_id)

    body = f"""
<p><a href="/">← All pending reviews</a></p>
<h1>Review Case</h1>
<p><code>{cid}</code></p>
<h2>Draft Appeal</h2>
<pre>{draft_html}</pre>
<h2>Critic Verdict</h2>
<pre>{verdict_html}</pre>
<h2>Your Decision</h2>
<form method="post" action="/review/{cid}">
  <button class="btn btn-appeal"  type="submit" name="decision" value="appeal">
    ✓ Approve Appeal
  </button>
  <button class="btn btn-docs"    type="submit" name="decision" value="request_docs">
    ⚠ Request Documents
  </button>
  <button class="btn btn-decline" type="submit" name="decision" value="decline">
    ✗ Decline
  </button>
</form>
<p style="color:#999;font-size:0.85rem">
  This decision is recorded in the audit log and cannot be undone.
</p>"""

    return _page(f"Review — {case_id}", body)


@app.post("/review/{case_id}")
def decide(case_id: str, decision: str = Form(...)):
    if decision not in _VALID_DECISIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision {decision!r}. Must be one of: {sorted(_VALID_DECISIONS)}",
        )

    with _conn() as conn:
        updated = conn.execute(
            """
            UPDATE human_reviews
            SET decision = %s, decided_at = NOW()
            WHERE case_id = %s::uuid AND decision IS NULL
            RETURNING case_id
            """,
            (decision, case_id),
        ).fetchone()
        conn.commit()

    if not updated:
        raise HTTPException(status_code=409, detail="Case already decided or not found")

    return RedirectResponse("/", status_code=303)
