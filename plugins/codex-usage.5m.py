#!/usr/bin/env python3
# <xbar.title>Codex Usage</xbar.title>
# <xbar.version>v1.0.0</xbar.version>
# <xbar.author>Codex Agent</xbar.author>
# <xbar.author.github>tats-tagawa</xbar.author.github>
# <xbar.desc>Shows Codex ChatGPT-plan usage every 5 minutes: 5-hour and weekly windows, tokens, daily breakdown, charts and tables. Refresh interval is set by the .5m. filename.</xbar.desc>
# <xbar.dependencies>python3</xbar.dependencies>
# <xbar.abouturl>https://github.com/tats-tagawa/xbar-codex</xbar.abouturl>
# <xbar.image></xbar.image>
"""xbar plugin entry point for Codex usage."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if (HERE.parent / "codex_usage").is_dir() else HERE
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from codex_usage.__main__ import load_report  # noqa: E402
from codex_usage.render import render_xbar  # noqa: E402


def main() -> int:
    args = sys.argv[1:]
    if "--doctor" in args:
        from codex_usage.auth import doctor_report

        print("\n".join(doctor_report()))
        return 0

    force_demo = "--demo" in args
    report = load_report(force_demo=force_demo)
    print(render_xbar(report, plugin_path=str(Path(__file__).resolve())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
