"""Any service that speaks the OpenAI Chat Completions format.

That includes OpenAI itself and local servers such as Ollama and LM Studio, plus many
hosted services that offer an OpenAI-compatible endpoint. Only the base URL, the model
name and (optionally) an API key change.
"""

from __future__ import annotations

from typing import Any

from .base import ChatProvider, ProviderError
from .http import Transport, post_json


class OpenAICompatibleProvider(ChatProvider):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        label: str = "OpenAI",
        timeout: float = 60.0,
        json_mode: bool = True,
        transport: Transport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.name = f"{label} · {model}"
        self.timeout = timeout
        self.json_mode = json_mode
        self.transport = transport or post_json

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        return self.transport(f"{self.base_url}/chat/completions", payload, headers, self.timeout)

    def complete(self, system: str, user: str) -> str:
        # No temperature or token limits: some newer models reject non-default values.
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            data = self._request(payload)
        except ProviderError as exc:
            if not (self.json_mode and exc.status == 400):
                raise
            # Some compatible servers do not support JSON mode: ask again without it.
            self.json_mode = False
            payload.pop("response_format", None)
            data = self._request(payload)

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("The AI service sent an unexpected reply") from None
        if isinstance(content, list):  # some servers return a list of content parts
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return content or ""
