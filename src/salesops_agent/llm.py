import os
from dotenv import load_dotenv


def _raise_configuration_error():
    raise RuntimeError("Unable to initialize the chat model. Check the configuration.") from None


def make_chat_model(cfg: dict):
    """Build the chat model selected by model.provider in the config."""
    load_dotenv()
    model_cfg = cfg.get("model")
    required_settings = {"provider", "name", "temperature"}
    if not isinstance(model_cfg, dict) or not required_settings.issubset(model_cfg):
        _raise_configuration_error()

    provider = model_cfg["provider"]
    if not isinstance(provider, str) or not provider.strip():
        _raise_configuration_error()
    provider = provider.strip().lower()
    kwargs = {"model": model_cfg["name"], "temperature": model_cfg["temperature"]}

    if provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            _raise_configuration_error()
        from langchain_anthropic import ChatAnthropic

        kwargs["api_key"] = api_key
        return ChatAnthropic(**kwargs)

    if provider in {"openai", "vocareum"}:
        if provider == "vocareum":
            base_url = os.getenv("VOCAREUM_BASE_URL")
            api_key = os.getenv("VOCAREUM_API_KEY")
            if not base_url or not api_key:
                _raise_configuration_error()
            kwargs.update({"base_url": base_url, "api_key": api_key})
        elif not os.getenv("OPENAI_API_KEY"):
            _raise_configuration_error()
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(**kwargs)

    _raise_configuration_error()