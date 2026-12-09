"""Render the Questions page: the question list and the view of one question.

``render_questions_parts(payload)`` returns ``{"html", "css", "js", "data_json"}``. The shell
places ``data_json`` in ``<script type="application/json" id="questions-data">``, loads
``vendor/d3.min.js`` and ``vendor/plot.umd.min.js``, then runs ``js``.
``render_explorer_html`` wraps the same parts in a bare page for tests and local previews.

The page has two states on one URL. Without ``?q=`` it lists every question, one row each with
a timeline of the market prices and the tweet consensus. With ``?q=<id>`` it shows that
question. The list rows are written here, so the page reads without the script; the script
draws the timelines, filters and sorts the rows, and renders the question view.

Every figure the page states comes from the pipeline: the study synthesis for the list, and each
scored checkpoint for the question view. This module only reshapes those figures, works out
each post's share of the tweet consensus with the published settings, samples venue prices for
drawing, and takes each venue's and the market's exact as-of price, by the pipeline's rule, at
every date the reader can land on. The browser never recomputes a published number.
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from functools import cache
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from idea_markets.report.search_matches import audit_filename
from idea_markets.report.study_results import (
    TIE_EPS,
    _market_at,
    _price_at,
    _prices,
    with_study_results,
)
from idea_markets.report.tokens import TOKENS_CSS

__all__ = [
    "DATA_ELEMENT_ID",
    "QUESTIONS_CSS",
    "question_titles",
    "questions_data",
    "render_explorer_html",
    "render_questions_parts",
]

DATA_ELEMENT_ID = "questions-data"
ISSUES_URL = "https://github.com/MaskyS/idea-markets/issues/new"
_ASSETS = Path(__file__).with_name("assets")

PLATFORMS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
# Official marks beside venue names (site/logos, see its TERMS.md). Kalshi publishes only a
# wordmark, which would repeat the name beside it, so Kalshi is named in plain text.
LOGOS = {"polymarket": "logos/polymarket.svg", "manifold": "logos/manifold.svg"}
DOMAIN_LABELS = {
    "ai_ml": "AI and models",
    "tech_startups": "Tech companies",
    "crypto": "Crypto",
    "science_health": "Science and health",
    "macro_finance": "Fed and economy",
    "us_politics": "US politics",
    "geopolitics": "Geopolitics",
    "internet_culture": "Internet culture",
    "entertainment": "Entertainment",
}
# Scored dates: (label in full, label beside a date, label on the chart's time axis).
# Labels the study does not name here (for example weekly checks) are shown as written.
STOP_LABELS = {
    "25% life": ("25% of the way to the outcome", "25% of the way", "25%"),
    "50% life": ("50% of the way to the outcome", "50% of the way", "50%"),
    "75% life": ("75% of the way to the outcome", "75% of the way", "75%"),
    "90% life": ("90% of the way to the outcome", "90% of the way", "90%"),
    "T-7d": ("A week before the outcome became clear", "a week before", "Week before"),
}
HEADLINE_LABEL = "T-7d"
SORTS = (
    ("discussed", "Most people posting"),
    ("gap", "Biggest gap"),
    ("tc", "Tweet consensus closer first"),
    ("market", "Markets closer first"),
    ("resolved", "Resolved most recently"),
    ("az", "A–Z"),
)
OUTCOMES = (("all", "All outcomes"), ("YES", "Resolved YES"), ("NO", "Resolved NO"))
_AUDIT_LINKS = (
    ("primary", "How posts were found"),
    ("election", "Posts found for this election"),
    ("supplemental", "Posts found for this name"),
)

# Published tweet-consensus settings (the Explorer's frozen defaults).
_K_EFF = 2.0
_HALF_LIFE_DAYS = 30.0
_STALE_HALF_LIFE_DAYS = 180.0
_RHO_THREAD = 0.5
_EVIDENCE_WEIGHT = 0.5
_DIRECTION_SCALE = 2.0
_MIN_RELEVANCE = 0.5
_EMBARGO_MS = 3_600_000
_DAY_MS = 86_400_000

_ACT_REASONS = {
    "irony_joke": "A joke, not a forecast",
    "question": "A question, not a forecast",
    "wish_normative": "A wish, not a forecast",
    "already_decided": "Says it had already happened",
    "market_relay": "Repeats market odds",
}
# Venues with more quotes than this are drawn from an even sample (plus the dates the reader can
# land on, where every price is exact).
_SERIES_POINTS = 240


def _compact_claim_for_html(claim: dict[str, Any]) -> dict[str, Any]:
    """Store identical scored post views once. Context and scores may vary between samples."""
    checkpoints = claim.get("checkpoints", [])
    if not checkpoints or not all(isinstance(cp.get("tweets"), list) for cp in checkpoints):
        return claim
    views: list[dict] = []
    by_id: dict[str, list[int]] = {}

    def references(rows: list[dict]) -> list[int]:
        indexes = []
        for row in rows:
            versions = by_id.setdefault(row["tweet_id"], [])
            for index in versions:
                if views[index] == row:
                    break
            else:
                index = len(views)
                views.append(row)
                versions.append(index)
            indexes.append(index)
        return indexes

    packed = {**claim, "tweets": references(claim["tweets"])}
    packed["checkpoints"] = [{**cp, "tweets": references(cp["tweets"])} for cp in checkpoints]
    headline_index = next((i for i, cp in enumerate(checkpoints) if cp == claim["headline"]), None)
    if headline_index is not None:
        packed["headline"] = headline_index
    packed["scored_post_views"] = views
    return packed


# ---------------------------------------------------------------- values


def _ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        day = datetime.fromisoformat(value)
    except ValueError:
        return None
    if day.tzinfo is None:
        day = day.replace(tzinfo=UTC)
    return round(day.timestamp() * 1000)


def _long_date(value: Any) -> str:
    at = _ms(value)
    if at is None:
        return ""
    day = datetime.fromtimestamp(at / 1000, UTC)
    return f"{day:%B} {day.day}, {day.year}"


def _prob(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and 0 <= value <= 1 else None


def _clean_title(title: Any) -> str:
    """Drop a venue's trailing tag such as "(Cuts)" or "[High Liquidity]" after the question."""
    text = re.sub(r"\s+", " ", str(title or "")).strip()
    return re.sub(r"\?\s*[\(\[][^\)\]]{1,32}[\)\]]$", "?", text)


def _domain_label(key: str, label: Any) -> str:
    if key in DOMAIN_LABELS:
        return DOMAIN_LABELS[key]
    text = str(label or key).replace("&", "and").replace("_", " ").strip()
    return text[:1].upper() + text[1:].lower()


def _closer(y: int, market: float | None, consensus: float | None) -> str | None:
    """Which source was closer to the outcome, by the pipeline's Brier rule and tie epsilon."""
    if market is None or consensus is None:
        return None
    gap = (market - y) ** 2 - (consensus - y) ** 2
    return "tc" if gap > TIE_EPS else "market" if gap < -TIE_EPS else "tie"


def _volume(venue: dict[str, Any]) -> str:
    value = venue.get("volume")
    parts = []
    if isinstance(value, (int, float)) and value > 0:
        short = (
            f"{value / 1e9:.1f}B"
            if value >= 1e9
            else f"{value / 1e6:.1f}M"
            if value >= 1e6
            else f"{value / 1e3:.1f}k"
            if value >= 1e3
            else f"{value:.0f}"
        )
        unit = venue.get("volume_unit")
        parts.append(
            f"${short}"
            if unit == "usdc"
            else f"{short} contracts"
            if unit == "contracts"
            else f"{short} mana"
            if unit == "mana"
            else short
        )
    people = venue.get("participants")
    if isinstance(people, int) and people > 0:
        parts.append(f"{people:,} trader" + ("" if people == 1 else "s"))
    return " · ".join(parts)


@cache
def _venue_urls() -> dict[str, str]:
    path = _ASSETS / "venue_urls.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _venue_url(venue: dict[str, Any]) -> str | None:
    """The venue's own market page, as ``scripts/venue_urls.py`` looked it up. Never an API record.

    No page is guessed for a listing it has not looked up: a Kalshi contract's page names its
    event and the series slug, which only Kalshi's API gives, and a series page opens whichever
    event is current rather than this one.
    """
    return _venue_urls().get(str(venue.get("listing_key") or "")) or None


@cache
def question_titles() -> dict[str, str]:
    """Editorial titles by question id: plain questions with a year and no venue shorthand."""
    path = _ASSETS / "question_titles.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _title(claim: dict[str, Any]) -> str:
    return question_titles().get(str(claim.get("id"))) or _clean_title(claim.get("title"))


def _stop_labels(label: Any) -> tuple[str, str, str, bool]:
    """(full label, label beside a date, time-axis label, whether the study names it)."""
    if label in STOP_LABELS:
        return (*STOP_LABELS[label], True)
    text = re.sub(r"\s+", " ", str(label or "")).strip() or "Checked"
    return text[:1].upper() + text[1:], text[:1].lower() + text[1:], "", False


_MIRROR_REASONS = (
    ("Manifold directly references the original market", "links to the {anchor} market"),
    ("The Manifold mirror names this original Kalshi contract", "copies the Kalshi market"),
    ("Manifold explicitly clones the linked Polymarket contract", "copies the Polymarket market"),
    (
        "The Manifold market explicitly adopts the original Polymarket",
        "copies the Polymarket market",
    ),
    ("Manifold explicitly follows the linked Polymarket", "copies the Polymarket market"),
)


def _plain_reason(reason: str, anchor: str) -> str:
    """Why a venue counts as the same question, with the mirror boilerplate in plain words."""
    for prefix, says in _MIRROR_REASONS:
        if reason.startswith(prefix):
            return f"Manifold's question {says.format(anchor=anchor)} and settles the same way."
    return reason


def _audit_links(claim: dict[str, Any]) -> list[dict[str, str]]:
    """Links to the question's search audit pages, when the build wrote them."""
    audit = claim.get("search_audit")
    if not isinstance(audit, dict):
        return []
    links = []
    for channel, label in _AUDIT_LINKS:
        window = audit if channel == "primary" else audit.get(channel)
        if not isinstance(window, dict):
            continue
        page = window.get("page")
        if not page and "before" in window:
            page = audit_filename(str(claim["id"]), channel=channel)
        if page:
            links.append({"href": str(page), "label": label})
    return links


# ---------------------------------------------------------------- tweet consensus inputs


def _logit(p: float) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def _expit(x: float) -> float:
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))


def _kish(weights: list[float]) -> float:
    largest = max(weights, default=0.0)
    if largest <= 0:
        return 0.0
    norm = [w / largest for w in weights]
    squares = sum(w * w for w in norm)
    return sum(norm) ** 2 / squares if squares > 0 else 0.0


def _lean(post: dict[str, Any]) -> float:
    explicit = _prob(post.get("explicit_prob"))
    return 2 * explicit - 1 if explicit is not None else float(post.get("direction") or 0.0)


def _pooled_inputs(
    posts: list[dict[str, Any]], at_ms: int
) -> tuple[float, int, dict[str, tuple[str | None, float]]]:
    """Pool one scored sample as published and return (p, people, {post id: (reason, share)}).

    ``share`` is the post's part of the pooled leaning, so the shares of counted posts sum to 1.
    ``reason`` says in words why a post did not count. Reproduces ``p_tw_noecho`` and
    ``n_authors`` of each scored checkpoint.
    """
    cutoff = at_ms - _EMBARGO_MS
    seen: set[str] = set()
    by_author: dict[str, list[dict[str, Any]]] = {}
    status: dict[str, tuple[str | None, float]] = {}
    min_age: float | None = None
    ordered = sorted(posts, key=lambda row: (_ms(row.get("created_at")) or 0, str(row["tweet_id"])))
    for post in ordered:
        tid = str(post["tweet_id"])
        created = _ms(post.get("created_at")) or 0
        reason = None
        if created > cutoff:
            reason = "Posted less than an hour before this date"
        elif post.get("context_tier") != 1:
            reason = "A reply that needs the post it answers"
        elif post.get("is_echo"):
            reason = "Repeats market odds"
        elif (post.get("rel") or 0) < _MIN_RELEVANCE:
            reason = "Not clearly about this question"
        if reason:
            status[tid] = (reason, 0.0)
            continue
        own, primary = post.get("own_forecast_prob"), post.get("primary_evidence_prob")
        if own is not None or primary is not None:
            act = min(1.0, (own or 0) + _EVIDENCE_WEIGHT * (primary or 0))
        else:
            base = post.get("act_weight")
            if base is None:
                base = 1.0 if post.get("act") in ("own_forecast", "primary_evidence") else 0.0
            act = base * _EVIDENCE_WEIGHT if post.get("act") == "primary_evidence" else base
        evidence = post["rel"] * act * (1 - 0.5 * (post.get("cond") or 0))
        cluster = post.get("copy_cluster_id") or tid
        if evidence <= 0:
            status[tid] = (_ACT_REASONS.get(post.get("act"), "Not a forecast or evidence"), 0.0)
            continue
        if cluster in seen:
            status[tid] = ("A copy of an earlier post", 0.0)
            continue
        age = (at_ms - created) / _DAY_MS
        weight = evidence * 2 ** (-age / _HALF_LIFE_DAYS)
        if weight <= 0:
            status[tid] = ("Too old to count", 0.0)
            continue
        seen.add(cluster)
        explicit = _prob(post.get("explicit_prob"))
        z = (
            max(-4.0, min(4.0, _logit(explicit)))
            if explicit is not None
            else _DIRECTION_SCALE * float(post.get("direction") or 0)
        )
        thread = post.get("conversation_id")
        account = str(post.get("account_id") or tid)
        by_author.setdefault(account, []).append(
            {
                "id": tid,
                "evidence": evidence,
                "weight": weight,
                "z": z,
                "thread": thread,
                "reply": bool(post.get("is_thread_child") or (thread and thread != tid)),
            }
        )
        min_age = age if min_age is None else min(min_age, age)
    if not by_author:
        return 0.5, 0, status
    authors = []
    for account, rows in by_author.items():
        raw = sum(r["evidence"] for r in rows)
        decayed = sum(r["weight"] for r in rows)
        groups: dict[str, list[float]] = {}
        for r in rows:
            totals = groups.setdefault(r["thread"] or f"solo:{account}", [0.0, 0.0])
            totals[0] += r["weight"]
            totals[1] += r["weight"] if r["reply"] else 0.0
        authors.append(
            {
                "account": account,
                "rows": rows,
                "decayed": decayed,
                "use": min(1.0, raw),
                "recency": decayed / raw,
                "z": sum(r["weight"] * r["z"] for r in rows) / decayed,
                "groups": [(k, w / decayed, child > 0.5 * w) for k, (w, child) in groups.items()],
            }
        )
    top = max(a["recency"] for a in authors)
    stale = 2 ** (-(min_age or 0) / _STALE_HALF_LIFE_DAYS)
    members: dict[str, list[float]] = {}
    for a in authors:
        a["base"] = a["use"] * (a["recency"] / top) * stale
        for key, share, _ in a["groups"]:
            members.setdefault(key, []).append(a["base"] * share)
    discount = {}
    for key, values in members.items():
        n = _kish(values) if len(values) > 1 else 1.0
        discount[key] = 1 / (1 + (n - 1) * _RHO_THREAD) if n > 1 else 1.0
    for a in authors:
        vote = 0.0
        for key, share, reply_group in a["groups"]:
            part = a["base"] * share * discount[key]
            if len(members[key]) == 1 and reply_group:
                part *= 1 - 0.5 * _RHO_THREAD
            vote += part
        a["vote"] = vote
    total = sum(a["vote"] for a in authors)
    independent = min(_kish([a["vote"] for a in authors]), total)
    p = 0.5
    if total > 0 and independent > 0:
        lean = sum(a["vote"] * a["z"] for a in authors) / total
        p = _expit(independent / (independent + _K_EFF) * lean)
    for a in authors:
        for r in a["rows"]:
            share = a["vote"] * r["weight"] / a["decayed"] / total if total > 0 else 0.0
            status[r["id"]] = (None, share)
    return p, len(authors), status


# ---------------------------------------------------------------- venue prices for drawing


def _bp(p: float | None) -> int | None:
    return None if p is None else round(p * 10_000)


def _landing(t0: int, t1: int, events: list[int | None], stops: list[int]) -> dict[int, int]:
    """The minutes the reader can land on, each mapped to the moment it stands for.

    These are every whole day since the market opened, the end of the chart, the events on it
    (the outcome becoming clear, the resolution) and the scored dates. Clicks, hovering and the
    arrow keys move the "as of" date between them, so every price the page states at a date is
    an exact as-of price. A scored date is written last so it keeps its own moment.
    """
    marks = {round(day / 60_000): t0 + day for day in range(0, t1 - t0 + 1, _DAY_MS)}
    for at in [t1, *events, *stops]:
        if at is not None and t0 <= at <= t1:
            marks[round((at - t0) / 60_000)] = at
    return marks


def _venue_series(venue: dict[str, Any], t0: int, t1: int, marks: dict[int, int]) -> list[list]:
    """Step points ``[minute, basis points or None]`` from t0 to t1.

    At every minute in ``marks`` the value is the venue's exact as-of price at that mark's
    moment: its last quote at or before then, or None once that quote no longer holds (the
    pipeline's rule, so scored dates equal the price the pipeline scored). Sparse venues keep
    every step, placed on the first whole minute it applies to, so they are exact at any
    minute. Noisy venues are drawn from an even sample between the marks.
    """
    prices = _prices(venue)
    end = round((t1 - t0) / 60_000)

    def first_minute(at: float) -> int:
        return max(0, math.ceil((at - t0) / 60_000))

    inside = [q for q in prices[1] if q[0] <= t1 and q[2] >= t0]
    if len(inside) <= _SERIES_POINTS:
        minutes = {first_minute(q[0]) for q in inside}
        minutes |= {first_minute(q[2] + 1) for q in inside if q[2] < t1}
    else:
        minutes = {round(i * end / _SERIES_POINTS) for i in range(_SERIES_POINTS + 1)}
    values = {m: _bp(_price_at(prices, t0 + m * 60_000)) for m in minutes if 0 <= m <= end}
    for minute, at in marks.items():  # Written last: each mark keeps its own moment's price.
        values[minute] = _bp(_price_at(prices, at))
    series: list[list] = []
    for minute in sorted(values):
        if series and series[-1][1] == values[minute] and minute != end:
            continue
        series.append([minute, values[minute]])
    return series


def _market_marks(
    venues: list[dict[str, Any]], marks: dict[int, int], scored: dict[int, float | None]
) -> list[list]:
    """``[minute, basis points or None]`` at every mark: the market price the pipeline scores.

    That is the mean of the same-rules venues with a quote that still holds, else the anchor
    venue (``study_results``). Scored dates keep the published ``p_market``.
    """
    legs = [_prices(v) for v in venues if v.get("is_exact") and v.get("outcome_consistent", True)]
    anchor = next((_prices(v) for v in venues if v.get("grade") == "anchor"), None)
    return [
        [m, _bp(scored[m]) if m in scored else _bp(_market_at(legs, anchor, at))]
        for m, at in sorted(marks.items())
    ]


# ---------------------------------------------------------------- page data


def _question(claim: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
    y = int(claim["y"])
    t0 = _ms(claim.get("open_ts"))
    checkpoints = sorted(
        (cp for cp in claim.get("checkpoints", []) if _ms(cp.get("t")) is not None),
        key=lambda cp: _ms(cp["t"]),
    )
    ends = [_ms(claim.get(k)) for k in ("resolution_ts", "t_star")]
    stamps = [_ms(cp["t"]) for cp in checkpoints]
    if t0 is None:
        t0 = min(stamps, default=0)
    t1 = max([t for t in ends + stamps if t is not None] + [t0 + _DAY_MS])

    def minute(at: int) -> int:
        return round((at - t0) / 60_000)

    posts: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    stops = []
    for cp, at in zip(checkpoints, stamps, strict=True):
        sample = [p for p in cp.get("tweets") or [] if isinstance(p, dict) and p.get("tweet_id")]
        _, _, status = _pooled_inputs(sample, at)
        rows = []
        for post in sample:
            tid = str(post["tweet_id"])
            if tid not in index:
                index[tid] = len(posts)
                created = _ms(post.get("created_at"))
                posts.append(
                    {
                        "id": tid,
                        "user": post.get("username"),
                        "m": minute(created) if created is not None else None,
                        "text": str(post.get("text") or "").strip(),
                        "parent": (
                            str(post["parent_text"]).strip() if post.get("parent_text") else None
                        ),
                        "c": 0,
                    }
                )
            reason, share = status.get(tid, ("Not scored", 0.0))
            if reason is None:
                posts[index[tid]]["c"] = 1  # Counted on at least one scored date.
            rows.append(
                [
                    index[tid],
                    round(_lean(post), 3),
                    round(share, 4) if reason is None else None,
                    reason,
                ]
            )
        market, consensus = _prob(cp.get("p_market")), _prob(cp.get("p_tw_noecho"))
        label, short, axis, named = _stop_labels(cp.get("label"))
        stops.append(
            {
                "m": minute(at),
                "label": label,
                "short": short,
                "axis": axis,
                "named": named,
                "headline": cp.get("label") == HEADLINE_LABEL,
                "pm": market,
                "pt": consensus,
                "n": int(cp.get("n_authors") or 0),
                "vp": {k: _prob(v) for k, v in (cp.get("venue_p") or {}).items()},
                "closer": _closer(y, market, consensus),
                "withheld": int(cp.get("withheld_posts") or 0),
                "rows": rows,
            }
        )
    venues = claim.get("venues", [])
    clear_at, resolved_at = (_ms(claim.get(k)) for k in ("t_star", "resolution_ts"))
    marks = _landing(t0, t1, [clear_at, resolved_at], stamps)
    scored = {stop["m"]: stop["pm"] for stop in stops}
    anchor = next((v for v in venues if v.get("grade") == "anchor"), None)
    anchor_label = PLATFORMS.get((anchor or {}).get("platform"), "original")
    markets = []
    for venue in venues:
        grade = venue.get("grade")
        platform = venue.get("platform")
        reason = str(venue.get("match_reason") or "") if grade != "anchor" else ""
        markets.append(
            {
                "platform": platform,
                "label": PLATFORMS.get(platform, venue.get("platform_label") or platform),
                "logo": LOGOS.get(platform),
                "url": _venue_url(venue),
                "question": _clean_title(venue.get("question")) or None,
                "exact": bool(venue.get("is_exact")),
                "rules": "same" if grade in ("anchor", "A_exact", "A_invertible") else "similar",
                "reversed": venue.get("polarity") == -1,
                "reason": _plain_reason(reason, anchor_label),
                "outcome": venue.get("outcome"),
                "agrees": venue.get("outcome_consistent", True),
                "volume": _volume(venue),
                "s": _venue_series(venue, t0, t1, marks),
            }
        )
    market_outcome = consensus_outcome = None
    people = None
    if row:
        market_outcome, consensus_outcome = (
            row.get("p_outcome_market"),
            row.get("p_outcome_archive"),
        )
        people = row.get("n_authors")
    return {
        "id": claim.get("id"),
        "title": _title(claim),
        "native": _clean_title(claim.get("title")),
        "domain": claim.get("domain"),
        "dlabel": _domain_label(claim.get("domain", ""), claim.get("domain_label")),
        "platforms": [p for p in PLATFORMS if p in (claim.get("platforms") or [])],
        "outcome": "YES" if y == 1 else "NO",
        "y": y,
        "rank": claim.get("cohort_rank"),
        "condition": claim.get("reviewed_yes_condition") or "",
        "after_release": bool(claim.get("is_clean_post_cutoff")),
        "audit": _audit_links(claim),
        "t0": t0,
        "end": minute(t1),
        "clear": minute(clear_at or t1),
        "resolved": minute(resolved_at or t1),
        "asof": _market_marks(venues, marks, scored),
        "mo": market_outcome,
        "to": consensus_outcome,
        "n": people,
        "closer": _closer(1, market_outcome, consensus_outcome),
        "stops": stops,
        "markets": markets,
        "posts": posts,
    }


def questions_data(payload: dict[str, Any]) -> dict[str, Any]:
    """The JSON the Questions page reads: one record per question plus filter options."""
    payload = with_study_results(payload)
    summary = payload.get("summary") or {}
    synthesis = (payload.get("study_results") or {}).get("synthesis") or {}
    # The synthesis has one row per claim with a priced week-before checkpoint, in claim order.
    rows = iter(synthesis.get("per_question") or [])
    questions = []
    for claim in payload.get("claims", []):
        scored = any(
            cp.get("label") == HEADLINE_LABEL
            and cp.get("p_market") is not None
            and cp.get("p_tw_noecho") is not None
            for cp in claim.get("checkpoints", [])
        )
        row = next(rows, None) if scored else None
        if row is not None and row.get("id") != claim.get("id"):
            raise ValueError(
                f"synthesis row {row.get('id')} does not match claim {claim.get('id')}"
            )
        questions.append(_question(claim, row))
    domains: dict[str, dict[str, Any]] = {}
    for q in questions:
        domains.setdefault(q["domain"], {"key": q["domain"], "label": q["dlabel"], "n": 0})[
            "n"
        ] += 1
    order = list(DOMAIN_LABELS)
    return {
        "scorer": {
            "model": summary.get("jev_model") or "",
            "released": _long_date(summary.get("jev_release_utc")),
            "released_ms": _ms(summary.get("jev_release_utc")),
        },
        "issues": ISSUES_URL,
        "domains": sorted(
            domains.values(),
            key=lambda d: (-d["n"], order.index(d["key"]) if d["key"] in order else len(order)),
        ),
        "venues": [
            {"key": key, "label": label, "n": sum(key in q["platforms"] for q in questions)}
            for key, label in PLATFORMS.items()
        ],
        "outcomes": [
            {"key": key, "label": label, "n": sum(key in ("all", q["outcome"]) for q in questions)}
            for key, label in OUTCOMES
        ],
        "questions": questions,
    }


# ---------------------------------------------------------------- page parts


def _options(data: dict[str, Any]) -> dict[str, str]:
    total = len(data["questions"])
    domain = [f'<option value="all">All topics ({total})</option>'] + [
        f'<option value="{escape(str(d["key"]))}">{escape(d["label"])} ({d["n"]})</option>'
        for d in data["domains"]
    ]
    venue = [f'<option value="all">All venues ({total})</option>'] + [
        f'<option value="{v["key"]}">{v["label"]} ({v["n"]})</option>'
        for v in data["venues"]
        if v["n"]
    ]
    outcome = [
        f'<option value="{o["key"]}">{o["label"]} ({o["n"]})</option>' for o in data["outcomes"]
    ]
    sort = [f'<option value="{key}">{label}</option>' for key, label in SORTS]
    return {
        "__DOMAIN_OPTIONS__": "".join(domain),
        "__VENUE_OPTIONS__": "".join(venue),
        "__OUTCOME_OPTIONS__": "".join(outcome),
        "__SORT_OPTIONS__": "".join(sort),
    }


def _month_day_year(at_ms: int) -> str:
    day = datetime.fromtimestamp(at_ms / 1000, UTC)
    return f"{day:%b} {day.day}, {day.year}"


def _venue_names(q: dict[str, Any]) -> str:
    names = []
    for key in q["platforms"]:
        logo = LOGOS.get(key)
        mark = (
            f'<img class="qr-logo" src="{logo}" alt="" width="14" height="14" loading="lazy" />'
            if logo
            else ""
        )
        names.append(f'<span class="qr-venue">{mark}{escape(PLATFORMS[key])}</span>')
    return "".join(names)


def _row(q: dict[str, Any]) -> str:
    """One list row. The script adds the timeline into ``.qr-spark``."""
    href = "?" + urlencode({"q": q["id"]})
    resolved = _month_day_year(q["t0"] + q["resolved"] * 60_000)
    people = "—" if q["n"] is None else str(q["n"])
    said = (
        ""
        if q["n"] is None
        else " person's post counted"
        if q["n"] == 1
        else " people's posts counted"
    )
    outcome = q["outcome"]
    return (
        f'<li class="qr" data-id="{escape(str(q["id"]))}">'
        f'<a class="qr-link" href="{escape(href)}">'
        f'<span class="qr-text"><span class="qr-title">{escape(q["title"])}</span>'
        f'<span class="qr-meta"><span>{escape(q["dlabel"])}</span>{_venue_names(q)}'
        f"<span>Resolved {resolved}</span></span></span>"
        f'<span class="qr-spark"><span class="qr-out is-{outcome.lower()}">'
        f'<span class="sr-only">Resolved </span>{outcome}</span></span>'
        f'<span class="qr-n">{people}<span class="sr-only">{said}</span></span>'
        "</a></li>"
    )


def _default_order(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Most people posting first, as the script sorts by default."""
    return sorted(
        questions,
        key=lambda q: (-(q["n"] if q["n"] is not None else -1), q["rank"] or 1e9),
    )


@cache
def _explorer_js() -> str:
    return (_ASSETS / "explorer.js").read_text(encoding="utf-8")


def render_questions_parts(payload: dict[str, Any]) -> dict[str, str]:
    """Return the Questions page body, CSS, JS and the JSON its script reads."""
    data = questions_data(payload)
    n = len(data["questions"])
    lede = (
        f"Prediction-market prices next to the tweet consensus for {n} "
        + ("question" if n == 1 else "questions")
        + " that have resolved."
    )
    html = _BODY.replace("__LEDE__", escape(lede)).replace(
        "__ROWS__", "".join(_row(q) for q in _default_order(data["questions"]))
    )
    for key, options in _options(data).items():
        html = html.replace(key, options)
    data_json = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return {
        "html": html,
        "css": QUESTIONS_CSS,
        "js": _explorer_js(),
        "data_json": data_json.replace("</", "<\\/"),
    }


def render_explorer_html(payload: dict[str, Any], *, open_snapshot: dict | None = None) -> str:
    """Render the Questions page as a standalone file for tests and local previews.

    ``open_snapshot`` is accepted for older callers and ignored: open questions have their own
    page.
    """
    del open_snapshot
    parts = render_questions_parts(payload)
    scorer = _scorer_line(payload)
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8" />\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1" />\n'
        '<link rel="icon" href="data:," />\n<title>Questions · Prediction markets</title>\n'
        f"<style>{TOKENS_CSS}\n.page {{ max-width: 1280px; margin: 0 auto; padding: 0 2rem 4rem; }}\n"
        f".page-footer {{ margin-top: 3rem; padding-top: 1rem; border-top: 1px solid var(--rule); "
        f"font-size: var(--fs-xs); color: var(--ink-3); }}\n{parts['css']}</style>\n</head>\n<body>\n"
        f'<main class="page">{parts["html"]}\n<footer class="page-footer">{scorer}</footer></main>\n'
        f'<script type="application/json" id="{DATA_ELEMENT_ID}">{parts["data_json"]}</script>\n'
        '<script src="vendor/d3.min.js"></script>\n<script src="vendor/plot.umd.min.js"></script>\n'
        f"<script>{parts['js']}</script>\n</body>\n</html>\n"
    )


def _scorer_line(payload: dict[str, Any]) -> str:
    """Footer line naming the pinned scorer, for the standalone preview."""
    summary = payload.get("summary") or {}
    model = escape(str(summary.get("jev_model") or "unspecified"))
    release = _long_date(summary.get("jev_release_utc"))
    return f"Posts read by the AI model <code>{model}</code>" + (
        f", released {release}" if release else ""
    )


_BODY = r"""
<div class="qx" id="questions">
  <section class="qx-index" id="qx-index" aria-labelledby="qx-h1">
    <header class="pg-head qx-head">
      <h1 id="qx-h1">Questions</h1>
      <p class="pg-lede">__LEDE__</p>
    </header>
    <form class="qx-filters" id="qx-filters" role="search" aria-label="Find questions">
      <label class="qx-search"><span>Search</span>
        <input type="search" id="qx-search" placeholder="A name, topic or word" autocomplete="off" spellcheck="false" />
      </label>
      <label><span>Topic</span><select id="qx-domain">__DOMAIN_OPTIONS__</select></label>
      <label><span>Venue</span><select id="qx-venue">__VENUE_OPTIONS__</select></label>
      <label><span>Outcome</span><select id="qx-outcome">__OUTCOME_OPTIONS__</select></label>
      <label><span>Sort</span><select id="qx-sort">__SORT_OPTIONS__</select></label>
    </form>
    <div class="qx-list-head">
      <span class="qx-key" aria-hidden="true"><span><i class="k-line k-v1"></i>Polymarket</span><span><i class="k-line k-v2"></i>Kalshi</span><span><i class="k-line k-v3"></i>Manifold</span><span><i class="k-line k-tc"></i>Tweet consensus</span><span><i class="k-line k-tc is-dashed"></i>No post counted</span><span><i class="k-tick"></i>Post that counted</span><span><i class="k-tick is-other"></i>Other post read</span><span><i class="k-hair"></i>A week before the outcome became clear</span><span><i class="k-dia"></i>Outcome</span></span>
      <span class="qx-count" id="qx-count" aria-live="polite"></span>
      <span class="qx-axis" aria-hidden="true">Chance of YES, from opening to outcome</span>
      <span class="qx-people" aria-hidden="true" title="People whose posts counted toward the tweet consensus a week before the outcome became clear">People</span>
    </div>
    <ol class="qx-list" id="qx-list">__ROWS__</ol>
    <p class="qx-empty" id="qx-empty" hidden>No questions match. <button type="button" id="qx-clear">Clear filters</button></p>
  </section>
  <article class="qv" id="qx-view" aria-labelledby="qv-title" hidden></article>
  <p class="sr-only" id="qx-live" aria-live="polite"></p>
</div>
"""


QUESTIONS_CSS = r"""
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.qx { color: var(--ink); }
.qx[data-view="question"] .qx-index { display: none; }
:where(.qx) :where(button, select, input) { font: inherit; }

/* Question list */
.qx-head { padding-bottom: 1.25rem; }
.qx-filters {
  display: grid; grid-template-columns: minmax(14rem, 1.6fr) repeat(4, minmax(0, 1fr)); gap: .75rem;
  margin: 0 0 1.75rem; align-items: end;
}
.qx-filters label { display: grid; gap: .2rem; font-size: var(--fs-xs); color: var(--ink-3); min-width: 0; }
.qx-filters input, .qx-filters select {
  width: 100%; font-size: var(--fs-sm); color: var(--ink); height: 2.25rem; padding: 0 .65rem;
  border: 1px solid var(--rule-strong); border-radius: var(--radius); background: var(--paper);
}
.qx-filters input::placeholder { color: var(--ink-3); }
.qx-filters select { padding-right: .3rem; }
.qx-list-head, .qr-link {
  display: grid; grid-template-columns: minmax(0, 1fr) 292px 4.5rem; column-gap: 2rem; align-items: center;
}
.qx-list-head { align-items: end; padding: 0 .5rem .45rem; border-bottom: 1px solid var(--ink); font-size: var(--fs-xs); line-height: 1.4; color: var(--ink-3); }
.qx-key {
  grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: .35rem 1.15rem; margin-bottom: .9rem;
  color: var(--ink-2);
}
.qx-key > span { display: inline-flex; align-items: center; gap: .4rem; white-space: nowrap; }
.qx-key i { display: inline-block; flex: none; }
.k-line { width: 16px; height: 1.5px; }
.k-v1 { background: var(--venue-1); }
.k-v2 { background: var(--venue-2); }
.k-v3 { background: var(--venue-3); }
.k-tc { height: 2.5px; background: var(--tc); }
.k-tc.is-dashed { background: repeating-linear-gradient(90deg, var(--tc) 0 4px, transparent 4px 6.5px); }
.k-tick { width: 1px; height: 10px; background: var(--tc); }
.k-tick.is-other { height: 6px; background: #D4D4D8; align-self: flex-end; margin-bottom: 4px; }
.k-hair { width: 1px; height: 12px; background: #D4D4D8; }
.k-dia { width: 7px; height: 7px; background: var(--ink); transform: rotate(45deg); margin: 0 1px; }
.qx-count { font-size: var(--fs-sm); font-weight: 600; color: var(--ink); }
.qx-people { text-align: right; }
.qx-list { list-style: none; margin: 0; padding: 0; }
.qr { border-bottom: 1px solid var(--rule); }
.qr-link { padding: .6rem .5rem; color: var(--ink); text-decoration: none; }
.qr-link:hover { background: var(--hover); color: var(--ink); }
.qr-link:focus-visible { outline: 2px solid var(--tc); outline-offset: -2px; }
.qr.is-last .qr-link { background: var(--tint); }
.qr-text { min-width: 0; display: grid; gap: .2rem; }
.qr-title { font-size: 15px; font-weight: 600; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.qr-meta { display: flex; flex-wrap: wrap; align-items: center; column-gap: .55rem; font-size: var(--fs-xs); color: var(--ink-3); }
.qr-meta > span + span::before { content: "·"; margin-right: .55rem; color: var(--ink-3); }
.qr-venue img { margin-right: .25rem; vertical-align: -2px; }
.qr-spark { position: relative; width: 292px; height: 52px; }
.qr-spark .qr-svg { position: absolute; left: 0; top: 0; }
.qr-out { position: absolute; left: 263px; font-size: var(--fs-xs); font-weight: 700; line-height: 14px; letter-spacing: .02em; color: var(--ink); }
.qr-out.is-yes { top: -2px; }
.qr-out.is-no { top: 32px; }
.qr-n { text-align: right; font-size: var(--fs-md); font-weight: 600; color: var(--ink-2); }
.qx-empty { font-size: var(--fs-sm); color: var(--ink-2); padding: 1.25rem .5rem; margin: 0; }
.qx-empty button { color: var(--ink); background: none; border: 0; padding: 0; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }

/* Question view */
.qv { min-width: 0; padding-bottom: 1rem; }
.qv-nav { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: .5rem 1rem; padding: 1.25rem 0 1rem; font-size: var(--fs-sm); }
.qv-nav a, .qv-nav span { display: inline-flex; align-items: center; gap: .2rem; }
.qv-nav a { color: var(--ink-2); text-decoration: none; }
.qv-nav a:hover { color: var(--ink); text-decoration: underline; }
.qv-nav .qv-steps { gap: 1rem; }
.qv-step.is-off { visibility: hidden; }
.qv-pos { color: var(--ink-3); }
.qv-head { margin: 0 0 1.25rem; }
.qv-title-row { max-width: 62rem; text-wrap: balance; }
.qv-head h1 {
  font-family: var(--serif); font-weight: 600; font-size: var(--fs-xl); line-height: 1.2; letter-spacing: -.01em;
  display: inline; margin: 0 .5rem 0 0;
}
.qv-head h1:focus { outline: none; }
.qv-badge {
  display: inline-flex; align-items: center; gap: .45rem; padding: .2rem .7rem .2rem .6rem; white-space: nowrap;
  border: 1.5px solid var(--ink); border-radius: 999px; font-size: var(--fs-sm); font-weight: 700; color: var(--ink);
  vertical-align: .3em; line-height: 1.4;
}
.qv-meta { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .6rem; margin: .65rem 0 0; font-size: var(--fs-sm); color: var(--ink-3); }
.qv-sep { color: var(--ink-3); }
.qv-meta-venue { display: inline-flex; align-items: center; }
.qv-meta-venue .qv-logo { margin-right: .3rem; }
.qv-meta a { color: var(--ink-2); }
.qv-rules-toggle {
  display: inline-flex; align-items: center; gap: .15rem; padding: 0; border: 0; background: none; cursor: pointer;
  color: var(--ink-2); text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 1px;
}
.qv-rules-toggle svg { transition: transform .15s ease-out; }
.qv-rules-toggle[aria-expanded="true"] svg { transform: rotate(90deg); }
.qv-rules { margin: .75rem 0 0; padding: .8rem 1rem; background: var(--tint); border-radius: var(--radius); max-width: 78ch; }
.qv-rules p { margin: 0; font-size: var(--fs-sm); color: var(--ink-2); }
.qv-rules strong { color: var(--ink); font-weight: 600; }

.qv-readout {
  display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 2rem; padding: .7rem 0; margin: 0 0 .25rem;
  border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); font-size: var(--fs-sm); color: var(--ink-2);
}
.qv-asof { display: inline-flex; align-items: center; border: 1px solid var(--rule-strong); border-radius: var(--radius); background: var(--paper); }
.qv-asof-step { display: grid; place-items: center; width: 2rem; height: 2rem; padding: 0; border: 0; background: none; color: var(--ink-2); cursor: pointer; border-radius: var(--radius); }
.qv-asof-step:hover:not(:disabled) { background: var(--hover); color: var(--ink); }
.qv-asof-step:disabled { color: var(--rule-strong); cursor: default; }
.qv-asof-date { min-width: 15.5rem; padding: 0 .4rem; text-align: center; color: var(--ink-3); white-space: nowrap; }
.qv-asof-date strong { color: var(--ink); font-weight: 600; }
.qv-read { display: inline-flex; align-items: baseline; gap: .3rem; white-space: nowrap; }
.qv-read strong { font-size: var(--fs-lg); font-weight: 700; color: var(--ink); line-height: 1.2; }
.qv-read.is-tc, .qv-read.is-tc strong { color: var(--tc); }
.qv-read-sub { font-size: var(--fs-xs); }
.qv-read.is-out { align-items: center; gap: .4rem; color: var(--ink); }
.qv-read.is-out strong { font-size: var(--fs-md); }

.qv-chart { position: relative; margin: .5rem 0 2.5rem; border-radius: var(--radius); }
.qv-chart:focus-visible { outline: 2px solid var(--tc); outline-offset: 4px; }
.qv-chart svg { display: block; overflow: visible; font-family: var(--sans); }
.qv-chart text { font-family: var(--sans); }
.qv-main svg { cursor: crosshair; touch-action: pan-y; }
.qv-ov .qv-future { fill: var(--paper); fill-opacity: .72; pointer-events: none; }
.qv-ov .qv-cross { stroke: var(--ink); stroke-width: 1; pointer-events: none; }
.qv-ov text, .qv-ev text, .qv-lane-note { font-size: var(--fs-xs); paint-order: stroke; stroke: var(--paper); stroke-width: 4px; stroke-linejoin: round; pointer-events: none; }
.qv-ev text { fill: var(--ink-3); }
.qv-ov .qv-date { font-weight: 600; fill: var(--ink); }
.qv-ov .qv-end { stroke: var(--ink); stroke-width: 2.5; stroke-linecap: round; }
.qv-guides path { fill: none; stroke-width: 1; }
.qv-label .qv-label-name { font-weight: 600; }
.qv-label .qv-label-value { font-size: var(--fs-sm); font-weight: 700; }
.qv-label.is-out .qv-label-name { font-size: var(--fs-sm); font-weight: 700; }
.qv-lane-note { fill: var(--ink-3); }
.qv-lane-dot { cursor: pointer; }
.qv-lane-dot.is-hl { stroke: var(--ink) !important; stroke-width: 2px !important; }
.qv-events { position: relative; height: 46px; }
.qv-events-label { position: absolute; left: 0; top: 0; width: calc(var(--qv-left, 76px) - 10px); text-align: right; font-size: var(--fs-xs); font-weight: 600; line-height: 14px; color: var(--ink-2); }
.qv-stop {
  position: absolute; top: -2px; transform: translateX(-50%); display: flex; flex-direction: column; align-items: center; gap: 3px;
  padding: 2px 3px; border: 0; background: none; cursor: pointer; font-size: var(--fs-xs); line-height: 14px; color: var(--ink-3);
}
.qv-stop i { width: 10px; height: 10px; border-radius: 50%; border: 1.5px solid var(--tc); background: var(--paper); }
.qv-stop.is-current i { background: var(--tc-tint); }
.qv-stop[aria-pressed="true"] i { background: var(--tc); }
.qv-stop span { white-space: nowrap; }
.qv-stop.is-row2 span { margin-top: 14px; }
.qv-stop.is-headline span { color: var(--ink); font-weight: 600; }
.qv-stop:hover span, .qv-stop:hover { color: var(--ink); }
.qv-stop:hover i { border-width: 2px; }
.qv-stop:focus-visible { outline: 2px solid var(--tc); outline-offset: 0; border-radius: 4px; }
.qv-flag {
  position: absolute; top: -1px; display: inline-flex; align-items: flex-start; gap: .3rem; max-width: 160px;
  font-size: var(--fs-xs); line-height: 1.3; color: var(--flag); cursor: help;
}
.qv-flag svg { flex: none; margin-top: 2px; }
.qv-tip {
  position: absolute; z-index: 2; pointer-events: none; max-width: 280px; padding: .45rem .6rem;
  background: var(--paper); border: 1px solid var(--rule-strong); border-radius: var(--radius);
  box-shadow: 0 4px 14px rgb(24 24 27 / .12); font-size: var(--fs-xs); line-height: 1.45; color: var(--ink-2);
}
.qv-tip strong { color: var(--ink); font-weight: 600; }

.qv-section { margin: 0 0 2.5rem; }
.qv-section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem 1rem; margin-bottom: .6rem; }
.qv-section-head h2 { font-family: var(--sans); font-size: var(--fs-md); font-weight: 700; line-height: 1.35; margin: 0; }
.qv-section-tools { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem 1.25rem; font-size: var(--fs-sm); }
.qv-audit { color: var(--ink-2); }
.qv-table { width: 100%; border-collapse: collapse; font-size: var(--fs-sm); }
.qv-table th { text-align: left; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-3); padding: .4rem .9rem .4rem 0; border-bottom: 1px solid var(--ink); white-space: nowrap; }
.qv-table td { padding: .6rem .9rem .6rem 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
.qv-table .num { text-align: right; white-space: nowrap; }
.qv-table th:last-child, .qv-table td:last-child { padding-right: 0; }
.qv-plain { color: var(--ink-2); }
.qv-venue-cell { white-space: nowrap; }
.qv-venue { display: inline-flex; align-items: center; gap: .45rem; font-weight: 600; }
.qv-venue a { color: inherit; }
.qv-logo { display: block; flex: none; }
.qv-glyph { flex: none; }
.qv-native { color: var(--ink-2); max-width: 40ch; }
.qv-rules-cell { color: var(--ink-2); }
.qv-price { display: inline-flex; align-items: center; justify-content: flex-end; gap: .4rem; font-weight: 600; color: var(--ink); }
.qv-venues tr.is-tc td, .qv-venues tr.is-tc .qv-price { color: var(--tc); }
.qv-table details summary { cursor: pointer; }
.qv-table details p { margin: .35rem 0 0; font-size: var(--fs-xs); color: var(--ink-2); max-width: 46ch; white-space: normal; }
.qv-seg { display: inline-flex; border: 1px solid var(--rule-strong); border-radius: var(--radius); overflow: hidden; }
.qv-seg button { padding: .3rem .7rem; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); background: var(--paper); border: 0; cursor: pointer; }
.qv-seg button + button { border-left: 1px solid var(--rule-strong); }
.qv-seg button[aria-pressed="true"] { background: var(--ink); color: var(--paper); }
.qv-posts tr.is-hl td { background: var(--tc-tint); }
.qv-posts .pt-date { white-space: nowrap; color: var(--ink-2); width: 7.5rem; }
.qv-posts .pt-user { white-space: nowrap; max-width: 11rem; overflow: hidden; text-overflow: ellipsis; }
.qv-bar { display: inline-flex; align-items: center; gap: .4rem; white-space: nowrap; }
.qv-bar i { display: inline-block; height: 6px; border-radius: 3px; background: var(--ink-3); }
.qv-bar.is-weight i { background: var(--tc); }
.qv-bar b { font-weight: 600; min-width: 2.2rem; }
.pt-reason { display: block; font-size: var(--fs-xs); color: var(--ink-2); min-width: 9rem; max-width: 12rem; }
.pt-text p { margin: 0; max-width: 62ch; white-space: pre-line; overflow-wrap: anywhere; }
.pt-text .is-clamped { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.pt-text .pt-parent { font-size: var(--fs-xs); color: var(--ink-3); margin-bottom: .3rem; }
.pt-actions { display: flex; gap: 1rem; margin-top: .25rem; font-size: var(--fs-xs); min-height: 1.2em; }
.pt-actions a { color: var(--ink-3); }
.pt-report { opacity: 0; transition: opacity .15s ease-out; }
.qv-posts tr:hover .pt-report, .qv-posts tr:focus-within .pt-report { opacity: 1; }
@media (hover: none) { .pt-report { opacity: 1; } }
.qv-more { padding: 0; border: 0; background: none; color: var(--ink-2); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; font-size: var(--fs-xs); }
.qv-empty-note { font-size: var(--fs-sm); color: var(--ink-2); margin: .5rem 0 0; }

@media (max-width: 900px) {
  .qx-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .qx-filters .qx-search { grid-column: 1 / -1; }
  .qx-list-head, .qr-link { grid-template-columns: minmax(0, 1fr) 3rem; column-gap: 1rem; }
  .qx-axis { display: none; }
  .qr-spark { grid-column: 1; grid-row: 2; margin-top: .4rem; }
  .qr-n { grid-column: 2; grid-row: 1; }
  .qv-asof-date { min-width: 0; }
  .qv-table { display: block; overflow-x: auto; }
  .qv-table td.pt-text { min-width: 18rem; }
  .qv-table td.qv-native { min-width: 12rem; }
}
"""
