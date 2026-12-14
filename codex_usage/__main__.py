"""CLI: print xbar output, JSON, HTML report, or auth doctor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .aggregate import UsageReport, fetch_usage_report
from .auth import doctor_report, ensure_fresh_session, load_auth_session
from .demo import demo_report
from .render import render_xbar, write_html_report


def load_report(*, force_demo: bool = False) -> UsageReport:
    if force_demo:
        return demo_report()

    session = load_auth_session()
    if session is not None:
        session = ensure_fresh_session(session)
    return fetch_usage_report(session)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Codex usage for xbar")
    parser.add_argument(
        "--format",
        choices=("xbar", "json", "html"),
        default="xbar",
        help="Output format (default: xbar)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Force sample data instead of live Codex session",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Print auth diagnostics without revealing tokens",
    )
    parser.add_argument(
        "--html-out",
        type=Path,
        default=Path("preview/index.html"),
        help="Path for --format html (default: preview/index.html)",
    )
    args = parser.parse_args(argv)

    if args.doctor:
        print("\n".join(doctor_report()))
        return 0

    report = load_report(force_demo=args.demo)

    if args.format == "json":
        json.dump(report.to_dict(), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0

    if args.format == "html":
        path = write_html_report(report, args.html_out)
        print(path)
        return 0

    print(render_xbar(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
