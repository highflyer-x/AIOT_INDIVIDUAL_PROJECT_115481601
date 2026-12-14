"""The interface every naming provider implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from ..models import Suggestion
from .parsing import parse_suggestion
from .prompt import build_system_prompt, build_user_prompt


class ProviderError(RuntimeError):
    """The AI service could not be reached or returned an error."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Provider(ABC):
    """Suggests a name and folder for one document."""

    name: str = "provider"
    is_ai: bool = False

    @abstractmethod
    def suggest(self, file_name: str, text: str, file_type: str, folders: Sequence[str]) -> Suggestion:
        """Return a suggestion for a file, based only on its name and text."""


class ChatProvider(Provider):
    """A provider backed by a chat-style language model that answers in JSON."""

    is_ai = True

    @abstractmethod
    def complete(self, system: str, user: str) -> str:
        """Send one system + user message and return the model's text reply."""

    def suggest(self, file_name: str, text: str, file_type: str, folders: Sequence[str]) -> Suggestion:
        reply = self.complete(build_system_prompt(folders), build_user_prompt(file_name, file_type, text))
        data = parse_suggestion(reply)
        return Suggestion(name=data["name"], folder=data["folder"], reason=data["reason"], source="ai")
