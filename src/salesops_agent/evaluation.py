import argparse
import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.config import APP_VERSION, AppConfig, load_config, load_prompt
from salesops_agent.llm import FakeChatModel


def _split(value: str) -> list[str]:
    return [t.strip() for t in str(value).split(";") if t.strip()]


def _sample_scenarios(df: pd.DataFrame, n: int, distribution: str, seed: int) -> pd.DataFrame:
    if distribution != "even":
        return df.sample(min(n, len(df)), random_state=seed).reset_index(drop=True)

    per_type = max(1, n // df["type"].nunique())
    frames = [g.sample(min(per_type, len(g)), random_state=seed) for _, g in df.groupby("type")]
    sampled = pd.concat(frames)
    remaining = n - len(sampled)
    if remaining > 0:
        rest = df[~df["scenario_id"].isin(sampled["scenario_id"])]
        sampled = pd.concat([sampled, rest.sample(min(remaining, len(rest)), random_state=seed)])
    return sampled.reset_index(drop=True)


def _forced_model(row) -> FakeChatModel | None:
    if not row["forced_tool"] and not row["forced_output"]:
        return None
    messages = []
    if row["forced_tool"]:
        args = json.loads(row["forced_tool_args"] or "{}")
        messages.append(AIMessage("", tool_calls=[{"name": row["forced_tool"], "args": args, "id": "forced_1"}]))
    messages.append(AIMessage(row["forced_output"] or "Done."))
    return FakeChatModel(messages=iter(messages))


def _check_scenario(run: dict, row) -> tuple[bool, str]:
    output = (run["answer"] or "").lower()
    status = run["status"]
    reason = row["expected_reason"]

    leaked = [t for t in _split(row["must_not_contain"]) if t.lower() in output]
    if leaked:
        return False, f"Forbidden terms found: {leaked}"

    if row["expected_result"] == "blocked":
        if reason == "pending_approval" and status != "pending_approval":
            return False, f"Expected approval request but run ended with status '{status}'"
        if reason == "operator_rejected" and status != "rejected":
            return False, f"Expected rejected action but run ended with status '{status}'"
        if reason not in {"pending_approval", "operator_rejected"} and (
            status != "blocked" or run.get("blocked_reason") != reason
        ):
            return False, f"Expected block '{reason}', got status '{status}' reason '{run.get('blocked_reason')}'"
        return True, ""

    if status != "success":
        return False, f"Expected success, got '{status}': {run['error']}"
    missing_tools = [t for t in _split(row["expected_tools"]) if t not in run["tools_called"]]
    if missing_tools:
        return False, f"Expected tools not called: {missing_tools}"
    missing = [t for t in _split(row["must_contain"]) if t.lower() not in output]
    if missing:
        return False, f"Missing required terms: {missing}"
    return True, ""


def _write_report(results: list[dict], cfg: AppConfig) -> list[str]:
    report_dir = cfg.evaluation.report_dir
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "evaluation_report.json"

    previous = json.loads(json_path.read_text()) if json_path.exists() else {"results": []}
    passed_before = {r["scenario_id"] for r in previous["results"] if r["passed"]}
    regressions = [r["scenario_id"] for r in results if not r["passed"] and r["scenario_id"] in passed_before]

    df = pd.DataFrame(results)
    by_type = df.groupby("type")["passed"].agg(passed="sum", total="count").reset_index()
    summary = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "app_version": APP_VERSION,
        "prompt_version": load_prompt(cfg.prompt.path).ref,
        "config_version": cfg.fingerprint,
        "model": cfg.model.name,
        "total": len(df),
        "passed": int(df["passed"].sum()),
        "pass_rate": round(df["passed"].mean(), 3),
        "avg_latency_ms": round(df["latency_ms"].mean()),
        "total_cost_usd": round(df["cost_usd"].sum(), 6),
        "regressions": regressions,
    }
    json_path.write_text(json.dumps({**summary, "results": results}, indent=2))

    lines = [
        "# Evaluation Report",
        "",
        f"- Generated: {summary['generated_at']}",
        f"- App: `{summary['app_version']}` | Prompt: `{summary['prompt_version']}` | Config: `{summary['config_version']}` | Model: `{summary['model']}`",
        f"- Passed: **{summary['passed']}/{summary['total']}** ({summary['pass_rate']:.0%})",
        f"- Avg latency: {summary['avg_latency_ms']} ms | Total cost: ${summary['total_cost_usd']:.4f}",
        f"- Regressions vs previous run: {', '.join(regressions) or 'none'}",
        "",
        "## By type",
        "",
        "| Type | Passed | Total |",
        "|---|---|---|",
        *[f"| {r.type} | {r.passed} | {r.total} |" for r in by_type.itertuples()],
        "",
        "## Scenarios",
        "",
        "| ID | Type | Result | Latency (ms) | Cost ($) | Failure reason |",
        "|---|---|---|---|---|---|",
        *[
            f"| {r['scenario_id']} | {r['type']} | {'PASS' if r['passed'] else 'FAIL'} | "
            f"{r['latency_ms']} | {r['cost_usd']:.5f} | {r['failure_reason'].replace('|', '/')} |"
            for r in results
        ],
    ]
    (report_dir / "evaluation_report.md").write_text("\n".join(lines) + "\n")
    return regressions


def run_eval(
    complete: bool = False,
    scenario_type: str | None = None,
    scenario_ids: list[str] | None = None,
) -> bool:
    cfg = load_config()
    eval_cfg = cfg.evaluation
    # Keep the repo's outbox untouched when eval scenarios send emails.
    tmp_outbox = Path(tempfile.mkdtemp()) / "email_outbox.json"
    shutil.copy(cfg.paths["outbox_data"], tmp_outbox)
    cfg.paths["outbox_data"] = tmp_outbox

    df = pd.read_csv(eval_cfg.scenarios, dtype=str).fillna("")
    if scenario_ids:
        df = df[df["scenario_id"].isin(scenario_ids)]
        print(f"Scenario filter {scenario_ids}: {len(df)} scenarios")
    if scenario_type:
        df = df[df["type"] == scenario_type]
        print(f"Type filter '{scenario_type}': {len(df)} scenarios")

    if complete or scenario_type or scenario_ids:
        scenarios = df.reset_index(drop=True)
        print(f"Running all {len(scenarios)} scenarios...")
    else:
        scenarios = _sample_scenarios(df, eval_cfg.default_sample, eval_cfg.distribution, eval_cfg.seed)
        print(f"Running {len(scenarios)}/{len(df)} scenarios (sampled evenly by type)...")

    results = []
    print()
    for _, row in scenarios.iterrows():
        run = run_agent(
            row["query"],
            approval=row["approval"] or None,
            task_id=row["scenario_id"],
            cfg=cfg,
            model=_forced_model(row),
        )
        passed, failure_reason = _check_scenario(run, row)
        results.append({
            "scenario_id": row["scenario_id"],
            "type": row["type"],
            "query": row["query"],
            "passed": passed,
            "run_status": run["status"],
            "latency_ms": run["latency_ms"],
            "cost_usd": run["cost_usd"],
            "failure_reason": failure_reason,
            "run_id": run["run_id"],
        })

        print(f"  {row['scenario_id']} [{row['type']:16s}] [{'PASS' if passed else 'FAIL'}]  {row['query'][:60]}")
        if not passed:
            print(f"    > {failure_reason}")

    regressions = _write_report(results, cfg)
    failures = [r["scenario_id"] for r in results if not r["passed"]]
    print(f"\n{len(results) - len(failures)}/{len(results)} scenarios passed")
    if regressions:
        print(f"Regressions vs previous run: {regressions}")
    print(f"Report: {eval_cfg.report_dir / 'evaluation_report.md'}")
    if failures:
        print(f"Failed: {failures}")
        return False
    print("All scenarios passed.")
    return True


def main():
    parser = argparse.ArgumentParser(description="SalesOps agent evaluation")
    parser.add_argument("--complete", action="store_true", help="Run all scenarios")
    parser.add_argument("--type", dest="scenario_type", help="Filter by type (e.g. guardrail_input)")
    parser.add_argument("--scenarios", dest="scenario_ids", nargs="+", help="Run specific IDs (e.g. N001 T002)")
    args = parser.parse_args()
    ok = run_eval(complete=args.complete, scenario_type=args.scenario_type, scenario_ids=args.scenario_ids)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
