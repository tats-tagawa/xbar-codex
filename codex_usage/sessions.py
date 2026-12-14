"""Read Codex quota snapshots and token usage from local session logs."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .auth import codex_home
from .models import window_kind


def _num(value: Any) -> float:
    if value is None or value is False:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _int(value: Any) -> int:
    return int(round(_num(value)))


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000.0
        try:
            return datetime.fromtimestamp(stamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return _parse_ts(int(text))
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


@dataclass
class WindowSnapshot:
    used_percent: float
    window_seconds: int | None
    window_minutes: int | None
    resets_at: int | None
    kind: str


@dataclass
class RateLimitSnapshot:
    observed_at: str
    plan_type: str | None
    primary: WindowSnapshot | None
    secondary: WindowSnapshot | None
    credits_balance: str | None = None
    has_credits: bool = False
    unlimited: bool = False
    rate_limit_reached_type: str | None = None


@dataclass
class TokenEvent:
    timestamp: datetime
    model: str
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int
    reasoning_tokens: int
    total_tokens: int


@dataclass
class SessionScan:
    events: list[TokenEvent] = field(default_factory=list)
    rate_limits: RateLimitSnapshot | None = None
    files_scanned: int = 0


def session_files(sessions_dir: Path) -> list[Path]:
    if not sessions_dir.is_dir():
        return []
    return sorted(sessions_dir.rglob("*.jsonl"))


def session_file_count(sessions_dir: Path) -> int:
    return len(session_files(sessions_dir))


def _iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    try:
        handle = path.open(encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def _window_from_session(raw: Any) -> WindowSnapshot | None:
    if not isinstance(raw, dict):
        return None
    used = raw.get("used_percent")
    if used is None:
        return None
    minutes = raw.get("window_minutes")
    minutes_i = int(minutes) if isinstance(minutes, (int, float)) else None
    seconds = minutes_i * 60 if minutes_i else None
    resets = raw.get("resets_at")
    resets_i = int(resets) if isinstance(resets, (int, float)) else None
    return WindowSnapshot(
        used_percent=_num(used),
        window_seconds=seconds,
        window_minutes=minutes_i,
        resets_at=resets_i,
        kind=window_kind(seconds, minutes_i),
    )


def _snapshot_from_rate_limits(raw: Any, observed_at: str) -> RateLimitSnapshot | None:
    if not isinstance(raw, dict):
        return None
    limit_id = str(raw.get("limit_id") or "codex")
    if limit_id not in ("", "codex"):
        return None
    primary = _window_from_session(raw.get("primary"))
    secondary = _window_from_session(raw.get("secondary"))
    if primary is None and secondary is None:
        return None
    credits = raw.get("credits") if isinstance(raw.get("credits"), dict) else {}
    balance = credits.get("balance")
    return RateLimitSnapshot(
        observed_at=observed_at,
        plan_type=str(raw.get("plan_type") or "") or None,
        primary=primary,
        secondary=secondary,
        credits_balance=str(balance) if balance is not None else None,
        has_credits=bool(credits.get("has_credits")),
        unlimited=bool(credits.get("unlimited")),
        rate_limit_reached_type=str(raw.get("rate_limit_reached_type") or "") or None,
    )


def _usage_from_mapping(raw: Any) -> dict[str, int]:
    data = raw if isinstance(raw, dict) else {}
    input_tokens = _int(data.get("input_tokens"))
    cached = _int(data.get("cached_input_tokens"))
    cache_write = _int(data.get("cache_write_input_tokens") or data.get("cache_write_tokens"))
    output_tokens = _int(data.get("output_tokens"))
    reasoning = _int(data.get("reasoning_output_tokens") or data.get("reasoning_tokens"))
    total = _int(data.get("total_tokens")) or (input_tokens + output_tokens)
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached,
        "cache_write_tokens": cache_write,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning,
        "total_tokens": total,
    }


def scan_sessions(sessions_dir: Path) -> SessionScan:
    scan = SessionScan()
    latest_rate_ts: datetime | None = None
    seen_responses: set[str] = set()
    seen_totals: set[tuple[str, int, int, int]] = set()

    files = session_files(sessions_dir)
    scan.files_scanned = len(files)
    known_models = thread_model_map()
    for path in files:
        model = known_models.get(str(path)) or known_models.get(path.name) or "unknown"
        file_has_usage_records = False
        pending_counts: list[TokenEvent] = []

        for obj in _iter_jsonl(path):
            ts = _parse_ts(obj.get("timestamp"))
            observed = ts.isoformat() if ts else ""
            payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}

            if obj.get("type") == "session_meta":
                thread_id = str(payload.get("id") or payload.get("session_id") or "")
                if thread_id and thread_id in known_models:
                    model = known_models[thread_id]
            if obj.get("type") == "turn_context" and payload.get("model"):
                model = str(payload.get("model")).strip() or model

            if obj.get("type") == "token_usage_record":
                file_has_usage_records = True
                response_id = str(payload.get("response_id") or "")
                if response_id and response_id in seen_responses:
                    continue
                if response_id:
                    seen_responses.add(response_id)
                usage = _usage_from_mapping(payload.get("usage"))
                event_ts = ts or datetime.now(timezone.utc)
                scan.events.append(
                    TokenEvent(
                        timestamp=event_ts,
                        model=str(payload.get("model") or model or "unknown"),
                        **usage,
                    )
                )
                continue

            if obj.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue

            snapshot = _snapshot_from_rate_limits(payload.get("rate_limits"), observed)
            if snapshot is not None and ts is not None:
                if latest_rate_ts is None or ts >= latest_rate_ts:
                    latest_rate_ts = ts
                    scan.rate_limits = snapshot

            if file_has_usage_records:
                continue

            info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
            last = _usage_from_mapping(info.get("last_token_usage"))
            total = info.get("total_token_usage") if isinstance(info.get("total_token_usage"), dict) else {}
            key = (
                path.name,
                _int(total.get("total_tokens")),
                _int(total.get("input_tokens")),
                _int(total.get("output_tokens")),
            )
            if key in seen_totals:
                continue
            seen_totals.add(key)
            pending_counts.append(
                TokenEvent(
                    timestamp=ts or datetime.now(timezone.utc),
                    model=model,
                    **last,
                )
            )

        if not file_has_usage_records:
            scan.events.extend(pending_counts)

    return scan


def thread_model_map() -> dict[str, str]:
    """Best-effort model names from Codex's local thread database."""
    db_path = codex_home() / "state_5.sqlite"
    if not db_path.is_file():
        return {}
    models: dict[str, str] = {}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return {}
    try:
        rows = conn.execute(
            "SELECT id, rollout_path, model FROM threads WHERE model IS NOT NULL AND model != ''"
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    for thread_id, rollout_path, model in rows:
        name = str(model).strip()
        if not name:
            continue
        if thread_id:
            models[str(thread_id)] = name
        if rollout_path:
            models[str(rollout_path)] = name
            models[Path(str(rollout_path)).name] = name
    return models


def latest_rate_limits(sessions_dir: Path) -> RateLimitSnapshot | None:
    return scan_sessions(sessions_dir).rate_limits
