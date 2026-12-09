"""Freeze native, open two-sided markets from a reviewed cross-venue registry."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import time
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
MANIFOLD = "https://api.manifold.markets/v0"
WEEK = timedelta(days=7)


class Unavailable(Exception):
    """A successfully fetched native record no longer satisfies the reviewed scope."""


def digest(fields):
    return hashlib.sha256(
        json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def stamp(value):
    return datetime.fromtimestamp(float(value) / 1000, UTC)


def get(client, url, params=None, *, binary=False):
    for attempt in range(3):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response.content if binary else response.json()
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in (
                429,
                500,
                502,
                503,
                504,
            ):
                raise
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def check_hash(fields, expected):
    if digest(fields) != expected:
        raise Unavailable("native terms changed; another review is required")


def midpoint(bids, asks, observed):
    if not bids or not asks:
        raise Unavailable("missing side of the native book")
    bid, ask = max(bids), min(asks)
    if not 0 < bid <= ask < 1:
        raise Unavailable("crossed or unavailable native book")
    return {
        "basis": "bid–ask midpoint",
        "probability": float((bid + ask) / 2),
        "bid": float(bid),
        "ask": float(ask),
        "observed_at": iso(observed),
    }


def points(rows, now):
    by_time = {}
    for ts, p in rows:
        if now - WEEK <= ts <= now and p is not None:
            probability = float(p)
            if not 0 <= probability <= 1:
                raise ValueError("invalid native probability history")
            by_time[ts] = probability
    return [{"t": iso(t), "p": by_time[t]} for t in sorted(by_time)]


def activity(raw, field):
    value = raw.get(field)
    return None if value is None else float(value)


def read_manifold(client, leg, now):
    mid = leg["native_id"]
    raw = get(client, f"{MANIFOLD}/market/{mid}")
    seen = datetime.now(UTC)
    if raw["id"] != mid:
        raise ValueError(f"unexpected Manifold record for {mid}")
    if raw["isResolved"] or stamp(raw["closeTime"]) <= seen:
        raise Unavailable("Manifold has closed")
    if raw["outcomeType"] != "BINARY" or raw["mechanism"] != "cpmm-1":
        raise Unavailable("Manifold is no longer a binary AMM")
    check_hash([raw["question"], raw["description"]], leg["rules_sha256"])
    probability = float(raw["probability"])
    if not 0 < probability < 1:
        raise Unavailable("Manifold AMM lacks an interior quote")
    bets = []
    cursor = None
    for _ in range(5):
        params = {"contractId": mid, "limit": 100}
        if cursor:
            params["before"] = cursor
        page = get(client, f"{MANIFOLD}/bets", params)
        if any(b.get("contractId") != mid for b in page):
            raise ValueError(f"wrong bet history for {mid}")
        bets.extend(
            (stamp(b["createdTime"]), b["probAfter"])
            for b in page
            if not b.get("isRedemption") and b.get("amount") and b.get("probAfter") is not None
        )
        if len(page) < 100 or stamp(page[-1]["createdTime"]) < now - WEEK:
            break
        cursor = page[-1]["id"]
    quote = {"basis": "AMM probability", "probability": probability, "observed_at": iso(seen)}
    if raw.get("lastBetTime"):
        quote["last_trade_at"] = iso(stamp(raw["lastBetTime"]))
    return {
        "title": raw["question"],
        "url": raw["url"],
        "api_url": f"{MANIFOLD}/market/{mid}",
        "opened_at": iso(stamp(raw["createdTime"])),
        "closes_at": iso(stamp(raw["closeTime"])),
        "volume": float(raw["volume"]),
        "volume_unit": "mana",
        "volume_24h": activity(raw, "volume24Hours"),
        "quote": quote,
        "history": points(bets, now),
        "history_basis": "Post-trade AMM probabilities",
    }


def read_poly(client, leg, now):
    mid = leg["native_id"]
    event = get(client, f"{GAMMA}/events/slug/{leg['event']}")
    raw = next((m for m in event["markets"] if str(m["id"]) == mid), None)
    if raw is None or event["slug"] != leg["event"]:
        raise ValueError(f"cannot locate reviewed Polymarket leg {mid}")
    if event["closed"] or raw["closed"] or not raw["active"] or not raw.get("acceptingOrders"):
        raise Unavailable("Polymarket is closed or does not accept orders")
    if datetime.fromisoformat(raw["endDate"]) <= now:
        raise Unavailable("Polymarket deadline has passed")
    check_hash(
        [raw["question"], raw["description"], raw["slug"], raw["endDate"]], leg["rules_sha256"]
    )
    clar = get(client, f"{GAMMA}/market-clarifications", {"market_id": mid, "limit": 100})
    if len(clar) >= 100 or any(str(x["marketId"]) != mid for x in clar):
        raise ValueError("unexpected clarification page")
    check_hash(
        sorted(x["content"] for x in clar if x.get("showInFrontend")), leg["clarifications_sha256"]
    )
    labels, tokens = json.loads(raw["outcomes"]), json.loads(raw["clobTokenIds"])
    if sorted(labels) != ["No", "Yes"] or len(tokens) != 2:
        raise Unavailable("Polymarket outcome labels changed")
    token = tokens[labels.index("Yes")]
    book = get(client, f"{CLOB}/book", {"token_id": token})
    if book["asset_id"] != token or book["market"].lower() != raw["conditionId"].lower():
        raise ValueError("Polymarket book identity mismatch")
    observed = stamp(book["timestamp"])
    if datetime.now(UTC) - observed > WEEK or observed > datetime.now(UTC) + timedelta(minutes=1):
        raise Unavailable("missing timely Polymarket book")

    def prices(side):
        return [Decimal(o["price"]) for o in book[side] if Decimal(o["size"]) > 0]

    quote = midpoint(prices("bids"), prices("asks"), observed)
    hist = get(
        client, f"{CLOB}/prices-history", {"market": token, "interval": "1w", "fidelity": 1440}
    )
    return {
        "title": raw["question"],
        "url": f"https://polymarket.com/event/{event['slug']}/{raw['slug']}",
        "api_url": f"{GAMMA}/markets/{mid}",
        "opened_at": iso(datetime.fromisoformat(raw["startDate"])),
        "closes_at": iso(datetime.fromisoformat(raw["endDate"])),
        "volume": float(raw["volumeNum"]),
        "volume_unit": "USD",
        "volume_24h": activity(raw, "volume24hr"),
        "quote": quote,
        "history": points(
            ((datetime.fromtimestamp(p["t"], UTC), p["p"]) for p in hist["history"]), now
        ),
        "history_basis": "Polymarket CLOB price history, daily sampling",
    }


def read_kalshi(client, leg, now):
    ticker = leg["native_id"]
    try:
        raw = get(client, f"{KALSHI}/markets/{ticker}")["market"]
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 404:
            raise
        raw = get(client, f"{KALSHI}/historical/markets/{ticker}")["market"]
    if raw["ticker"] != ticker or raw["event_ticker"] != leg["event"]:
        raise ValueError("Kalshi event identity mismatch")
    if raw["status"] != "active" or datetime.fromisoformat(raw["close_time"]) <= now:
        raise Unavailable("Kalshi is closed")
    if raw["market_type"] != "binary":
        raise Unavailable("Kalshi is no longer binary")
    check_hash(
        [raw["title"], raw["yes_sub_title"], raw.get("rules_primary"), raw.get("rules_secondary")],
        leg["rules_sha256"],
    )
    series = get(client, f"{KALSHI}/series/{leg['series']}")["series"]
    if series["contract_terms_url"] != leg["terms_url"]:
        raise Unavailable("Kalshi binding rules URL changed")
    if (
        hashlib.sha256(get(client, leg["terms_url"], binary=True)).hexdigest()
        != leg["terms_sha256"]
    ):
        raise Unavailable("Kalshi binding rules document changed")
    ob = get(client, f"{KALSHI}/markets/{ticker}/orderbook", {"depth": 1})["orderbook_fp"]
    bids = [Decimal(p) for p, size in ob["yes_dollars"] if Decimal(size) > 0]
    asks = [1 - Decimal(p) for p, size in ob["no_dollars"] if Decimal(size) > 0]
    quote = midpoint(bids, asks, datetime.now(UTC))
    candles = get(
        client,
        f"{KALSHI}/series/{leg['series']}/markets/{ticker}/candlesticks",
        {
            "start_ts": int((now - WEEK).timestamp()),
            "end_ts": int(now.timestamp()),
            "period_interval": 1440,
        },
    )
    if candles["ticker"] != ticker:
        raise ValueError("Kalshi candle identity mismatch")
    history = [
        (datetime.fromtimestamp(c["end_period_ts"], UTC), c["price"]["close_dollars"])
        for c in candles["candlesticks"]
        if float(c["volume_fp"]) > 0
    ]
    return {
        "title": raw["title"],
        "url": leg["url"],
        "api_url": f"{KALSHI}/markets/{ticker}",
        "opened_at": iso(datetime.fromisoformat(raw["open_time"])),
        "closes_at": iso(datetime.fromisoformat(raw["close_time"])),
        "volume": float(raw["volume_fp"]),
        "volume_unit": "contracts",
        "volume_24h": activity(raw, "volume_24h_fp"),
        "quote": quote,
        "history": points(history, now),
        "history_basis": "Kalshi daily closing trade, positive volume",
    }


READERS = {"kalshi": read_kalshi, "manifold": read_manifold, "polymarket": read_poly}


def claim(client, row, now):
    venues, omitted_legs = [], []
    for leg in row["legs"]:
        try:
            data = READERS[leg["platform"]](client, leg, now)
        except Unavailable as exc:
            if len(row["legs"]) <= 2 or row["id"] == leg["platform"] + ":" + leg["native_id"]:
                raise
            omitted_legs.append(
                {"platform": leg["platform"], "native_id": leg["native_id"], "reason": str(exc)}
            )
            continue
        venues.append(
            dict(
                platform=leg["platform"],
                native_id=leg["native_id"],
                polarity=leg["polarity"],
                **data,
            )
        )
    if len({v["platform"] for v in venues}) < 2:
        raise Unavailable("fewer than two reviewed venues remain available")
    r = {k: row[k] for k in ("id", "title", "domain", "yes_condition", "review", "search_terms")}
    for field in ("rule_difference", "shared_yes_condition"):
        if field in row:
            r[field] = row[field]
    return dict(
        **r,
        omitted_legs=omitted_legs,
        opened_at=iso(max(datetime.fromisoformat(v["opened_at"]) for v in venues)),
        closes_at=iso(min(datetime.fromisoformat(v["closes_at"]) for v in venues)),
        venues=venues,
    )


def rank(claims):
    distributions = defaultdict(list)
    for row in claims:
        for venue in row["venues"]:
            for field in ("volume", "volume_24h"):
                if venue[field] is not None:
                    distributions[(venue["platform"], field)].append(venue[field])
    for values in distributions.values():
        values.sort()
    for row in claims:
        for field, rank_field in (
            ("volume", "lifetime_volume_percentile"),
            ("volume_24h", "volume_percentile"),
        ):
            ranks = []
            for venue in row["venues"]:
                values = distributions[(venue["platform"], field)]
                value = venue[field]
                pct = bisect_right(values, value) / len(values) if value is not None else None
                venue[rank_field] = pct
                if pct is not None:
                    ranks.append(pct)
            row[rank_field] = sum(ranks) / len(ranks) if len(ranks) == len(row["venues"]) else None
    return sorted(
        claims,
        key=lambda r: (
            r["volume_percentile"] is None,
            -(r["volume_percentile"] or 0),
            -r["lifetime_volume_percentile"],
            r["id"],
        ),
    )


def build(client, registry):
    now = datetime.now(UTC)

    def check(row):
        try:
            return claim(client, row, now), None
        except Unavailable as exc:
            return None, {"id": row["id"], "reason": str(exc)}

    snapshots = {}
    omitted = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        for key, output_key in (("pairs", "claims"), ("near_matches", "near_matches")):
            results = list(executor.map(check, registry.get(key, [])))
            snapshots[output_key] = rank([c for c, _ in results if c])
            omitted.extend({**e, "group": output_key} for _, e in results if e)
    all_claims = [*snapshots["claims"], *snapshots["near_matches"]]
    if not all_claims:
        raise ValueError(
            "No reviewed questions remain quotable; review the registry before publishing"
        )
    native_ids = [v["platform"] + ":" + v["native_id"] for c in all_claims for v in c["venues"]]
    if len(set(native_ids)) != len(native_ids):
        raise ValueError("reused a native market in different questions")
    return {
        "schema_version": 1,
        "as_of": iso(datetime.now(UTC)),
        "snapshot_started_at": iso(now),
        "discovery": {
            **registry["discovery"],
            "reviewed": len(registry["pairs"]),
            "near_reviewed": len(registry.get("near_matches", [])),
            "included": len(snapshots["claims"]),
            "near_included": len(snapshots["near_matches"]),
            "omitted": omitted,
            "ranking": "Each group ranks the mean within-venue percentile of native trailing 24-hour volume among its included listings. Missing activity ranks after complete reports; ties use lifetime volume percentiles, then question ID.",
        },
        **snapshots,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/open-markets.json")
    parser.add_argument(
        "--registry", type=Path, default=ROOT / "src/idea_markets/cohorts/open_pairs.json"
    )
    args = parser.parse_args()
    with httpx.Client(timeout=25, follow_redirects=True) as client:
        snapshot = build(client, json.loads(args.registry.read_text()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=args.output.parent, delete=False) as out:
        try:
            json.dump(snapshot, out, indent=2, ensure_ascii=False, allow_nan=False)
            out.write("\n")
            out.close()
            os.replace(out.name, args.output)
        finally:
            Path(out.name).unlink(missing_ok=True)
    print(
        f"Wrote {len(snapshot['claims'])} exact and {len(snapshot['near_matches'])} near matches as of {snapshot['as_of']}"
    )


if __name__ == "__main__":
    main()
