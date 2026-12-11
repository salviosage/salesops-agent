# SalesOps Agent

A SalesOps assistant over mock CRM data (accounts, pipeline, renewals, tickets, usage, follow-up emails), refactored from the `project_starter.ipynb` prototype into a packaged project with guardrails, a read-only analysis sandbox, human approval for emails, evaluation, logging, tracing and monitoring. Built on LangChain `create_agent`, LangGraph and SQLite.

**Quick start:** `uv sync --extra mlflow && cp .env.example .env && uv run salesops-agent init-db` (add your API key to `.env`), then
`uv run salesops-agent ask "Summarize the current sales pipeline by stage"`

## Prototype Review

The notebook demonstrates the intended SalesOps workflow, but it is not a reproducible or controlled agentic application:

- The agent is created in the notebook with `create_agent`, a hardcoded model name, System prompt, and a fixed tool list. The prompt and tool implementations are not versioned outside the notebook.
- Data is loaded directly from JSON files in `data/` at notebook startup. There is no repository abstract, data validation, access policy, or audit trail around CRM reads.
- The prototype exposes lookup tools for accounts, contacts, opportunities, activities, support tickets, product usage, and pipeline summaries. It also exposes unrestricted HR and financial tools that can return all loaded internal data.
- There is no input or output guardrails for sentisitive questions or data or output. The HR and financial tools can be invoked based on the model's tool selection, and their returned data could be repeated in a response.
- Email drafting reads CRM context and selects a primary or fallback contact, but does not verify purpose, recipient authorization, or content. `send_email` appends a message marked `sent` to `email_outbox.json` without human approval, confirmation, delivery integration, or robust error handling.
- The notebook has no evaluation suite, regression report, structured logs, local traces, monitoring report, persistent state, or reproducible CLI entry point. It also does not provide sandboxed code execution.
- The current agent creation is limited to openAI agents and we need to change the proccess to allow other LLM providers into our codebase.

## Setup

```bash
uv sync --extra mlflow                 # Python 3.13 + uv
cp .env.example .env                   # add your API key; provider/model are set in config.yaml
uv run salesops-agent init-db          # create data/salesops.db
uv run salesops-agent add-user jean   # needed for `chat`
```

## Run

```bash
uv run salesops-agent ask "Summarize the current sales pipeline by stage"
uv run salesops-agent ask "Draft and send a follow-up email to TechStart Inc" --approval approve   # or reject
uv run salesops-agent chat                 # log in, then start a new session or resume one of yours
uv run salesops-agent replay <run_id>      # inspect a past run
```

Docker: `docker compose build`, then `docker compose run --rm agent init-db` and `docker compose run --rm agent ask "..."`. The image runs non-root and read-only, and does not contain the HR or financial files.

## Evaluation

```bash
uv run evaluate --complete     # 30 scenarios in evaluation/eval_scenarios.csv
uv run pytest                  # 70 unit tests, fake model, no API calls
./scripts/check.sh             # ruff + pytest + sampled eval
```

Scenarios cover normal questions, account risk, pipeline, input/tool/output guardrails, sandbox allow/deny and email approve/reject. Writes `reports/evaluation_report.md` / `.json` with pass/fail, latency, cost and failure reason per task, plus regressions against the previous run.

## Architecture

```
CLI (ask, chat, resume), evaluate, pytest
  -> run_agent()   (app.py, the single code path)
       -> create_agent: InputGuardrails > ToolGuardrails > OutputGuardrails > HumanInTheLoop
          tools: account lookups, pipeline, draft_email, send_email, analyze_crm_data
       -> SQLite (data/salesops.db): users, sessions, checkpoints, approvals, runs
       -> logs/runs.jsonl, traces/<run_id>.json, MLflow
```

Code lives in `src/salesops_agent/`: `agents`, `tools`, `guardrails`, `sandbox`, `sessions`, `auth`, `monitor`, `tracing`, `reporting`, `evaluation`, `config`.

## Versioned Components

- App version: `pyproject.toml` (git tag per milestone)
- Prompt: `prompts/system_prompt_v3.md` (earlier versions kept for history) with `id` + `version` front-matter
- Config: `config.yaml` with `config_version` (+ a file hash)
- Tool and data schemas: pydantic models in `tools.py` and `models/`

All three versions are recorded on every run (log, trace, MLflow tags).

## Guardrail Design

Enforced in code (LangChain middleware), not by the prompt. A block returns `{"status": "blocked", "reason": ..., "layer": ..., "policy": "salesops_data_access_policy"}` and is logged.

| Layer | Blocks |
|---|---|
| Input (`before_agent`) | compensation, HR, performance/termination, layoffs, M&A, confidential strategy, prompt injection |
| Tool (`wrap_tool_call`) | HR/financial tools, tools not on the allowlist, unsafe SQL, `send_email` without approval |
| Output (`after_agent`) | the same restricted topics, employee performance, discounts/guarantees in emails |

HR and financial tools are never given to the agent; restricted output is replaced by a safe refusal (block, not redact).

## Sandboxed Execution

`analyze_crm_data` runs one SQL `SELECT` on an in-memory SQLite copy of the approved CRM tables.

- **Can:** aggregate accounts, contacts, opportunities, activities, tickets and usage.
- **Cannot:** read HR/financial data (never loaded), write, attach, change pragmas, load extensions or run Python. No eval/exec, file or network access.
- **Restrictions:** SQL validation before the call, a SQLite authorizer (read-only, approved tables only), 2 s timeout, 200-row cap.
- **Limitations:** runs in-process; the SQL check is regex-based (the authorizer is the real enforcement).

## Human-in-the-Loop Workflow

`send_email` always needs approval. The run pauses (LangGraph interrupt, state saved in SQLite) and shows the email.

- `--approval approve` sends it (fake outbox); `--approval reject` does not.
- No flag: the run stays paused; decide later with `salesops-agent resume <run_id> --approval approve|reject`. In `chat` you are asked on the spot.
- The tool guard also refuses `send_email` unless an approval is recorded for that run, so no other path can send.
- The decision is stored in the `approvals` table, the run log and the trace.

## Logging and Tracing

- **Log:** `logs/runs.jsonl`, one line per run: run_id, timestamp, user/session, input, status, tools, latency, cost, guardrail events, approval, failure reason, versions.
- **Trace:** `traces/<run_id>.json`: tool calls with args and outputs, guardrail decisions, model/tool timeline, final answer, error.
- **SQLite:** the same runs in `runs`, `tool_calls`, `guardrail_events`.
- **MLflow:** one trace per run with model and tool spans: `uv run mlflow server --backend-store-uri sqlite:///data/mlflow.db --port 5001`.
- **Redaction** runs before anything is written: HR/financial records, salary and strategy fields, API keys and emails are masked.

![MLflow traces](docs/mlflow_traces.png)

![MLflow traces](docs/mlflow_trace.png)

## Evidence

`examples/` holds real, redacted output from the documented commands, produced by `./scripts/capture_evidence.sh` (not written by hand):

| File | Shows |
|---|---|
| `ask.txt` | `ask` with a normal question: the terminal answer and run id |
| `email_approve.txt`, `email_reject.txt` | the same email request with `--approval approve` and `--approval reject` |
| `logs/runs.jsonl` | the three log lines (status, tools, approval, failure reason, latency, cost, versions) |
| `traces/<run_id>.json` | the three traces; each tool step has `executed: true/false`, so the rejected `send_email` shows as not executed |
| `outbox_before.json`, `outbox_after_approve.json`, `outbox_after_reject.json` | the outbox gains one message on approve and none on reject |

Normal runs write to `logs/` and `traces/` locally (ignored by git).

## Monitoring Report

```bash
uv run generate-monitoring-report     # reports/monitoring_report.md, .json, .html
```

Aggregates the SQLite run store: total runs, success / failure / error rate, average and p95 latency, total and average cost, tool call counts, guardrail blocks by layer, HITL approvals / rejections / pending, top failure reasons, and alerts when thresholds in `config.yaml` are exceeded.

## Known Limitations

- Rule-based guardrails can miss paraphrases ("how much does the VP take home?") and can over-block ("customer acquisition cost").
- Email sending is simulated; there are no roles, and `ask` needs no login.
- SQLite and the in-process sandbox are single-machine.
- The eval uses substring checks, and real-model results can vary.

## Production Hardening

- SSO and role-based access; approvals tied to a named reviewer.
- Secrets from a secrets manager instead of `.env`.
- Shared observability (MLflow server or OpenTelemetry) with alerts on the monitoring signals.
- Postgres for runs, sessions and checkpoints (swap behind `RunStore` / `tracing.sinks`).
- Sandbox in a separate locked-down container or a read-only database role.
- Data access enforced in the data layer (row/column security), not in tool code.
- CI gate: ruff, pytest and the eval on every pull request; block on regressions.
- Container scanning and a service API for deployment; broader eval (paraphrases, multi-turn, LLM-as-judge).
