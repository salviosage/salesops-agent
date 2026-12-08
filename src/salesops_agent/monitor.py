import json
from pathlib import Path
from typing import Protocol


class RunStore(Protocol):
    def save(self, run: dict, trace: dict) -> None: ...


class FileRunStore:
    def __init__(self, log_dir: Path, trace_dir: Path):
        self.log_file = log_dir / "runs.jsonl"
        self.trace_dir = trace_dir

    def save(self, run: dict, trace: dict) -> None:
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        with self.log_file.open("a") as f:
            f.write(json.dumps(run, default=str) + "\n")
        trace_file = self.trace_dir / f"{run['run_id']}.json"
        trace_file.write_text(json.dumps(trace, indent=2, default=str))
