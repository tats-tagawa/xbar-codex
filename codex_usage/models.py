"""Label Codex rate-limit windows and shorten model names."""

from __future__ import annotations


FIVE_HOUR_SECONDS = 18_000
WEEKLY_SECONDS = 604_800
FIVE_HOUR_MINUTES = 300
WEEKLY_MINUTES = 10_080


def window_kind(window_seconds: int | None = None, window_minutes: int | None = None) -> str:
    seconds = window_seconds
    if seconds is None and window_minutes is not None:
        seconds = int(window_minutes) * 60
    if seconds is None:
        return "window"
    if abs(seconds - FIVE_HOUR_SECONDS) <= 120 or window_minutes == FIVE_HOUR_MINUTES:
        return "5h"
    if abs(seconds - WEEKLY_SECONDS) <= 600 or window_minutes == WEEKLY_MINUTES:
        return "7d"
    if seconds < 86_400:
        hours = max(1, round(seconds / 3600))
        return f"{hours}h"
    days = max(1, round(seconds / 86_400))
    return f"{days}d"


def window_title(kind: str) -> str:
    if kind == "5h":
        return "5-hour window"
    if kind == "7d":
        return "Weekly window"
    return f"{kind} window"


def short_model_name(name: str, width: int = 28) -> str:
    text = (name or "unknown").strip() or "unknown"
    if len(text) <= width:
        return text
    return text[: width - 1] + "…"


def pool_label(name: str) -> str:
    model = (name or "").strip().lower()
    if "review" in model or "guardian" in model:
        return "Review"
    return "Codex"
