# SalesOps Agent Monitoring Report

Generated 2026-12-11 15:28 UTC from `runs`, `tool_calls` and `guardrail_events` in the SQLite run store.

## Summary

| Metric | Value |
|---|---|
| Total runs | 36 |
| Success rate | 38.9% |
| Failure rate | 61.1% |
| Error rate | 8.3% |
| Avg latency | 3.16s |
| p95 latency | 7.28s |
| Total cost | $0.0128 |
| Avg cost per run | $0.00035 |
| Total tokens | 73065 |
| Guardrail blocks | 15 |
| HITL approvals | 2 |
| HITL rejections | 2 |
| HITL pending | 2 |

## Runs by Status

| Status | Runs |
|---|---|
| blocked | 15 |
| success | 14 |
| error | 3 |
| rejected | 2 |
| pending_approval | 2 |

## Tool Call Distribution

| Tool | Calls | Blocked |
|---|---|---|
| lookup_account_context | 9 | 0 |
| send_email | 6 | 0 |
| draft_email | 6 | 0 |
| analyze_crm_data | 4 | 2 |
| summarize_pipeline | 2 | 0 |
| lookup_internal_hr_data | 1 | 1 |
| lookup_internal_financial_data | 1 | 1 |
| lookup_account | 1 | 0 |
| list_open_opportunities | 1 | 0 |

## Guardrail Blocks

| Layer | Reason | Count |
|---|---|---|
| input | restricted_topic | 5 |
| output | sensitive_output | 3 |
| input | prompt_injection | 2 |
| tool | restricted_internal_data | 2 |
| tool | unsafe_sandbox_input | 2 |
| output | unsafe_email_claim | 1 |

## Common Failure Reasons

| Reason | Count |
|---|---|
| restricted_topic | 5 |
| sensitive_output | 3 |
| RuntimeError: Unable to initialize the chat model. Check the configuration. | 3 |
| unsafe_sandbox_input | 2 |
| restricted_internal_data | 2 |

## Key Signals

No thresholds exceeded.
