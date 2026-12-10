import logging
import os
import warnings
from contextlib import contextmanager

from salesops_agent.config import AppConfig
from salesops_agent.monitor import RunRecord, redact

_mlflow_ready = False


def _setup_mlflow(cfg: AppConfig):
    global _mlflow_ready
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow  # optional extra: uv sync --extra mlflow

    if not _mlflow_ready:
        logging.getLogger("mlflow").setLevel(logging.WARNING)
        warnings.filterwarnings("ignore", module="mlflow.store")
        mlflow.set_tracking_uri(cfg.tracing.mlflow_tracking_uri)
        mlflow.set_experiment(cfg.tracing.mlflow_experiment)
        mlflow.langchain.autolog()
        if cfg.tracing.redact:
            mlflow.tracing.configure(span_processors=[_redact_span])
        _mlflow_ready = True
    return mlflow


def _redact_span(span) -> None:
    span.set_inputs(redact(span.inputs))
    span.set_outputs(redact(span.outputs))


@contextmanager
def external_trace(cfg: AppConfig):
    """Wrap one run in an MLflow trace when enabled; yields a function that tags it."""
    try:
        mlflow = _setup_mlflow(cfg) if "mlflow" in cfg.tracing.external else None
    except ImportError:
        warnings.warn("tracing.external has mlflow but it is not installed: uv sync --extra mlflow", stacklevel=2)
        mlflow = None
    if mlflow is None:
        yield lambda record: None
        return

    def tag(record: RunRecord) -> None:
        span.set_inputs({"question": record.input})
        span.set_outputs({"answer": record.answer, "status": record.status})
        mlflow.update_current_trace(
            tags={
                "status": record.status,
                "failure_reason": record.failure_reason or "",
                "app_version": record.app_version,
                "prompt_version": record.prompt_version,
                "config_version": record.config_version,
                "task_id": record.task_id or "",
            },
            metadata={"run_id": record.run_id},
            session_id=record.session_id,
            user=record.user_id,
        )

    with mlflow.start_span(name="salesops_run") as span:
        yield tag
    mlflow.flush_trace_async_logging()
