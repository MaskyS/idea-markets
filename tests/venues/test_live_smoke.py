"""Live read-only API smoke tests for Polymarket, Kalshi, Manifold, and Metaculus."""

from __future__ import annotations

import pytest

from idea_markets.venues.base import HttpClient
from idea_markets.venues.kalshi import KalshiAdapter
from idea_markets.venues.manifold import ManifoldAdapter
from idea_markets.venues.metaculus import MetaculusAdapter
from idea_markets.venues.polymarket import PolymarketAdapter


@pytest.mark.live
def test_live_polymarket_smoke() -> None:
    client = HttpClient()
    adapter = PolymarketAdapter(client)
    items = adapter.discover(limit=3)
    assert len(items) >= 1
    listing, raw = items[0]
    assert listing.clob_token_ids
    pts = adapter.fetch_price_history(raw, fidelity_minutes=1440)
    assert isinstance(pts, list)


@pytest.mark.live
def test_live_kalshi_cutoff_and_smoke() -> None:
    client = HttpClient()
    adapter = KalshiAdapter(client)
    cutoff = adapter.cutoff()
    assert cutoff.market_settled_ts.year >= 2026
    items = adapter.discover(page_size=20, max_pages=1, include_historical=False)
    assert len(items) >= 1


@pytest.mark.live
def test_live_manifold_smoke() -> None:
    client = HttpClient()
    adapter = ManifoldAdapter(client)
    items = adapter.discover(limit=3)
    assert len(items) >= 1
    listing, _raw = items[0]
    first_bet = next(adapter.iter_bets(listing.native_id, page_size=20, max_pages=2))
    assert "probAfter" in first_bet


@pytest.mark.live
def test_live_metaculus_capability_graceful() -> None:
    client = HttpClient()
    adapter = MetaculusAdapter(client, env={})
    cap = adapter.capability_check()
    assert cap.reason
