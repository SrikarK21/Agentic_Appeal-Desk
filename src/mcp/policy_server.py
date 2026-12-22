"""Coverage Policy MCP Server — JSON-RPC over HTTP (FastAPI).

Exposes search_policy as an MCP-compatible tool endpoint.
No patient-scoping needed; policy data is not PHI.

Run standalone:
    uvicorn src.mcp.policy_server:app --port 8002
"""
from __future__ import annotations

import os

import psycopg_pool
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from src.tools.policy_search import PolicySearchArgs, make_search_fn

load_dotenv()

app = FastAPI(title="Appeal Desk — Coverage Policy MCP Server")

_pool: psycopg_pool.ConnectionPool | None = None


@app.on_event("startup")
def _startup() -> None:
    global _pool
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL not configured")
    _pool = psycopg_pool.ConnectionPool(db_url, min_size=1, max_size=5)


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict


@app.get("/tools")
def list_tools() -> dict:
    return {
        "tools": [
            {
                "name": "search_policy",
                "description": "Search the Medicare LCD coverage policy for criteria.",
                "inputSchema": PolicySearchArgs.model_json_schema(),
            }
        ]
    }


@app.post("/tools/call")
def call_tool(request: ToolCallRequest) -> dict:
    if request.name != "search_policy":
        raise HTTPException(status_code=404, detail=f"Unknown tool: {request.name!r}")

    try:
        args = PolicySearchArgs(**request.arguments)
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))

    with _pool.connection() as conn:
        result = make_search_fn(conn)(args)

    return {"content": [{"type": "text", "text": str(result)}]}
