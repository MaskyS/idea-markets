from __future__ import annotations

import importlib.util
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("venue_urls", ROOT / "scripts/venue_urls.py")
assert SPEC and SPEC.loader
venue_urls = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(venue_urls)
API = venue_urls.KALSHI


def kalshi_api(records):
    """A stand-in for Kalshi's public API: records by path, 404 for anything else."""

    def fetch(url):
        path = url.removeprefix(API)
        if path not in records:
            raise urllib.error.HTTPError(url, 404, "not found", {}, None)
        return records[path]

    return fetch


def test_contracts_in_one_series_link_to_their_own_events():
    fetch = kalshi_api(
        {
            # A settled contract is only in the historical records.
            "/historical/markets/KXCPI-25JUL-T0.0": {"market": {"event_ticker": "KXCPI-25JUL"}},
            "/markets/KXCPI-25MAR-T0.1": {"market": {"event_ticker": "KXCPI-25MAR"}},
            "/events/KXCPI-25JUL": {"event": {"series_ticker": "KXCPI"}},
            "/events/KXCPI-25MAR": {"event": {"series_ticker": "KXCPI"}},
            "/series/KXCPI": {"series": {"title": "CPI"}},
        }
    )
    july = venue_urls.kalshi_page("KXCPI-25JUL-T0.0", fetch)
    march = venue_urls.kalshi_page("KXCPI-25MAR-T0.1", fetch)
    assert july == "https://kalshi.com/markets/kxcpi/cpi/kxcpi-25jul"
    assert march == "https://kalshi.com/markets/kxcpi/cpi/kxcpi-25mar"
    assert venue_urls.kalshi_page("KXCPI-99XYZ-T0.0", fetch) is None


def test_older_contracts_use_the_series_kalshi_files_them_under():
    fetch = kalshi_api(
        {
            "/historical/markets/RATECUT-24JUL31": {"market": {"event_ticker": "RATECUT-24JUL31"}},
            "/events/RATECUT-24JUL31": {"event": {"series_ticker": "KXRATECUT"}},
            "/series/KXRATECUT": {"series": {"title": "Fed rate cut"}},
        }
    )
    assert venue_urls.kalshi_page("RATECUT-24JUL31", fetch) == (
        "https://kalshi.com/markets/kxratecut/fed-rate-cut/ratecut-24jul31"
    )


def test_stored_kalshi_series_pages_are_looked_up_again():
    known = {
        "kalshi:KXCPI-25JUL-T0.0": "https://kalshi.com/markets/kxcpi",
        "kalshi:KXCPI-25MAR-T0.1": "https://kalshi.com/markets/kxcpi/cpi/kxcpi-25mar",
        "kalshi:KXCPI-25MAY-T0.0": "https://kalshi.com/markets/kxcpi/cpi/kxcpi-25mar",
        "kalshi:RATECUT-24JUL31": "https://kalshi.com/markets/kxratecut/fed-rate-cut/ratecut-24jul31",
        "manifold:abc": "https://manifold.markets/someone/question",
    }
    assert venue_urls.stale(known) == {"kalshi:KXCPI-25JUL-T0.0", "kalshi:KXCPI-25MAY-T0.0"}


def test_every_stored_kalshi_link_names_its_own_event():
    known = venue_urls.json.loads(venue_urls.OUT.read_text())
    assert any(key.startswith("kalshi:") for key in known)
    assert not venue_urls.stale(known)
