"""Paired descriptive results for the Explorer's fixed, as-published forecast settings.

Intervals come from a bootstrap over question families. `robustness` rebuilds the tweet
consensus under the Explorer's other settings, using the port in `consensus.py`.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from statistics import fmean, median
from typing import Any

import numpy as np

from idea_markets.report.consensus import (
    DEFAULT_PARAMS,
    PRESETS,
    checkpoint_posts,
    epoch_ms,
    pool,
    published,
)

# One row is a comparison against the same settled outcome at the same checkpoint.
Observation = tuple[int, float, float, bool]
TIMING_THRESHOLD = 0.60
# Brier gaps this small are float noise, not a closer forecast.
TIE_EPS = 1e-10
# Always guessing 50% scores 0.25; skill is the share of that error a source removes.
BASELINE_BRIER = 0.25
# Intervals resample whole question families, so related questions move together.
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 20260125
CONFIDENCE = 0.95
CHECKPOINT_ORDER = ("25% life", "50% life", "75% life", "90% life", "T-7d")
CALIBRATION_BINS = 5
VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
GRID_K0 = (1, 2, 5, 10)
GRID_HALF_LIFE_DAYS = (7, 14, 30)


def _scores(rows: list[Observation]) -> dict[str, Any]:
    archive_errors = [(p - y) ** 2 for y, p, _, _ in rows]
    market_errors = [(q - y) ** 2 for y, _, q, _ in rows]
    differences = [m - a for a, m in zip(archive_errors, market_errors, strict=True)]
    archive_closer = sum(delta > TIE_EPS for delta in differences)
    market_closer = sum(delta < -TIE_EPS for delta in differences)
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


def _synthesis(paired: list[tuple[dict, dict]]) -> dict[str, Any]:
    """Whole-study figures for the homepage hero, one row per (claim, headline checkpoint)."""
    per_question = []
    for claim, headline in paired:
        y, p, q = claim["y"], headline["p_tw_noecho"], headline["p_market"]
        per_question.append(
            {
                "id": claim.get("id"),
                "title": claim.get("title"),
                "domain": claim["domain"],
                "domain_label": claim.get("domain_label", claim["domain"]),
                "y": y,
                "p_market": q,
                "p_archive": p,
                "p_outcome_market": q if y else 1 - q,
                "p_outcome_archive": p if y else 1 - p,
                "n_authors": headline["n_authors"],
                "n_contributing_posts": headline.get("n_tweets"),
            }
        )
    quadrants = dict.fromkeys(("both", "market_only", "archive_only", "neither"), 0)
    archive_closer = archive_closer_market_wrong = archive_closer_with_posts = 0
    for row in per_question:
        market_right = row["p_outcome_market"] > 0.5
        archive_right = row["p_outcome_archive"] > 0.5
        quadrants[
            "both"
            if market_right and archive_right
            else "market_only"
            if market_right
            else "archive_only"
            if archive_right
            else "neither"
        ] += 1
        # Same rule as _scores: the archive is closer when its Brier error is lower by > TIE_EPS.
        y = row["y"]
        if (row["p_market"] - y) ** 2 - (row["p_archive"] - y) ** 2 > TIE_EPS:
            archive_closer += 1
            archive_closer_market_wrong += row["p_outcome_market"] < 0.5
            archive_closer_with_posts += row["n_authors"] > 0
    market_outcome = [row["p_outcome_market"] for row in per_question]
    archive_outcome = [row["p_outcome_archive"] for row in per_question]
    return {
        "n": len(per_question),
        "per_question": per_question,
        "mean_p_outcome": {
            "market": fmean(market_outcome) if per_question else None,
            "archive": fmean(archive_outcome) if per_question else None,
        },
        "no_contributing_posts": sum(row["n_authors"] == 0 for row in per_question),
        "quadrants": quadrants,
        "archive_outcome_probability_range": {
            "min": min(archive_outcome, default=None),
            "max": max(archive_outcome, default=None),
        },
        "archive_closer": archive_closer,
        "archive_closer_market_wrong_side": archive_closer_market_wrong,
        "archive_closer_with_posts": archive_closer_with_posts,
        "archive_closer_without_posts": archive_closer - archive_closer_with_posts,
    }


def _errors(rows: list[Observation]) -> tuple[list[float], list[float]]:
    return [(q - y) ** 2 for y, _, q, _ in rows], [(p - y) ** 2 for y, p, _, _ in rows]


def _family_means(families: list[str], *columns: list[float]) -> np.ndarray:
    """Question-weighted column means over family resamples, shape (columns, draws)."""
    keys = {family: i for i, family in enumerate(dict.fromkeys(families))}
    index = np.array([keys[family] for family in families])
    counts = np.bincount(index, minlength=len(keys))
    sums = np.stack([np.bincount(index, weights=col, minlength=len(keys)) for col in columns])
    # A fresh generator per call keeps every interval independent of call order.
    draws = np.random.default_rng(BOOTSTRAP_SEED).integers(
        0, len(keys), size=(BOOTSTRAP_DRAWS, len(keys))
    )
    return sums[:, draws].sum(axis=2) / counts[draws].sum(axis=1)


def _bounds(samples: np.ndarray) -> tuple[float, float]:
    tail = (1 - CONFIDENCE) / 2
    lo, hi = np.quantile(samples, [tail, 1 - tail])
    return float(lo), float(hi)


def _skill(rows: list[Observation], families: list[str]) -> dict[str, Any]:
    """Brier skill against always guessing 50%, with family-bootstrap intervals."""
    n_families = len(set(families))
    block = {
        "n": len(rows),
        "n_families": n_families,
        "baseline_brier": BASELINE_BRIER,
        "level": CONFIDENCE,
        "draws": BOOTSTRAP_DRAWS,
        "seed": BOOTSTRAP_SEED,
        "reason": None,
    }
    if n_families < 2:
        empty = {"value": None, "lo": None, "hi": None}
        reason = "No paired questions." if not rows else "Needs questions from at least 2 families."
        return {
            **block,
            "reason": reason,
            "market": empty,
            "archive": dict(empty),
            "difference": dict(empty),
        }
    market, archive = _errors(rows)
    market_skill, archive_skill = 1 - _family_means(families, market, archive) / BASELINE_BRIER
    points = 1 - fmean(market) / BASELINE_BRIER, 1 - fmean(archive) / BASELINE_BRIER
    blocks = {}
    for name, value, samples in (
        ("market", points[0], market_skill),
        ("archive", points[1], archive_skill),
        ("difference", points[0] - points[1], market_skill - archive_skill),
    ):
        lo, hi = _bounds(samples)
        blocks[name] = {"value": value, "lo": lo, "hi": hi}
    return {**block, **blocks}


def _group_scores(rows: list[Observation], families: list[str], label: str) -> dict[str, Any]:
    """A topic or venue row: the shared scores plus a family-bootstrap interval of the gap."""
    scores = _scores(rows)
    n_families = len(set(families))
    diff = scores["market_brier"] - scores["archive_brier"] if rows else None
    lo = hi = None
    if n_families >= 2:
        market_mean, archive_mean = _family_means(families, *_errors(rows))
        lo, hi = _bounds(market_mean - archive_mean)
    return {
        **scores,
        "label": label,
        "n_families": n_families,
        "diff": diff,
        "diff_lo": lo,
        "diff_hi": hi,
    }


def _accuracy(rows: list[Observation]) -> dict[str, Any]:
    market, archive = _errors(rows)
    market_brier, archive_brier = fmean(market), fmean(archive)
    return {
        "n": len(rows),
        "market_brier": market_brier,
        "archive_brier": archive_brier,
        "market_mean_p_outcome": fmean(q if y else 1 - q for y, _, q, _ in rows),
        "archive_mean_p_outcome": fmean(p if y else 1 - p for y, p, _, _ in rows),
        "market_skill": 1 - market_brier / BASELINE_BRIER,
        "archive_skill": 1 - archive_brier / BASELINE_BRIER,
    }


def _by_checkpoint(claims: list[dict]) -> list[dict[str, Any]]:
    """Accuracy at each checkpoint label, on questions priced by both sources at that label."""
    rows: dict[str, list[Observation]] = defaultdict(list)
    days: dict[str, list[float]] = defaultdict(list)
    for claim in claims:
        seen = set()
        for cp in claim["checkpoints"]:
            label = cp["label"]
            if cp.get("p_market") is None or cp.get("p_tw_noecho") is None or label in seen:
                continue
            seen.add(label)
            active = cp.get("n_authors", 0) > 0
            rows[label].append((claim["y"], cp["p_tw_noecho"], cp["p_market"], active))
            if cp.get("days_before") is not None:
                days[label].append(cp["days_before"])
    order = sorted(
        rows,
        key=lambda label: (
            CHECKPOINT_ORDER.index(label) if label in CHECKPOINT_ORDER else len(CHECKPOINT_ORDER),
            label,
        ),
    )
    return [
        {
            "label": label,
            **_accuracy(rows[label]),
            "median_days_before": median(days[label]) if days[label] else None,
        }
        for label in order
    ]


def _calibration(rows: list[Observation]) -> dict[str, list[dict[str, Any]]]:
    """Equal-width bins of chance of YES; each bin holds lo <= p < hi, the last also p = 1."""
    edges = [i / CALIBRATION_BINS for i in range(CALIBRATION_BINS + 1)]
    result = {}
    for source, column in (("market", 2), ("archive", 1)):
        bins: list[list[tuple[float, int]]] = [[] for _ in range(CALIBRATION_BINS)]
        for row in rows:
            p = row[column]
            bins[min(max(bisect_right(edges, p) - 1, 0), CALIBRATION_BINS - 1)].append((p, row[0]))
        result[source] = [
            {
                "lo": edges[i],
                "hi": edges[i + 1],
                "n": len(members),
                "mean_forecast": fmean(p for p, _ in members) if members else None,
                "observed_rate": fmean(y for _, y in members) if members else None,
            }
            for i, members in enumerate(bins)
        ]
    return result


def _settings() -> list[dict[str, Any]]:
    grid = [
        {
            "setting": f"grid-k0-{k0}-hl-{half_life}",
            "label": f"{k0} {'voice' if k0 == 1 else 'voices'} to move off 50%, "
            f"{half_life}-day memory",
            "params": {"k0": float(k0), "halfLifeDays": float(half_life)},
            "kind": "grid",
        }
        for k0 in GRID_K0
        for half_life in GRID_HALF_LIFE_DAYS
    ]
    return [{**preset, "kind": "preset"} for preset in PRESETS] + grid


def _robustness(paired: list[tuple[dict, dict]]) -> list[dict[str, Any]]:
    """The headline comparison with the tweet consensus rebuilt under other Explorer settings.

    Needs the scored posts behind every headline checkpoint; without them it returns [].
    """
    samples = []
    for claim, headline in paired:
        posts = checkpoint_posts(claim, headline)
        if posts is None:
            return []
        samples.append((claim["y"], headline["p_market"], posts, epoch_ms(headline["t"])))
    if not samples:
        return []
    results = []
    for setting in _settings():
        params = {**DEFAULT_PARAMS, **setting["params"]}
        rows = []
        for y, q, posts, t_ms in samples:
            signal = pool(posts, t_ms, params)
            rows.append((y, published(signal["p"]), q, signal["n_authors"] > 0))
        scores = _scores(rows)
        results.append(
            {
                "setting": setting["setting"],
                "label": setting["label"],
                "kind": setting["kind"],
                "params": params,
                "n": scores["n"],
                "archive_brier": scores["archive_brier"],
                "archive_skill": 1 - scores["archive_brier"] / BASELINE_BRIER,
                "market_brier": scores["market_brier"],
                "archive_closer": scores["archive_closer"],
                "market_closer": scores["market_closer"],
                "archive_mean_p_outcome": fmean(p if y else 1 - p for y, p, _, _ in rows),
            }
        )
    return results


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
    families: list[str] = []
    paired: list[tuple[dict, dict]] = []
    post_release: list[Observation] = []
    domains: dict[str, list[Observation]] = defaultdict(list)
    domain_families: dict[str, list[str]] = defaultdict(list)
    domain_labels: dict[str, str] = {}
    venues: dict[str, list[Observation]] = defaultdict(list)
    venue_families: dict[str, list[str]] = defaultdict(list)
    crossings = []
    venue_crossings = defaultdict(list)
    for index, claim in enumerate(claims):
        y = claim["y"]
        family = claim.get("family_key") or claim.get("id") or f"#{index}"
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
            families.append(family)
            paired.append((claim, headline))
            if headline.get("clean"):
                post_release.append(row)
            domain = claim["domain"]
            domains[domain].append(row)
            domain_families[domain].append(family)
            domain_labels.setdefault(domain, claim.get("domain_label") or domain)
            for leg in claim["venues"]:
                q = headline["venue_p"].get(leg["platform"])
                if q is not None and leg["is_exact"] and leg["y"] == y:
                    venues[leg["platform"]].append((y, p, q, active))
                    venue_families[leg["platform"]].append(family)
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
        "synthesis": _synthesis(paired),
        "skill": _skill(rows, families),
        "by_checkpoint": _by_checkpoint(claims),
        "calibration": _calibration(rows),
        "robustness": _robustness(paired),
        "post_release": _scores(post_release),
        "covered": _scores([row for row in rows if row[3]]),
        "timing": _timing(crossings),
        "venue_timing": {platform: _timing(group) for platform, group in venue_crossings.items()},
        "venues": {
            platform: _group_scores(
                group, venue_families[platform], VENUE_LABELS.get(platform, platform.title())
            )
            for platform, group in venues.items()
        },
        "domains": {
            domain: _group_scores(group, domain_families[domain], domain_labels[domain])
            for domain, group in domains.items()
        },
    }


def with_study_results(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Derive the published comparison from this snapshot's scored checkpoints."""
    claims = snapshot["claims"]
    return {
        **snapshot,
        "study_results": study_results(claims),
        "summary": {**snapshot["summary"], "n_claims": len(claims)},
    }
