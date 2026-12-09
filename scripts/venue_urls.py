"""Look up each venue's own market page for the listings in a study payload.

The payload's ``source_links`` point at API records. The Questions page links readers to the
venue's market page instead, so this writes ``listing_key -> page URL`` to
``src/idea_markets/report/assets/venue_urls.json``. Entries already there are kept, except a
Kalshi entry that does not name its contract's event, which is looked up again. ``--refresh``
looks every listing up again.

Kalshi's API gives no page URL. Its event pages live at
``https://kalshi.com/markets/<series>/<series title slug>/<event>``: the event ticker comes from
the market record, the series ticker from the event record and the slug from the series title.
Kalshi has no page for one contract, so a contract links to its event's page, which lists every
contract in the event. A series page alone (``/markets/<series>``) shows whichever event is
current, not the one in the study.

    uv run python3 scripts/venue_urls.py path/to/explorer_data.json
"""

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/idea_markets/report/assets/venue_urls.json"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
KALSHI_PAGE = re.compile(r"https://kalshi\.com/markets/([a-z0-9]+)/([a-z0-9-]+)/([a-z0-9.-]+)")
# A generic client name: requests say nothing about who runs them.
USER_AGENT = "venue-page-lookup/1.0"


def get(url):
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def slug(title):
    """Kalshi's slug for a series title, as its pages use it ("Fed rate cut" -> fed-rate-cut)."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def kalshi_page(ticker, fetch=get):
    """The page of the event a Kalshi contract belongs to, or None when Kalshi has no record.

    Settled contracts move to the historical endpoint, so both are tried.
    """
    quoted = urllib.parse.quote(ticker, safe="")
    event = None
    for base in (f"{KALSHI}/markets/", f"{KALSHI}/historical/markets/"):
        try:
            event = (fetch(base + quoted).get("market") or {}).get("event_ticker")
        except OSError:
            continue
        if event:
            break
    if not event:
        return None
    record = fetch(f"{KALSHI}/events/{urllib.parse.quote(event, safe='')}").get("event") or {}
    series = record.get("series_ticker")
    if not series:
        return None
    path = f"{KALSHI}/series/{urllib.parse.quote(series, safe='')}"
    title = (fetch(path).get("series") or {}).get("title") or ""
    if not slug(title):
        return None
    return f"https://kalshi.com/markets/{series.lower()}/{slug(title)}/{event.lower()}"


def names_event(listing_key, url):
    """Whether a stored URL is the page of a Kalshi event that holds this contract."""
    match = KALSHI_PAGE.fullmatch(url or "")
    if not match:
        return False
    ticker, event = listing_key.split(":", 1)[1].lower(), match[3]
    return ticker == event or ticker.startswith(event + "-")


def stale(known):
    """Stored entries to look up again: Kalshi entries that do not name the contract's event."""
    return {
        key for key, url in known.items() if key.startswith("kalshi:") and not names_event(key, url)
    }


def page_url(listing_key):
    platform, native = listing_key.split(":", 1)
    quoted = urllib.parse.quote(native, safe="")
    if platform == "polymarket":
        market = get(f"https://gamma-api.polymarket.com/markets/{quoted}")
        events = [e["slug"] for e in market.get("events") or [] if e.get("slug")]
        if events:
            return f"https://polymarket.com/event/{events[0]}/{market['slug']}"
        return f"https://polymarket.com/market/{market['slug']}" if market.get("slug") else None
    if platform == "manifold":
        return get(f"https://api.manifold.markets/v0/market/{quoted}").get("url")
    if platform == "kalshi":
        return kalshi_page(native)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("--refresh", action="store_true", help="look every listing up again")
    args = parser.parse_args()
    known = json.loads(OUT.read_text()) if OUT.exists() else {}
    claims = json.loads(args.payload.read_text())["claims"]
    listed = {v["listing_key"] for c in claims for v in c["venues"]}
    redo = stale(known)
    keys = sorted((listed | known.keys()) if args.refresh else (listed - known.keys()) | redo)
    for key in keys:
        try:
            url = page_url(key)
        except OSError as exc:
            print(f"skipped {key}: {exc}")
            if key in redo:
                known.pop(key, None)  # no link beats a link to another market
            continue
        if url:
            known[key] = url
        else:
            known.pop(key, None)
            print(f"no page for {key}")
        time.sleep(0.15)
    OUT.write_text(json.dumps(known, indent=0, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"{len(keys)} looked up; {len(known)} known")


if __name__ == "__main__":
    main()
