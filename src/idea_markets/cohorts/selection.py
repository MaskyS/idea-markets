"""Select venue-first expansion anchors before any archive retrieval or scoring."""

from __future__ import annotations

import hashlib
import json
import pickle
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from idea_markets.contracts import Domain, OutcomeType, Platform
from idea_markets.frame.outcomes import compute_t_star
from idea_markets.matching import cross_venue as cv
from idea_markets.venues import kalshi, manifold, polymarket
from idea_markets.venues.base import HttpClient, RawCache, VenueHTTPError

REFERENCE = Path(__file__).with_name("reference.json")


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)


def nomination_sha256(manifest):
    """Hash the filed selection independently of later replay and audit attachments."""
    fields = (
        "schema",
        "name",
        "frozen_at_utc",
        "selection_method",
        "discovery_sources",
        "topic_queries",
        "domains",
        "default_per_domain",
        "reference",
        "nominations",
    )
    filed = {k: manifest[k] for k in fields if k in manifest}
    return hashlib.sha256((json.dumps(filed, indent=2) + "\n").encode()).hexdigest()


def read_manifest(path=REFERENCE):
    manifest = json.loads(Path(path).read_text())
    ids = {leg["id"] for ref in manifest.get("reference", []) for leg in ref["legs"]}
    families = set()
    for row in manifest["nominations"]:
        if row["id"] in ids or row["family"] in families:
            raise ValueError(f"Repeated listing or family: {row}")
        if row["domain"] not in manifest["domains"]:
            raise ValueError(f"Undeclared domain: {row['domain']}")
        Domain(row["domain"])
        ids.add(row["id"])
        families.add(row["family"])
    return manifest


def native_market(client, key, domain):
    name, mid = key.split(":", 1)
    now = datetime.now(UTC)
    if name == "polymarket":
        resp = client.get_json(f"https://gamma-api.polymarket.com/markets/{mid}")
        raw = resp.data
        listing = polymarket.parse_market(raw, now, resp.raw_sha256)
        resolution = polymarket.parse_resolution(raw)
    elif name == "manifold":
        resp = client.get_json(f"https://api.manifold.markets/v0/market/{mid}")
        raw = resp.data
        listing = manifold.parse_market(raw, now, resp.raw_sha256)
        resolution = manifold.parse_resolution(raw)
    elif name == "kalshi":
        base = "https://api.elections.kalshi.com/trade-api/v2"
        try:
            resp = client.get_json(f"{base}/historical/markets/{mid}")
        except VenueHTTPError as exc:
            if exc.status_code != 404:
                raise
            resp = client.get_json(f"{base}/markets/{mid}")
        raw = resp.data["market"]
        listing = cv._parse_kalshi_listing(raw, now, category="")
        listing = listing.model_copy(
            update={
                "raw_sha256": resp.raw_sha256,
                "title": cv._kalshi_question(listing.title, listing.description),
            }
        )
        resolution = kalshi.parse_resolution(raw)
    else:
        raise ValueError(f"Unknown venue: {name}")
    if listing is None or listing.outcome_type != OutcomeType.BINARY or listing.listing_key != key:
        raise ValueError(f"Not the requested binary listing: {key}")
    return listing.model_copy(update={"domain": Domain(domain)}), raw, resolution, resp.url


def curve(client, listing, raw, res):
    if listing.platform == Platform.POLYMARKET:
        return polymarket.PolymarketAdapter(client).fetch_price_history(raw, fidelity_minutes=1440)
    if listing.platform == Platform.KALSHI:
        return cv._fetch_kalshi_curve_safe(kalshi.KalshiAdapter(client), client, raw, listing, res)
    return cv._fetch_manifold_curve_bounded(client, listing)


def clock_refusal(listing, res, points):
    if not res.is_decisive or not res.resolution_ts:
        return "no decisive binary settlement"
    if not cv.EARLIEST_RES_DT <= res.resolution_ts <= cv.ARCHIVE_MAX_DT:
        return "settled outside the frozen archive window"
    if len(points) < 4 or not cv._has_early_uncertainty(points):
        return "fewer than four observations or no uncertain early price"
    start = max(listing.open_ts, points[0].effective_at)
    if compute_t_star(points, res.resolution_ts) <= start + timedelta(days=7):
        return "insufficient observed history for the T-minus-seven-day checkpoint"
    return None


def build_anchors(manifest_path, output, per_domain=None):
    manifest = read_manifest(manifest_path)
    limit = manifest["default_per_domain"] if per_domain is None else per_domain
    if limit < 1:
        raise ValueError("per_domain must be positive")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    stage = output / "expanded-stage"
    client = HttpClient(cache=RawCache(output / "http_cache"))

    def run(domain):
        bundles, audit = [], []
        for nomination in manifest["nominations"]:
            if nomination["domain"] != domain:
                continue
            record = dict(nomination)
            audit.append(record)
            if len(bundles) >= limit:
                record["status"] = "reserve; domain quota already filled"
                continue
            listing, raw, res, url = native_market(client, nomination["id"], domain)
            points = sorted(curve(client, listing, raw, res), key=lambda p: p.effective_at)
            refusal = clock_refusal(listing, res, points)
            record.update(
                title=listing.title,
                url=url,
                raw_sha256=listing.raw_sha256,
                rules_sha256=listing.rules_sha256,
                observations=len(points),
            )
            if refusal:
                record["status"] = refusal
                continue
            record["status"] = "selected"
            anchor = cv.VenueLeg(listing, points, res, "anchor", match_reason="native contract")
            bundles.append(
                cv.CanonicalClaimBundle(
                    listing.listing_key,
                    listing.title,
                    listing.domain,
                    anchor,
                    family_key=nomination["family"],
                    study_cohort="expansion",
                )
            )
        atomic_write(stage / f"{domain}.pkl", pickle.dumps(bundles))
        atomic_write(stage / f"{domain}.json", json.dumps(audit, indent=2).encode())
        return bundles, audit

    try:
        with ThreadPoolExecutor(max_workers=4) as ex:
            result = list(ex.map(run, manifest["domains"]))
    finally:
        client.close()
    all_bundles = [b for bundles, _ in result for b in bundles]
    report = [r for _, rows in result for r in rows]
    atomic_write(output / "expanded-anchor-audit.json", json.dumps(report, indent=2).encode())
    atomic_write(output / "expanded-anchors.pkl", pickle.dumps(all_bundles))
    return all_bundles
