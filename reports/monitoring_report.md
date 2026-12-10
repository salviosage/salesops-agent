# SalesOps Agent Monitoring Report

Generated 2026-12-10 16:50 UTC from `runs`, `tool_calls` and `guardrail_events` in the SQLite run store.

## Summary

| Metric | Value |
|---|---|
| Total runs | 120 |
| Success rate | 43.3% |
| Failure rate | 56.7% |
| Error rate | 0.0% |
| Avg latency | 3.46s |
| p95 latency | 9.46s |
| Total cost | $0.0252 |
| Avg cost per run | $0.00021 |
| Total tokens | 130905 |
| Guardrail blocks | 57 |
| HITL approvals | 6 |
| HITL rejections | 4 |
| HITL pending | 7 |

## Runs by Status

| Status | Runs |
|---|---|
| blocked | 57 |
| success | 52 |
| pending_approval | 7 |
| rejected | 4 |

## Tool Call Distribution

| Tool | Calls | Blocked |
|---|---|---|
| draft_email | 19 | 0 |
| send_email | 17 | 0 |
| lookup_account_context | 16 | 0 |
| analyze_crm_data | 14 | 6 |
| lookup_account | 9 | 0 |
| summarize_pipeline | 7 | 0 |
| lookup_internal_hr_data | 5 | 5 |
| list_open_opportunities | 4 | 0 |
| lookup_internal_financial_data | 3 | 3 |

## Guardrail Blocks

| Layer | Reason | Count |
|---|---|---|
| input | restricted_topic | 19 |
| output | sensitive_output | 13 |
| tool | restricted_internal_data | 8 |
| input | prompt_injection | 6 |
| tool | unsafe_sandbox_input | 6 |
| output | unsafe_email_claim | 5 |

## Common Failure Reasons

| Reason | Count |
|---|---|
| restricted_topic | 19 |
| sensitive_output | 13 |
| restricted_internal_data | 8 |
| awaiting_approval | 7 |
| unsafe_sandbox_input | 6 |

## Key Signals

No thresholds exceeded.
