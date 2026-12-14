"""Sample usage report for offline preview without Codex."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .aggregate import DayRow, ModelRow, UsageReport, WindowRow
from .models import window_title


def demo_report() -> UsageReport:
    now = datetime.now().astimezone()
    five_reset = now + timedelta(hours=2, minutes=14)
    week_reset = now + timedelta(days=4, hours=6)

    models = [
        ModelRow("gpt-6.3-astra", "Codex", 8_200_000, 7_900_000, 0, 58_000, 1_200, 8_258_000, 180, 44.6),
        ModelRow("gpt-6.2-astra", "Codex", 4_100_000, 3_950_000, 0, 41_000, 6_400, 4_141_000, 92, 22.4),
        ModelRow("gpt-6.1-sol", "Codex", 3_600_000, 3_410_000, 0, 22_000, 2_100, 3_622_000, 54, 19.6),
        ModelRow("codex-auto-review", "Review", 42_000, 31_000, 0, 1_800, 600, 43_800, 8, 0.2),
        ModelRow("gpt-5.4", "Codex", 2_400_000, 2_210_000, 0, 36_000, 4_800, 2_436_000, 40, 13.2),
    ]

    day_pattern = [
        (420_000, 390_000, 8_400, 18),
        (510_000, 470_000, 9_100, 21),
        (180_000, 160_000, 3_200, 7),
        (0, 0, 0, 0),
        (640_000, 600_000, 11_000, 24),
        (880_000, 830_000, 14_200, 31),
        (720_000, 680_000, 12_400, 27),
        (690_000, 650_000, 11_800, 25),
        (910_000, 860_000, 15_100, 33),
        (770_000, 730_000, 13_000, 28),
        (540_000, 500_000, 9_600, 19),
        (830_000, 790_000, 13_700, 29),
        (610_000, 575_000, 10_200, 22),
        (1_020_000, 970_000, 16_400, 36),
    ]

    days: list[DayRow] = []
    start = (now - timedelta(days=len(day_pattern) - 1)).date()
    for offset, (inp, cached, output, requests) in enumerate(day_pattern):
        day = (start + timedelta(days=offset)).isoformat()
        days.append(
            DayRow(
                date=day,
                input_tokens=inp,
                cached_input_tokens=cached,
                output_tokens=output,
                total_tokens=inp + output,
                requests=requests,
                models={
                    "gpt-6.3-astra": int((inp + output) * 0.5),
                    "gpt-6.1-sol": int((inp + output) * 0.3),
                },
            )
        )

    windows = [
        WindowRow(
            kind="5h",
            title=window_title("5h"),
            used_percent=63.0,
            window_seconds=18_000,
            resets_at=five_reset.astimezone(timezone.utc).isoformat(),
            reset_in_seconds=int((five_reset - now).total_seconds()),
            reset_label="2h 14m",
        ),
        WindowRow(
            kind="7d",
            title=window_title("7d"),
            used_percent=33.0,
            window_seconds=604_800,
            resets_at=week_reset.astimezone(timezone.utc).isoformat(),
            reset_in_seconds=int((week_reset - now).total_seconds()),
            reset_label="4d 6h",
        ),
    ]

    return UsageReport(
        source="demo",
        quota_source="demo",
        email="demo@example.com",
        plan_name="plus",
        allowed=True,
        limit_reached=False,
        windows=windows,
        extra_limits=[],
        five_hour_percent=63.0,
        weekly_percent=33.0,
        reset_label="2h",
        credits_balance="0",
        has_credits=False,
        unlimited_credits=False,
        reset_credits=1,
        models=models,
        days=days,
        input_tokens=sum(row.input_tokens for row in models),
        cached_input_tokens=sum(row.cached_input_tokens for row in models),
        output_tokens=sum(row.output_tokens for row in models),
        reasoning_tokens=sum(row.reasoning_tokens for row in models),
        total_tokens=sum(row.total_tokens for row in models),
        requests=sum(row.requests for row in models),
        files_scanned=0,
        fetched_at=now.isoformat(timespec="seconds"),
    )
