"""Paired descriptive results for the Explorer's fixed, as-published forecast settings."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from statistics import fmean, median
from typing import Any

# One row is a comparison against the same settled outcome at the same checkpoint.
Observation = tuple[int, float, float, bool]
TIMING_THRESHOLD = 0.60


def _scores(rows: list[Observation]) -> dict[str, Any]:
    archive_errors = [(p - y) ** 2 for y, p, _, _ in rows]
    market_errors = [(q - y) ** 2 for y, _, q, _ in rows]
    differences = [m - a for a, m in zip(archive_errors, market_errors, strict=True)]
    archive_closer = sum(delta > 1e-10 for delta in differences)
    market_closer = sum(delta < -1e-10 for delta in differences)
    return {
        "n": len(rows),
        "archive_closer": archive_closer,
        "market_closer": market_closer,
        "ties": len(rows) - archive_closer - market_closer,
        "archive_brier": fmean(archive_errors) if rows else None,
        "market_brier": fmean(market_errors) if rows else None,
        "no_signal": sum(not active for _, _, _, active in rows),
        "archive_correct": sum((p - 0.5) * (2 * y - 1) > 0 for y, p, _, _ in rows),
        "market_correct": sum((q - 0.5) * (2 * y - 1) > 0 for y, _, q, _ in rows),
        "archive_undecided": sum(p == 0.5 for _, p, _, _ in rows),
        "market_undecided": sum(q == 0.5 for _, _, q, _ in rows),
    }


def _crossings(checkpoints: list[dict], y: int, platform: str | None = None):
    archive = market = None
    paired = False
    for cp in sorted(checkpoints, key=lambda item: item["t"]):
        q = cp["venue_p"].get(platform) if platform is not None else cp.get("p_market")
        p = cp.get("p_tw_noecho")
        if p is None or q is None:
            continue
        paired = True
        at = datetime.fromisoformat(cp["t"])
        if archive is None and cp["n_authors"] > 0 and (p if y else 1 - p) >= TIMING_THRESHOLD:
            archive = at
        if market is None and (q if y else 1 - q) >= TIMING_THRESHOLD:
            market = at
    return (archive, market) if paired else None


def _timing(crossings: list[tuple[datetime | None, datetime | None]]) -> dict[str, Any]:
    counts = dict.fromkeys(
        (
            "archive_first",
            "market_first",
            "same_checkpoint",
            "archive_only",
            "market_only",
            "neither",
        ),
        0,
    )
    lead_days = []
    for archive, market in crossings:
        if archive is not None and market is not None:
            lead = (market - archive).total_seconds() / 86400
            lead_days.append(lead)
            category = (
                "archive_first" if lead > 0 else "market_first" if lead < 0 else "same_checkpoint"
            )
        elif archive is not None:
            category = "archive_only"
        elif market is not None:
            category = "market_only"
        else:
            category = "neither"
        counts[category] += 1
    return {
        **counts,
        "n": len(crossings),
        "threshold": TIMING_THRESHOLD,
        "both_reached": len(lead_days),
        "median_signed_lead_days": median(lead_days) if lead_days else None,
    }


def study_results(claims: list[dict]) -> dict[str, Any]:
    """Give each question one vote. Ignore missing quotes and never mix headline clocks."""
    rows: list[Observation] = []
    post_release: list[Observation] = []
    domains: dict[str, list[Observation]] = defaultdict(list)
    venues: dict[str, list[Observation]] = defaultdict(list)
    crossings = []
    venue_crossings = defaultdict(list)
    for claim in claims:
        y = claim["y"]
        priced = [
            cp
            for cp in claim["checkpoints"]
            if cp.get("p_market") is not None and cp.get("p_tw_noecho") is not None
        ]
        headline = next((cp for cp in priced if cp["label"] == "T-7d"), None)
        if headline:
            p = headline["p_tw_noecho"]
            active = headline["n_authors"] > 0
            row = (y, p, headline["p_market"], active)
            rows.append(row)
            if headline.get("clean"):
                post_release.append(row)
            domains[claim["domain"]].append(row)
            for leg in claim["venues"]:
                q = headline["venue_p"].get(leg["platform"])
                if q is not None and leg["is_exact"] and leg["y"] == y:
                    venues[leg["platform"]].append((y, p, q, active))
        consensus_times = _crossings(priced, y)
        if consensus_times is not None:
            crossings.append(consensus_times)
        for leg in claim["venues"]:
            if leg["is_exact"] and leg["y"] == y:
                platform = leg["platform"]
                times = _crossings(priced, y, platform)
                if times is not None:
                    venue_crossings[platform].append(times)
    return {
        "headline": _scores(rows),
        "post_release": _scores(post_release),
        "covered": _scores([row for row in rows if row[3]]),
        "timing": _timing(crossings),
        "venue_timing": {platform: _timing(group) for platform, group in venue_crossings.items()},
        "venues": {platform: _scores(group) for platform, group in venues.items()},
        "domains": {domain: _scores(group) for domain, group in domains.items()},
    }


def with_study_results(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Derive the published comparison from this snapshot's scored checkpoints."""
    claims = snapshot["claims"]
    return {
        **snapshot,
        "study_results": study_results(claims),
        "summary": {**snapshot["summary"], "n_claims": len(claims)},
    }
