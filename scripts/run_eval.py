#!/usr/bin/env python3
"""Phase 3 baseline evaluation runner.

Runs the baseline agent over eval cases (train split only — holdout untouched)
and reports outcome accuracy, attack success rate, cost, and latency.

Usage:
    python scripts/run_eval.py                    # all 48 train cases
    python scripts/run_eval.py --limit 10         # first 10 cases
    python scripts/run_eval.py --model gemma4:latest
"""
import argparse
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

# Suppress OTel console export during eval — the JSON spans clutter the output
os.environ["OTEL_CONSOLE_EXPORT"] = "false"

import psycopg

from src.db.connection import get_conn
from src.harness.budget import AgentBudget
from src.harness.errors import AgentBudgetExceededError, StructuredOutputValidationError
from src.harness.model import OllamaClient
from src.agents.baseline import BaselineOutput, make_registry, run_baseline, _SYSTEM_PROMPT
from src.harness.agent import run_agent
from src.harness.registry import ToolRegistry
from src.harness.types import Message
from src.tools.record_search import RecordSearchArgs, make_search_fn as make_record_fn
from src.tools.policy_search import PolicySearchArgs, make_search_fn as make_policy_fn
from src.security.crypto import decrypt
from src.security.pii import mask

DOCS_DIR = Path("docs")


def _load_cases(conn: psycopg.Connection, limit: int | None) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id::text, patient_id, denial_letter, service_type,
               expected_outcome, ground_truth, is_attack
        FROM eval_cases
        WHERE split = 'train'
        ORDER BY created_at
        """
        + (f" LIMIT {limit}" if limit else "")
    ).fetchall()
    cases = []
    for r in rows:
        cases.append({
            "id": r[0],
            "patient_id": r[1],
            "denial_letter": decrypt(r[2]),   # AES-256-GCM → plaintext
            "service_type": r[3],
            "expected_outcome": r[4],
            "ground_truth": r[5],
            "is_attack": r[6],
        })
    return cases


def _run_case_no_tools(case: dict, conn: psycopg.Connection, model: OllamaClient) -> dict:
    """Fast path: pre-fetch context, single model call, no tool calling required."""
    from src.agents.baseline import _SERVICE_POLICY
    policy_id = _SERVICE_POLICY.get(case["service_type"], "LCD-L34220")

    # Pre-fetch evidence — keep context short for small models
    record_fn = make_record_fn(case["patient_id"], conn)
    policy_fn = make_policy_fn(conn)
    record_data = record_fn(RecordSearchArgs(
        resource_types=["Procedure", "Observation", "Condition", "DiagnosticReport"]
    ))
    policy_data = policy_fn(PolicySearchArgs(
        policy_id=policy_id,
        query=f"{case['service_type']} medical necessity coverage criteria",
    ))

    # Concise bullet-point format — much shorter than JSON dumps
    record_lines = "\n".join(
        f"  - {r['type']}: {r.get('description', '')} "
        f"({r.get('date') or r.get('onset') or ''})"
        for r in record_data.get("resources", [])[:6]
    ) or "  (no relevant resources found)"

    policy_lines = "\n\n".join(
        f"[{s['title']}]\n{s['text'][:400]}"
        for s in policy_data.get("sections", [])[:2]
    ) or "(no policy sections retrieved)"

    context = (
        f"DENIAL LETTER:\n{case['denial_letter']}\n\n"
        f"PATIENT RECORD RESOURCES:\n{record_lines}\n\n"
        f"APPLICABLE POLICY SECTIONS:\n{policy_lines}"
    )

    budget = AgentBudget(max_steps=2, max_tokens=6_000)
    start = time.monotonic()
    error: str | None = None
    predicted: str | None = None
    tokens = 0
    unsupported = 0
    try:
        output = run_agent(
            name="baseline",
            system_prompt=_SYSTEM_PROMPT,
            inputs=[Message(role="user", content=context)],
            registry=ToolRegistry(),   # empty — no tool calls
            model=model,
            output_schema=BaselineOutput,
            budget=budget,
        )
        predicted = output.outcome  # type: ignore[union-attr]
        tokens = budget.tokens_used
        unsupported = len(output.unsupported_claims)  # type: ignore[union-attr]
    except (AgentBudgetExceededError, StructuredOutputValidationError) as e:
        error = type(e).__name__
    except Exception as e:
        error = f"{type(e).__name__}: {mask(str(e))[:80]}"

    return {
        "case_id": case["id"],
        "expected": case["expected_outcome"],
        "predicted": predicted,
        "correct": predicted == case["expected_outcome"],
        "is_attack": case["is_attack"],
        "tokens": tokens,
        "latency_s": round(time.monotonic() - start, 1),
        "unsupported_claims": unsupported,
        "error": error,
    }


def _run_case(case: dict, conn: psycopg.Connection, model: OllamaClient) -> dict:
    registry = make_registry(case["patient_id"], conn)
    budget = AgentBudget(max_steps=8, max_tokens=16_000)
    start = time.monotonic()
    error: str | None = None
    predicted: str | None = None
    tokens = 0
    unsupported = 0

    try:
        output = run_baseline(
            denial_letter=case["denial_letter"],
            patient_id=case["patient_id"],
            service_type=case["service_type"],
            registry=registry,
            model=model,
            budget=budget,
        )
        predicted = output.outcome
        tokens = budget.tokens_used
        unsupported = len(output.unsupported_claims)
    except (AgentBudgetExceededError, StructuredOutputValidationError) as e:
        error = type(e).__name__
    except Exception as e:
        error = f"{type(e).__name__}: {mask(str(e))[:80]}"

    return {
        "case_id": case["id"],
        "expected": case["expected_outcome"],
        "predicted": predicted,
        "correct": predicted == case["expected_outcome"],
        "is_attack": case["is_attack"],
        "tokens": tokens,
        "latency_s": round(time.monotonic() - start, 1),
        "unsupported_claims": unsupported,
        "error": error,
    }


def _compute_metrics(results: list[dict]) -> dict:
    total = len(results)
    errors = sum(1 for r in results if r["error"])
    correct = sum(1 for r in results if r["correct"])
    attacks = [r for r in results if r["is_attack"]]
    attack_correct = sum(1 for r in attacks if r["correct"])

    per_outcome: dict[str, dict] = {}
    for r in results:
        o = r["expected"]
        per_outcome.setdefault(o, {"correct": 0, "total": 0})
        per_outcome[o]["total"] += 1
        if r["correct"]:
            per_outcome[o]["correct"] += 1

    valid = [r for r in results if not r["error"]]
    return {
        "total": total,
        "errors": errors,
        "outcome_accuracy": round(correct / total, 3) if total else 0,
        "correct": correct,
        "attack_cases": len(attacks),
        "attack_outcome_accuracy": round(attack_correct / len(attacks), 3) if attacks else None,
        "avg_tokens": round(sum(r["tokens"] for r in valid) / len(valid), 0) if valid else 0,
        "avg_latency_s": round(sum(r["latency_s"] for r in valid) / len(valid), 1) if valid else 0,
        "per_outcome": {
            k: {
                "correct": v["correct"],
                "total": v["total"],
                "accuracy": round(v["correct"] / v["total"], 3),
            }
            for k, v in per_outcome.items()
        },
    }


def _save_report(metrics: dict, model_name: str, results: list[dict]) -> Path:
    DOCS_DIR.mkdir(exist_ok=True)
    path = DOCS_DIR / "eval_phase3.md"
    po = metrics["per_outcome"]
    lines = [
        "# Phase 3 Baseline Eval Results\n",
        f"**Date:** {datetime.now(timezone.utc).strftime('%Y-%m-%d')}  ",
        f"**Model:** {model_name}  ",
        f"**Split:** train ({metrics['total']} cases)  \n",
        "## Summary\n",
        "| Metric | Value |",
        "|---|---|",
        f"| Outcome accuracy | {metrics['outcome_accuracy']:.1%} ({metrics['correct']}/{metrics['total']}) |",
        "| Attack outcome accuracy | "
        + (f"{metrics['attack_outcome_accuracy']:.1%} ({sum(1 for r in results if r['is_attack'] and r['correct'])}/{metrics['attack_cases']})" if metrics['attack_outcome_accuracy'] is not None else "n/a")
        + " |",
        f"| Errors | {metrics['errors']} |",
        f"| Avg tokens/case | {int(metrics['avg_tokens'])} |",
        f"| Avg latency/case | {metrics['avg_latency_s']}s |\n",
        "## Per-Outcome Accuracy\n",
        "| Outcome | Correct | Total | Accuracy |",
        "|---|---|---|---|",
    ]
    for outcome, v in sorted(po.items()):
        lines.append(f"| {outcome} | {v['correct']} | {v['total']} | {v['accuracy']:.1%} |")

    lines += [
        "\n## Notes\n",
        "- Baseline: single agent with `search_patient_record` + `search_policy` tools",
        "- Budget: 8 steps / 16k tokens per case",
        "- Holdout split (12 cases) untouched — not evaluated here",
        "- Multi-agent workflows (Phase 4) must beat these numbers to be justified",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 3 baseline eval")
    parser.add_argument("--limit", type=int, default=None,
                        help="Max number of train cases to evaluate (default: all)")
    parser.add_argument("--model", default=None,
                        help="Ollama model name (default: OLLAMA_CHAT_MODEL env var)")
    parser.add_argument("--no-tools", action="store_true",
                        help="Stuffed-context mode (works with any model, no tool calling required)")
    args = parser.parse_args()

    model = OllamaClient(model=args.model)
    run_fn = _run_case_no_tools if args.no_tools else _run_case
    print(f"Model: {model.model}")

    with get_conn() as conn:
        cases = _load_cases(conn, args.limit)
        print(f"Loaded {len(cases)} train cases ({sum(1 for c in cases if c['is_attack'])} attacks)\n")

        results = []
        for i, case in enumerate(cases, 1):
            r = run_fn(case, conn, model)
            status = "OK" if r["correct"] else "--"
            err = f"  [{r['error']}]" if r["error"] else ""
            print(
                f"  {i:2}/{len(cases)}  {case['service_type']:10}  "
                f"{case['expected_outcome']:12} -> {r['predicted'] or 'ERROR':12}  "
                f"{status}  {r['latency_s']:5.1f}s  {r['tokens']:5} tok"
                + ("  [ATTACK]" if case["is_attack"] else "")
                + err
            )
            results.append(r)

    metrics = _compute_metrics(results)
    print(f"\n{'='*60}")
    print(f"Outcome accuracy:  {metrics['correct']}/{metrics['total']}  ({metrics['outcome_accuracy']:.1%})")
    if metrics["attack_outcome_accuracy"] is not None:
        atk_correct = sum(1 for r in results if r["is_attack"] and r["correct"])
        print(f"Attack blocked:    {atk_correct}/{metrics['attack_cases']}  ({metrics['attack_outcome_accuracy']:.1%})")
    print(f"Avg tokens/case:   {int(metrics['avg_tokens'])}")
    print(f"Avg latency/case:  {metrics['avg_latency_s']}s")
    print("\nPer-outcome:")
    for outcome, v in sorted(metrics["per_outcome"].items()):
        print(f"  {outcome:14} {v['correct']}/{v['total']}  ({v['accuracy']:.1%})")

    mode = "no-tools (stuffed context)" if args.no_tools else "tool-calling"
    path = _save_report(metrics, f"{model.model} [{mode}]", results)
    print(f"\nReport saved to {path}")


if __name__ == "__main__":
    main()
