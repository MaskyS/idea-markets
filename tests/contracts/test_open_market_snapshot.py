from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "open_market_snapshot", ROOT / "scripts/open_markets.py"
)
assert SPEC and SPEC.loader
markets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(markets)
NOW = datetime(2026, 12, 9, tzinfo=UTC)


def test_activity_uses_native_units_within_venue_and_keeps_missing_distinct_from_zero():
    def row(key, pair):
        return {
            "id": key,
            "venues": [
                {"platform": platform, "volume": 100, "volume_24h": amount}
                for platform, amount in zip(("polymarket", "manifold"), pair, strict=True)
            ],
        }

    result = markets.rank([row("missing", [None, 100]), row("zero", [0, 0]), row("active", [2, 1])])
    assert [r["id"] for r in result] == ["active", "zero", "missing"]
    assert result[1]["venues"][0]["volume_percentile"] == 0.5
    assert result[-1]["volume_percentile"] is None
    assert markets.activity({"n": "0"}, "n") == 0 and markets.activity({}, "n") is None


def test_midpoint_requires_real_uncrossed_orders_and_keeps_native_yes():
    quote = markets.midpoint([Decimal(".01")], [Decimal(".03")], NOW)
    assert quote["probability"] == 0.02 and quote["basis"] == "bid–ask midpoint"
    for bids, asks in [([], [0.2]), ([0.5], []), ([0.6], [0.4]), ([0], [0.9]), ([0.1], [1])]:
        with pytest.raises(markets.Unavailable):
            markets.midpoint(bids, asks, NOW)


def test_history_excludes_future_data_and_respects_observation_window():
    assert markets.points(
        [(NOW, 0.3), (NOW - timedelta(days=8), 0.4), (NOW + timedelta(milliseconds=1), 0.5)], NOW
    ) == [{"t": markets.iso(NOW), "p": 0.3}]


def test_review_and_source_errors_cannot_be_confused_with_an_empty_open_group(monkeypatch):
    def read(client, row, now):
        if row["id"] == "closed":
            raise markets.Unavailable("source is closed")
        if row["id"] == "outage":
            raise ConnectionError("no source")
        return {
            "id": row["id"],
            "venues": [
                {"platform": v, "volume": 1, "volume_24h": 0, "native_id": "a"}
                for v in ("kalshi", "polymarket")
            ],
        }

    monkeypatch.setattr(markets, "claim", read)
    registry = {"pairs": [{"id": "closed"}], "near_matches": [{"id": "open"}], "discovery": {}}
    snap = markets.build(None, registry)
    assert snap["claims"] == [] and len(snap["near_matches"]) == 1
    assert snap["discovery"]["omitted"][0]["reason"] == "source is closed"
    registry["near_matches"] = [{"id": "outage"}]
    with pytest.raises(ConnectionError):
        markets.build(None, registry)
    with pytest.raises(markets.Unavailable, match="terms changed"):
        markets.check_hash(["new"], markets.digest(["old"]))
