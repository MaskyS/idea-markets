"""Paired descriptive results for the Explorer's fixed, as-published forecast settings.

Intervals come from a bootstrap over question families. `robustness` rebuilds the tweet
consensus under the Explorer's other settings, using the port in `consensus.py`. `series`
gives each question's chance of YES over its market's life, for the Study page's overview.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from statistics import fmean, median
from typing import Any

import numpy as np
from scipy.stats import binom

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
CALIBRATION_BINS = 5
# Each calibration bin's expected range holds the middle 90% of outcomes.
CALIBRATION_BAND = 0.90
VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
# Topic names as every page writes them: sentence case, "and" for "&".
DOMAIN_LABELS = {
    "us_politics": "US politics",
    "geopolitics": "Geopolitics",
    "macro_finance": "Fed and economy",
    "crypto": "Crypto",
    "science_health": "Science and health",
    "tech_startups": "Tech companies",
    "ai_ml": "AI and models",
    "internet_culture": "Internet culture",
    "entertainment": "Entertainment",
}
GRID_K0 = (1, 2, 5, 10)
GRID_HALF_LIFE_DAYS = (7, 14, 30)
# Scored dates run on one of two clocks: a share of the market's life, or days before the
# outcome became clear. Labels name the clock ("25% life", "T-7d").
_LIFE_LABEL = re.compile(r"^(\d+(?:\.\d+)?)% life$")
_DAYS_LABEL = re.compile(r"^T-(\d+(?:\.\d+)?)d$")
# The overview series samples each market's average price at this many even steps of its
# life, plus every scored date. Positions are thousandths of the life, prices per mille.
SERIES_STEPS = 40
SERIES_SCALE = 1000


def domain_label(key: str, label: Any = None) -> str:
    """The topic's name in sentence case, the same on every page."""
    if key in DOMAIN_LABELS:
        return DOMAIN_LABELS[key]
    text = re.sub(r"\s+", " ", str(label or key).replace("&", "and").replace("_", " ")).strip()
    return text[:1].upper() + text[1:].lower()


def _clean_title(title: Any) -> str:
    """Drop a venue's trailing tag such as "(Cuts)" or "[High Liquidity]" after the question."""
    text = re.sub(r"\s+", " ", str(title or "")).strip()
    return re.sub(r"\?\s*[\(\[][^\)\]]{1,32}[\)\]]$", "?", text)


def _clock(label: str) -> dict[str, Any]:
    """Which clock a scored date runs on, and where it sits on it."""
    if match := _LIFE_LABEL.match(label):
        return {"clock": "life", "life_share": float(match[1]) / 100, "days": None}
    if match := _DAYS_LABEL.match(label):
        return {"clock": "days", "life_share": None, "days": float(match[1])}
    return {"clock": None, "life_share": None, "days": None}


def _clock_order(label: str) -> tuple:
    """Life shares in order, then fixed days from the most days before to the fewest."""
    clock = _clock(label)
    if clock["clock"] == "life":
        return (0, clock["life_share"], label)
    if clock["clock"] == "days":
        return (1, -clock["days"], label)
    return (2, 0.0, label)


def _family(claim: dict, index: int) -> str:
    return claim.get("family_key") or claim.get("id") or f"#{index}"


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
                "title": _clean_title(claim.get("title")) or None,
                "domain": claim["domain"],
                "domain_label": domain_label(claim["domain"], claim.get("domain_label")),
                "y": y,
                "p_market": q,
                "p_archive": p,
                "p_outcome_market": q if y else 1 - q,
                "p_outcome_archive": p if y else 1 - p,
                "n_authors": headline["n_authors"],
                "n_contributing_posts": headline.get("n_tweets"),
                # The comparison date falls after the release of the model that read the posts.
                "after_release": bool(headline.get("clean")),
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


def _outcome_chances(rows: list[Observation]) -> tuple[list[float], list[float]]:
    """Chance each source gave to what actually happened: markets, then the tweet consensus."""
    return [q if y else 1 - q for y, _, q, _ in rows], [p if y else 1 - p for y, p, _, _ in rows]


CHANCE_KEYS = (
    "market_mean_p_outcome",
    "archive_mean_p_outcome",
    "archive_minus_market_p_outcome",
)


def _chance(rows: list[Observation], families: list[str]) -> dict[str, Any]:
    """Average chance each source gave to what actually happened, the tweet consensus minus
    markets, and a family-bootstrap interval (``_lo``, ``_hi``) for each of the three."""
    market, archive = _outcome_chances(rows)
    points = (
        (fmean(market), fmean(archive), fmean(archive) - fmean(market))
        if rows
        else (None, None, None)
    )
    result: dict[str, Any] = dict(zip(CHANCE_KEYS, points, strict=True))
    for key in CHANCE_KEYS:
        result[f"{key}_lo"] = result[f"{key}_hi"] = None
    if len(set(families)) >= 2:
        market_mean, archive_mean = _family_means(families, market, archive)
        for key, samples in zip(
            CHANCE_KEYS, (market_mean, archive_mean, archive_mean - market_mean), strict=True
        ):
            result[f"{key}_lo"], result[f"{key}_hi"] = _bounds(samples)
    return result


def _group_scores(rows: list[Observation], families: list[str], label: str) -> dict[str, Any]:
    """A topic or venue row: the shared scores, the average chance each source gave to what
    actually happened, and family-bootstrap intervals of the gaps.

    ``diff`` is market Brier minus tweet consensus Brier; ``archive_minus_market_p_outcome``
    is the gap in average chance on what happened, positive when the tweet consensus gave more.
    """
    scores = _scores(rows)
    n_families = len(set(families))
    diff = scores["market_brier"] - scores["archive_brier"] if rows else None
    lo = hi = None
    if n_families >= 2:
        market_mean, archive_mean = _family_means(families, *_errors(rows))
        lo, hi = _bounds(market_mean - archive_mean)
    return {
        **scores,
        **_chance(rows, families),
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
    """Accuracy at each checkpoint label, on questions priced by both sources at that label.

    Each row names its clock: ``"life"`` with ``life_share`` (0.25 for "25% life"), or
    ``"days"`` with ``days`` before the outcome became clear (7 for "T-7d"). Rows run through
    the life shares in order, then from the most days before to the fewest.
    """
    rows: dict[str, list[Observation]] = defaultdict(list)
    families: dict[str, list[str]] = defaultdict(list)
    days: dict[str, list[float]] = defaultdict(list)
    for index, claim in enumerate(claims):
        seen = set()
        for cp in claim["checkpoints"]:
            label = cp["label"]
            if cp.get("p_market") is None or cp.get("p_tw_noecho") is None or label in seen:
                continue
            seen.add(label)
            active = cp.get("n_authors", 0) > 0
            rows[label].append((claim["y"], cp["p_tw_noecho"], cp["p_market"], active))
            families[label].append(_family(claim, index))
            if cp.get("days_before") is not None:
                days[label].append(cp["days_before"])
    return [
        {
            "label": label,
            **_clock(label),
            **_accuracy(rows[label]),
            **_chance(rows[label], families[label]),
            "n_families": len(set(families[label])),
            "median_days_before": median(days[label]) if days[label] else None,
        }
        for label in sorted(rows, key=_clock_order)
    ]


def _band(n: int, p: float) -> tuple[float, float]:
    """The middle ``CALIBRATION_BAND`` of the share of YES among ``n`` questions.

    Assumes the outcomes are independent and each is YES with chance ``p``. Each bound is a
    binomial quantile (the smallest count of YES whose cumulative chance reaches the tail,
    5% and 95% at a 90% band), divided by ``n``.
    """
    tail = (1 - CALIBRATION_BAND) / 2
    lo, hi = binom.ppf([tail, 1 - tail], n, p)
    return float(lo) / n, float(hi) / n


def _calibration(rows: list[Observation]) -> dict[str, list[dict[str, Any]]]:
    """Equal-width bins of chance of YES; each bin holds lo <= p < hi, the last also p = 1.

    ``band_lo`` and ``band_hi`` bound the share of YES a source with right chances would
    show in that bin 90% of the time (see ``_band``), taking the bin's questions as
    independent, each YES with the bin's mean forecast. Empty bins carry None.
    """
    edges = [i / CALIBRATION_BINS for i in range(CALIBRATION_BINS + 1)]
    result = {}
    for source, column in (("market", 2), ("archive", 1)):
        bins: list[list[tuple[float, int]]] = [[] for _ in range(CALIBRATION_BINS)]
        for row in rows:
            p = row[column]
            bins[min(max(bisect_right(edges, p) - 1, 0), CALIBRATION_BINS - 1)].append((p, row[0]))
        result[source] = []
        for i, members in enumerate(bins):
            mean = fmean(p for p, _ in members) if members else None
            band_lo, band_hi = _band(len(members), mean) if members else (None, None)
            result[source].append(
                {
                    "lo": edges[i],
                    "hi": edges[i + 1],
                    "n": len(members),
                    "mean_forecast": mean,
                    "observed_rate": fmean(y for _, y in members) if members else None,
                    "band_lo": band_lo,
                    "band_hi": band_hi,
                }
            )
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
    """The headline comparison under each Explorer setting.

    A setting with the published parameters takes the frozen headline scores, so its row
    matches the rest of the study. Every other setting rebuilds the tweet consensus from the
    posts scored at each headline checkpoint (``rebuilt``). A published build drops posts that
    are no longer public and records how many on the checkpoint (``withheld_posts``), so a
    rebuild sees only what is left: ``incomplete_questions`` counts the questions with posts
    missing, and is 0 for the published setting. Needs the scored posts behind every headline
    checkpoint; without them it returns [].
    """
    samples = []
    for claim, headline in paired:
        posts = checkpoint_posts(claim, headline)
        if posts is None:
            return []
        samples.append((claim["y"], headline, posts, epoch_ms(headline["t"])))
    if not samples:
        return []
    incomplete = sum(int(headline.get("withheld_posts") or 0) > 0 for _, headline, _, _ in samples)
    results = []
    for setting in _settings():
        params = {**DEFAULT_PARAMS, **setting["params"]}
        rebuilt = params != DEFAULT_PARAMS
        rows = []
        for y, headline, posts, t_ms in samples:
            q = headline["p_market"]
            if rebuilt:
                signal = pool(posts, t_ms, params)
                rows.append((y, published(signal["p"]), q, signal["n_authors"] > 0))
            else:
                rows.append((y, headline["p_tw_noecho"], q, headline["n_authors"] > 0))
        scores = _scores(rows)
        results.append(
            {
                "setting": setting["setting"],
                "label": setting["label"],
                "kind": setting["kind"],
                "params": params,
                "rebuilt": rebuilt,
                "incomplete_questions": incomplete if rebuilt else 0,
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


Prices = tuple[list[int], list[tuple[int, float, float]]]


def _prices(venue: dict) -> Prices:
    """A venue's quotes as (start, chance of YES, last moment the quote still holds)."""
    quotes = venue.get("quotes")
    if isinstance(quotes, list):
        rows = [
            (int(q[0]), float(q[1]), math.inf if len(q) < 3 or q[2] is None else float(q[2]))
            for q in quotes
            if len(q) >= 2 and q[0] is not None and q[1] is not None
        ]
    else:
        rows = [
            (epoch_ms(pt["t"]), float(pt["p"]), math.inf)
            for pt in venue.get("curve") or []
            if pt.get("t") and pt.get("p") is not None
        ]
    rows.sort(key=lambda q: q[0])
    return [q[0] for q in rows], rows


def _price_at(prices: Prices, at: int) -> float | None:
    starts, quotes = prices
    i = bisect_right(starts, at)
    if not i:
        return None
    _, p, holds_until = quotes[i - 1]
    return p if at <= holds_until else None


def _market_at(legs: list[Prices], anchor: Prices | None, at: int) -> float | None:
    """The scored market price: the mean of same-rules venues, else the anchor venue."""
    values = [p for prices in legs if (p := _price_at(prices, at)) is not None]
    if values:
        return fmean(values)
    return _price_at(anchor, at) if anchor else None


def _permille(p: float | None) -> int | None:
    return None if p is None else round(p * SERIES_SCALE)


def _question_series(claim: dict, index: int) -> dict[str, Any] | None:
    """One question's chance of YES over its market's life, on a clock shared by every
    question: 0 is the market's opening and ``SERIES_SCALE`` the moment its outcome became
    clear. ``market`` is ``[[position, per mille or None], ...]`` to draw as steps; values at
    scored dates are the scored market price, and where no venue has a fresh quote the line
    holds its last price (None only before the first). ``tc`` is ``[[position, per mille, people]]``
    at each scored date. ``posts`` holds the positions of posts that counted at any scored
    date. ``week`` is the position of the date a week before the outcome became clear.
    """
    if not claim.get("open_ts") or not claim.get("t_star"):
        return None
    start, clear = epoch_ms(claim["open_ts"]), epoch_ms(claim["t_star"])
    span = clear - start
    if span <= 0:
        return None

    def position(at: int) -> int:
        return round((at - start) / span * SERIES_SCALE)

    venues = claim.get("venues") or []
    legs = [_prices(v) for v in venues if v.get("is_exact") and v.get("outcome_consistent", True)]
    anchor = next((_prices(v) for v in venues if v.get("grade") == "anchor"), None)
    scored = sorted(
        (cp for cp in claim.get("checkpoints") or [] if cp.get("t")),
        key=lambda cp: epoch_ms(cp["t"]),
    )
    values: dict[int, float | None] = {}
    for step in range(SERIES_STEPS + 1):
        at = start + span * step // SERIES_STEPS
        values[position(at)] = _market_at(legs, anchor, at)
    tc = []
    counted: dict[str, str] = {}
    week = None
    headline = None
    for cp in scored:
        at = epoch_ms(cp["t"])
        if not start <= at <= clear:
            continue
        if cp.get("p_market") is not None:
            values[position(at)] = cp["p_market"]
        if cp.get("p_tw_noecho") is not None:
            tc.append([position(at), _permille(cp["p_tw_noecho"]), int(cp.get("n_authors") or 0)])
        if cp.get("label") == "T-7d":
            week, headline = position(at), cp
        posts = checkpoint_posts(claim, cp)
        if posts:
            created = {str(post["tweet_id"]): post.get("created_at") for post in posts}
            for tid in pool(posts, at)["counted"]:
                if created.get(tid):
                    counted[tid] = created[tid]
    market: list[list] = []
    for at in sorted(values):
        value = _permille(values[at])
        if value is None and market:
            value = market[-1][1]  # no fresh quote anywhere: the line holds its last price
        if market and market[-1][1] == value and at != SERIES_SCALE:
            continue
        market.append([at, value])
    posts_at = sorted(
        p for created in counted.values() if 0 <= (p := position(epoch_ms(created))) <= SERIES_SCALE
    )
    domain = claim.get("domain") or ""
    return {
        "id": claim.get("id") or f"#{index}",
        "title": _clean_title(claim.get("title")) or None,
        "domain": domain,
        "domain_label": domain_label(domain, claim.get("domain_label")),
        "y": claim["y"],
        "after_release": bool(headline and headline.get("clean")),
        "people": int(headline.get("n_authors") or 0) if headline else None,
        "week": week,
        "market": market,
        "tc": tc,
        "posts": posts_at,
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
        family = _family(claim, index)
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
            domain_labels.setdefault(domain, domain_label(domain, claim.get("domain_label")))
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
    series = [_question_series(claim, index) for index, claim in enumerate(claims)]
    return {
        "headline": {**_scores(rows), **_chance(rows, families)},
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
        "series": [entry for entry in series if entry is not None],
    }


def with_study_results(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Derive the published comparison from this snapshot's scored checkpoints."""
    claims = snapshot["claims"]
    return {
        **snapshot,
        "study_results": study_results(claims),
        "summary": {**snapshot["summary"], "n_claims": len(claims)},
    }
