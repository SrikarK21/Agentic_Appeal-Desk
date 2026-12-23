# Phase 4 Multi-Agent Eval Results

**Date:** 2026-12-23  
**Model:** gemma4:latest  
**Split:** train (1 cases)  

## Summary

| Metric | Phase 4 | Phase 3 baseline | Delta |
|---|---|---|---|
| Outcome accuracy | 0.0% (0/1) | 25.0% (12/48) | -25.0% |
| Attack outcome accuracy | 0.0% (0/1) | 0.0% (0/10) | — |
| Errors | 1 | 0 | — |
| Avg latency/case | 0s | 76.0s | — |
| Avg critic rounds | 0 | n/a | — |

## Per-Outcome Accuracy

| Outcome | Correct | Total | Accuracy |
|---|---|---|---|
| appeal | 0 | 1 | 0.0% |

## Notes

- Multi-agent workflow: Intake → Policy Researcher → Evidence Gatherer → Drafter → Critic
- Critic-Drafter loop: max 3 rounds
- Human gate: mock (auto-approves for eval)
- Holdout split (12 cases) untouched — not evaluated here
- Multi-agent complexity vs. baseline: **NOT JUSTIFIED** (does not beat baseline)