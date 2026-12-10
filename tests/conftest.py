import pytest

from salesops_agent.config import load_config
from salesops_agent.sessions import init_db


@pytest.fixture
def cfg(tmp_path):
    cfg = load_config()
    cfg.logging["log_dir"] = tmp_path / "logs"
    cfg.tracing.trace_dir = tmp_path / "traces"
    cfg.storage.db_path = tmp_path / "salesops.db"
    cfg.tracing.external = []
    init_db(cfg.storage.db_path)
    return cfg
