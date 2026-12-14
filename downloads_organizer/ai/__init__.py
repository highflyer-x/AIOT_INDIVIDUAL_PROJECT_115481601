"""Naming providers: OpenAI-compatible services, Anthropic, and offline rules."""

from __future__ import annotations

from ..config import PROVIDERS, ConfigError, Settings
from .anthropic import AnthropicProvider
from .base import ChatProvider, Provider, ProviderError
from .http import Transport, post_json
from .offline import OfflineProvider
from .openai_compat import OpenAICompatibleProvider
from .parsing import SuggestionError, parse_suggestion

PROVIDER_CHOICES = PROVIDERS

__all__ = [
    "PROVIDER_CHOICES",
    "AnthropicProvider",
    "ChatProvider",
    "OfflineProvider",
    "OpenAICompatibleProvider",
    "Provider",
    "ProviderError",
    "SuggestionError",
    "create_provider",
    "describe_provider",
    "parse_suggestion",
    "post_json",
]


def create_provider(settings: Settings, transport: Transport | None = None) -> Provider:
    """Build the provider chosen in ``settings`` (raises ``ConfigError`` if it can't be used)."""
    choice = settings.provider.strip().lower()
    if choice == "offline":
        return OfflineProvider()
    if choice == "openai":
        if not settings.openai_api_key:
            raise ConfigError(
                "The OpenAI provider needs an API key. Add OPENAI_API_KEY=... to your .env file, "
                "or choose the offline provider."
            )
        label = "OpenAI" if "api.openai.com" in settings.openai_base_url else "OpenAI-compatible"
        return OpenAICompatibleProvider(
            settings.openai_base_url,
            settings.openai_api_key,
            settings.openai_model,
            label=label,
            timeout=settings.timeout,
            transport=transport,
        )
    if choice == "ollama":
        return OpenAICompatibleProvider(
            settings.ollama_base_url,
            "",
            settings.ollama_model,
            label="Ollama",
            timeout=settings.timeout,
            transport=transport,
        )
    if choice == "anthropic":
        if not settings.anthropic_api_key:
            raise ConfigError(
                "The Anthropic provider needs an API key. Add ANTHROPIC_API_KEY=... to your .env file, "
                "or choose the offline provider."
            )
        return AnthropicProvider(
            settings.anthropic_api_key,
            settings.anthropic_model,
            base_url=settings.anthropic_base_url,
            version=settings.anthropic_version,
            timeout=settings.timeout,
            transport=transport,
        )
    raise ConfigError(f'Unknown provider "{settings.provider}". Choose one of: {", ".join(PROVIDERS)}.')


def describe_provider(settings: Settings) -> str:
    """A short label for the chosen provider, for the window and the terminal."""
    choice = settings.provider
    if choice == "openai":
        return f"OpenAI · {settings.openai_model}"
    if choice == "anthropic":
        return f"Anthropic · {settings.anthropic_model}"
    if choice == "ollama":
        return f"Ollama (local) · {settings.ollama_model}"
    if choice == "offline":
        return "Offline rules (no AI)"
    return choice
