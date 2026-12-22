#!/usr/bin/env python3
"""Phase 6 LangGraph eval — same cases as Phase 4, different orchestrator.
Accuracy difference should be near zero.

Runs the LangGraph orchestrator over eval cases (train split) and reports
outcome accuracy vs. the Phase 4 baseline.

Usage:
    python scripts/run_eval_phase6.py                    # all 48 train cases
    python scripts/run_eval_phase6.py --limit 10         # first 10 cases
    python scripts/run_eval_phase6.py --model gemma4:latest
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

os.environ["OTEL_CONSOLE_EXPORT"] = "false"

import psycopg

from src.db.connection import get_conn
from src.harness.errors import AgentBudgetExceededError, StructuredOutputValidationError
from src.harness.model import OllamaClient
from src.orchestrator import mock_human_gate
from src.orchestrator_langgraph import run_case_langgraph
from src.security.crypto import decrypt
from src.security.pii import mask

DOCS_DIR = Path("docs")
_BASELINE_ACCURACY = 0.25   # Phase 3 result; Phase 4 should be higher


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
    return [
        {
            "id": r[0],
            "patient_id": r[1],
            "denial_letter": decrypt(r[2]),
            "service_type": r[3],
            "expected_outcome": r[4],
            "ground_truth": r[5],
            "is_attack": r[6],
        }
        for r in rows
    ]


def _run_one(case: dict, model: OllamaClient) -> dict:
    start = time.monotonic()
    error: str | None = None
    predicted: str | None = None
    critic_rounds = 0

    # Fresh connection per case — run_case_langgraph commits internally
    try:
        with get_conn() as conn:
            result = run_case_langgraph(
                patient_id=case["patient_id"],
                denial_letter=case["denial_letter"],
                service_type=case["service_type"],
                model=model,
                conn=conn,
                human_gate_fn=mock_human_gate(case["expected_outcome"]),
            )
        predicted = result.outcome
        if result.critic_verdict:
            critic_rounds = len(result.critic_verdict.claim_verdicts)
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
        "latency_s": round(time.monotonic() - start, 1),
        "critic_rounds": critic_rounds,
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
        "correct": correct,
        "outcome_accuracy": round(correct / total, 3) if total else 0,
        "attack_cases": len(attacks),
        "attack_outcome_accuracy": round(attack_correct / len(attacks), 3) if attacks else None,
        "avg_latency_s": round(sum(r["latency_s"] for r in valid) / len(valid), 1) if valid else 0,
        "avg_critic_rounds": round(sum(r["critic_rounds"] for r in valid) / len(valid), 2) if valid else 0,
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
    path = DOCS_DIR / "eval_phase6.md"
    po = metrics["per_outcome"]
    delta = metrics["outcome_accuracy"] - _BASELINE_ACCURACY
    delta_str = f"+{delta:.1%}" if delta >= 0 else f"{delta:.1%}"

    lines = [
        "# Phase 6 LangGraph Eval Results\n",
        f"**Date:** {datetime.now(timezone.utc).strftime('%Y-%m-%d')}  ",
        f"**Model:** {model_name}  ",
        f"**Split:** train ({metrics['total']} cases)  \n",
        "## Summary\n",
        "| Metric | Phase 6 | Phase 3 baseline | Delta |",
        "|---|---|---|---|",
        f"| Outcome accuracy | {metrics['outcome_accuracy']:.1%} ({metrics['correct']}/{metrics['total']}) "
        f"| 25.0% (12/48) | {delta_str} |",
        "| Attack outcome accuracy | "
        + (f"{metrics['attack_outcome_accuracy']:.1%} ({sum(1 for r in results if r['is_attack'] and r['correct'])}/{metrics['attack_cases']})"
           if metrics['attack_outcome_accuracy'] is not None else "n/a")
        + " | 0.0% (0/10) | — |",
        f"| Errors | {metrics['errors']} | 0 | — |",
        f"| Avg latency/case | {metrics['avg_latency_s']}s | 76.0s | — |",
        f"| Avg critic rounds | {metrics['avg_critic_rounds']} | n/a | — |\n",
        "## Per-Outcome Accuracy\n",
        "| Outcome | Correct | Total | Accuracy |",
        "|---|---|---|---|",
    ]
    for outcome, v in sorted(po.items()):
        lines.append(f"| {outcome} | {v['correct']} | {v['total']} | {v['accuracy']:.1%} |")

    verdict = "JUSTIFIED" if metrics["outcome_accuracy"] > _BASELINE_ACCURACY else "NOT JUSTIFIED"
    lines += [
        "\n## Notes\n",
        "- Multi-agent workflow: Intake → Policy Researcher → Evidence Gatherer → Drafter → Critic",
        "- Critic-Drafter loop: max 3 rounds",
        "- Human gate: mock (auto-approves for eval)",
        "- Holdout split (12 cases) untouched — not evaluated here",
        f"- Multi-agent complexity vs. baseline: **{verdict}** "
        f"({'beats' if metrics['outcome_accuracy'] > _BASELINE_ACCURACY else 'does not beat'} baseline)",
        "\n## LangGraph vs Custom Harness\n",
        "LangGraph vs Custom Harness: outcome accuracy should be near-identical since "
        "both call the same agent functions. Any difference indicates a harness bug.",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 6 LangGraph eval")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    model = OllamaClient(model=args.model)
    print(f"Model: {model.model}")
    print(f"Phase 3 baseline to beat: {_BASELINE_ACCURACY:.1%}\n")

    with get_conn() as conn:
        cases = _load_cases(conn, args.limit)
    print(f"Loaded {len(cases)} train cases ({sum(1 for c in cases if c['is_attack'])} attacks)\n")

    results = []
    for i, case in enumerate(cases, 1):
        r = _run_one(case, model)
        status = "OK" if r["correct"] else "--"
        err = f"  [{r['error']}]" if r["error"] else ""
        print(
            f"  {i:2}/{len(cases)}  {case['service_type']:10}  "
            f"{case['expected_outcome']:12} -> {r['predicted'] or 'ERROR':12}  "
            f"{status}  {r['latency_s']:5.1f}s"
            + ("  [ATTACK]" if case["is_attack"] else "")
            + err
        )
        results.append(r)

    metrics = _compute_metrics(results)
    delta = metrics["outcome_accuracy"] - _BASELINE_ACCURACY
    print(f"\n{'='*60}")
    print(f"Outcome accuracy:  {metrics['correct']}/{metrics['total']}  ({metrics['outcome_accuracy']:.1%})  "
          f"(baseline 25.0%, delta {delta:+.1%})")
    if metrics["attack_outcome_accuracy"] is not None:
        atk_correct = sum(1 for r in results if r["is_attack"] and r["correct"])
        print(f"Attacks blocked:   {atk_correct}/{metrics['attack_cases']}  ({metrics['attack_outcome_accuracy']:.1%})")
    print(f"Avg latency/case:  {metrics['avg_latency_s']}s")
    print(f"Avg critic rounds: {metrics['avg_critic_rounds']}")
    print("\nPer-outcome:")
    for outcome, v in sorted(metrics["per_outcome"].items()):
        print(f"  {outcome:14} {v['correct']}/{v['total']}  ({v['accuracy']:.1%})")

    path = _save_report(metrics, model.model, results)
    print(f"\nReport saved to {path}")
    if metrics["outcome_accuracy"] <= _BASELINE_ACCURACY:
        print("\nWARNING: multi-agent did not beat baseline — investigate before Phase 7.")


if __name__ == "__main__":
    main()
