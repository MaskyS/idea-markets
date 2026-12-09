"""Look up each venue's own market page for the listings in a study payload.

The payload's ``source_links`` point at API records. The Questions page links readers to the
venue's market page instead, so this writes ``listing_key -> page URL`` to
``src/idea_markets/report/assets/venue_urls.json``. Existing entries are kept.

    uv run python3 scripts/venue_urls.py path/to/explorer_data.json
"""

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/idea_markets/report/assets/venue_urls.json"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"


def get(url):
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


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
        series = None
        for base in (f"{KALSHI}/markets/", f"{KALSHI}/historical/markets/"):
            try:
                event = (get(base + quoted).get("market") or {}).get("event_ticker")
            except OSError:
                continue
            if event:
                record = get(f"{KALSHI}/events/{urllib.parse.quote(event, safe='')}")
                series = (record.get("event") or {}).get("series_ticker") or event.split("-")[0]
                break
        return f"https://kalshi.com/markets/{(series or native.split('-')[0]).lower()}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    args = parser.parse_args()
    known = json.loads(OUT.read_text()) if OUT.exists() else {}
    claims = json.loads(args.payload.read_text())["claims"]
    keys = sorted({v["listing_key"] for c in claims for v in c["venues"]} - known.keys())
    for key in keys:
        try:
            url = page_url(key)
        except OSError as exc:
            print(f"skipped {key}: {exc}")
            continue
        if url:
            known[key] = url
        time.sleep(0.15)
    OUT.write_text(json.dumps(known, indent=0, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"{len(keys)} looked up; {len(known)} known")


if __name__ == "__main__":
    main()
