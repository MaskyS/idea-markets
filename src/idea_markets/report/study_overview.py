"""Study page body: accuracy over each market's life, every question at a glance, then the
week-before comparison and its breakdowns.

``render_study_overview`` returns the body as escaped HTML. Its text comes from the pipeline's
``study_results`` blocks and the run's ``summary``; the charts are drawn by ``HERO_JS``
(``assets/study.js``) with Observable Plot, from the ``<script type="application/json"
id="study-data">`` element the page shell embeds (``{"study_results": ..., "summary": ...}``).
A block the pipeline did not supply leaves its section out. Public names: ``OVERVIEW_CSS``,
``HERO_JS``, ``render_study_overview`` and ``study_date``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from idea_markets.report.study_results import DOMAIN_LABELS

__all__ = ["HERO_JS", "OVERVIEW_CSS", "render_study_overview", "study_date"]

VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
VENUE_ORDER = ("polymarket", "kalshi", "manifold")
# Labels on the timeline take about this share of its width; closer ones move down a lane.
TIMELINE_LABEL_SHARE = 24.0


# ---------------------------------------------------------------- value hygiene


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not (math.isfinite(value) and value.is_integer()):
        return None
    return int(value) if value >= 0 else None


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    return v if math.isfinite(v) else None


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        day = datetime.fromisoformat(value)
    except ValueError:
        return None
    return day.astimezone(UTC) if day.tzinfo else day.replace(tzinfo=UTC)


# ---------------------------------------------------------------- formatting


def _q(n: int) -> str:
    return f"{n} question" if n == 1 else f"{n} questions"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _whole_pct(p: float) -> str:
    return f"{round(p * 100)}%"


def study_date(value: Any) -> str:
    day = _when(value)
    return f"{day:%B} {day.day}, {day.year}" if day else ""


def _href(qid: Any) -> str:
    return "questions.html?q=" + quote(str(qid), safe="")


def _section(key: str, title: str, body: str, *, intro: str = "", sub: str = "") -> str:
    return (
        f'<section class="so-section" id="so-{key}" aria-labelledby="so-{key}-h">'
        f'<h2 id="so-{key}-h">{title}</h2>'
        + (f'<p class="so-sub">{sub}</p>' if sub else "")
        + (f'<p class="so-intro">{intro}</p>' if intro else "")
        + body
        + "</section>"
    )


def _figure(key: str, title: str, sub: str, body: str) -> str:
    return (
        f'<div class="so-figure" id="so-{key}"><h3 id="so-{key}-h">{title}</h3>'
        + (f'<p class="so-sub">{sub}</p>' if sub else "")
        + body
        + "</div>"
    )


# ---------------------------------------------------------------- clocks


def _clock(row: Mapping[str, Any]) -> str | None:
    """The clock a scored date runs on: a share of the market's life, or days before."""
    clock = row.get("clock")
    if clock in ("life", "days"):
        return clock
    label = str(row.get("label") or "")
    if label.endswith("% life"):
        return "life"
    if label.startswith("T-") and label.endswith("d"):
        return "days"
    return None


def _life_share(row: Mapping[str, Any]) -> float | None:
    share = _num(row.get("life_share"))
    if share is not None:
        return share
    try:
        return float(str(row.get("label")).removesuffix("% life")) / 100
    except ValueError:
        return None


def _paired_rows(res: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        r
        for r in (res.get("by_checkpoint") or [])
        if isinstance(r, Mapping)
        and _num(r.get("market_mean_p_outcome")) is not None
        and _num(r.get("archive_mean_p_outcome")) is not None
    ]


def _life_rows(res: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = [r for r in _paired_rows(res) if _clock(r) == "life" and _life_share(r) is not None]
    return sorted(rows, key=_life_share)


# ---------------------------------------------------------------- header


def _head(res: Mapping[str, Any], summ: Mapping[str, Any]) -> str:
    syn = _map(res.get("synthesis"))
    n = _int(syn.get("n")) or 0
    venues = [VENUE_LABELS[v] for v in VENUE_ORDER if v in _map(res.get("venues"))]
    accounts = _int(_map(summ.get("corpus_stats")).get("accounts"))
    run_date = study_date(summ.get("generated_at"))
    dateline = [
        f"{n} resolved {'question' if n == 1 else 'questions'}" if n else "",
        _join(venues),
        f"posts from {accounts:,} accounts that opted in to Community Archive" if accounts else "",
        f"study scored {run_date}" if run_date else "",
    ]
    dateline_html = " · ".join(_e(part) for part in dateline if part)
    lede = _lede(res, n)
    return (
        '<header class="so-head">'
        '<h1 id="so-title">Did tweets point to outcomes earlier than prediction markets?</h1>'
        + (f'<p class="so-dateline">{dateline_html}</p>' if dateline_html else "")
        + f'<p class="so-lede">{lede}</p></header>'
    )


def _lede(res: Mapping[str, Any], n: int) -> str:
    life = _life_rows(res)
    sentences = []
    if len(life) >= 2:
        first, last = life[0], life[-1]
        m0, m1 = _num(first["market_mean_p_outcome"]), _num(last["market_mean_p_outcome"])
        s0, s1 = _life_share(first), _life_share(last)
        moved = (
            "came closer to"
            if round(m1 * 100) > round(m0 * 100)
            else "moved away from"
            if round(m1 * 100) < round(m0 * 100)
            else "stayed as close to"
        )
        sentences.append(
            f"Market prices {moved} what actually happened as each market's life went on: "
            f"they put an average <strong>{_whole_pct(m0)}</strong> on it at "
            f"{_whole_pct(s0)} of each market's life and <strong>{_whole_pct(m1)}</strong> "
            f"at {_whole_pct(s1)}."
        )
        tweets = sorted({round(_num(r["archive_mean_p_outcome"]) * 100) for r in life})
        if len(tweets) == 1:
            sentences.append(
                f'The tweet consensus put <strong class="so-tc">{tweets[0]}%</strong> on it '
                "at every one of those points."
            )
        else:
            sentences.append(
                f'The tweet consensus put between <strong class="so-tc">{tweets[0]}%</strong> '
                f'and <strong class="so-tc">{tweets[-1]}%</strong>.'
            )
    else:
        syn = _map(res.get("synthesis"))
        mean = _map(syn.get("mean_p_outcome"))
        market, tweets = _num(mean.get("market")), _num(mean.get("archive"))
        if not n or market is None or tweets is None:
            return (
                "No question had both a market price and a tweet consensus a week before its "
                "outcome became clear."
            )
        sentences.append(
            f"A week before each outcome became clear, market prices put an average "
            f"<strong>{_whole_pct(market)}</strong> on what actually happened. The tweet "
            f'consensus put <strong class="so-tc">{_whole_pct(tweets)}</strong>.'
        )
    sentences.append(_timing_sentence(_map(res.get("timing"))))
    return " ".join(s for s in sentences if s)


def _timing_sentence(timing: Mapping[str, Any]) -> str:
    counts = [
        _int(timing.get(k))
        for k in ("archive_first", "archive_only", "market_first", "market_only")
    ]
    threshold, total = _num(timing.get("threshold")), _int(timing.get("n"))
    if any(c is None for c in counts) or threshold is None or not total:
        return ""
    tweets_earlier = counts[0] + counts[1]
    markets_earlier = counts[2] + counts[3]
    if not tweets_earlier and not markets_earlier:
        return ""
    return (
        f"It gave what happened {_whole_pct(threshold)} or more earlier than markets on "
        f"{tweets_earlier} of the {_q(total)}; markets did so earlier on {markets_earlier}."
    )


# ---------------------------------------------------------------- hero: over each market's life


def _life(res: Mapping[str, Any]) -> str:
    rows = _paired_rows(res)
    if len(rows) < 2 or not _life_rows(res):
        return ""
    return (
        '<section class="so-hero" aria-labelledby="so-life-h">'
        '<h2 id="so-life-h">Average chance given to what actually happened, through each '
        "market's life</h2>"
        '<div class="so-chart" id="study-life"></div></section>'
    )


# ---------------------------------------------------------------- every question


def _series(res: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        s
        for s in (res.get("series") or [])
        if isinstance(s, Mapping) and s.get("id") and s.get("y") in (0, 1)
    ]


def _topics(series: list[Mapping[str, Any]]) -> list[tuple[str, str, list[Mapping[str, Any]]]]:
    """Topics with the most questions first; inside each, the most discussed first."""
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for s in series:
        groups.setdefault(str(s.get("domain") or ""), []).append(s)
    order = list(DOMAIN_LABELS)

    def rank(key: str) -> tuple:
        return (-len(groups[key]), order.index(key) if key in order else len(order), key)

    result = []
    for key in sorted(groups, key=rank):
        members = sorted(
            groups[key], key=lambda s: (-(_int(s.get("people")) or 0), str(s.get("title") or ""))
        )
        label = str(members[0].get("domain_label") or DOMAIN_LABELS.get(key) or key or "Other")
        result.append((key, label, members))
    return result


def _tile(s: Mapping[str, Any]) -> str:
    qid = str(s["id"])
    outcome = "Resolved YES" if s["y"] == 1 else "Resolved NO"
    title = str(s.get("title") or qid)
    return (
        f'<li><a class="so-tile" href="{_e(_href(qid))}">'
        f'<span class="so-spark" data-q="{_e(qid)}" aria-hidden="true"></span>'
        f'<span class="so-tile-t">{_e(title)}</span>'
        f'<span class="so-sr">{outcome}.</span></a></li>'
    )


def _grid(res: Mapping[str, Any]) -> str:
    series = _series(res)
    if not series:
        return ""
    example = max(series, key=lambda s: _int(s.get("people")) or 0)
    groups = []
    for key, label, members in _topics(series):
        gid = "so-g-" + "".join(c if c.isalnum() else "-" for c in key or "other")
        groups.append(
            f'<section class="so-group" style="--n:{len(members)}" aria-labelledby="{gid}">'
            f'<h3 id="{gid}">{_e(label)} <span class="so-count">{len(members)}</span></h3>'
            f'<ul class="so-tiles">{"".join(_tile(s) for s in members)}</ul></section>'
        )
    key = (
        '<figure class="so-key">'
        f'<div class="so-chart" id="study-key" data-q="{_e(example["id"])}" aria-hidden="true">'
        "</div>"
        f'<figcaption>Example: <a href="{_e(_href(example["id"]))}">'
        f"{_e(example.get('title') or example['id'])}</a></figcaption></figure>"
    )
    intro = (
        '<div class="so-grid-intro"><p>Each tile shows one question\'s chance of YES, from its '
        "market's opening to the day its outcome became clear. Topics with the most questions "
        "come first, and within each topic the most discussed.</p></div>"
    )
    return _section(
        "grid",
        f"All {_q(len(series))}",
        f'<div class="so-grid-head">{intro}{key}</div>'
        f'<div class="so-grid" id="study-grid">{"".join(groups)}</div>',
    )


# ---------------------------------------------------------------- a week before


def _week(res: Mapping[str, Any], summ: Mapping[str, Any]) -> str:
    syn = _map(res.get("synthesis"))
    n = _int(syn.get("n")) or 0
    mean = _map(syn.get("mean_p_outcome"))
    market, tweets = _num(mean.get("market")), _num(mean.get("archive"))
    if not n or market is None or tweets is None:
        return ""
    quiet = _int(syn.get("no_contributing_posts")) or 0
    intro = (
        f"Market prices put an average <strong>{_whole_pct(market)}</strong> on what actually "
        f'happened. The tweet consensus put <strong class="so-tc">{_whole_pct(tweets)}</strong>'
    )
    intro += f"; on {_q(quiet)}, no post counted toward it, so it sat at 50%." if quiet else "."
    rows = _figure(
        "rows",
        "Chance given to what actually happened",
        "Each dot is one question",
        '<div class="so-chart" id="hero-rows"></div>',
    )
    scatter = _figure(
        "scatter",
        "Which source leaned the right way, question by question",
        "Chance each source gave to what actually happened",
        '<div class="so-split"><div class="so-chart so-main" id="hero-scatter"></div>'
        f'<div class="so-aside">{_scatter_aside(syn, n)}</div></div>' + _release(res, summ, n),
    )
    return _section("week", "A week before the outcome became clear", rows + scatter, intro=intro)


def _scatter_aside(syn: Mapping[str, Any], n: int) -> str:
    closer = _int(syn.get("archive_closer")) or 0
    if not closer:
        return ""
    wrong = _int(syn.get("archive_closer_market_wrong_side"))
    text = f"The tweet consensus came closer on {closer} of the {_q(n)}."
    if wrong is not None and wrong == closer:
        text += (
            f" In all {closer}, the market leaned the wrong way."
            if closer > 1
            else " The market leaned the wrong way."
        )
    elif wrong:
        text += f" In {wrong} of them, the market leaned the wrong way."
    parts = [f"<p>{text}</p>"]
    with_posts = _int(syn.get("archive_closer_with_posts"))
    without = _int(syn.get("archive_closer_without_posts"))
    if with_posts is not None and without is not None and with_posts + without == closer:
        if without == closer:
            parts.append(f"<p>On all {closer}, no post counted and it sat at 50%.</p>")
        elif without:
            parts.append(f"<p>{without} of the {closer} had no post counted and sat at 50%.</p>")
    return "".join(parts)


def _release(res: Mapping[str, Any], summ: Mapping[str, Any], n: int) -> str:
    """How many comparison dates fall before and after the scoring model's release."""
    after = _int(_map(res.get("post_release")).get("n"))
    if after is None or after > n or not n:
        return ""
    before = n - after
    released = study_date(summ.get("jev_release_utc"))
    model = "The AI model that read the posts came out" + (f" on {released}" if released else "")
    if not before:
        caption = f"{model}, before all {_q(n)} dates."
    else:
        caption = (
            f"{model}, after {before} of these {n} dates, so it may have known those outcomes."
        )
        if after:
            caption += (
                f" Rings in the chart above mark the {after} "
                f"{'date' if after == 1 else 'dates'} after its release."
            )
    segments = []
    if before:
        segments.append(
            f'<span class="so-bar-before" style="flex:{before}"><b>{before}</b> before the '
            "model's release</span>"
        )
    if after:
        segments.append(
            f'<span class="so-bar-after" style="flex:{after}"><b>{after}</b> after</span>'
        )
    return (
        '<figure class="so-release">'
        f'<div class="so-bar">{"".join(segments)}</div>'
        f"<figcaption>{_e(caption)}</figcaption></figure>"
    )


# ---------------------------------------------------------------- topics and venues


def _groups(res: Mapping[str, Any]) -> str:
    entries = [_map(v) for v in _map(res.get("domains")).values()]
    entries += [_map(v) for v in _map(res.get("venues")).values()]
    entries = [e for e in entries if _int(e.get("n"))]
    keys = ("market_mean_p_outcome", "archive_mean_p_outcome")
    if not entries or not all(_num(e.get(k)) is not None for e in entries for k in keys):
        return ""
    intervals = any(
        _num(e.get("archive_minus_market_p_outcome_lo")) is not None
        and _num(e.get("archive_minus_market_p_outcome_hi")) is not None
        for e in entries
    )
    return _section(
        "groups",
        "By topic and venue",
        f'<div class="so-chart so-groups" id="study-groups" '
        f'data-intervals="{"1" if intervals else ""}"></div>',
        sub="A week before each outcome became clear. Faded: fewer than 5 questions.",
    )


# ---------------------------------------------------------------- dates and links


def _timeline(summ: Mapping[str, Any], open_snapshot: Mapping[str, Any]) -> str:
    """Key dates in order on a proportional strip. Dates from the same day share a label."""
    events = [
        (summ.get("jev_release_utc"), "The AI model that read the posts came out"),
        (summ.get("archive_cutoff_utc"), "Last posts used for resolved questions"),
        (open_snapshot.get("archive_as_of"), "Last posts used for open questions"),
        (open_snapshot.get("as_of"), "Prices for open questions observed"),
        (summ.get("generated_at"), "Study scored"),
    ]
    days: dict[str, tuple[datetime, list[str]]] = {}
    for value, text in sorted(
        ((_when(v), t) for v, t in events if _when(v)), key=lambda item: item[0]
    ):
        key = f"{value:%Y-%m-%d}"
        days.setdefault(key, (value, []))[1].append(text)
    if len(days) < 2:
        return ""
    stamps = [when for when, _ in days.values()]
    first, last = stamps[0], stamps[-1]
    span = (last - first).total_seconds() or 1.0
    lanes: list[list[tuple[float, float]]] = []
    items = []
    for key, (when, texts) in days.items():
        at = (when - first).total_seconds() / span * 100
        end = at > 50
        extent = (at - TIMELINE_LABEL_SHARE, at) if end else (at, at + TIMELINE_LABEL_SHARE)
        lane = next(
            (
                i
                for i, taken in enumerate(lanes)
                if all(extent[1] + 1 < a or extent[0] - 1 > b for a, b in taken)
            ),
            len(lanes),
        )
        if lane == len(lanes):
            lanes.append([])
        lanes[lane].append(extent)
        label = "".join(f"<span>{_e(t)}</span>" for t in texts)
        items.append(
            f'<li class="{"is-end" if end else "is-start"}" style="--at:{at:.2f}%;--lane:{lane}">'
            f'<time datetime="{key}">{_e(study_date(when.isoformat()))}</time>{label}</li>'
        )
    return _section(
        "dates",
        "Study dates",
        f'<ol class="so-timeline" style="--lanes:{len(lanes)}">{"".join(items)}</ol>',
    )


def _links(res: Mapping[str, Any]) -> str:
    n = _int(_map(res.get("synthesis")).get("n")) or len(_series(res))
    browse = f"Browse all {_q(n)}" if n else "Browse the questions"
    return (
        f'<p class="so-links"><a href="questions.html">{browse}</a>'
        '<a href="method.html">How we measured</a></p>'
    )


# ---------------------------------------------------------------- page body


def render_study_overview(
    results: dict, summary: dict, *, open_snapshot: Mapping[str, Any] | None = None
) -> str:
    """Return the Study page body: one h1, escaped text, chart hosts for ``HERO_JS``.

    ``open_snapshot`` is the Open questions page's snapshot; its ``as_of`` and
    ``archive_as_of`` dates join the summary's dates on the timeline.
    """
    res, summ = _map(results), _map(summary)
    return "".join(
        [
            '<div class="so" id="study-overview">',
            _head(res, summ),
            _life(res),
            _grid(res),
            _week(res, summ),
            _groups(res),
            _timeline(summ, _map(open_snapshot)),
            _links(res),
            "</div>",
        ]
    )


OVERVIEW_CSS = r"""
.so { color: var(--ink); padding: 0 0 48px; }
.so-head { max-width: 72ch; padding: 40px 0 0; }
.so h1 {
  font-family: var(--serif); font-weight: 600; font-size: var(--fs-2xl); line-height: 1.15;
  letter-spacing: -.01em; margin: 0 0 8px;
}
.so-dateline { font-size: var(--fs-sm); line-height: 1.5; color: var(--ink-3); margin: 0 0 20px; }
.so-lede { font-size: var(--fs-lg); line-height: 1.5; margin: 0; max-width: 62ch; }
.so-lede strong, .so-intro strong { font-weight: 700; }
.so-tc { color: var(--tc); }
.so-sr {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);
  white-space: nowrap;
}

/* Sections: a heading and its figures, separated by space and a rule, not boxes. */
.so-hero { margin: 32px 0 0; }
.so-hero h2, .so-section > h2 { font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0; }
.so-section { margin: 72px 0 0; padding-top: 28px; border-top: 1px solid var(--rule); }
.so-sub { font-size: var(--fs-sm); line-height: 1.45; color: var(--ink-3); margin: 4px 0 16px; max-width: 75ch; }
.so-intro { font-size: var(--fs-md); line-height: 1.55; color: var(--ink-2); margin: 8px 0 0; max-width: 68ch; }
.so-figure { margin: 40px 0 0; }
.so-figure h3 { font-size: var(--fs-md); font-weight: 700; line-height: 1.35; margin: 0; }
.so-hero .so-chart { margin-top: 12px; }

/* Charts */
.so-chart { min-width: 0; }
.so-chart svg { overflow: visible; position: relative; }
/* A tip drawn by one chart stays above the chart that follows it. */
.so-chart svg:hover, .so-chart svg:focus-within { z-index: 2; }
.so-chart a text { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 3px; }
.so-chart a:hover text { fill: var(--ink); }
.so-rowlabel { display: flex; align-items: center; gap: 8px; font-size: var(--fs-sm); font-weight: 600; margin: 8px 0 0; }
.so-swatch { width: 10px; height: 10px; border-radius: 50%; flex: none; }
.so-ends {
  display: grid; grid-template-columns: 1fr auto 1fr; font-size: var(--fs-xs); color: var(--ink-3);
  padding: 2px 10px 0;
}
.so-ends span:last-child { text-align: right; }
.so-split { display: flex; flex-wrap: wrap; gap: 16px 40px; align-items: flex-start; }
.so-split .so-main { flex: 1 1 520px; max-width: 760px; }
.so-aside { flex: 1 1 240px; max-width: 340px; font-size: var(--fs-md); line-height: 1.55; color: var(--ink-2); padding-top: 24px; }
.so-aside p { margin: 0 0 12px; }
.so-groups { display: flex; gap: 24px; }
.so-groups > div:first-child { flex: 1 1 auto; min-width: 0; }
.so-groups > div + div { flex: none; }

/* Every question: small multiples grouped by topic */
.so-grid-head { display: flex; flex-wrap: wrap; align-items: center; gap: 16px 48px; margin: 8px 0 28px; }
.so-grid-intro { flex: 1 1 360px; max-width: 62ch; }
.so-grid-intro p { font-size: var(--fs-md); line-height: 1.55; color: var(--ink-2); margin: 0; }
.so-key { flex: 0 1 520px; margin: 0; min-width: 0; }
.so-key figcaption { font-size: var(--fs-xs); color: var(--ink-3); margin: 2px 0 0; }
.so-key figcaption a { color: var(--ink-3); }
.so-grid { --tile: 136px; --gap: 16px; display: flex; flex-wrap: wrap; gap: 28px 32px; }
.so-group {
  flex: 0 1 calc(var(--n) * (var(--tile) + var(--gap)) - var(--gap));
  min-width: var(--tile); max-width: 100%;
}
.so-group h3 {
  font-size: var(--fs-sm); font-weight: 700; margin: 0 0 8px; padding-bottom: 6px;
  border-bottom: 1px solid var(--rule);
}
.so-count { font-weight: 400; color: var(--ink-3); margin-left: 4px; }
.so-tiles {
  list-style: none; margin: 0; padding: 0; display: grid; gap: 14px var(--gap);
  grid-template-columns: repeat(auto-fill, minmax(var(--tile), 1fr));
}
.so-tile { display: block; color: var(--ink-2); text-decoration: none; border-radius: 4px; padding: 4px 4px 6px; margin: -4px; }
.so-tile:hover { background: var(--hover); color: var(--ink); }
.so-tile:hover .so-tile-t { text-decoration: underline; text-underline-offset: 2px; }
.so-spark { display: block; height: 62px; }
.so-spark svg { display: block; overflow: visible; }
.so-tile-t {
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden;
  font-size: var(--fs-xs); line-height: 1.35; margin-top: 6px;
}

/* Comparison dates before and after the scoring model's release */
.so-release { margin: 24px 0 0; max-width: 760px; }
.so-bar { display: flex; gap: 2px; font-size: var(--fs-sm); line-height: 1.2; }
.so-bar span { padding: 8px 10px; border-radius: 3px; white-space: nowrap; min-width: max-content; }
.so-bar-before { background: var(--tint); color: var(--ink-2); }
.so-bar-after { border: 1.5px solid var(--ink-2); color: var(--ink); }
.so-bar b { font-weight: 700; color: var(--ink); }
.so-release figcaption { font-size: var(--fs-sm); line-height: 1.5; color: var(--ink-2); margin: 8px 0 0; max-width: 75ch; }

/* Timeline of study dates */
.so-timeline {
  --lane-h: 64px; list-style: none; margin: 28px 0 0; padding: 0; position: relative;
  border-top: 2px solid var(--rule-strong); height: calc(var(--lanes) * var(--lane-h) + 16px);
}
.so-timeline li {
  position: absolute; left: var(--at); top: calc(var(--lane) * var(--lane-h) + 12px);
  width: max-content; max-width: 40ch; font-size: var(--fs-sm); line-height: 1.4; color: var(--ink-2);
}
.so-timeline li.is-end { transform: translateX(-100%); text-align: right; }
.so-timeline li::before {
  content: ""; position: absolute; top: calc(-12px - var(--lane) * var(--lane-h)); width: 1px;
  height: calc(10px + var(--lane) * var(--lane-h)); background: var(--rule-strong);
}
.so-timeline li.is-start::before { left: 0; }
.so-timeline li.is-end::before { right: 0; }
.so-timeline li::after {
  content: ""; position: absolute; top: calc(-17px - var(--lane) * var(--lane-h)); width: 8px; height: 8px;
  border-radius: 50%; background: var(--ink);
}
.so-timeline li.is-start::after { left: -4px; }
.so-timeline li.is-end::after { right: -4px; }
.so-timeline time { display: block; font-weight: 700; color: var(--ink); }
.so-timeline span { display: block; }

.so-links { display: flex; flex-wrap: wrap; gap: 12px 28px; margin: 56px 0 40px; font-weight: 600; }
.so-links a::after { content: " \2192"; }

@media (max-width: 640px) {
  .so-head { padding-top: 24px; }
  .so h1 { font-size: var(--fs-xl); }
  .so-lede { font-size: var(--fs-md); }
  .so-section { margin-top: 48px; }
  .so-aside { padding-top: 0; max-width: none; }
  .so-grid { --tile: 140px; }
  .so-links { flex-direction: column; }
  .so-timeline { height: auto; border-top: 0; border-left: 2px solid var(--rule-strong); padding-left: 16px; }
  .so-timeline li, .so-timeline li.is-end { position: static; transform: none; text-align: left; margin: 0 0 12px; }
  .so-timeline li::before, .so-timeline li::after { display: none; }
}
"""

# Draws every chart on the page from #study-data with Observable Plot (see assets/study.js).
HERO_JS = (Path(__file__).parent / "assets" / "study.js").read_text(encoding="utf-8")
