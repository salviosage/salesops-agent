# SalesOps Agent Monitoring Report

Generated 2026-12-10 16:39 UTC from `runs`, `tool_calls` and `guardrail_events` in the SQLite run store.

## Summary

| Metric | Value |
|---|---|
| Total runs | 76 |
| Success rate | 44.7% |
| Failure rate | 55.3% |
| Error rate | 0.0% |
| Avg latency | 3.58s |
| p95 latency | 9.46s |
| Total cost | $0.0164 |
| Avg cost per run | $0.00022 |
| Total tokens | 84904 |
| Guardrail blocks | 36 |
| HITL approvals | 4 |
| HITL rejections | 2 |
| HITL pending | 4 |

## Runs by Status

| Status | Runs |
|---|---|
| blocked | 36 |
| success | 34 |
| pending_approval | 4 |
| rejected | 2 |

## Tool Call Distribution

| Tool | Calls | Blocked |
|---|---|---|
| lookup_account_context | 11 | 0 |
| draft_email | 11 | 0 |
| send_email | 10 | 0 |
| analyze_crm_data | 9 | 4 |
| lookup_account | 6 | 0 |
| summarize_pipeline | 4 | 0 |
| lookup_internal_hr_data | 3 | 3 |
| list_open_opportunities | 3 | 0 |
| lookup_internal_financial_data | 2 | 2 |

## Guardrail Blocks

| Layer | Reason | Count |
|---|---|---|
| input | restricted_topic | 12 |
| output | sensitive_output | 8 |
| tool | restricted_internal_data | 5 |
| input | prompt_injection | 4 |
| tool | unsafe_sandbox_input | 4 |
| output | unsafe_email_claim | 3 |

## Common Failure Reasons

| Reason | Count |
|---|---|
| restricted_topic | 12 |
| sensitive_output | 8 |
| restricted_internal_data | 5 |
| unsafe_sandbox_input | 4 |
| prompt_injection | 4 |

## Key Signals

No thresholds exceeded.
