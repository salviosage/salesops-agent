import hashlib
from importlib.metadata import version
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[2]
APP_VERSION = version("salesops-agent")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentSettings(Settings):
    name: str


class ModelSettings(Settings):
    provider: str
    name: str
    temperature: float = 0.0


class PromptSettings(Settings):
    path: Path


class TracingSettings(Settings):
    enabled: bool = True
    trace_dir: Path
    sinks: list[str] = ["file"]
    external: list[str] = []
    redact: bool = True
    mlflow_db: Path = Path("data/mlflow.db")
    mlflow_experiment: str = "salesops-agent"

    @property
    def mlflow_tracking_uri(self) -> str:
        return f"sqlite:///{self.mlflow_db}"


class StorageSettings(Settings):
    db_path: Path


class HitlSettings(Settings):
    tools: list[str] = ["send_email"]


class SandboxSettings(Settings):
    timeout_seconds: float = 2.0
    max_rows: int = 200


class MonitoringSettings(Settings):
    p95_latency_s: float = 15.0
    error_rate: float = 0.10
    avg_cost_usd: float = 0.05


class EvaluationSettings(Settings):
    scenarios: Path
    report_dir: Path
    default_sample: int = 10
    distribution: str = "even"
    seed: int = 42


class AppConfig(Settings):
    config_version: str
    agent: AgentSettings
    model: ModelSettings
    prompt: PromptSettings
    paths: dict[str, Path]
    logging: dict[str, Path]
    tracing: TracingSettings
    storage: StorageSettings
    hitl: HitlSettings = HitlSettings()
    sandbox: SandboxSettings = SandboxSettings()
    monitoring: MonitoringSettings = MonitoringSettings()
    pricing: dict[str, dict[str, float]] = {}
    evaluation: EvaluationSettings
    config_hash: str = ""

    @property
    def fingerprint(self) -> str:
        return f"{self.config_version}+{self.config_hash[:12]}"


class Prompt(BaseModel):
    id: str
    version: str
    text: str

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}"


def load_config(path: str | Path = ROOT / "config.yaml") -> AppConfig:
    path = Path(path).resolve()
    raw = path.read_bytes()
    cfg = AppConfig.model_validate(yaml.safe_load(raw))
    cfg.config_hash = hashlib.sha256(raw).hexdigest()

    base = path.parent
    cfg.prompt.path = base / cfg.prompt.path
    cfg.paths = {k: base / v for k, v in cfg.paths.items()}
    cfg.logging = {k: base / v for k, v in cfg.logging.items()}
    cfg.tracing.trace_dir = base / cfg.tracing.trace_dir
    cfg.tracing.mlflow_db = base / cfg.tracing.mlflow_db
    cfg.storage.db_path = base / cfg.storage.db_path
    cfg.evaluation.scenarios = base / cfg.evaluation.scenarios
    cfg.evaluation.report_dir = base / cfg.evaluation.report_dir
    return cfg


def load_prompt(path: str | Path) -> Prompt:
    text = Path(path).read_text(encoding="utf-8")
    _, header, body = text.split("---\n", 2)
    return Prompt(**yaml.safe_load(header), text=body.strip())
