import os

from dotenv import load_dotenv
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from salesops_agent.config import AppConfig


class FakeChatModel(GenericFakeChatModel):
    """Scripted model for tests and forced eval scenarios."""

    def bind_tools(self, tools, **kwargs):
        return self


def _raise_configuration_error():
    raise RuntimeError("Unable to initialize the chat model. Check the configuration.") from None


def make_chat_model(cfg: AppConfig):
    """Build the chat model selected by model.provider in the config."""
    load_dotenv()
    provider = cfg.model.provider.strip().lower()
    if not provider:
        _raise_configuration_error()
    kwargs = {"model": cfg.model.name, "temperature": cfg.model.temperature}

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