"""Fetch and shape Codex usage into window / model / daily summaries."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .auth import AuthSession, find_sessions_dir
from .client import CodexAPIError, CodexClient
from .models import pool_label, window_kind, window_title
from .sessions import SessionScan, WindowSnapshot, scan_sessions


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


def _clamp_percent(value: float) -> float:
    return max(0.0, min(100.0, value))


@dataclass
class WindowRow:
    kind: str
    title: str
    used_percent: float
    window_seconds: int | None
    resets_at: str | None
    reset_in_seconds: int | None
    reset_label: str | None


@dataclass
class ExtraLimitRow:
    id: str
    title: str
    windows: list[WindowRow] = field(default_factory=list)


@dataclass
class ModelRow:
    name: str
    pool: str
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int
    reasoning_tokens: int
    total_tokens: int
    requests: int
    token_share: float


@dataclass
class DayRow:
    date: str
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    total_tokens: int
    requests: int
    models: dict[str, int] = field(default_factory=dict)


@dataclass
class UsageReport:
    source: str
    quota_source: str
    email: str | None
    plan_name: str | None
    allowed: bool
    limit_reached: bool
    windows: list[WindowRow]
    extra_limits: list[ExtraLimitRow]
    five_hour_percent: float | None
    weekly_percent: float | None
    reset_label: str | None
    credits_balance: str | None
    has_credits: bool
    unlimited_credits: bool
    reset_credits: int | None
    models: list[ModelRow]
    days: list[DayRow]
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    total_tokens: int
    requests: int
    files_scanned: int
    fetched_at: str
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def format_reset_label(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds <= 0:
        return "now"
    days, rem = divmod(seconds, 86_400)
    hours, rem = divmod(rem, 3_600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{max(1, minutes)}m"


def compact_reset_label(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds <= 0:
        return "now"
    if seconds >= 86_400:
        return f"{seconds // 86_400}d"
    if seconds >= 3_600:
        return f"{seconds // 3_600}h"
    return f"{max(1, seconds // 60)}m"


def _reset_seconds(resets_at: int | None, reset_after: Any = None) -> int | None:
    if reset_after is not None:
        try:
            return max(0, int(reset_after))
        except (TypeError, ValueError):
            pass
    if resets_at is None:
        return None
    return max(0, int(resets_at) - int(datetime.now(timezone.utc).timestamp()))


def window_from_api(raw: Any) -> WindowRow | None:
    if not isinstance(raw, dict) or raw.get("used_percent") is None:
        return None
    seconds = raw.get("limit_window_seconds")
    seconds_i = int(seconds) if isinstance(seconds, (int, float)) else None
    resets = raw.get("reset_at")
    resets_i = int(resets) if isinstance(resets, (int, float)) else None
    kind = window_kind(seconds_i)
    remaining = _reset_seconds(resets_i, raw.get("reset_after_seconds"))
    reset_iso = None
    if resets_i is not None:
        reset_iso = datetime.fromtimestamp(resets_i, tz=timezone.utc).isoformat()
    return WindowRow(
        kind=kind,
        title=window_title(kind),
        used_percent=_clamp_percent(_num(raw.get("used_percent"))),
        window_seconds=seconds_i,
        resets_at=reset_iso,
        reset_in_seconds=remaining,
        reset_label=format_reset_label(remaining),
    )


def window_from_session(raw: WindowSnapshot | None) -> WindowRow | None:
    if raw is None:
        return None
    remaining = _reset_seconds(raw.resets_at)
    reset_iso = None
    if raw.resets_at is not None:
        reset_iso = datetime.fromtimestamp(raw.resets_at, tz=timezone.utc).isoformat()
    return WindowRow(
        kind=raw.kind,
        title=window_title(raw.kind),
        used_percent=_clamp_percent(raw.used_percent),
        window_seconds=raw.window_seconds,
        resets_at=reset_iso,
        reset_in_seconds=remaining,
        reset_label=format_reset_label(remaining),
    )


def _percent_for(windows: list[WindowRow], kind: str) -> float | None:
    for window in windows:
        if window.kind == kind:
            return window.used_percent
    return None


def _soonest_reset(windows: list[WindowRow]) -> WindowRow | None:
    dated = [window for window in windows if window.reset_in_seconds is not None]
    if not dated:
        return None
    return min(dated, key=lambda window: window.reset_in_seconds or 0)


def _build_model_rows(events: list) -> list[ModelRow]:
    buckets: dict[str, dict[str, int]] = {}
    for event in events:
        name = (event.model or "unknown").strip() or "unknown"
        bucket = buckets.setdefault(
            name,
            {
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "requests": 0,
            },
        )
        bucket["input_tokens"] += event.input_tokens
        bucket["cached_input_tokens"] += event.cached_input_tokens
        bucket["cache_write_tokens"] += event.cache_write_tokens
        bucket["output_tokens"] += event.output_tokens
        bucket["reasoning_tokens"] += event.reasoning_tokens
        bucket["total_tokens"] += event.total_tokens
        bucket["requests"] += 1

    total = sum(bucket["total_tokens"] for bucket in buckets.values()) or 1
    rows: list[ModelRow] = []
    for name, bucket in buckets.items():
        rows.append(
            ModelRow(
                name=name,
                pool=pool_label(name),
                input_tokens=bucket["input_tokens"],
                cached_input_tokens=bucket["cached_input_tokens"],
                cache_write_tokens=bucket["cache_write_tokens"],
                output_tokens=bucket["output_tokens"],
                reasoning_tokens=bucket["reasoning_tokens"],
                total_tokens=bucket["total_tokens"],
                requests=bucket["requests"],
                token_share=100.0 * bucket["total_tokens"] / total,
            )
        )
    rows.sort(key=lambda row: (-row.total_tokens, row.name.lower()))
    return rows


def _build_day_rows(events: list, max_daily_days: int) -> list[DayRow]:
    if not events:
        return []
    local_today = datetime.now().astimezone().date()
    start = local_today - timedelta(days=max_daily_days - 1)
    buckets: dict[str, DayRow] = {}
    day = start
    while day <= local_today:
        buckets[day.isoformat()] = DayRow(
            date=day.isoformat(),
            input_tokens=0,
            cached_input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            requests=0,
        )
        day += timedelta(days=1)

    for event in events:
        local_day = event.timestamp.astimezone().date()
        if local_day < start or local_day > local_today:
            continue
        row = buckets[local_day.isoformat()]
        row.input_tokens += event.input_tokens
        row.cached_input_tokens += event.cached_input_tokens
        row.output_tokens += event.output_tokens
        row.total_tokens += event.total_tokens
        row.requests += 1
        name = (event.model or "unknown").strip() or "unknown"
        row.models[name] = row.models.get(name, 0) + event.total_tokens
    return [buckets[key] for key in sorted(buckets)]


def _attach_session_usage(report: UsageReport, scan: SessionScan, max_daily_days: int) -> UsageReport:
    report.models = _build_model_rows(scan.events)
    report.days = _build_day_rows(scan.events, max_daily_days)
    report.input_tokens = sum(event.input_tokens for event in scan.events)
    report.cached_input_tokens = sum(event.cached_input_tokens for event in scan.events)
    report.output_tokens = sum(event.output_tokens for event in scan.events)
    report.reasoning_tokens = sum(event.reasoning_tokens for event in scan.events)
    report.total_tokens = sum(event.total_tokens for event in scan.events)
    report.requests = len(scan.events)
    report.files_scanned = scan.files_scanned
    return report


def report_from_api(
    payload: dict[str, Any],
    *,
    session: AuthSession | None,
    scan: SessionScan | None,
    max_daily_days: int = 14,
) -> UsageReport:
    rate = payload.get("rate_limit") if isinstance(payload.get("rate_limit"), dict) else {}
    windows: list[WindowRow] = []
    for key in ("primary_window", "secondary_window"):
        window = window_from_api(rate.get(key))
        if window is not None:
            windows.append(window)

    extra_limits: list[ExtraLimitRow] = []
    extras = payload.get("additional_rate_limits")
    if isinstance(extras, list):
        for item in extras:
            if not isinstance(item, dict):
                continue
            extra_windows: list[WindowRow] = []
            for key in ("primary_window", "secondary_window"):
                window = window_from_api(item.get(key))
                if window is not None:
                    extra_windows.append(window)
            extra_limits.append(
                ExtraLimitRow(
                    id=str(item.get("id") or "extra"),
                    title=str(item.get("title") or item.get("id") or "Extra limit"),
                    windows=extra_windows,
                )
            )

    review = payload.get("code_review_rate_limit")
    if isinstance(review, dict):
        review_windows: list[WindowRow] = []
        for key in ("primary_window", "secondary_window"):
            window = window_from_api(review.get(key))
            if window is not None:
                review_windows.append(window)
        if review_windows:
            extra_limits.append(
                ExtraLimitRow(id="code-review", title="Code review", windows=review_windows)
            )

    credits = payload.get("credits") if isinstance(payload.get("credits"), dict) else {}
    reset_credits = payload.get("rate_limit_reset_credits")
    reset_count = None
    if isinstance(reset_credits, dict) and reset_credits.get("available_count") is not None:
        reset_count = _int(reset_credits.get("available_count"))

    soonest = _soonest_reset(windows)
    report = UsageReport(
        source="live",
        quota_source="api",
        email=(str(payload.get("email")).strip() if payload.get("email") else None)
        or (session.email if session else None),
        plan_name=str(payload.get("plan_type") or (session.plan_type if session else "") or "")
        or None,
        allowed=bool(rate.get("allowed", True)),
        limit_reached=bool(rate.get("limit_reached")),
        windows=windows,
        extra_limits=extra_limits,
        five_hour_percent=_percent_for(windows, "5h"),
        weekly_percent=_percent_for(windows, "7d"),
        reset_label=compact_reset_label(soonest.reset_in_seconds) if soonest else None,
        credits_balance=str(credits.get("balance")) if credits.get("balance") is not None else None,
        has_credits=bool(credits.get("has_credits")),
        unlimited_credits=bool(credits.get("unlimited")),
        reset_credits=reset_count,
        models=[],
        days=[],
        input_tokens=0,
        cached_input_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        total_tokens=0,
        requests=0,
        files_scanned=0,
        fetched_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    if scan is not None:
        _attach_session_usage(report, scan, max_daily_days)
    return report


def report_from_sessions(
    scan: SessionScan,
    *,
    session: AuthSession | None,
    error: str | None = None,
    max_daily_days: int = 14,
) -> UsageReport | None:
    snapshot = scan.rate_limits
    if snapshot is None and not scan.events:
        return None

    windows: list[WindowRow] = []
    if snapshot is not None:
        for item in (snapshot.primary, snapshot.secondary):
            window = window_from_session(item)
            if window is not None:
                windows.append(window)

    soonest = _soonest_reset(windows)
    report = UsageReport(
        source="local",
        quota_source="session" if snapshot is not None else "none",
        email=session.email if session else None,
        plan_name=(snapshot.plan_type if snapshot else None)
        or (session.plan_type if session else None),
        allowed=True,
        limit_reached=bool(snapshot.rate_limit_reached_type) if snapshot else False,
        windows=windows,
        extra_limits=[],
        five_hour_percent=_percent_for(windows, "5h"),
        weekly_percent=_percent_for(windows, "7d"),
        reset_label=compact_reset_label(soonest.reset_in_seconds) if soonest else None,
        credits_balance=snapshot.credits_balance if snapshot else None,
        has_credits=snapshot.has_credits if snapshot else False,
        unlimited_credits=snapshot.unlimited if snapshot else False,
        reset_credits=None,
        models=[],
        days=[],
        input_tokens=0,
        cached_input_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        total_tokens=0,
        requests=0,
        files_scanned=scan.files_scanned,
        fetched_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        error=error,
    )
    return _attach_session_usage(report, scan, max_daily_days)


def fetch_usage_report(
    session: AuthSession | None,
    *,
    max_daily_days: int = 14,
) -> UsageReport:
    sessions_dir = find_sessions_dir()
    scan = scan_sessions(sessions_dir) if sessions_dir is not None else SessionScan()

    api_error = None
    if session is not None:
        try:
            payload = CodexClient(session.access_token, session.account_id).usage()
            return report_from_api(payload, session=session, scan=scan, max_daily_days=max_daily_days)
        except CodexAPIError as exc:
            api_error = str(exc)

    local = report_from_sessions(
        scan,
        session=session,
        error=api_error,
        max_daily_days=max_daily_days,
    )
    if local is not None:
        return local

    from .demo import demo_report

    report = demo_report()
    report.error = api_error or (
        "No Codex session or local usage logs found. Showing sample data. "
        "Run: python3 -m codex_usage --doctor"
    )
    return report
