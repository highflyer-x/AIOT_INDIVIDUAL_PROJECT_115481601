"""A tiny JSON-over-HTTPS client built on the standard library (no SDKs needed)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .. import __version__
from .base import ProviderError

# (url, payload, headers, timeout) -> parsed JSON response
Transport = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]

RETRY_STATUSES = {429, 500, 502, 503, 504, 529}


def _error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        return exc.reason if isinstance(exc.reason, str) else "request failed"
    try:
        data = json.loads(raw)
        error = data.get("error", data) if isinstance(data, dict) else data
        message = error.get("message") if isinstance(error, dict) else None
        if message:
            return str(message)[:200]
    except (ValueError, AttributeError):
        pass
    return raw.strip()[:200] or "request failed"


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    *,
    retries: int = 2,
    backoff: float = 1.5,
) -> dict[str, Any]:
    """POST ``payload`` as JSON and return the decoded JSON reply.

    Rate limits (HTTP 429), temporary server errors and timeouts are retried with a
    short back-off. Everything else raises ``ProviderError`` straight away.
    """
    body = json.dumps(payload).encode("utf-8")
    all_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"ai-downloads-organizer/{__version__}",
        **headers,
    }
    attempt = 0
    while True:
        request = urllib.request.Request(url, data=body, headers=all_headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
            break
        except urllib.error.HTTPError as exc:
            if exc.code in RETRY_STATUSES and attempt < retries:
                attempt += 1
                time.sleep(backoff * attempt)
                continue
            raise ProviderError(f"HTTP {exc.code}: {_error_detail(exc)}", status=exc.code) from None
        except TimeoutError:
            if attempt < retries:
                attempt += 1
                continue
            raise ProviderError("The AI service did not answer in time", status=408) from None
        except urllib.error.URLError as exc:
            raise ProviderError(f"Could not reach the AI service ({exc.reason})") from None
        except OSError as exc:
            raise ProviderError(f"Could not reach the AI service ({exc})") from None

    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderError("The AI service sent a reply that is not JSON") from None
