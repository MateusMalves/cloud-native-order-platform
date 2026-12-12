"""ops_cli: health probing and the per-status report (no network)."""

from __future__ import annotations

import importlib.util
import sys
import urllib.error
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "ops_cli", Path(__file__).resolve().parents[1] / "scripts" / "ops_cli.py"
)
ops_cli = importlib.util.module_from_spec(_SPEC)
sys.modules["ops_cli"] = ops_cli
_SPEC.loader.exec_module(ops_cli)


def test_check_health_ok():
    responses = {
        "http://api/health": {"status": "ok"},
        "http://api/ready": {"status": "ready", "database": "ok"},
    }
    result = ops_cli.check_health("http://api/", fetch=responses.__getitem__)
    assert result["ok"] is True
    assert result["base_url"] == "http://api"


def test_check_health_reports_failure():
    def fetch(url):
        raise urllib.error.URLError("connection refused")

    result = ops_cli.check_health("http://api", fetch=fetch)
    assert result["ok"] is False
    assert "connection refused" in result["error"]


def test_orders_report_aggregates_across_pages():
    orders = [
        {"status": "PAID", "total_cents": 1000},
        {"status": "PENDING", "total_cents": 500},
        {"status": "PAID", "total_cents": 250},
    ]

    def fetch(url):
        offset = int(url.rsplit("offset=", 1)[1])
        return {"items": orders[offset : offset + 2], "total": len(orders)}

    report = ops_cli.orders_report("http://api", fetch=fetch, page_size=2)
    assert report["total_orders"] == 3
    assert report["by_status"] == {
        "PAID": {"count": 2, "total_cents": 1250},
        "PENDING": {"count": 1, "total_cents": 500},
    }


def test_cli_parser_requires_subcommand():
    with pytest.raises(SystemExit):
        ops_cli.main([])
