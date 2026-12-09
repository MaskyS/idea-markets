"""Study page body: the headline comparison and the charts that break it down.

``render_study_overview`` returns the body as escaped HTML: the title, dateline and summary,
then chart cards whose text comes from the pipeline's ``study_results`` blocks. The charts
themselves are drawn by ``HERO_JS`` (``assets/study.js``) with Observable Plot, from the
``<script type="application/json" id="study-data">`` element the page shell embeds. A block
the pipeline did not supply leaves its card out. Public names: ``OVERVIEW_CSS``, ``HERO_JS``,
``render_study_overview`` and ``study_date``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

__all__ = ["HERO_JS", "OVERVIEW_CSS", "render_study_overview", "study_date"]

VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
VENUE_ORDER = ("polymarket", "kalshi", "manifold")
MINUS = "−"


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


# ---------------------------------------------------------------- formatting


def _q(n: int) -> str:
    return f"{n} question" if n == 1 else f"{n} questions"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _whole_pct(p: float) -> str:
    return f"{round(p * 100)}%"


def _points(x: float) -> str:
    """Percentage points, with a true minus sign."""
    v = round(x * 100)
    return f"{MINUS}{-v}" if v < 0 else str(v)


def study_date(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    try:
        day = datetime.fromisoformat(value)
    except ValueError:
        return ""
    if day.tzinfo:
        day = day.astimezone(UTC)
    return f"{day:%B} {day.day}, {day.year}"


def _card(key: str, title: str, sub: str, body: str) -> str:
    return (
        f'<section class="so-card" id="so-{key}" aria-labelledby="so-{key}-h">'
        f'<h2 id="so-{key}-h">{title}</h2><p class="so-sub">{sub}</p>{body}</section>'
    )


# ---------------------------------------------------------------- hero


def _hero(res: Mapping[str, Any], summ: Mapping[str, Any]) -> str:
    syn = _map(res.get("synthesis"))
    n = _int(syn.get("n")) or 0
    run_date = study_date(summ.get("generated_at"))
    venues = [VENUE_LABELS[v] for v in VENUE_ORDER if v in _map(res.get("venues"))]
    accounts = _int(_map(summ.get("corpus_stats")).get("accounts"))
    dateline = [f"Study scored {run_date}" if run_date else "", _join(venues)]
    if accounts:
        dateline.append(f"posts from {accounts:,} accounts that opted in to Community Archive")
    dateline_html = " · ".join(_e(part) for part in dateline if part)
    head = [
        '<header class="so-head">',
        f'<h1 id="so-title">Tweets and prediction markets on {n} resolved '
        f"{'question' if n == 1 else 'questions'}</h1>"
        if n
        else '<h1 id="so-title">Tweets and prediction markets</h1>',
        f'<p class="so-dateline">{dateline_html}</p>' if dateline_html else "",
    ]
    mean = _map(syn.get("mean_p_outcome"))
    market, tweets = _num(mean.get("market")), _num(mean.get("archive"))
    if not n or market is None or tweets is None:
        head.append(
            '<p class="so-lede">No question had both a market price and a tweet consensus '
            "a week before its outcome became clear.</p></header>"
        )
        return "".join(head)
    quiet = _int(syn.get("no_contributing_posts")) or 0
    lede = (
        f"A week before each outcome became clear, market prices put an average "
        f"<strong>{_whole_pct(market)}</strong> chance on what actually happened. "
        f'The tweet consensus put <strong class="so-tc">{_whole_pct(tweets)}</strong>.'
    )
    if quiet:
        lede += f" On {_q(quiet)}, no post counted toward it."
    head += [f'<p class="so-lede">{lede}</p>', "</header>"]

    rows = _card(
        "rows",
        "Chance given to what actually happened, a week before it became clear",
        "Each dot is one question",
        '<div class="so-chart" id="hero-rows"></div>',
    )
    scatter = _card(
        "scatter",
        "Question by question: which source leaned the right way",
        "Chance each source gave to what actually happened · dot size: people whose posts "
        "counted · hollow: no post counted",
        '<div class="so-split"><div class="so-chart so-main" id="hero-scatter"></div>'
        f'<div class="so-aside">{_scatter_aside(syn, n)}</div></div>',
    )
    post = _int(_map(res.get("post_release")).get("n"))
    caveat = ""
    if post is not None and n - post > 0:
        caveat = (
            f'<p class="so-caveat">For {n - post} of the {_q(n)}, the comparison date falls '
            "before the release of the AI model that read the posts, so the model may have "
            "learned some outcomes in training.</p>"
        )
    links = (
        f'<p class="so-links"><a href="questions.html">Browse all {_q(n)}</a>'
        '<a href="method.html">How we measured</a></p>'
    )
    return "".join(head) + rows + scatter + caveat + links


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
        if without == 0:
            parts.append(f"<p>Posts counted toward the tweet consensus on all {closer}.</p>")
        elif with_posts == 0:
            parts.append(
                f"<p>On all {closer}, no post counted: the tweet consensus sat at 50%.</p>"
            )
        else:
            parts.append(
                f"<p>On {without} of them, no post counted: the tweet consensus sat at 50%. "
                f"Posts counted on the other {with_posts}.</p>"
            )
    return "".join(parts)


# ---------------------------------------------------------------- compared with 50%


def _estimate(raw: Any) -> tuple[float | None, float | None, float | None, str]:
    r = _map(raw)
    return _num(r.get("value")), _num(r.get("lo")), _num(r.get("hi")), str(r.get("reason") or "")


def _skill_gap(
    market: float | None,
    archive: float | None,
    diff: tuple[float | None, float | None, float | None, str],
) -> str:
    """Name the source that is ahead and the size of its lead, with the 95% interval."""
    value, lo, hi, reason = diff
    if market is None or archive is None or market == archive:
        return _e(reason) if reason else ""
    if value is None and (lo is None or hi is None):
        return _e(reason) if reason else ""
    reference = value if value is not None else (lo + hi) / 2  # type: ignore[operator]
    # The pipeline states the difference one way round; its sign tells which.
    archive_minus_market = (reference >= 0) == (archive > market)
    archive_ahead = archive > market
    sign = 1 if archive_minus_market == archive_ahead else -1
    leader = "The tweet consensus" if archive_ahead else "Markets"
    text = leader + " ahead"
    if value is not None:
        text += f" by {_points(sign * value)} points"
    if lo is not None and hi is not None:
        low, high = sorted((sign * lo, sign * hi))
        text += f"; 95% interval {_points(low)} to {_points(high)} points"
        if low <= 0:
            text += ", which includes no difference"
    return text + "."


def _skill(res: Mapping[str, Any]) -> str:
    raw = res.get("skill")
    if not isinstance(raw, Mapping):
        return ""
    market, archive = _estimate(raw.get("market")), _estimate(raw.get("archive"))
    diff = _estimate(raw.get("difference"))
    notes = [
        f"<p>{name}: {_e(reason)}</p>"
        for name, (value, _, _, reason) in (
            ("Prediction markets", market),
            ("Tweet consensus", archive),
        )
        if value is None and reason
    ]
    chart = market[0] is not None or archive[0] is not None
    if not chart and raw.get("reason"):
        notes.insert(0, f"<p>{_e(raw['reason'])}</p>")
    if not chart and not notes:
        return ""
    gap = _skill_gap(market[0], archive[0], diff)
    if gap:
        notes.insert(0, f"<p>{gap}</p>")
    body = (
        '<div class="so-split">'
        + ('<div class="so-chart so-main" id="study-skill"></div>' if chart else "")
        + f'<div class="so-aside">{"".join(notes)}</div></div>'
    )
    return _card(
        "skill",
        "Compared with always guessing 50%",
        "How much smaller each source's error was than that of someone who always says 50%, "
        "a week before the outcome became clear · lines: 95% intervals",
        body,
    )


# ---------------------------------------------------------------- over time


def _over_time(res: Mapping[str, Any]) -> str:
    rows = [
        r
        for r in (res.get("by_checkpoint") or [])
        if isinstance(r, Mapping)
        and _num(r.get("market_mean_p_outcome")) is not None
        and _num(r.get("archive_mean_p_outcome")) is not None
    ]
    if len(rows) < 2:
        return ""
    return _card(
        "time",
        "Accuracy over time",
        "Average chance each source gave to what actually happened, at points between each "
        "market's opening and the outcome becoming clear",
        '<div class="so-chart" id="study-time"></div>',
    )


# ---------------------------------------------------------------- calibration


def _calibration(res: Mapping[str, Any]) -> str:
    cal = _map(res.get("calibration"))
    panels = []
    for key, name in (("market", "Prediction markets"), ("archive", "Tweet consensus")):
        bins = [
            b
            for b in (cal.get(key) or [])
            if isinstance(b, Mapping)
            and _int(b.get("n"))
            and _num(b.get("mean_forecast")) is not None
            and _num(b.get("observed_rate")) is not None
        ]
        if bins:
            panels.append(
                f'<div class="so-panel"><h3>{name}</h3>'
                f'<div class="so-chart" id="study-cal-{key}"></div></div>'
            )
    if not panels:
        return ""
    return _card(
        "calibration",
        "Chance of YES given, and how often YES happened",
        "Questions grouped by the chance of YES each source gave · dot size and number: "
        "questions in the group · grey bar: where a forecaster whose chances were exactly "
        "right would land 9 times in 10",
        f'<div class="so-panels">{"".join(panels)}</div>',
    )


# ---------------------------------------------------------------- topics and venues


def _tc_better(entry: Mapping[str, Any]) -> float | None:
    """Positive when the tweet consensus did better than markets in this group."""
    mb, ab = _num(entry.get("market_brier")), _num(entry.get("archive_brier"))
    if mb is not None and ab is not None:
        return mb - ab
    mc, ac = _num(entry.get("market_mean_p_outcome")), _num(entry.get("archive_mean_p_outcome"))
    if mc is not None and ac is not None:
        return ac - mc
    return None


def _group_entries(res: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    entries = [_map(v) for v in _map(res.get("domains")).values()]
    entries += [_map(v) for v in _map(res.get("venues")).values()]
    return [e for e in entries if _int(e.get("n"))]


def _measure(entries: list[Mapping[str, Any]]) -> str | None:
    """Chance on what happened when every group has it, else mean error, else nothing."""
    keys = {
        "chance": ("market_mean_p_outcome", "archive_mean_p_outcome"),
        "error": ("market_brier", "archive_brier"),
    }
    for name, pair in keys.items():
        if entries and all(_num(e.get(k)) is not None for e in entries for k in pair):
            return name
    return None


def _diff_sign(entries: list[Mapping[str, Any]]) -> int:
    """+1 if diff_lo/diff_hi are stated so that positive favours the tweet consensus, -1 if
    the other way round, 0 when no group carries an interval."""
    vote, seen = 0.0, False
    for e in entries:
        lo, hi, better = _num(e.get("diff_lo")), _num(e.get("diff_hi")), _tc_better(e)
        if lo is None or hi is None:
            continue
        seen = True
        if better is not None:
            vote += math.copysign(1, (lo + hi) / 2) * math.copysign(1, better) if better else 0
    if not seen:
        return 0
    return 1 if vote >= 0 else -1


def _groups(res: Mapping[str, Any]) -> str:
    entries = _group_entries(res)
    measure = _measure(entries)
    if measure is None:
        return ""
    sign = _diff_sign(entries)
    sub = (
        "Average chance each source gave to what actually happened, a week before the "
        "outcome became clear"
        if measure == "chance"
        else "Average error of each source a week before the outcome became clear; further "
        "right is closer"
    ) + " · faded: fewer than 5 questions"
    if sign:
        sub += " · right: the gap between them, with its 95% interval"
    return _card(
        "groups",
        "By topic and venue",
        sub,
        f'<div class="so-chart so-groups" id="study-groups" data-measure="{measure}" '
        f'data-diff-sign="{sign or ""}"></div>',
    )


# ---------------------------------------------------------------- page body


def render_study_overview(results: dict, summary: dict) -> str:
    """Return the Study page body: one h1, escaped text, chart hosts for ``HERO_JS``."""
    res, summ = _map(results), _map(summary)
    return "".join(
        [
            '<div class="so" id="study-overview">',
            _hero(res, summ),
            _skill(res),
            _over_time(res),
            _calibration(res),
            _groups(res),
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
.so-lede { font-size: var(--fs-lg); line-height: 1.5; margin: 0 0 32px; max-width: 60ch; }
.so-lede strong { font-weight: 700; }
.so-tc { color: var(--tc); }

/* Chart cards */
.so-card { border: 1px solid var(--rule); border-radius: var(--radius); padding: 24px 24px 20px; margin: 0 0 24px; }
.so-card h2 { font-size: var(--fs-md); font-weight: 700; line-height: 1.35; margin: 0; }
.so-sub { font-size: var(--fs-sm); line-height: 1.45; color: var(--ink-3); margin: 4px 0 16px; max-width: 75ch; }
.so-chart { min-width: 0; }
.so-chart svg { overflow: visible; }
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
.so-panels { display: flex; flex-wrap: wrap; gap: 24px 48px; }
.so-panel { flex: 1 1 300px; max-width: 460px; min-width: 0; }
.so-panel h3 { font-size: var(--fs-sm); font-weight: 700; margin: 0 0 4px; }
.so-groups { display: flex; gap: 24px; }
.so-groups > div:first-child { flex: 1 1 auto; min-width: 0; }
.so-groups > div + div { flex: none; }

.so-caveat { font-size: var(--fs-sm); line-height: 1.5; color: var(--ink-2); max-width: 75ch; margin: 0 0 16px; }
.so-links { display: flex; flex-wrap: wrap; gap: 12px 28px; margin: 0 0 40px; font-weight: 600; }
.so-links a::after { content: " \2192"; }

@media (max-width: 640px) {
  .so-head { padding-top: 24px; }
  .so h1 { font-size: var(--fs-xl); }
  .so-lede { font-size: var(--fs-md); }
  .so-card { padding: 16px 12px 12px; }
  .so-aside { padding-top: 0; max-width: none; }
  .so-links { flex-direction: column; }
}
"""

# Draws every chart on the page from #study-data with Observable Plot (see assets/study.js).
HERO_JS = (Path(__file__).parent / "assets" / "study.js").read_text(encoding="utf-8")
