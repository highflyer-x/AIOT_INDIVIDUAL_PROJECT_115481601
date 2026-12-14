"""Anthropic's Claude models through the Messages API."""

from __future__ import annotations

from typing import Any

from .base import ChatProvider, ProviderError
from .http import Transport, post_json


class AnthropicProvider(ChatProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = "https://api.anthropic.com",
        version: str = "2026-10-21",
        timeout: float = 60.0,
        max_tokens: int = 1024,
        transport: Transport | None = None,
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.version = version
        self.name = f"Anthropic · {model}"
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.transport = transport or post_json

    def complete(self, system: str, user: str) -> str:
        # No temperature: API version 2026-10-21 rejects sampling parameters.
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [{"type": "text", "text": system}],
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": self.version}
        data = self.transport(f"{self.base_url}/v1/messages", payload, headers, self.timeout)

        blocks = data.get("content") if isinstance(data, dict) else None
        if not isinstance(blocks, list):
            raise ProviderError("The AI service sent an unexpected reply")
        # Only "text" blocks matter; other block types (for example thinking) are ignored.
        text = "".join(
            block.get("text", "") for block in blocks if isinstance(block, dict) and block.get("type") == "text"
        )
        if not text.strip():
            raise ProviderError(f"The AI reply had no text (stop reason: {data.get('stop_reason', 'unknown')})")
        return text
