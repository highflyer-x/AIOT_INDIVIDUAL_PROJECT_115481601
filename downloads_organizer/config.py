"""Settings, read from environment variables and an optional ``.env`` file.

Nothing here is required: with no configuration at all the organizer uses its offline
rules, so it works without an API key. See ``.env.example`` for every option.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

PROVIDERS: tuple[str, ...] = ("offline", "openai", "anthropic", "ollama")

DEFAULT_FOLDERS: tuple[str, ...] = (
    "Assignments",
    "Notes",
    "Receipts",
    "Bills",
    "Forms",
    "Careers",
    "Reading",
    "Personal",
    "Other",
)


class ConfigError(ValueError):
    """The chosen AI provider cannot be used, for example because an API key is missing."""


@dataclass(frozen=True)
class Settings:
    provider: str = "offline"

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-5.4-mini"

    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_model: str = "claude-haiku-5-5"
    anthropic_version: str = "2026-10-21"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "llama3.2"

    max_chars: int = 2000  # characters of document text sent to the AI
    max_pages: int = 3  # PDF pages read per file
    workers: int = 4  # files processed in parallel
    timeout: float = 60.0  # seconds per AI request

    folders: tuple[str, ...] = DEFAULT_FOLDERS
    duplicates_folder: str = "Duplicates"
    move_duplicates: bool = True  # False: duplicates are only flagged and left in place

    def with_provider(self, provider: str) -> Settings:
        return replace(self, provider=provider.strip().lower())


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse simple ``KEY=value`` lines. Blank lines and ``#`` comments are ignored."""
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key:
            values[key] = value
    return values


def _as_int(raw: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(raw)))
    except (TypeError, ValueError):
        return default


def _as_float(raw: str, default: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(raw)))
    except (TypeError, ValueError):
        return default


def _as_bool(raw: str, default: bool) -> bool:
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(
    env: Mapping[str, str] | None = None,
    dotenv_path: str | Path | None = None,
) -> Settings:
    """Build settings from ``.env`` (if present) and the environment.

    Real environment variables win over values in ``.env``. When ``env`` is passed
    (as the tests do), the ``.env`` file is only read if ``dotenv_path`` is given too.
    """
    values: dict[str, str] = {}
    path: Path | None = None
    if dotenv_path is not None:
        path = Path(dotenv_path)
    elif env is None:
        path = Path.cwd() / ".env"
    if path is not None and path.is_file():
        try:
            values.update(parse_dotenv(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            pass
    values.update(os.environ if env is None else env)

    def get(key: str, default: str = "") -> str:
        value = values.get(key, "")
        value = value.strip() if isinstance(value, str) else ""
        return value or default

    defaults = Settings()
    provider = get("ORGANIZER_PROVIDER", "auto").lower()
    if provider == "auto":
        if get("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        elif get("OPENAI_API_KEY"):
            provider = "openai"
        else:
            provider = "offline"

    folders = tuple(part.strip() for part in get("ORGANIZER_FOLDERS").split(",") if part.strip())

    return Settings(
        provider=provider,
        openai_api_key=get("OPENAI_API_KEY"),
        openai_base_url=get("OPENAI_BASE_URL", defaults.openai_base_url),
        openai_model=get("OPENAI_MODEL", defaults.openai_model),
        anthropic_api_key=get("ANTHROPIC_API_KEY"),
        anthropic_base_url=get("ANTHROPIC_BASE_URL", defaults.anthropic_base_url),
        anthropic_model=get("ANTHROPIC_MODEL", defaults.anthropic_model),
        anthropic_version=get("ANTHROPIC_VERSION", defaults.anthropic_version),
        ollama_base_url=get("OLLAMA_BASE_URL", defaults.ollama_base_url),
        ollama_model=get("OLLAMA_MODEL", defaults.ollama_model),
        max_chars=_as_int(get("ORGANIZER_MAX_CHARS"), defaults.max_chars, 200, 20000),
        max_pages=_as_int(get("ORGANIZER_MAX_PAGES"), defaults.max_pages, 1, 50),
        workers=_as_int(get("ORGANIZER_WORKERS"), defaults.workers, 1, 16),
        timeout=_as_float(get("ORGANIZER_TIMEOUT"), defaults.timeout, 5.0, 600.0),
        folders=folders or defaults.folders,
        duplicates_folder=get("ORGANIZER_DUPLICATES_FOLDER", defaults.duplicates_folder),
        move_duplicates=_as_bool(get("ORGANIZER_MOVE_DUPLICATES"), defaults.move_duplicates),
    )
