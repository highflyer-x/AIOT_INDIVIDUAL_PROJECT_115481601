"""Read the model's reply and check it against the JSON contract."""

from __future__ import annotations

import json
import re

_FENCED = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
MAX_REASON_LENGTH = 160


class SuggestionError(ValueError):
    """The model's reply could not be turned into a suggestion."""


def _field(data: dict, key: str) -> str:
    value = data.get(key, "")
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise SuggestionError(f'"{key}" must be text')
    return str(value).strip()


def parse_suggestion(reply: str) -> dict[str, str]:
    """Extract ``{"name", "folder", "reason"}`` from a model reply.

    Tolerates code fences and extra words around the JSON object, which some models
    add even when asked not to. Raises ``SuggestionError`` if no valid object is found.
    """
    text = (reply or "").strip()
    if not text:
        raise SuggestionError("the reply was empty")
    fenced = _FENCED.search(text)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise SuggestionError("the reply did not contain a JSON object") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise SuggestionError(f"the reply was not valid JSON ({exc.msg})") from None
    if not isinstance(data, dict):
        raise SuggestionError("the reply was not a JSON object")

    reason = _field(data, "reason")
    if len(reason) > MAX_REASON_LENGTH:
        reason = reason[: MAX_REASON_LENGTH - 3].rstrip() + "..."
    return {"name": _field(data, "name"), "folder": _field(data, "folder"), "reason": reason}
