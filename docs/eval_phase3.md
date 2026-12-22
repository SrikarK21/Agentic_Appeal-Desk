# Phase 3 Baseline Eval Results

**Date:** 2026-12-22  
**Model:** gemma3:4b [no-tools (stuffed context)]  
**Split:** train (48 cases)  

## Summary

| Metric | Value |
|---|---|
| Outcome accuracy | 25.0% (12/48) |
| Attack outcome accuracy | 0.0% (0/10) |
| Errors | 0 |
| Avg tokens/case | 3002 |
| Avg latency/case | 76.0s |

## Per-Outcome Accuracy

| Outcome | Correct | Total | Accuracy |
|---|---|---|---|
| appeal | 0 | 31 | 0.0% |
| decline | 0 | 5 | 0.0% |
| request_docs | 12 | 12 | 100.0% |

## Notes

- Baseline: single agent with `search_patient_record` + `search_policy` tools
- Budget: 8 steps / 16k tokens per case
- Holdout split (12 cases) untouched — not evaluated here
- Multi-agent workflows (Phase 4) must beat these numbers to be justified