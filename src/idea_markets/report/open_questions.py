"""Archived open-question snapshot: venue YES quotes beside historical archive estimates.

Static, escaped HTML with no scripts. Market quotes and archive estimates come from
different dates and are never subtracted. Public names: ``OPEN_QUESTIONS_CSS`` and
``render_open_questions``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from typing import Any
from urllib.parse import urlsplit

__all__ = ["OPEN_QUESTIONS_CSS", "render_open_questions"]

MAX_HISTORY_ROWS = 12
OLD_QUOTE_DAYS = 7.0
PLATFORMS = {
    "polymarket": ("Polymarket", ("polymarket.com",)),
    "kalshi": ("Kalshi", ("kalshi.com",)),
    "manifold": ("Manifold", ("manifold.markets",)),
}
BASIS_LABELS = {
    "last_trade": "last trade", "last_traded": "last trade", "last_price": "last trade",
    "midpoint": "midpoint of bid and ask", "mid": "midpoint of bid and ask",
    "best_ask": "best ask", "ask": "best ask", "best_bid": "best bid", "bid": "best bid",
    "probability": "Market probability", "amm_probability": "AMM probability",
    "amm probability": "AMM probability", "bid–ask midpoint": "Bid–ask midpoint",
}
STATUS_TEXT = {
    "no_qualifying_evidence": "No qualifying forecasts in the sampled posts.",
    "opened_after_archive": "Trading opened after the archive cutoff. There is no overlapping trading period to score.",
    "embargoed": "Trading opened within the one-hour archive embargo, leaving no eligible post window.",
    "unavailable": "No archive estimate is available for this question.",
}


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not (math.isfinite(value) and value.is_integer()):
        return None
    return int(value) if value >= 0 else None


def _prob(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    return v if math.isfinite(v) and 0.0 <= v <= 1.0 else None


def _time(value: Any) -> datetime | None:
    raw = _text(value)
    if raw is None:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt.astimezone(UTC) if dt.tzinfo is not None else None


def _time_html(dt: datetime | None, date_only: bool = False) -> str:
    if dt is None:
        return "unknown"
    label = f"{dt:%B} {dt.day}, {dt.year}" if date_only else dt.strftime("%Y-%m-%d %H:%M UTC")
    return f'<time datetime="{dt.strftime("%Y-%m-%dT%H:%M:%SZ")}">{label}</time>'


def _pct(p: float) -> str:
    if p == 0.0:
        return "0%"
    if p == 1.0:
        return "100%"
    if p < 0.001:
        return "&lt;0.1%"
    if p > 0.999:
        return "&gt;99.9%"
    return f"{p * 100:.1f}%"


def _age(seconds: float) -> str:
    hours = seconds / 3600
    if hours < 1:
        return "under 1 hour"
    if hours < 48:
        return _plural(int(hours), "hour")
    days = hours / 24
    return f"{days:.1f} days" if days < 14 else f"{round(days)} days"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _safe_url(value: Any, platform: str) -> str | None:
    raw = _text(value)
    if raw is None or "\\" in raw or any(c.isspace() or ord(c) < 32 for c in raw):
        return None
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        return None
    domains = PLATFORMS.get(platform, ("", ()))[1]
    return raw if any(host == d or host.endswith("." + d) for d in domains) else None


def _basis(value: Any) -> str:
    raw = _text(value)
    if raw is None:
        return "price type not reported"
    return BASIS_LABELS.get(raw.lower(), raw.replace("_", " "))


# ---------------------------------------------------------------- venues

def _to_yes(p: float, polarity: Any) -> float | None:
    if polarity == 1 and not isinstance(polarity, bool):
        return p
    if polarity == -1:
        return 1.0 - p
    return None


def _history(raw: list[Any], polarity: Any, as_of: datetime | None, basis: str | None) -> str:
    pts: list[tuple[datetime, float]] = []
    for item in raw:
        item = _map(item)
        t, p = _time(item.get("t")), _prob(item.get("p"))
        y = _to_yes(p, polarity) if p is not None else None
        if t is not None and y is not None and (as_of is None or t <= as_of):
            pts.append((t, y))
    if len(pts) < 2:
        return ""
    pts.sort(key=lambda x: x[0])
    lo, hi = min(p for _, p in pts), max(p for _, p in pts)
    rows = "".join(
        f"<tr><td>{_time_html(t)}</td><td class=\"oq-r\">{_pct(p)}</td></tr>"
        for t, p in pts[-MAX_HISTORY_ROWS:][::-1]
    )
    shown = min(len(pts), MAX_HISTORY_ROWS)
    source = f" {_e(basis)}." if basis else ""
    return (
        f'<details class="oq-hist"><summary>Recorded prices ({len(pts)} observations)</summary>'
        f"<p>From {_time_html(pts[0][0])} to {_time_html(pts[-1][0])}, the recorded YES price "
        f"ranged from {_pct(lo)} to {_pct(hi)}. "
        f"The latest {shown} observations are listed.{source}</p>"
        '<table><thead><tr><th scope="col">Observed</th><th scope="col" class="oq-r">YES price</th>'
        f"</tr></thead><tbody>{rows}</tbody></table></details>"
    )


def _venue(v: Mapping[str, Any], as_of: datetime | None) -> tuple[str, str, str]:
    platform_name = _text(v.get("platform"))
    platform = platform_name if platform_name in PLATFORMS else None
    name = PLATFORMS[platform][0] if platform else _e(platform_name or "Unknown venue")
    url = _safe_url(v.get("url"), platform) if platform else None
    name_html = f'<a href="{_e(url)}" rel="noopener noreferrer">{name}</a>' if url else name
    polarity = v.get("polarity")
    quote = _map(v.get("quote"))
    native = _prob(quote.get("probability"))
    observed = _time(quote.get("observed_at"))
    yes = _to_yes(native, polarity) if native is not None else None

    notes: list[str] = []
    marker = ""
    if native is None:
        price = '<span class="oq-none">No price recorded</span>'
    elif observed is None or (as_of is not None and observed > as_of):
        yes = None
        price = '<span class="oq-none">No dated quote at the snapshot</span>'
    elif yes is None:
        price = '<span class="oq-none">Price not shown</span>'
        notes.append("The direction of this contract could not be checked against the question.")
    else:
        price = f'<span class="oq-price">{_pct(yes)}</span> <span class="oq-unit">YES</span>'
        if polarity == -1:
            notes.append(f"The venue asks the opposite question. Its native YES price was {_pct(native)}.")

    if observed is None:
        when = "Observation time not recorded" if native is not None else ""
        old = native is not None
    else:
        when = f"Last observed {_time_html(observed)}"
        old = False
        if as_of is not None:
            gap = (as_of - observed).total_seconds()
            if gap < 0:
                when += ", after the snapshot time"
            else:
                old = gap > OLD_QUOTE_DAYS * 86400
                when += f", {_age(gap)} before the snapshot"
        if old:
            when += '. <strong class="oq-old">Older than 7 days</strong>'
    if native is not None:
        notes.insert(0, f"{_e(_basis(quote.get('basis')))}. {when}.")
        bid, ask = _prob(quote.get("bid")), _prob(quote.get("ask"))
        if bid is not None and ask is not None and bid <= ask and yes is not None:
            low, high = (1 - ask, 1 - bid) if polarity == -1 else (bid, ask)
            notes.append(f"YES bid {_pct(low)}, ask {_pct(high)}.")
        trade = _time(quote.get("last_trade_at"))
        if trade and (as_of is None or trade <= as_of):
            notes.append(f"Last trade {_time_html(trade)}.")

    closes = _time(v.get("closes_at"))
    if closes is not None:
        verb = "Closed" if as_of is not None and closes <= as_of else "Scheduled to close"
        notes.append(f"{verb} {_time_html(closes)} on this venue.")
    if "volume_24h" in v:
        amount = v.get("volume_24h")
        unit = _text(v.get("volume_unit"))
        if isinstance(amount, (int, float)) and not isinstance(amount, bool) and math.isfinite(amount) and amount >= 0 and unit:
            display = f"{amount:,.2f}".rstrip("0").rstrip(".")
            notes.append(f"24-hour trading volume {display} {_e(unit)}.")
        else:
            notes.append("24-hour trading volume was unavailable.")
    own_title = _text(v.get("title"))
    title_html = f'<span class="oq-vtitle">Listed as “{_e(own_title)}”</span>' if own_title else ""

    if yes is not None and platform:
        hollow = " oq-hollow" if old or observed is None else ""
        marker = (f'<span class="oq-mk oq-mk-{platform}{hollow}" style="left:{yes * 100:.2f}%" '
                  'aria-hidden="true"></span>')
    note_html = "".join(f"<span>{n}</span>" for n in notes)
    item = (
        f'<li class="oq-venue"><span class="oq-vname">'
        f'<span class="oq-key oq-mk-{platform or "other"}" aria-hidden="true"></span>{name_html}'
        f"{title_html}</span><span class=\"oq-vprice\">{price}</span>"
        f'<span class="oq-vnotes">{note_html}</span>'
        f"{_history(_list(v.get('history')), polarity, as_of, _text(v.get('history_basis')))}</li>"
    )
    status = ' <small>older than 7d</small>' if old and yes is not None else ""
    value = _pct(yes) if yes is not None else "No quote"
    compact = f'<span class="oq-quick-price">{name} <b>{value}</b>{status}</span>'
    return item, marker, compact


# ---------------------------------------------------------------- archive

def _has_estimate(a: Mapping[str, Any], snapshot_time: datetime | None) -> bool:
    authors, posts = _count(a.get("n_authors")), _count(a.get("n_posts"))
    at, latest = _time(a.get("as_of")), _time(a.get("latest_post_at"))
    return bool(a.get("status") == "historical_estimate" and _prob(a.get("p_yes")) is not None
                and authors and posts and posts >= authors and at and latest and latest <= at
                and (snapshot_time is None or at <= snapshot_time))


def _archive(a: Mapping[str, Any], snapshot_time: datetime | None) -> tuple[str, str]:
    status = _text(a.get("status"))
    p = _prob(a.get("p_yes"))
    authors, posts, sampled = (_count(a.get(k)) for k in ("n_authors", "n_posts", "n_sampled"))
    cutoff, latest = _time(a.get("as_of")), _time(a.get("latest_post_at"))
    scored = f" {_plural(sampled, 'post')} scored." if sampled is not None else ""
    cutoff_txt = f" Archive cutoff {_time_html(cutoff)}." if cutoff else ""
    if _has_estimate(a, snapshot_time):
        detail = f"From {_plural(authors, 'account')}"
        if posts is not None:
            detail += f" and {_plural(posts, 'post')}"
        age = _age((cutoff - latest).total_seconds())
        detail += f". Latest counted post {_time_html(latest)}, {age} before the cutoff.{cutoff_txt}{scored}"
        body = (f'<span class="oq-price oq-arch">{_pct(p)}</span> <span class="oq-unit">YES</span>'
                f'<span class="oq-vnotes"><span>{detail}</span></span>')
        marker = f'<span class="oq-mk oq-mk-archive" style="left:{p * 100:.2f}%" aria-hidden="true"></span>'
        return body, marker
    if status == "historical_estimate":
        reason = "A dated estimate with a contributing account is unavailable."
    else:
        reason = STATUS_TEXT.get(status or "", STATUS_TEXT["unavailable"])
    return (f'<span class="oq-none">No estimate</span><span class="oq-vnotes">'
            f"<span>{reason}{cutoff_txt}{scored}</span></span>"), ""


# ---------------------------------------------------------------- question

def _claim(c: Mapping[str, Any], as_of: datetime | None, rank: int, *, near: bool) -> str:
    title = _e(_text(c.get("title")) or "Untitled question")
    meta: list[str] = []
    if _text(c.get("domain")):
        meta.append(_e(c["domain"].replace("_", " ").capitalize()))
    closes = _time(c.get("closes_at"))
    if closes is not None:
        passed = as_of is not None and closes <= as_of
        meta.append(f"First scheduled venue close {_time_html(closes)}" + (", already passed at the snapshot" if passed else ""))
    cond = _text(c.get("yes_condition"))
    condition_label = "Question used for the archive estimate" if near else "What counts as YES"
    cond_html = (f'<p class="oq-cond"><span>{condition_label}</span><br>{_e(cond)}</p>' if cond
                 else '<p class="oq-cond">No reviewed YES condition was recorded.</p>')

    items, markers, prices = [], [], []
    for v in _list(c.get("venues")):
        item, mk, compact = _venue(_map(v), as_of)
        prices.append(compact)
        items.append(item)
        markers.append(mk)
    venues = (f'<ul class="oq-venues">{"".join(items)}</ul>' if items
              else '<p class="oq-none">No venue listings were recorded.</p>')
    archive = _map(c.get("archive"))
    cutoff = _time(archive.get("as_of"))
    latest = _time(archive.get("latest_post_at"))
    arch_body, arch_mk = _archive(archive, as_of)
    markers.append(arch_mk)
    strip = ""
    if any(markers) and not near:
        strip = ('<div class="oq-strip" aria-hidden="true"><span class="oq-axis">'
                 f'{"".join(markers)}</span><span class="oq-ticks"><span>0%</span><span>50%</span>'
                 "<span>100%</span></span></div>")

    review = c.get("review")
    review_txt = _text(review) or (_text(_map(review).get("note")) if isinstance(review, Mapping) else None)
    if near and review_txt == _text(c.get("rule_difference")):
        review_txt = None
    review_html = (f'<details class="oq-hist"><summary>How the listings were matched</summary>'
                   f"<p>{_e(review_txt)}</p></details>") if review_txt else ""
    meta_html = f'<p class="oq-meta">{" · ".join(meta)}</p>' if meta else ""
    estimate = _pct(archive["p_yes"]) if arch_mk else "No estimate"
    author_count = _count(archive.get("n_authors"))
    account_label = ""
    if arch_mk:
        age = _age((cutoff - latest).total_seconds())
        account_label = f'<small>{_plural(author_count, "account")} · last post {age} before cutoff</small>'
    difference = ""
    if near:
        reason = _text(c.get("rule_difference")) or "The specific rule difference is unavailable."
        difference = f'<span class="oq-difference"><b>Rule difference.</b> {_e(reason)}</span>'
    estimate_class = "" if arch_mk else ' class="oq-absent"'
    quote_summary = "".join(prices) or "No quotes"
    return (
        f'<li class="oq-q"><details class="oq-question"><summary>'
        f'<span class="oq-identity"><span class="oq-title"><span class="oq-rank">{rank}.</span> {title}</span>{difference}</span>'
        f'<span class="oq-quotes"><span class="oq-mobile-label">Market YES prices</span>{quote_summary}</span>'
        f'<span class="oq-quick-archive"><span class="oq-mobile-label">Archive estimate</span>'
        f'<b{estimate_class}>{estimate}</b>{account_label}</span></summary>'
        f'<article class="oq-detail" aria-label="{title}">{meta_html}{cond_html}'
        f"{strip}<div class=\"oq-cols\"><div><h4>Market prices at the snapshot</h4>{venues}</div>"
        f'<div class="oq-archcol"><h4>Archived posts estimate</h4><div class="oq-venue">'
        f"<span class=\"oq-vprice\">{arch_body}</span></div></div></div>{review_html}</article></details></li>"
    )


def render_open_questions(snapshot: dict | None) -> str:
    """Return the complete ``#open-questions`` section as escaped HTML (no scripts)."""
    snap = _map(snapshot)
    claims = [_map(c) for c in _list(snap.get("claims")) if isinstance(c, Mapping)]
    as_of, arch = _time(snap.get("as_of")), _time(snap.get("archive_as_of"))
    title = f'Questions open on {_time_html(as_of, date_only=True)}' if as_of else 'Open-question snapshot'
    head = ('<section class="oq" id="open-questions" aria-labelledby="oq-h">'
            f'<h2 id="oq-h">{title}</h2>')
    near = [_map(c) for c in _list(snap.get("near_matches")) if isinstance(c, Mapping)]
    if not claims and not near:
        reason = "This snapshot contains no reviewed open questions." if snap else "The open-market snapshot is unavailable."
        link = ' <a href="open-questions.json" download>Download the snapshot</a>.' if snap else ""
        return head + f'<p class="oq-lead">{reason}{link}</p></section>'
    market_txt = (f"Market quotes as of {_time_html(as_of)}." if as_of
                  else "The market snapshot time is unavailable.")
    arch_txt = (f"Archive estimates use opted-in Twitter posts available through {_time_html(arch)}."
                if arch else "The archive cutoff is unavailable.")
    lead = f"{market_txt} {arch_txt}"
    if arch is not None:
        questions = claims + near
        contributing = sum(_has_estimate(_map(c.get("archive")), as_of) for c in questions)
        lead += f" Qualifying posts supplied an estimate for {contributing} of {len(questions)} questions."
    discovery_info = snap.get("discovery")
    info = _map(discovery_info)
    ranking = _text(info.get("ranking"))
    if ranking and ranking.startswith("Mean within-venue percentile of lifetime native volume"):
        ranking = ("Questions are ranked by lifetime trading volume relative to the other included "
                   "markets on each venue, then averaged across venues.")
    scope = _text(discovery_info) or _text(info.get("scope"))
    coverage = " ".join(_e(line) for line in (scope, ranking) if line)
    reviewed, included = _count(info.get("reviewed")), _count(info.get("included"))
    if reviewed is not None and included is not None:
        near_reviewed, near_included = _count(info.get("near_reviewed")), _count(info.get("near_included"))
        counts = f"This snapshot includes {included} of {reviewed} reviewed exact matches"
        if near_reviewed is not None and near_included is not None:
            counts += f" and {near_included} of {near_reviewed} reviewed near matches"
        coverage = f"{counts}. {coverage}"
    ranking_note = f"<p>{coverage.strip()}</p>" if coverage else ""
    exclusions = []
    for item in _list(info.get("exclusions")):
        row = _map(item)
        event, reason = _text(row.get("event")), _text(row.get("reason"))
        if event and reason:
            exclusions.append(f"<li><strong>{_e(event)}.</strong> {_e(reason)}</li>")
    if exclusions:
        ranking_note += (
            '<details class="oq-hist"><summary>Why some contracts were excluded from exact matches</summary>'
            f'<ul>{"".join(exclusions)}</ul></details>'
        )
    run = _map(snap.get("archive_run"))
    window, limit = _count(run.get("window_days")), _count(run.get("sample_limit"))
    sampling = ""
    if window and limit:
        sampling = f" Each archive search covers up to {window} days and scores up to {limit} posts."
        if run.get("embargo_seconds") == 3600:
            sampling += " The last hour before the estimate is excluded."
    prior = _prob(run.get("prior_probability"))
    if prior is not None:
        sampling += (f" The estimate starts at {_pct(prior)}. A few forecasts usually move it only a "
                     "short distance, especially when the posts are old.")
    method = (
        '<details class="oq-hist"><summary>How the questions were selected and scored</summary><p>Each venue price '
        "is expressed in the direction of the question, under that venue’s own settlement terms. Prices from an oppositely worded "
        "contract are converted to 100% minus its native YES price. The age is measured from "
        "the last observed quote to the snapshot time. Quotes more than 7 days old are drawn hollow "
        "and labelled. The archive estimate pools stance from opted-in Community Archive posts "
        "written before its cutoff. It is shown only when at least one account contributed."
        + sampling + "</p>" + ranking_note + "</details>"
    )
    def question_list(rows: list[Mapping[str, Any]], *, near: bool = False) -> str:
        if not rows:
            return '<p class="oq-meta">There are no exact matches in this snapshot.</p>'
        items = "".join(_claim(c, as_of, i, near=near) for i, c in enumerate(rows, 1))
        return (
            '<div class="oq-columns" aria-hidden="true"><span>Question</span><span>Market YES prices</span>'
            f'<span>Archive estimate</span></div><ol class="oq-list">{items}</ol>'
        )

    exact_title = '<h3 class="oq-group">Questions with matching rules</h3>' if near else ""
    near_section = ""
    if near:
        near_section = (
            '<h3 class="oq-group">Similar questions with different rules</h3>'
            '<p class="oq-lead">Each venue’s price follows its own rules. An archived Twitter forecast '
            'addresses the question as worded here. The venues can settle differently in the cases listed below.</p>'
            + question_list(near, near=True)
        )
    return (
        head + f'<p class="oq-lead">{lead}</p>'
        '<p class="oq-meta">Select a question for settlement rules, price history and archive coverage. '
        '<a href="open-questions.json" download>Download the snapshot</a>.</p>' + method
        + exact_title + question_list(claims) + near_section + '</section>'
    )


OPEN_QUESTIONS_CSS = r"""
.oq { padding: 1.5rem 0 1.25rem; border-top: 1px solid var(--rule, #DDD7CB); color: var(--ink, #171715); }
.oq h2 { font-family: var(--serif, "Newsreader", Georgia, serif); font-size: clamp(1.35rem, 1.1rem + 1vw, 1.72rem); font-weight: 600; line-height: 1.2; margin: 0 0 .45rem; }
.oq-lead { font-family: var(--serif, "Newsreader", Georgia, serif); font-size: 1.04rem; line-height: 1.55; color: var(--ink-2, #44413B); max-width: 72ch; margin: 0 0 .5rem; }
.oq-meta { font-size: .78rem; color: var(--ink-3, #635E55); margin: 0 0 .4rem; }
.oq-list { list-style: none; margin: .8rem 0 0; padding: 0; border-top: 1.5px solid var(--ink, #171715); }
.oq-q { padding: .9rem 0 1rem; border-bottom: 1px solid var(--rule, #DDD7CB); }
.oq h3 { font-family: var(--serif, "Newsreader", Georgia, serif); font-size: 1.12rem; font-weight: 600; line-height: 1.3; margin: 0 0 .25rem; max-width: 60ch; }
.oq h4 { font-size: .74rem; font-weight: 600; color: var(--ink-2, #44413B); margin: 0 0 .3rem; }
.oq-cond { font-size: .86rem; line-height: 1.45; max-width: 74ch; margin: 0 0 .6rem; overflow-wrap: anywhere; }
.oq-cond span { font-weight: 600; }
.oq-cols { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 0 1.5rem; }
.oq-archcol { border-left: 1px solid var(--rule, #DDD7CB); padding-left: 1.25rem; }
.oq-venues { list-style: none; margin: 0; padding: 0; }
.oq-venue { display: grid; grid-template-columns: minmax(7rem, 11rem) minmax(4.5rem, auto) minmax(0, 1fr); gap: .1rem .75rem; align-items: baseline; padding: .35rem 0; border-top: 1px solid var(--rule, #DDD7CB); font-size: .82rem; }
.oq-archcol .oq-venue { grid-template-columns: minmax(0, 1fr); }
.oq-vname { font-weight: 600; min-width: 0; }
.oq-vtitle { display: block; font-weight: 400; font-size: .72rem; color: var(--ink-3, #635E55); overflow-wrap: anywhere; }
.oq-price { font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); font-variant-numeric: tabular-nums; font-weight: 700; font-size: 1rem; }
.oq-arch { color: var(--twitter, #0F5C54); }
.oq-unit { font-size: .72rem; color: var(--ink-3, #635E55); }
.oq-none { color: var(--ink-3, #635E55); font-style: italic; }
.oq-vnotes { display: flex; flex-direction: column; gap: .1rem; font-size: .76rem; color: var(--ink-2, #44413B); min-width: 0; overflow-wrap: anywhere; }
.oq-archcol .oq-vnotes { margin-top: .2rem; }
.oq-old { color: var(--echo, #B45309); font-weight: 600; }
.oq-hist { grid-column: 1 / -1; font-size: .76rem; color: var(--ink-2, #44413B); margin-top: .25rem; }
.oq-hist summary { cursor: pointer; width: fit-content; border-bottom: 1px dashed var(--rule-strong, #B8B0A0); }
.oq-hist summary:focus-visible { outline: 2px solid var(--twitter, #0F5C54); outline-offset: 2px; }
.oq-hist p { max-width: 70ch; margin: .35rem 0; }
.oq-hist table { border-collapse: collapse; font-variant-numeric: tabular-nums; }
.oq-hist th, .oq-hist td { padding: .15rem 1rem .15rem 0; border-bottom: 1px solid var(--rule, #DDD7CB); text-align: left; font-weight: 400; }
.oq-hist .oq-r { text-align: right; font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); }
.oq-strip { margin: .2rem 7px .7rem; max-width: 36rem; }
.oq-axis { position: relative; display: block; height: 16px; }
.oq-axis::before { content: ""; position: absolute; left: 0; right: 0; top: 50%; border-top: 1px solid var(--rule-strong, #B8B0A0); }
.oq-ticks { display: flex; justify-content: space-between; font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); font-size: .66rem; color: var(--ink-3, #635E55); }
.oq-mk { position: absolute; top: 50%; width: 10px; height: 10px; margin: -5px 0 0 -5px; box-sizing: border-box; }
.oq-key { display: inline-block; position: relative; width: .62em; height: .62em; margin-right: .35em; vertical-align: .02em; box-sizing: border-box; }
.oq-mk-polymarket { border-radius: 50%; background: var(--poly, #1D4ED8); }
.oq-mk-kalshi { background: var(--kalshi, #C2410C); clip-path: polygon(50% 0, 100% 100%, 0 100%); }
.oq-mk-manifold { background: var(--manifold, #7C3AED); }
.oq-mk-other { border: 1.5px solid var(--ink-3, #635E55); }
.oq-mk-archive { transform: rotate(45deg); border: 2px solid var(--twitter, #0F5C54); background: var(--paper, #F8F6F1); width: 11px; height: 11px; }
.oq-hollow { background: var(--paper, #F8F6F1); box-shadow: inset 0 0 0 2px var(--ink-3, #635E55); clip-path: none; }
@media (max-width: 760px) {
  .oq-cols { grid-template-columns: minmax(0, 1fr); }
  .oq-archcol { border-left: 0; padding-left: 0; margin-top: .6rem; }
  .oq-venue { grid-template-columns: minmax(0, 1fr) auto; }
  .oq-vnotes { grid-column: 1 / -1; }
}
"""

OPEN_QUESTIONS_CSS += r"""
.oq-columns, .oq-question > summary {
  display:grid; grid-template-columns:minmax(0,1.45fr) minmax(0,.9fr) minmax(0,.55fr);
  gap:.8rem 1.2rem; align-items:center;
}
.oq-columns { margin-top:1rem; font-size:.85rem; font-weight:600; color:var(--ink-2); }
.oq-list { margin-top:.25rem; }
.oq-q { padding:0; }
.oq-question > summary { list-style:none; cursor:pointer; padding:.65rem .15rem; }
.oq-question > summary::-webkit-details-marker { display:none; }
.oq-question > summary:hover { background:var(--paper-tint,#f0ede7); }
.oq-question > summary:focus-visible { outline:2px solid var(--twitter,#0f5c54); outline-offset:2px; }
.oq-title { font:600 1.04rem/1.35 var(--serif); }
.oq-rank { font:400 .78rem var(--mono); color:var(--ink-3); }
.oq .oq-group { margin-top:1.6rem; }
.oq-difference { display:block; margin-top:.3rem; font:.84rem/1.4 var(--sans, sans-serif); color:var(--ink-2); }
.oq-title::after { content:""; margin-left:.6rem; display:inline-block; width:.37em; height:.37em;
  border-right:1px solid currentColor; border-bottom:1px solid currentColor; transform:rotate(45deg) translateY(-.15em); }
.oq-question[open] .oq-title::after { transform:rotate(225deg); }
.oq-quotes,.oq-quick-archive { display:flex; flex-wrap:wrap; align-items:baseline; gap:.15rem 1rem; font-size:.84rem; }
.oq-quick-price { white-space:nowrap; }
.oq-quick-price b,.oq-quick-archive b { font-variant-numeric:tabular-nums; }
.oq-quick-archive b { color:var(--twitter,#0f5c54); }
.oq-quick-price small,.oq-quick-archive small { font-size:.78rem; color:var(--ink-2); }
.oq-detail { padding:.2rem .5rem 1rem; }
.oq-quick-archive b.oq-absent { color:var(--ink-3); font-weight:400; }
.oq-mobile-label { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
@media(max-width:700px) {
  .oq-columns { display:none; }
  .oq-list { margin-top:1rem; }
  .oq-question > summary { grid-template-columns:minmax(0,1.25fr) minmax(0,1fr); gap:.4rem 1rem; }
  .oq-identity { grid-column:1/-1; }
  .oq-mobile-label { position:static; width:auto; height:auto; overflow:visible; clip-path:none; display:block; flex:0 0 100%; color:var(--ink-3); font-size:.78rem; }
  .oq-quotes,.oq-quick-archive { align-self:start; gap:.12rem .6rem; }
}
"""
