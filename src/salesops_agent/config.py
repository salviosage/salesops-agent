import pathlib
import pandas as pd
import yaml



def load_config(config_path: str = "config.yaml") -> dict:
    """
    Load the configuration from a YAML file.

    Args:
        config_path (str): Path to the configuration YAML file.
    """
    with open(config_path, "r") as file:
        return yaml.safe_load(file)


def load_prompt(prompt_path: str) -> str:
    """
    Load prompts from a Markdown file.

    Args:
        prompt_path (str): Path to the prompt Markdown file.
    """
    with open(prompt_path, "r") as file:
        return file.read()


def resolve_paths(config: dict, config_path: str) -> dict:
    """
    Resolve relative paths in the configuration to absolute paths.

    Args:
        config (dict): The configuration dictionary.
        config_path (str): Path to the configuration YAML file.
    """
    base_path = pathlib.Path(config_path).parent
    config["paths"] = {k: str(base_path / v) for k, v in config["paths"].items()}
    return config
  
