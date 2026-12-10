import pytest

from salesops_agent.config import load_config


@pytest.fixture
def cfg(tmp_path):
    cfg = load_config()
    cfg.logging["log_dir"] = tmp_path / "logs"
    cfg.tracing.trace_dir = tmp_path / "traces"
    cfg.storage.db_path = tmp_path / "salesops.db"
    cfg.tracing.external = []
    return cfg
