# Codex Usage for xbar

macOS [xbar](https://xbarapp.com) plugin that reads your local Codex / ChatGPT session and shows **plan usage** in the menu bar: 5-hour window, weekly window, reset timing, local token totals, daily breakdown, plus charts and tables.

## Menu bar

```
◇ 5h:63% 7d:33% 2h
```

- **5h** — 5-hour window usage %
- **7d** — weekly window usage %
- trailing time — time until the soonest window reset

Plans that only report one window show that window. Click the item for gauges, token-share and daily charts, per-model and per-day tables.

## Requirements

- macOS with [xbar](https://xbarapp.com) installed
- Python 3.9+ (stdlib only — no pip packages)
- Codex signed in on this Mac (`codex login`, Codex desktop, or ChatGPT Codex)

## Install

```bash
git clone https://github.com/tats-tagawa/xbar-codex.git
cd xbar-codex
./scripts/install.sh
```

Then in xbar: **Preferences → Refresh all**.

The installer copies the plugin to:

`~/Library/Application Support/xbar/plugins/codex-usage.5m.py`

xbar reads the refresh interval from that filename: **`.5m.` means every 5 minutes**. The installer removes older `codex-usage*.py` copies with other intervals. To change it later, rename the file in xbar’s plugin folder (e.g. `codex-usage.1m.py`) or use xbar’s plugin settings.

## Preview without Codex

```bash
python3 plugins/codex-usage.5m.py --demo
python3 -m codex_usage --demo --format html --html-out preview/index.html
```

`preview/index.html` is a standalone dashboard with the same window / model / daily charts and tables.

## Auth troubleshooting

If the menu shows **sample/demo data** or stale local percentages:

```bash
cd xbar-codex
python3 -m codex_usage --doctor
```

The plugin looks for a session in this order:

1. `CODEX_ACCESS_TOKEN` env var
2. `~/.codex/auth.json` (`tokens.access_token`, written by `codex login`)

Expired access tokens are refreshed in-memory via OpenAI’s OAuth endpoint when a refresh token is available.

Quota is resolved in this order:

1. Live ChatGPT usage API (`GET https://chatgpt.com/backend-api/wham/usage`)
2. Latest `token_count` rate-limit snapshot in `~/.codex/sessions/**/*.jsonl`

Token, model, and daily tables always come from local Codex session logs.

Common fixes:

- Run `codex login` and confirm Codex desktop / CLI is signed in
- Send one Codex prompt so a session log contains a `token_count` event
- Re-install the plugin after pulling updates: `./scripts/install.sh`
- In xbar: **Refresh all**

## What it shows

| Section | Contents |
| --- | --- |
| Usage % | 5-hour window, weekly window, extra model limits when reported |
| Tokens | Local log totals: input, cached input, output, request count |
| Charts | Plan usage gauges, token-share bar, daily stacked bars, top models |
| Models table | Model, pool, tokens, share %, request count |
| Daily table | Per-day input / cache / output / total (submenu lists top models) |

## How it works

1. Reads the ChatGPT access token (read-only) from `~/.codex/auth.json`
2. Calls Codex’s ChatGPT usage endpoint for current window percentages and reset times
3. Scans `~/.codex/sessions` for:
   - `token_usage_record` events — per-request tokens and model
   - `token_count` events — fallback token deltas and the latest 5-hour / weekly snapshot
   - `~/.codex/state_5.sqlite` thread rows, used only to fill in a missing model name

No third-party servers. The token is only sent to ChatGPT / OpenAI’s own endpoints.

These endpoints are undocumented and may change. Not affiliated with OpenAI.

## CLI

```bash
python3 -m codex_usage                 # xbar text (live, local logs, or demo fallback)
python3 -m codex_usage --doctor        # auth diagnostics (no token printed)
python3 -m codex_usage --demo          # force sample data
python3 -m codex_usage --format json
python3 -m codex_usage --format html --html-out preview/index.html
```

Optional env overrides:

- `CODEX_HOME` — custom Codex home (default `~/.codex`)
- `CODEX_ACCESS_TOKEN` — use this bearer token instead of `auth.json`
- `CODEX_REFRESH_TOKEN` — optional companion for env-based auth
- `CODEX_ACCOUNT_ID` — ChatGPT account id for the usage API
- `CODEX_AUTH_PATH` — custom path to `auth.json`
- `CODEX_SESSIONS_DIR` — custom path to the sessions folder

## Uninstall

```bash
rm -f "$HOME/Library/Application Support/xbar/plugins/codex-usage.5m.py"
rm -rf "$HOME/Library/Application Support/xbar/plugins/codex-usage"
```

## License

MIT
