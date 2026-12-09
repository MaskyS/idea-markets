"""Render the Questions page: the question list and the view of one question.

``render_questions_parts(payload)`` returns ``{"html", "css", "js", "data_json"}``. The shell
places ``data_json`` in ``<script type="application/json" id="questions-data">``, loads
``vendor/d3.min.js`` and ``vendor/plot.umd.min.js``, then runs ``js``.
``render_explorer_html`` wraps the same parts in a bare page for tests and local previews.

Every figure the page states comes from the pipeline: the study synthesis for the list, and each
scored checkpoint for the question view. This module only reshapes those figures, works out
each post's share of the tweet consensus with the published settings, and samples venue prices
for drawing. The browser never recomputes a published number.
"""

from __future__ import annotations

import json
import math
import re
from bisect import bisect_right
from datetime import UTC, datetime
from functools import cache
from html import escape
from pathlib import Path
from typing import Any

from idea_markets.report.study_results import TIE_EPS, with_study_results
from idea_markets.report.tokens import TOKENS_CSS

__all__ = [
    "DATA_ELEMENT_ID",
    "QUESTIONS_CSS",
    "questions_data",
    "render_explorer_html",
    "render_questions_parts",
]

DATA_ELEMENT_ID = "questions-data"
ISSUES_URL = "https://github.com/MaskyS/idea-markets/issues/new"
_ASSETS = Path(__file__).with_name("assets")

PLATFORMS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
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
STOP_LABELS = {
    "25% life": "25% of the market's life",
    "50% life": "50% of the market's life",
    "75% life": "75% of the market's life",
    "90% life": "90% of the market's life",
    "T-7d": "A week before the outcome became clear",
}
SORTS = (
    ("discussed", "Most discussed"),
    ("gap", "Biggest gap"),
    ("tc", "Tweet consensus closer first"),
    ("market", "Market closer first"),
    ("resolved", "Resolution date, newest first"),
    ("az", "A–Z"),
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
# Venues with more quotes than this are sampled on an even grid for drawing.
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
    """The venue's own market page. Never an API record."""
    key = str(venue.get("listing_key") or "")
    known = _venue_urls().get(key)
    if known:
        return known
    platform, _, native = key.partition(":")
    if platform == "kalshi" and native:
        return f"https://kalshi.com/markets/{native.split('-')[0].lower()}"
    return None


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


def _venue_series(venue: dict[str, Any], t0: int, t1: int, stops: list[int]) -> list[list]:
    """Step points ``[minute, basis points or None]`` from t0 to t1.

    Values at the scored dates equal the as-of price the pipeline scored. Noisy venues are
    sampled on an even grid so the line stays readable; sparse venues keep every step.
    """
    quotes = venue.get("quotes")
    if not isinstance(quotes, list):
        points = [(_ms(pt.get("t")), _prob(pt.get("p"))) for pt in venue.get("curve") or []]
        quotes = [[at, p, math.inf] for at, p in points if at is not None and p is not None]
    quotes = sorted(quotes, key=lambda q: q[0])
    starts = [q[0] for q in quotes]

    def as_of(at: int) -> float | None:
        i = bisect_right(starts, at)
        if not i:
            return None
        _, p, expiry = quotes[i - 1]
        return p if at <= expiry else None

    inside = [q for q in quotes if q[0] <= t1 and q[2] >= t0]
    if len(inside) <= _SERIES_POINTS:
        times = {max(t0, int(q[0])) for q in inside}
        times |= {int(q[2]) + 1 for q in inside if q[2] < t1}
    else:
        step = (t1 - t0) / _SERIES_POINTS
        times = {t0 + round(i * step) for i in range(_SERIES_POINTS + 1)}
    values: dict[int, int | None] = {}
    for at in sorted((times | {t0, t1}) - set(stops)):
        if t0 <= at <= t1:
            p = as_of(at)
            values[round((at - t0) / 60_000)] = None if p is None else round(p * 10_000)
    for at in stops:  # Written last so a scored date keeps its exact price.
        p = as_of(at)
        values[round((at - t0) / 60_000)] = None if p is None else round(p * 10_000)
    series: list[list] = []
    stop_minutes = {round((at - t0) / 60_000) for at in stops}
    for minute in sorted(values):
        if series and series[-1][1] == values[minute] and minute not in stop_minutes:
            continue
        series.append([minute, values[minute]])
    return series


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
                    }
                )
            reason, share = status.get(tid, ("Not scored", 0.0))
            rows.append(
                [
                    index[tid],
                    round(_lean(post), 3),
                    round(share, 4) if reason is None else None,
                    reason,
                ]
            )
        market, consensus = _prob(cp.get("p_market")), _prob(cp.get("p_tw_noecho"))
        stops.append(
            {
                "m": minute(at),
                "label": STOP_LABELS.get(cp.get("label"), str(cp.get("label") or "")),
                "headline": cp.get("label") == "T-7d",
                "pm": market,
                "pt": consensus,
                "n": int(cp.get("n_authors") or 0),
                "vp": {k: _prob(v) for k, v in (cp.get("venue_p") or {}).items()},
                "closer": _closer(y, market, consensus),
                "withheld": int(cp.get("withheld_posts") or 0),
                "rows": rows,
            }
        )
    markets = []
    for venue in claim.get("venues", []):
        grade = venue.get("grade")
        platform = venue.get("platform")
        markets.append(
            {
                "platform": platform,
                "label": PLATFORMS.get(platform, venue.get("platform_label") or platform),
                "url": _venue_url(venue),
                "question": venue.get("question"),
                "exact": bool(venue.get("is_exact")),
                "rules": "same" if grade in ("anchor", "A_exact", "A_invertible") else "similar",
                "reversed": venue.get("polarity") == -1,
                "reason": venue.get("match_reason") if grade != "anchor" else "",
                "outcome": venue.get("outcome"),
                "agrees": venue.get("outcome_consistent", True),
                "volume": _volume(venue),
                "s": _venue_series(venue, t0, t1, stamps),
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
        "title": _clean_title(claim.get("title")),
        "domain": claim.get("domain"),
        "dlabel": _domain_label(claim.get("domain", ""), claim.get("domain_label")),
        "platforms": [p for p in PLATFORMS if p in (claim.get("platforms") or [])],
        "outcome": "YES" if y == 1 else "NO",
        "y": y,
        "rank": claim.get("cohort_rank"),
        "condition": claim.get("reviewed_yes_condition") or "",
        "after_release": bool(claim.get("is_clean_post_cutoff")),
        "t0": t0,
        "end": minute(t1),
        "clear": minute(_ms(claim.get("t_star")) or t1),
        "resolved": minute(_ms(claim.get("resolution_ts")) or t1),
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
            cp.get("label") == "T-7d"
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
        "questions": questions,
    }


# ---------------------------------------------------------------- page parts


def _options(data: dict[str, Any]) -> tuple[str, str, str]:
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
    sort = [f'<option value="{key}">{label}</option>' for key, label in SORTS]
    return "".join(domain), "".join(venue), "".join(sort)


@cache
def _explorer_js() -> str:
    return (_ASSETS / "explorer.js").read_text(encoding="utf-8")


def render_questions_parts(payload: dict[str, Any]) -> dict[str, str]:
    """Return the Questions page body, CSS, JS and the JSON its script reads."""
    data = questions_data(payload)
    n = len(data["questions"])
    domain, venue, sort = _options(data)
    lede = (
        f"Prediction-market prices next to the tweet consensus for {n} "
        + ("question" if n == 1 else "questions")
        + " that have resolved."
    )
    html = (
        _BODY.replace("__LEDE__", escape(lede))
        .replace("__DOMAIN_OPTIONS__", domain)
        .replace("__VENUE_OPTIONS__", venue)
        .replace("__SORT_OPTIONS__", sort)
    )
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
        '<link rel="icon" href="data:," />\n<title>Resolved questions · Prediction markets</title>\n'
        f"<style>{TOKENS_CSS}\n.page {{ max-width: 1440px; margin: 0 auto; padding: 1.5rem 1.75rem 4rem; }}\n"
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
    return f"Posts scored by <code>{model}</code>" + (f", released {release}" if release else "")


_BODY = r"""
<div class="qx" id="questions">
  <header class="qx-head">
    <h1>Resolved questions</h1>
    <p class="qx-lede">__LEDE__</p>
  </header>
  <div class="qx-body">
    <aside class="qx-rail" aria-label="Question list">
      <div class="qx-filters">
        <label class="qx-search">
          <span class="sr-only">Search questions</span>
          <input type="search" id="qx-search" placeholder="Search questions" autocomplete="off" spellcheck="false" />
        </label>
        <div class="qx-selects">
          <label><span>Topic</span><select id="qx-domain">__DOMAIN_OPTIONS__</select></label>
          <label><span>Venue</span><select id="qx-venue">__VENUE_OPTIONS__</select></label>
          <label><span>Sort</span><select id="qx-sort">__SORT_OPTIONS__</select></label>
        </div>
      </div>
      <div class="qx-list-head">
        <span class="qx-head-text">
          <span class="qx-count" id="qx-count" aria-live="polite"></span>
          <span class="qx-axis-note">Chance each gave to what actually happened, a week before it became clear</span>
        </span>
        <span class="qx-axis" aria-hidden="true">
          <span class="qx-key"><span class="qx-dot is-market"></span>Market</span>
          <span class="qx-key"><span class="qx-dot is-tc"></span>Tweet consensus</span>
          <span class="qx-ticks"><span>0%</span><span>50%</span><span>100%</span></span>
        </span>
        <span class="qx-people" aria-hidden="true">People counted</span>
      </div>
      <ol class="qx-list" id="qx-list" role="listbox" aria-label="Questions"></ol>
      <p class="qx-empty" id="qx-empty" hidden>No questions match. <button type="button" id="qx-clear">Clear filters</button></p>
    </aside>
    <article class="qv" id="qx-view" aria-labelledby="qv-title"></article>
  </div>
</div>
"""


QUESTIONS_CSS = r"""
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.qx { color: var(--ink); }
.qx-head { max-width: 72ch; margin: 0 0 1.5rem; }
.qx-head h1 { font-family: var(--serif); font-weight: 600; font-size: var(--fs-xl); line-height: 1.2; letter-spacing: -.01em; margin: 0 0 .4rem; }
.qx-lede { margin: 0; color: var(--ink-2); }
.qx-body { display: grid; grid-template-columns: minmax(380px, 460px) minmax(0, 1fr); gap: 2.5rem; align-items: start; }

/* Question list */
.qx-rail { position: sticky; top: 1rem; display: flex; flex-direction: column; max-height: calc(100vh - 2rem); min-height: 420px; }
.qx-filters { display: grid; gap: .5rem; padding-bottom: .75rem; }
.qx-search input {
  width: 100%; font: inherit; font-size: var(--fs-sm); color: var(--ink); padding: .5rem .75rem;
  border: 1px solid var(--rule-strong); border-radius: var(--radius); background: var(--paper);
}
.qx-search input::placeholder { color: var(--ink-3); }
.qx-selects { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .5rem; }
.qx-selects label { display: grid; gap: .15rem; font-size: var(--fs-xs); color: var(--ink-3); }
.qx-selects select {
  width: 100%; font: inherit; font-size: var(--fs-sm); color: var(--ink); padding: .35rem .4rem;
  border: 1px solid var(--rule-strong); border-radius: var(--radius); background: var(--paper);
}
.qx-list-head {
  display: grid; grid-template-columns: minmax(0, 1fr) 112px 3rem; column-gap: .75rem; align-items: end;
  padding: .5rem .5rem .4rem; border-bottom: 1px solid var(--ink); font-size: var(--fs-xs); line-height: 1.4; color: var(--ink-3);
}
.qx-head-text { display: grid; gap: .25rem; max-width: 26ch; }
.qx-count { font-size: var(--fs-sm); font-weight: 600; color: var(--ink); }
.qx-axis { display: grid; gap: .1rem; }
.qx-key { display: flex; align-items: center; gap: .35rem; color: var(--ink-2); white-space: nowrap; }
.qx-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; flex: none; }
.qx-dot.is-market { background: var(--market); }
.qx-dot.is-tc { background: var(--tc); }
.qx-ticks { display: flex; justify-content: space-between; margin-top: .2rem; }
.qx-people { text-align: right; }
.qx-list { position: relative; list-style: none; margin: 0; padding: 0; overflow-y: auto; flex: 1 1 auto; min-height: 0; overscroll-behavior: contain; }
.qr {
  display: grid; grid-template-columns: minmax(0, 1fr) 112px 3rem; column-gap: .75rem; align-items: center;
  padding: .45rem .5rem; border-bottom: 1px solid var(--rule); cursor: pointer;
}
.qr:hover { background: var(--hover); }
.qr[aria-selected="true"] { background: var(--tc-tint); }
.qr:focus-visible { outline: 2px solid var(--tc); outline-offset: -2px; }
.qr-text { min-width: 0; display: grid; }
.qr-title { font-size: var(--fs-sm); font-weight: 600; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.qr-meta { font-size: var(--fs-xs); color: var(--ink-3); }
.qr-strip { width: 112px; height: 16px; display: block; }
.qr-n { text-align: right; font-size: var(--fs-sm); color: var(--ink-2); }
.qx-empty { font-size: var(--fs-sm); color: var(--ink-2); padding: 1rem .5rem; margin: 0; }
.qx-empty button, .qv-seg button, .qv-more, .qv-stops button { font: inherit; }
.qx-empty button { color: var(--ink); background: none; border: 0; padding: 0; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }

/* Question view */
.qv { min-width: 0; }
.qv h2 { font-family: var(--sans); font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0; max-width: 60ch; }
.qv h2:focus { outline: none; }
.qv h3 { font-size: var(--fs-md); font-weight: 700; line-height: 1.35; margin: 0; }
.qv-meta { margin: .3rem 0 1rem; font-size: var(--fs-sm); color: var(--ink-3); }
.qv-res { margin: 0 0 1.5rem; padding: 1rem 1.25rem; background: var(--tint); border-radius: var(--radius); display: grid; gap: .75rem; }
.qv-res dl { margin: 0; display: grid; grid-template-columns: repeat(4, minmax(0, auto)); gap: .25rem 2rem; justify-content: start; }
.qv-res dt { font-size: var(--fs-xs); color: var(--ink-3); }
.qv-res dd { margin: 0; font-size: var(--fs-sm); }
.qv-res .qv-rule { margin: 0; font-size: var(--fs-sm); max-width: 75ch; }
.qv-res .qv-rule strong { font-weight: 600; }
.qv-res code { font-family: var(--mono); font-size: var(--fs-xs); }
.qv-res .qv-note { margin: 0; font-size: var(--fs-xs); color: var(--ink-2); max-width: 90ch; }
.qv-sentence { font-size: var(--fs-md); line-height: 1.5; margin: 0 0 .75rem; max-width: 75ch; min-height: 3em; }
.qv-sentence strong { font-weight: 700; }
.qv-sentence .is-tc { color: var(--tc); }

.qv-chart { position: relative; margin: 0 0 .5rem; border-radius: var(--radius); }
.qv-chart:focus-visible { outline: 2px solid var(--tc); outline-offset: 4px; }
.qv-chart svg { display: block; overflow: visible; font-family: var(--sans); }
.qv-chart text { font-family: var(--sans); }
.qv-main svg { cursor: crosshair; touch-action: pan-y; }
.qv-ov .qv-future { fill: var(--paper); fill-opacity: .72; pointer-events: none; }
.qv-ov .qv-cross { stroke: var(--ink); stroke-width: 1; pointer-events: none; }
.qv-ov text { font-size: var(--fs-xs); paint-order: stroke; stroke: var(--paper); stroke-width: 4px; stroke-linejoin: round; pointer-events: none; }
.qv-ov .qv-date { font-weight: 600; fill: var(--ink); }
.qv-ov .qv-label { font-weight: 600; fill: var(--ink-2); }
.qv-ov .qv-label.is-tc { fill: var(--tc); }
.qv-lane-dot { cursor: pointer; }
.qv-lane-dot.is-hl { stroke: var(--ink) !important; stroke-width: 2px !important; }
.qv-tip {
  position: absolute; z-index: 2; pointer-events: none; max-width: 280px; padding: .45rem .6rem;
  background: var(--paper); border: 1px solid var(--rule-strong); border-radius: var(--radius);
  box-shadow: 0 4px 14px rgb(24 24 27 / .12); font-size: var(--fs-xs); line-height: 1.45; color: var(--ink-2);
}
.qv-tip strong { color: var(--ink); font-weight: 600; }

.qv-stops { margin: 1rem 0 2rem; }
.qv-stops h3 { margin-bottom: .15rem; }
.qv-stops .qv-sub { margin: 0 0 .6rem; font-size: var(--fs-xs); color: var(--ink-3); }
.qv-stop-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: .5rem; }
.qv-stops button {
  display: grid; gap: .2rem; text-align: left; padding: .55rem .65rem .6rem; color: var(--ink);
  background: var(--paper); border: 1px solid var(--rule); border-radius: var(--radius); cursor: pointer;
}
.qv-stops button:hover { border-color: var(--rule-strong); }
.qv-stops button[aria-pressed="true"] { border-color: var(--tc); background: var(--tc-tint); }
.qv-stops button.is-current:not([aria-pressed="true"]) { border-color: var(--rule-strong); }
.qs-date { font-size: var(--fs-sm); font-weight: 600; }
.qs-label { font-size: var(--fs-xs); color: var(--ink-3); min-height: 2.6em; }
.qs-strip { width: 100%; height: 14px; display: block; }
.qs-vals { display: grid; font-size: var(--fs-xs); color: var(--ink-2); }
.qs-vals .is-tc { color: var(--tc); }

.qv-section { margin: 0 0 2rem; }
.qv-section-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: .5rem 1rem; margin-bottom: .5rem; }
.qv-table { width: 100%; border-collapse: collapse; font-size: var(--fs-sm); }
.qv-table th { text-align: left; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-3); padding: .4rem .6rem .4rem 0; border-bottom: 1px solid var(--ink); white-space: nowrap; }
.qv-table td { padding: .55rem .6rem .55rem 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
.qv-table .num { text-align: right; white-space: nowrap; }
.qv-table tr.is-tc td { color: var(--tc); }
.qv-table tr.is-tc td.qv-plain { color: var(--ink-2); }
.qv-venue { display: inline-flex; align-items: center; gap: .4rem; font-weight: 600; white-space: nowrap; }
.qv-venue svg { flex: none; }
.qv-table details summary { cursor: pointer; color: var(--ink-2); }
.qv-table details p { margin: .35rem 0 0; font-size: var(--fs-xs); color: var(--ink-2); max-width: 60ch; }
.qv-seg { display: inline-flex; border: 1px solid var(--rule-strong); border-radius: var(--radius); overflow: hidden; }
.qv-seg button { padding: .3rem .7rem; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); background: var(--paper); border: 0; cursor: pointer; }
.qv-seg button + button { border-left: 1px solid var(--rule-strong); }
.qv-seg button[aria-pressed="true"] { background: var(--ink); color: var(--paper); }
.qv-posts td { font-size: var(--fs-sm); }
.qv-posts tr.is-hl td { background: var(--tc-tint); }
.qv-posts .pt-date { white-space: nowrap; color: var(--ink-2); width: 7.5rem; }
.qv-posts .pt-user { white-space: nowrap; max-width: 11rem; overflow: hidden; text-overflow: ellipsis; }
.qv-bar { display: inline-flex; align-items: center; gap: .4rem; white-space: nowrap; }
.qv-bar i { display: inline-block; height: 6px; border-radius: 3px; background: var(--ink-3); }
.qv-bar.is-weight i { background: var(--tc); }
.qv-bar b { font-weight: 600; min-width: 2.2rem; }
.pt-reason { display: block; font-size: var(--fs-xs); color: var(--ink-2); min-width: 9rem; max-width: 12rem; }
.pt-text p { margin: 0; max-width: 70ch; white-space: pre-line; overflow-wrap: anywhere; }
.pt-text .is-clamped { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.pt-text .pt-parent { font-size: var(--fs-xs); color: var(--ink-3); margin-bottom: .3rem; }
.pt-actions { display: flex; gap: 1rem; margin-top: .25rem; font-size: var(--fs-xs); }
.pt-actions a { color: var(--ink-3); }
.qv-more { padding: 0; border: 0; background: none; color: var(--ink-2); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; font-size: var(--fs-xs); }
.qv-empty-note { font-size: var(--fs-sm); color: var(--ink-2); margin: .5rem 0 0; }

@media (max-width: 900px) {
  .qx-body { grid-template-columns: minmax(0, 1fr); gap: 1.5rem; }
  .qx-rail { position: static; max-height: none; min-height: 0; }
  .qx-list { max-height: 60vh; }
  .qv-res dl { grid-template-columns: minmax(0, 1fr); }
  .qv-table { display: block; overflow-x: auto; }
}
"""
