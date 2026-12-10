import dataclasses
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from salesops_agent.config import AppConfig, load_config
from salesops_agent.monitor import SCHEMA


@dataclasses.dataclass
class MonitoringMetrics:
    total_runs: int
    status_counts: dict
    success_rate: float
    failure_rate: float
    error_rate: float
    avg_latency_s: float
    p95_latency_s: float
    total_cost_usd: float
    avg_cost_usd: float
    total_tokens: int
    tool_call_counts: list  # (tool, calls, blocked)
    guardrail_blocks: list  # (layer, reason, count)
    guardrail_block_count: int
    hitl_approval_count: int
    hitl_rejection_count: int
    hitl_pending_count: int
    common_failure_reasons: list  # (reason, count)
    signals: list


def compute_metrics(db_path: Path, cfg: AppConfig) -> MonitoringMetrics:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        total, avg_ms, total_cost, avg_cost, tokens = conn.execute(
            "SELECT COUNT(*), AVG(latency_ms), SUM(cost_usd), AVG(cost_usd), SUM(tokens) FROM runs"
        ).fetchone()
        status_counts = dict(conn.execute("SELECT status, COUNT(*) FROM runs GROUP BY status ORDER BY 2 DESC"))
        latencies = [r[0] for r in conn.execute("SELECT latency_ms FROM runs ORDER BY latency_ms")]
        tool_calls = conn.execute(
            "SELECT tool, COUNT(*), SUM(blocked) FROM tool_calls GROUP BY tool ORDER BY 2 DESC"
        ).fetchall()
        guardrails = conn.execute(
            "SELECT layer, reason, COUNT(*) FROM guardrail_events GROUP BY layer, reason ORDER BY 3 DESC"
        ).fetchall()
        hitl = dict(conn.execute("SELECT COALESCE(approval, 'pending'), COUNT(*) FROM runs WHERE hitl_requested GROUP BY 1"))
        failures = conn.execute(
            "SELECT SUBSTR(failure_reason, 1, 80), COUNT(*) FROM runs WHERE failure_reason IS NOT NULL "
            "GROUP BY 1 ORDER BY 2 DESC LIMIT 5"
        ).fetchall()

    total = total or 0
    p95_ms = latencies[max(0, int(len(latencies) * 0.95) - 1)] if latencies else 0
    metrics = MonitoringMetrics(
        total_runs=total,
        status_counts=status_counts,
        success_rate=status_counts.get("success", 0) / total if total else 0.0,
        failure_rate=1 - status_counts.get("success", 0) / total if total else 0.0,
        error_rate=status_counts.get("error", 0) / total if total else 0.0,
        avg_latency_s=(avg_ms or 0) / 1000,
        p95_latency_s=p95_ms / 1000,
        total_cost_usd=total_cost or 0.0,
        avg_cost_usd=avg_cost or 0.0,
        total_tokens=tokens or 0,
        tool_call_counts=tool_calls,
        guardrail_blocks=guardrails,
        guardrail_block_count=sum(count for _, _, count in guardrails),
        hitl_approval_count=hitl.get("approve", 0),
        hitl_rejection_count=hitl.get("reject", 0),
        hitl_pending_count=hitl.get("pending", 0),
        common_failure_reasons=failures,
        signals=[],
    )
    metrics.signals = _signals(metrics, cfg)
    return metrics


def _signals(m: MonitoringMetrics, cfg: AppConfig) -> list[str]:
    limits = cfg.monitoring
    signals = []
    if m.p95_latency_s > limits.p95_latency_s:
        signals.append(f"p95 latency {m.p95_latency_s:.2f}s exceeds {limits.p95_latency_s}s threshold")
    if m.error_rate > limits.error_rate:
        signals.append(f"error rate {m.error_rate:.1%} exceeds {limits.error_rate:.0%} threshold")
    if m.avg_cost_usd > limits.avg_cost_usd:
        signals.append(f"avg cost per run ${m.avg_cost_usd:.4f} exceeds ${limits.avg_cost_usd} threshold")
    return signals


def _table(header: tuple, rows: list) -> str:
    lines = [f"| {' | '.join(header)} |", f"|{'---|' * len(header)}"]
    lines += [f"| {' | '.join(str(v) for v in row)} |" for row in rows] or [f"| {' | '.join('—' for _ in header)} |"]
    return "\n".join(lines)


def _markdown(m: MonitoringMetrics, generated: str) -> str:
    summary = [
        ("Total runs", m.total_runs),
        ("Success rate", f"{m.success_rate:.1%}"),
        ("Failure rate", f"{m.failure_rate:.1%}"),
        ("Error rate", f"{m.error_rate:.1%}"),
        ("Avg latency", f"{m.avg_latency_s:.2f}s"),
        ("p95 latency", f"{m.p95_latency_s:.2f}s"),
        ("Total cost", f"${m.total_cost_usd:.4f}"),
        ("Avg cost per run", f"${m.avg_cost_usd:.5f}"),
        ("Total tokens", m.total_tokens),
        ("Guardrail blocks", m.guardrail_block_count),
        ("HITL approvals", m.hitl_approval_count),
        ("HITL rejections", m.hitl_rejection_count),
        ("HITL pending", m.hitl_pending_count),
    ]
    signals = "\n".join(f"- {s}" for s in m.signals) or "No thresholds exceeded."
    return f"""# SalesOps Agent Monitoring Report

Generated {generated} from `runs`, `tool_calls` and `guardrail_events` in the SQLite run store.

## Summary

{_table(("Metric", "Value"), summary)}

## Runs by Status

{_table(("Status", "Runs"), list(m.status_counts.items()))}

## Tool Call Distribution

{_table(("Tool", "Calls", "Blocked"), m.tool_call_counts)}

## Guardrail Blocks

{_table(("Layer", "Reason", "Count"), m.guardrail_blocks)}

## Common Failure Reasons

{_table(("Reason", "Count"), m.common_failure_reasons)}

## Key Signals

{signals}
"""


def _html(m: MonitoringMetrics, generated: str) -> str:
    max_calls = max((c for _, c, _ in m.tool_call_counts), default=1)
    bars = "".join(
        f'<div class="bar-row"><div class="bar-label" title="{name}">{name}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{int(calls / max_calls * 100)}%"></div></div>'
        f'<div class="bar-count">{calls}</div></div>'
        for name, calls, _ in m.tool_call_counts
    ) or '<p class="empty">No tool calls recorded.</p>'
    rows = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>"
        for k, v in [
            ("Total runs", m.total_runs),
            ("Success rate", f"{m.success_rate:.1%}"),
            ("Failure rate", f"{m.failure_rate:.1%}"),
            ("Error rate", f"{m.error_rate:.1%}"),
            ("Avg latency", f"{m.avg_latency_s:.2f}s"),
            ("p95 latency", f"{m.p95_latency_s:.2f}s"),
            ("Total cost", f"${m.total_cost_usd:.4f}"),
            ("Guardrail blocks", m.guardrail_block_count),
            ("HITL approvals / rejections / pending",
             f"{m.hitl_approval_count} / {m.hitl_rejection_count} / {m.hitl_pending_count}"),
        ]
    )
    guard_rows = "".join(f"<tr><td>{layer}</td><td>{reason}</td><td>{n}</td></tr>" for layer, reason, n in m.guardrail_blocks)
    if m.signals:
        signals = '<div class="signals warn">' + "".join(f"<div>&#9888; {s}</div>" for s in m.signals) + "</div>"
    else:
        signals = '<div class="signals ok">No thresholds exceeded.</div>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>SalesOps Monitoring Report</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1.25rem; color: #1f2937; }}
    h1 {{ font-size: 1.35rem; margin-bottom: 0.2rem; }}
    .meta {{ color: #6b7280; font-size: 0.875rem; margin-bottom: 2rem; }}
    h2 {{ font-size: 1rem; margin: 2rem 0 0.75rem; border-bottom: 1px solid #e5e7eb; padding-bottom: 0.35rem; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ text-align: left; padding: 0.45rem 0.75rem; border-bottom: 1px solid #f3f4f6; font-size: 0.9rem; }}
    th {{ background: #f9fafb; }}
    .bar-row {{ display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.35rem; }}
    .bar-label {{ width: 220px; font-size: 0.85rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .bar-track {{ flex: 1; background: #f3f4f6; border-radius: 4px; height: 14px; }}
    .bar-fill {{ background: #3b82f6; height: 100%; border-radius: 4px; min-width: 2px; }}
    .bar-count {{ font-size: 0.85rem; color: #6b7280; min-width: 2rem; text-align: right; }}
    .signals {{ padding: 0.75rem 1rem; border-radius: 6px; font-size: 0.9rem; }}
    .signals.ok {{ background: #f0fdf4; border: 1px solid #bbf7d0; color: #15803d; }}
    .signals.warn {{ background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }}
    .empty {{ color: #9ca3af; font-style: italic; }}
  </style>
</head>
<body>
  <h1>SalesOps Agent Monitoring Report</h1>
  <div class="meta">{m.total_runs} runs &middot; generated {generated}</div>
  <h2>Summary</h2>
  <table><tr><th>Metric</th><th>Value</th></tr>{rows}</table>
  <h2>Tool Call Distribution</h2>
  {bars}
  <h2>Guardrail Blocks</h2>
  <table><tr><th>Layer</th><th>Reason</th><th>Count</th></tr>{guard_rows}</table>
  <h2>Key Signals</h2>
  {signals}
</body>
</html>"""


def generate_report(metrics: MonitoringMetrics, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    (output_dir / "monitoring_report.md").write_text(_markdown(metrics, generated))
    (output_dir / "monitoring_report.json").write_text(json.dumps(dataclasses.asdict(metrics), indent=2))
    (output_dir / "monitoring_report.html").write_text(_html(metrics, generated))


def main() -> None:
    cfg = load_config()
    metrics = compute_metrics(cfg.storage.db_path, cfg)
    generate_report(metrics, cfg.logging["reports_dir"])
    print(f"{metrics.total_runs} runs >> {cfg.logging['reports_dir'] / 'monitoring_report.md'}")
    for signal in metrics.signals:
        print(f"  >>{signal}")
