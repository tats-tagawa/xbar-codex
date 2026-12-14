"""Render UsageReport as xbar menu text and optional HTML report."""

from __future__ import annotations

import json
from pathlib import Path

from .aggregate import UsageReport
from .charts import (
    FIVE_HOUR_COLOR,
    OUTPUT_COLOR,
    WEEKLY_COLOR,
    model_bars_chart,
    sparkline,
    stacked_daily_chart,
    token_share_chart,
    usage_gauge_chart,
)
from .models import short_model_name


def _fmt_tokens(n: int) -> str:
    abs_n = abs(n)
    if abs_n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if abs_n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if abs_n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _pct_color(pct: float) -> str:
    if pct >= 90:
        return "red"
    if pct >= 70:
        return "orange"
    return "green"


def _bar(pct: float, width: int = 10) -> str:
    filled = int(round(min(100.0, max(0.0, pct)) / 100 * width))
    return "█" * filled + "░" * (width - filled)


def _title_percent(report: UsageReport) -> tuple[str, float]:
    parts: list[str] = []
    percents: list[float] = []
    if report.five_hour_percent is not None:
        parts.append(f"5h:{report.five_hour_percent:.0f}%")
        percents.append(report.five_hour_percent)
    if report.weekly_percent is not None:
        parts.append(f"7d:{report.weekly_percent:.0f}%")
        percents.append(report.weekly_percent)
    if not parts:
        for window in report.windows:
            parts.append(f"{window.kind}:{window.used_percent:.0f}%")
            percents.append(window.used_percent)
    title = "◇ " + (" ".join(parts) if parts else "Codex")
    if report.reset_label:
        title += f" {report.reset_label}"
    if report.source == "demo":
        title = "◇ demo " + title[2:]
    peak = max(percents) if percents else 0.0
    return title, peak


def render_xbar(report: UsageReport, *, plugin_path: str | None = None) -> str:
    _ = plugin_path
    lines: list[str] = []
    title, peak = _title_percent(report)
    color = "red" if report.limit_reached or not report.allowed else _pct_color(peak)
    lines.append(f"{title} | color={color} size=13")
    lines.append("---")

    if report.error:
        lines.append(f"Note: {report.error} | color=orange length=90 size=15")
        lines.append("Sign in with codex login, then Refresh | refresh=true size=15")
        lines.append("---")

    plan = (report.plan_name or "Codex plan").replace("_", " ")
    account = report.email or "local session"
    lines.append(f"{plan} · {account} | size=14")
    if report.limit_reached or not report.allowed:
        lines.append("Rate limit reached | color=red size=13")
    lines.append(f"Quota source: {report.quota_source} | size=13")
    lines.append("---")

    lines.append("Usage windows | size=14")
    if not report.windows:
        lines.append("No rate-limit windows reported | size=13")
    for window in report.windows:
        reset = f"  resets {window.reset_label}" if window.reset_label else ""
        lines.append(
            f"{window.title:<16} {window.used_percent:5.1f}%  {_bar(window.used_percent)}{reset}"
            f" | font=Menlo size=13 color={_pct_color(window.used_percent)}"
        )

    if report.extra_limits:
        lines.append("---")
        lines.append("Extra limits | size=14")
        for extra in report.extra_limits:
            lines.append(f"{extra.title} | size=13")
            for window in extra.windows:
                reset = f"  resets {window.reset_label}" if window.reset_label else ""
                lines.append(
                    f"--{window.title:<14} {window.used_percent:5.1f}%  {_bar(window.used_percent)}{reset}"
                    f" | font=Menlo size=13 color={_pct_color(window.used_percent)}"
                )

    if report.has_credits or report.unlimited_credits or report.credits_balance not in (None, "0"):
        credit_text = "unlimited" if report.unlimited_credits else (report.credits_balance or "available")
        lines.append(f"Credits: {credit_text} | size=13")
    if report.reset_credits:
        lines.append(f"Banked resets: {report.reset_credits} | size=13")

    gauge_rows = []
    for window in report.windows:
        color_rgb = FIVE_HOUR_COLOR if window.kind == "5h" else WEEKLY_COLOR
        gauge_rows.append((window.title.upper(), window.used_percent, color_rgb))
    if gauge_rows:
        lines.append(f"| image={usage_gauge_chart(gauge_rows)}")

    uncached = max(0, report.input_tokens - report.cached_input_tokens)
    if report.total_tokens:
        lines.append("---")
        lines.append(
            f"Tokens · in {_fmt_tokens(report.input_tokens)} · "
            f"cache {_fmt_tokens(report.cached_input_tokens)} · "
            f"out {_fmt_tokens(report.output_tokens)} · "
            f"all {_fmt_tokens(report.total_tokens)} | size=13"
        )
        lines.append(
            f"Requests {report.requests} · files {report.files_scanned} | size=13"
        )
        lines.append(
            f"| image={token_share_chart(report.cached_input_tokens, uncached, report.output_tokens)}"
        )

        if report.days:
            daily = stacked_daily_chart(
                [d.date for d in report.days],
                [d.cached_input_tokens for d in report.days],
                [max(0, d.input_tokens - d.cached_input_tokens) for d in report.days],
                [d.output_tokens for d in report.days],
            )
            lines.append(f"| image={daily}")
            spark = sparkline(d.total_tokens for d in report.days)
            lines.append(f"Daily sparkline {spark} | font=Menlo size=13")

        if report.models:
            top = report.models[:6]
            model_chart = model_bars_chart(
                [short_model_name(m.name, 18) for m in top],
                [m.total_tokens for m in top],
            )
            lines.append(f"| image={model_chart}")

        lines.append("---")
        lines.append("Models in local logs | size=14")
        lines.append(
            "Model                          Pool     Tokens    Share  Reqs | font=Menlo size=12"
        )
        for model in report.models[:12]:
            row = (
                f"{short_model_name(model.name, 28):<28} "
                f"{model.pool:<8} "
                f"{_fmt_tokens(model.total_tokens):>7} "
                f"{model.token_share:5.1f}% "
                f"{model.requests:>5}"
            )
            lines.append(f"{row} | font=Menlo size=12")
        if len(report.models) > 12:
            lines.append(f"… and {len(report.models) - 12} more models | size=12")

        lines.append("---")
        lines.append("Daily breakdown | size=14")
        lines.append(
            "Date        Input     Cache     Output    Total | font=Menlo size=12"
        )
        for day in report.days:
            if day.total_tokens == 0 and day.requests == 0:
                continue
            row = (
                f"{day.date}  "
                f"{_fmt_tokens(day.input_tokens):>7}  "
                f"{_fmt_tokens(day.cached_input_tokens):>7}  "
                f"{_fmt_tokens(day.output_tokens):>7}  "
                f"{_fmt_tokens(day.total_tokens):>7}"
            )
            lines.append(f"{row} | font=Menlo size=12")
            if day.total_tokens and day.models:
                top_day = sorted(day.models.items(), key=lambda item: -item[1])[:4]
                detail = ", ".join(
                    f"{short_model_name(name, 16)} {_fmt_tokens(tokens)}"
                    for name, tokens in top_day
                    if tokens
                )
                if detail:
                    lines.append(f"--{detail} | font=Menlo size=12")

    lines.append("---")
    lines.append("Open Codex usage | href=https://chatgpt.com/codex/settings/usage size=15")
    lines.append("Refresh now | refresh=true size=15")
    lines.append("Auto-refresh: every 5 minutes | size=13")

    if report.source == "demo":
        msg = report.error or "Showing sample data"
        lines.append(f"{msg} | color=orange size=13 length=80")
    lines.append(f"Fetched {report.fetched_at} · source={report.source} | size=12")
    lines.append("codex-usage xbar plugin | href=https://github.com/tats-tagawa/xbar-codex size=12")
    return "\n".join(lines)


def write_html_report(report: UsageReport, path: Path) -> Path:
    """Write a standalone HTML dashboard for richer charts/tables."""
    payload = report.to_dict()
    data_json = json.dumps(payload)
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Codex Usage</title>
  <style>
    :root {{
      --bg: #0f141b;
      --panel: #171d27;
      --ink: #e8eef7;
      --muted: #8b97a8;
      --five: #10a37f;
      --week: #58a6ff;
      --accent: #ffb347;
      --line: #2a3342;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
      background:
        radial-gradient(1000px 500px at 10% -10%, #16352c 0%, transparent 55%),
        radial-gradient(800px 400px at 100% 0%, #1b2a44 0%, transparent 50%),
        var(--bg);
      color: var(--ink);
      min-height: 100vh;
    }}
    main {{
      max-width: 1100px;
      margin: 0 auto;
      padding: 32px 20px 64px;
    }}
    h1 {{
      font-family: "IBM Plex Serif", Georgia, serif;
      font-weight: 600;
      font-size: clamp(2rem, 4vw, 2.8rem);
      margin: 0 0 8px;
      letter-spacing: -0.02em;
    }}
    .sub {{ color: var(--muted); margin-bottom: 28px; }}
    .badge {{
      display: inline-block;
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 4px 10px;
      font-size: 12px;
      color: var(--muted);
      margin-right: 8px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 14px;
      margin-bottom: 18px;
    }}
    @media (max-width: 800px) {{
      .grid {{ grid-template-columns: 1fr; }}
    }}
    .stat {{
      background: color-mix(in srgb, var(--panel) 92%, black);
      border: 1px solid var(--line);
      border-radius: 16px;
      padding: 16px 18px;
    }}
    .stat .label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }}
    .stat .value {{ font-size: 2rem; font-weight: 600; margin-top: 6px; }}
    .stat .hint {{ color: var(--muted); font-size: 13px; margin-top: 4px; }}
    section {{
      background: color-mix(in srgb, var(--panel) 92%, black);
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 18px;
      margin-bottom: 16px;
    }}
    section h2 {{
      margin: 0 0 14px;
      font-size: 1.05rem;
      font-weight: 600;
    }}
    canvas {{ width: 100%; height: auto; display: block; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-variant-numeric: tabular-nums;
      font-size: 14px;
    }}
    th, td {{
      text-align: left;
      padding: 10px 8px;
      border-bottom: 1px solid var(--line);
    }}
    th {{ color: var(--muted); font-weight: 500; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }}
    .bar {{
      height: 8px;
      border-radius: 999px;
      background: var(--line);
      overflow: hidden;
      margin-top: 8px;
    }}
    .bar > span {{ display: block; height: 100%; }}
    .five {{ color: var(--five); }}
    .week {{ color: var(--week); }}
    .foot {{ color: var(--muted); font-size: 12px; margin-top: 20px; }}
  </style>
</head>
<body>
  <main>
    <div class="badge" id="sourceBadge">loading</div>
    <div class="badge" id="planBadge"></div>
    <h1>Codex usage</h1>
    <p class="sub" id="cycleLine">ChatGPT plan windows</p>

    <div class="grid">
      <div class="stat">
        <div class="label">5-hour window</div>
        <div class="value five" id="fivePct">—</div>
        <div class="hint" id="fiveReset"></div>
        <div class="bar"><span id="fiveBar" style="width:0%;background:var(--five)"></span></div>
      </div>
      <div class="stat">
        <div class="label">Weekly window</div>
        <div class="value week" id="weekPct">—</div>
        <div class="hint" id="weekReset"></div>
        <div class="bar"><span id="weekBar" style="width:0%;background:var(--week)"></span></div>
      </div>
      <div class="stat">
        <div class="label">Local tokens</div>
        <div class="value" id="tokenTotal">—</div>
        <div class="hint" id="tokenHint"></div>
        <div class="bar"><span id="tokenBar" style="width:0%;background:var(--accent)"></span></div>
      </div>
    </div>

    <section>
      <h2>Daily tokens</h2>
      <canvas id="dailyChart" width="1000" height="280"></canvas>
    </section>

    <section>
      <h2>Models in local logs</h2>
      <table>
        <thead>
          <tr>
            <th>Model</th><th>Pool</th><th>Tokens</th><th>Share</th><th>Requests</th>
          </tr>
        </thead>
        <tbody id="modelBody"></tbody>
      </table>
    </section>

    <section>
      <h2>Daily breakdown</h2>
      <table>
        <thead>
          <tr>
            <th>Date</th><th>Input</th><th>Cache</th><th>Output</th><th>Total</th>
          </tr>
        </thead>
        <tbody id="dayBody"></tbody>
      </table>
    </section>

    <p class="foot" id="foot"></p>
  </main>
  <script>
    const data = {data_json};

    const fmtTokens = (n) => {{
      const a = Math.abs(n);
      if (a >= 1e9) return (n/1e9).toFixed(2) + "B";
      if (a >= 1e6) return (n/1e6).toFixed(2) + "M";
      if (a >= 1e3) return (n/1e3).toFixed(1) + "K";
      return String(n);
    }};
    const pct = (value) => value == null ? "—" : value.toFixed(1) + "%";
    const windowByKind = (kind) => (data.windows || []).find(w => w.kind === kind);

    document.getElementById("sourceBadge").textContent =
      data.source === "demo" ? "Sample data" : (data.quota_source === "api" ? "Live Codex usage API" : "Local Codex session logs");
    document.getElementById("planBadge").textContent = (data.plan_name || "Plan") + (data.email ? " · " + data.email : "");
    document.getElementById("cycleLine").textContent =
      "Quota source: " + data.quota_source + (data.reset_label ? " · next reset " + data.reset_label : "");

    const five = windowByKind("5h");
    const week = windowByKind("7d");
    document.getElementById("fivePct").textContent = pct(five ? five.used_percent : data.five_hour_percent);
    document.getElementById("weekPct").textContent = pct(week ? week.used_percent : data.weekly_percent);
    document.getElementById("fiveReset").textContent = five && five.reset_label ? "Resets in " + five.reset_label : "";
    document.getElementById("weekReset").textContent = week && week.reset_label ? "Resets in " + week.reset_label : "";
    document.getElementById("fiveBar").style.width = Math.min(100, (five ? five.used_percent : data.five_hour_percent) || 0) + "%";
    document.getElementById("weekBar").style.width = Math.min(100, (week ? week.used_percent : data.weekly_percent) || 0) + "%";
    document.getElementById("tokenTotal").textContent = fmtTokens(data.total_tokens);
    document.getElementById("tokenHint").textContent = data.requests + " requests · cache " + fmtTokens(data.cached_input_tokens);
    const cacheShare = data.total_tokens ? (100 * data.cached_input_tokens / data.total_tokens) : 0;
    document.getElementById("tokenBar").style.width = Math.min(100, cacheShare) + "%";

    const modelBody = document.getElementById("modelBody");
    for (const m of data.models) {{
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${{m.name}}</td><td>${{m.pool}}</td><td>${{fmtTokens(m.total_tokens)}}</td><td>${{m.token_share.toFixed(1)}}%</td><td>${{m.requests}}</td>`;
      modelBody.appendChild(tr);
    }}

    const dayBody = document.getElementById("dayBody");
    for (const d of data.days) {{
      if (!d.total_tokens && !d.requests) continue;
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${{d.date}}</td><td>${{fmtTokens(d.input_tokens)}}</td><td>${{fmtTokens(d.cached_input_tokens)}}</td><td>${{fmtTokens(d.output_tokens)}}</td><td>${{fmtTokens(d.total_tokens)}}</td>`;
      dayBody.appendChild(tr);
    }}

    document.getElementById("foot").textContent =
      "Fetched " + data.fetched_at + " · quota from Codex usage API or local session logs; token tables from ~/.codex/sessions";

    const canvas = document.getElementById("dailyChart");
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    const pad = {{ l: 48, r: 20, t: 20, b: 36 }};
    const days = data.days;
    const peak = Math.max(1, ...days.map(d => d.total_tokens));
    ctx.fillStyle = "#10161f";
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = "#2a3342";
    ctx.beginPath();
    for (let i = 0; i <= 4; i++) {{
      const y = pad.t + ((h - pad.t - pad.b) * i) / 4;
      ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y);
    }}
    ctx.stroke();
    const n = Math.max(1, days.length);
    const gap = 6;
    const barW = Math.max(4, ((w - pad.l - pad.r) - gap * (n + 1)) / n);
    days.forEach((d, i) => {{
      const x = pad.l + gap + i * (barW + gap);
      const cached = d.cached_input_tokens || 0;
      const uncached = Math.max(0, (d.input_tokens || 0) - cached);
      const output = d.output_tokens || 0;
      const cachedH = (h - pad.t - pad.b) * (cached / peak);
      const uncachedH = (h - pad.t - pad.b) * (uncached / peak);
      const outputH = (h - pad.t - pad.b) * (output / peak);
      let y = h - pad.b;
      ctx.fillStyle = "#8b97a8";
      ctx.fillRect(x, y - cachedH, barW, cachedH);
      y -= cachedH;
      ctx.fillStyle = "#10a37f";
      ctx.fillRect(x, y - uncachedH, barW, uncachedH);
      y -= uncachedH;
      ctx.fillStyle = "#ffb347";
      ctx.fillRect(x, y - outputH, barW, outputH);
    }});
    ctx.fillStyle = "#8b97a8";
    ctx.font = "12px sans-serif";
    if (days.length) {{
      ctx.fillText(days[0].date.slice(5), pad.l, h - 12);
      ctx.fillText(days[days.length-1].date.slice(5), w - pad.r - 40, h - 12);
    }}
    ctx.fillStyle = "#8b97a8"; ctx.fillRect(pad.l, 8, 10, 10);
    ctx.fillStyle = "#8b97a8"; ctx.fillText("Cache", pad.l + 16, 17);
    ctx.fillStyle = "#10a37f"; ctx.fillRect(pad.l + 70, 8, 10, 10);
    ctx.fillStyle = "#8b97a8"; ctx.fillText("Input", pad.l + 86, 17);
    ctx.fillStyle = "#ffb347"; ctx.fillRect(pad.l + 140, 8, 10, 10);
    ctx.fillStyle = "#8b97a8"; ctx.fillText("Output", pad.l + 156, 17);
  </script>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path
