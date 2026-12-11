import pytest
from pydantic import ValidationError

from salesops_agent.config import ROOT, load_config, load_prompt


def test_load_config():
    cfg = load_config()
    assert cfg.fingerprint.startswith("1.2.0+")
    assert all(p.exists() for p in cfg.paths.values())


def test_unknown_key_rejected(tmp_path):
    bad = tmp_path / "config.yaml"
    bad.write_text((ROOT / "config.yaml").read_text() + "\nfoo: 1\n")
    with pytest.raises(ValidationError):
        load_config(bad)


def test_load_prompt():
    prompt = load_prompt(load_config().prompt.path)
    assert prompt.ref == "salesops_system@3.0.0"
    assert prompt.text.startswith("You are the SalesOps assistant")
    assert "{as_of}" in prompt.text
