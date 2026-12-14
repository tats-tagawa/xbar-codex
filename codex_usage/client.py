"""Thin client for Codex ChatGPT usage, plus local session fallbacks."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
TIMEOUT_SECONDS = 20
USER_AGENT = "codex-cli/0.177.4"


class CodexAPIError(Exception):
    def __init__(self, message: str, *, status: int | None = None, auth: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.auth = auth


class CodexClient:
    def __init__(self, token: str, account_id: str | None = None, usage_url: str = USAGE_URL) -> None:
        self.token = token
        self.account_id = account_id
        self.usage_url = usage_url

    def usage(self) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.account_id:
            headers["ChatGPT-Account-Id"] = self.account_id
        request = urllib.request.Request(self.usage_url, method="GET", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise CodexAPIError(
                    "Session expired — run `codex login` again.",
                    status=exc.code,
                    auth=True,
                ) from exc
            raise CodexAPIError(
                f"Codex usage API returned HTTP {exc.code}.",
                status=exc.code,
            ) from exc
        except urllib.error.URLError as exc:
            raise CodexAPIError(f"Could not reach Codex usage API: {exc.reason}") from exc

        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise CodexAPIError("Codex usage API returned invalid JSON.") from exc
        if not isinstance(parsed, dict):
            raise CodexAPIError("Codex usage API returned unexpected payload.")
        return parsed
