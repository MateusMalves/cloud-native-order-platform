#!/usr/bin/env python3
"""Ops CLI for the order platform (stdlib only, no extra dependencies).

Examples:
    python scripts/ops_cli.py health --base-url http://localhost:8000
    python scripts/ops_cli.py report --base-url http://localhost:8000

Both commands print JSON to stdout and exit non-zero on failure, so they
drop straight into Bash automation, cron jobs or CI smoke checks.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from typing import Any

FetchJson = Callable[[str], Any]


def fetch_json(url: str, timeout: float = 5.0) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_health(base_url: str, fetch: FetchJson = fetch_json) -> dict[str, Any]:
    """Probe /health and /ready; ``ok`` is True only if both pass."""
    base = base_url.rstrip("/")
    result: dict[str, Any] = {"base_url": base, "ok": False}
    try:
        result["health"] = fetch(f"{base}/health")
        result["ready"] = fetch(f"{base}/ready")
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        result["error"] = str(exc)
        return result
    result["ok"] = (
        result["health"].get("status") == "ok" and result["ready"].get("status") == "ready"
    )
    return result


def orders_report(
    base_url: str, fetch: FetchJson = fetch_json, page_size: int = 100
) -> dict[str, Any]:
    """Aggregate orders by status (count + revenue), paging through the API."""
    base = base_url.rstrip("/")
    counts: Counter[str] = Counter()
    revenue: Counter[str] = Counter()
    offset = 0
    total = 0
    while True:
        page = fetch(f"{base}/orders?limit={page_size}&offset={offset}")
        total = page["total"]
        for order in page["items"]:
            counts[order["status"]] += 1
            revenue[order["status"]] += order["total_cents"]
        offset += len(page["items"])
        if offset >= total or not page["items"]:
            break
    return {
        "base_url": base,
        "total_orders": total,
        "by_status": {
            status: {"count": counts[status], "total_cents": revenue[status]}
            for status in sorted(counts)
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Order platform ops CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("health", "check /health and /ready"),
        ("report", "report orders grouped by status"),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("--base-url", default="http://localhost:8000")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "health":
            result = check_health(args.base_url)
            print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        print(json.dumps(orders_report(args.base_url), indent=2))
        return 0
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
