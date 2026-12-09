"""Build a private review list of active contracts before verifying equivalence."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from open_markets import GAMMA, KALSHI, MANIFOLD, get
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

DEFAULT_SERIES = ["KXFEDDECISION", "KXSB", "KXNBA", "KXPRESPERSON"]
ROOT = Path(__file__).resolve().parents[1]


def discover(client, series, limit):
    poly = get(
        client,
        f"{GAMMA}/markets",
        {
            "active": "true",
            "closed": "false",
            "order": "volume24hr",
            "ascending": "false",
            "limit": limit,
        },
    )
    manifold = get(
        client,
        f"{MANIFOLD}/search-markets",
        {
            "term": "",
            "sort": "24-hour-vol",
            "filter": "open",
            "contractType": "BINARY",
            "limit": limit,
        },
    )
    rows = []
    for market in poly:
        if market.get("acceptingOrders") and market.get("events"):
            event = market["events"][0]["slug"]
            rows.append(
                (
                    "polymarket",
                    str(market["id"]),
                    market["question"],
                    market.get("volume24hr"),
                    f"https://polymarket.com/event/{event}/{market['slug']}",
                )
            )
    for market in manifold:
        if not market["isResolved"] and market["outcomeType"] == "BINARY":
            rows.append(
                (
                    "manifold",
                    market["id"],
                    market["question"],
                    market.get("volume24Hours"),
                    market["url"],
                )
            )
    for ticker in sorted(set(series)):
        params = {"series_ticker": ticker, "status": "open", "limit": 1000}
        seen = set()
        while True:
            page = get(client, f"{KALSHI}/markets", params)
            for market in page["markets"]:
                if market.get("market_type") != "binary":
                    continue
                title = market["title"]
                if market.get("yes_sub_title"):
                    title += " — " + market["yes_sub_title"]
                rows.append(
                    (
                        "kalshi",
                        market["ticker"],
                        title,
                        market.get("volume_24h_fp"),
                        f"{KALSHI}/markets/{market['ticker']}",
                    )
                )
            cursor = page.get("cursor")
            if not cursor:
                break
            if cursor in seen:
                raise ValueError(f"Repeated Kalshi cursor for {ticker}")
            seen.add(cursor)
            params["cursor"] = cursor
    return [
        {
            "platform": platform,
            "id": key,
            "title": title,
            "volume_24h": float(volume) if volume is not None else None,
            "url": url,
        }
        for platform, key, title, volume, url in rows
    ]


def suggestions(rows):
    if not rows:
        return []
    titles = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4)).fit_transform(
        [r["title"] for r in rows]
    )
    leads = []
    for i, row in enumerate(rows):
        if row["platform"] == "kalshi":
            continue
        scores = linear_kernel(titles[i], titles)[0]
        others = [j for j, other in enumerate(rows) if other["platform"] != row["platform"]]
        nearest = sorted(others, key=lambda j: -scores[j])[:3]
        leads.append(
            {
                **row,
                "candidates_to_review": [
                    {**rows[j], "title_similarity": round(float(scores[j]), 3)}
                    for j in nearest
                    if scores[j] > 0
                ],
            }
        )
    return leads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/open-candidates.json")
    parser.add_argument("--limit", type=int, default=100, choices=range(1, 101), metavar="1..100")
    parser.add_argument("--kalshi-series", nargs="+", default=DEFAULT_SERIES)
    args = parser.parse_args()
    registry = json.loads((ROOT / "src/idea_markets/cohorts/open_pairs.json").read_text())
    series = sorted(
        set(args.kalshi_series)
        | {
            leg["series"]
            for row in [*registry["pairs"], *registry.get("near_matches", [])]
            for leg in row["legs"]
            if leg["platform"] == "kalshi"
        }
    )
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        rows = discover(client, series, args.limit)
    payload = {
        "observed_at": datetime.now(UTC).isoformat(),
        "kalshi_series": series,
        "source_limit": args.limit,
        "counts": {
            p: sum(r["platform"] == p for r in rows) for p in ("polymarket", "manifold", "kalshi")
        },
        "leads": suggestions(rows),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"Review list saved to {args.output}: {payload['counts']}")


if __name__ == "__main__":
    main()
