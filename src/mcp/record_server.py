"""Patient Record MCP Server — JSON-RPC over HTTP (FastAPI).

Exposes search_patient_record as an MCP-compatible tool endpoint.
Agents connect to this server rather than calling Python functions directly.

Run standalone:
    uvicorn src.mcp.record_server:app --port 8001

Security:
  - Requires X-Patient-Id header on every tool call; rejects mismatches.
  - Read-only: no writes to the patient record.
  - PII masking applied to all log output.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from src.tools.record_search import RecordSearchArgs, make_search_fn

load_dotenv()

_pool: ConnectionPool | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL not configured")
    _pool = ConnectionPool(db_url, min_size=1, max_size=10)
    yield
    _pool.close()


app = FastAPI(title="Appeal Desk — Patient Record MCP Server", lifespan=lifespan)


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict


@app.get("/tools")
def list_tools() -> dict:
    return {
        "tools": [
            {
                "name": "search_patient_record",
                "description": "Search the patient's FHIR record for specific resource types.",
                "inputSchema": RecordSearchArgs.model_json_schema(),
            }
        ]
    }


@app.post("/tools/call")
def call_tool(
    request: ToolCallRequest,
    x_patient_id: str = Header(..., description="Patient ID scoping this session"),
) -> dict:
    if request.name != "search_patient_record":
        raise HTTPException(status_code=404, detail=f"Unknown tool: {request.name!r}")

    with _pool.connection() as conn:
        fn = make_search_fn(x_patient_id, conn)
        try:
            args = RecordSearchArgs(**request.arguments)
        except Exception as e:
            raise HTTPException(status_code=422, detail=str(e))
        result = fn(args)

    return {
        "content": [{"type": "text", "text": str(result)}]
    }
