"""The Open questions page: current venue prices beside the tweet consensus for unsettled questions.

Static, escaped HTML with no scripts. Market quotes and the tweet consensus come from different
dates and are never subtracted. Questions with a tweet consensus come first; the rest sit behind
one disclosure. Venue prices sit in fixed columns (Polymarket, Kalshi, Manifold) so they scan
down a column. Public names: ``OPEN_QUESTIONS_CSS`` and ``render_open_questions``.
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
VENUES = ("polymarket", "kalshi", "manifold")
PLATFORMS = {
    "polymarket": ("Polymarket", ("polymarket.com",)),
    "kalshi": ("Kalshi", ("kalshi.com",)),
    "manifold": ("Manifold", ("manifold.markets",)),
}
SHAPES = {
    "polymarket": '<circle cx="5" cy="5" r="4.2"/>',
    "kalshi": '<path d="M5 .8 9.4 9H.6z"/>',
    "manifold": '<rect x="1" y="1" width="8" height="8"/>',
}
BASIS_LABELS = {
    "last_trade": "last trade",
    "last_traded": "last trade",
    "last_price": "last trade",
    "midpoint": "midpoint of bid and ask",
    "mid": "midpoint of bid and ask",
    "bid–ask midpoint": "midpoint of bid and ask",
    "order_book_midpoint": "midpoint of bid and ask",
    "best_ask": "best ask",
    "ask": "best ask",
    "best_bid": "best bid",
    "bid": "best bid",
    "probability": "venue's displayed chance",
    "amm_probability": "venue's displayed chance",
    "amm probability": "venue's displayed chance",
}
STATUS_TEXT = {
    "no_qualifying_evidence": "None of the posts found was a forecast that counts.",
    "opened_after_archive": "Trading opened after the latest available posts.",
    "embargoed": "Trading opened within an hour of the latest available posts.",
    "unavailable": "No tweet consensus is available for this question.",
}
DOMAINS = {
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
ICON_OLD = (
    '<svg class="oq-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.6 15 14H1z" '
    'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'
    '<path d="M8 6v3.6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
    '<circle cx="8" cy="11.8" r=".95" fill="currentColor"/></svg>'
)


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


def _date(dt: datetime) -> str:
    return f"{dt:%B} {dt.day}, {dt.year}"


def _time_html(dt: datetime | None, date_only: bool = False) -> str:
    if dt is None:
        return "unknown"
    label = _date(dt) if date_only else f"{_date(dt)}, {dt:%H:%M} UTC"
    return f'<time datetime="{dt.strftime("%Y-%m-%dT%H:%M:%SZ")}">{label}</time>'


def _pct(p: float) -> str:
    """Whole percent. Values that would round to 0% or 100% without being exact say so."""
    if p == 0.0:
        return "0%"
    if p == 1.0:
        return "100%"
    if p < 0.005:
        return "&lt;1%"
    if p > 0.995:
        return "&gt;99%"
    return f"{round(p * 100)}%"


def _age(seconds: float) -> str:
    hours = seconds / 3600
    if hours < 1:
        return "under 1 hour"
    if hours < 48:
        return _plural(int(hours), "hour")
    return _plural(round(hours / 24), "day")


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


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


def _shape(platform: str | None) -> str:
    inner = SHAPES.get(
        platform or "", '<circle cx="5" cy="5" r="3.6" fill="none" stroke="currentColor"/>'
    )
    return f'<svg class="oq-shape" viewBox="0 0 10 10" aria-hidden="true">{inner}</svg>'


def _to_yes(p: float, polarity: Any) -> float | None:
    if polarity == 1 and not isinstance(polarity, bool):
        return p
    if polarity == -1:
        return 1.0 - p
    return None


# ---------------------------------------------------------------- venues


def _history(raw: list[Any], polarity: Any, as_of: datetime | None, name: str) -> str:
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
        f'<tr><td>{_time_html(t, date_only=True)}</td><td class="oq-r">{_pct(p)}</td></tr>'
        for t, p in pts[-MAX_HISTORY_ROWS:][::-1]
    )
    shown = min(len(pts), MAX_HISTORY_ROWS)
    latest = f" The latest {shown} are listed." if shown < len(pts) else ""
    return (
        f'<details class="oq-hist"><summary>{name} price history '
        f"({_plural(len(pts), 'recorded price')})</summary>"
        f"<p>From {_time_html(pts[0][0], date_only=True)} to "
        f"{_time_html(pts[-1][0], date_only=True)}, the chance of YES ranged from {_pct(lo)} to "
        f"{_pct(hi)}.{latest}</p>"
        '<table><thead><tr><th scope="col">Date</th>'
        '<th scope="col" class="oq-r">Chance of YES</th>'
        f"</tr></thead><tbody>{rows}</tbody></table></details>"
    )


def _venue(v: Mapping[str, Any], as_of: datetime | None) -> dict[str, str]:
    """A venue's column cell, its row in the detail table and its price history."""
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
    if native is None:
        price = '<span class="oq-none">No price recorded</span>'
        cell = '<span class="oq-none">No quote</span>'
    elif observed is None or (as_of is not None and observed > as_of):
        yes = None
        price = '<span class="oq-none">No dated quote at the snapshot</span>'
        cell = '<span class="oq-none">No quote</span>'
    elif yes is None:
        price = cell = '<span class="oq-none">Not shown</span>'
        notes.append("The direction of this contract could not be checked against the question.")
    else:
        price = f"{_pct(yes)} YES"
        cell = _pct(yes)
        if polarity == -1:
            notes.append(
                f"This venue asks the opposite question; its own price was {_pct(native)}."
            )

    if native is not None:
        old = False
        if observed is None:
            when = "Observation time not recorded"
        else:
            when = f"Observed {_time_html(observed)}"
            if as_of is not None:
                gap = (as_of - observed).total_seconds()
                if gap < 0:
                    when += ", after the snapshot time"
                else:
                    old = gap > OLD_QUOTE_DAYS * 86400
                    when += f", {_age(gap)} before the snapshot"
        notes.insert(0, f"{when}. The price is the {_e(_basis(quote.get('basis')))}.")
        if old:
            notes.insert(1, f'<span class="oq-old">{ICON_OLD}Older than 7 days.</span>')
            if yes is not None:
                age = _age((as_of - observed).total_seconds())
                cell += f'<small class="oq-old">{ICON_OLD}{age} old</small>'
        bid, ask = _prob(quote.get("bid")), _prob(quote.get("ask"))
        if bid is not None and ask is not None and bid <= ask and yes is not None:
            low, high = (1 - ask, 1 - bid) if polarity == -1 else (bid, ask)
            notes.append(f"YES bid {_pct(low)}, ask {_pct(high)}.")
        trade = _time(quote.get("last_trade_at"))
        if trade and (as_of is None or trade <= as_of):
            notes.append(f"Last trade {_time_html(trade)}.")

    closes = _time(v.get("closes_at"))
    if closes is not None:
        verb = "Closed" if as_of is not None and closes <= as_of else "Closes"
        notes.append(f"{verb} {_time_html(closes, date_only=True)}.")
    amount, unit = v.get("volume_24h"), _text(v.get("volume_unit"))
    if (
        isinstance(amount, (int, float))
        and not isinstance(amount, bool)
        and math.isfinite(amount)
        and amount >= 0
        and unit
    ):
        shown = f"${amount:,.0f}" if unit == "USD" else f"{amount:,.0f} {_e(unit)}"
        notes.append(f"Traded in the last 24 hours: {shown}.")
    own_title = _text(v.get("title"))
    listed = f"<small>Listed as “{_e(own_title)}”</small>" if own_title else ""
    row = (
        f'<tr><th scope="row">{_shape(platform)}{name_html}{listed}</th>'
        f'<td class="oq-r">{price}</td><td>{" ".join(notes)}</td></tr>'
    )
    return {
        "platform": platform or "",
        "cell": cell,
        "row": row,
        "history": _history(_list(v.get("history")), polarity, as_of, name),
    }


# ---------------------------------------------------------------- tweet consensus


def _has_estimate(a: Mapping[str, Any], snapshot_time: datetime | None) -> bool:
    authors, posts = _count(a.get("n_authors")), _count(a.get("n_posts"))
    at, latest = _time(a.get("as_of")), _time(a.get("latest_post_at"))
    return bool(
        a.get("status") == "historical_estimate"
        and _prob(a.get("p_yes")) is not None
        and authors
        and posts
        and posts >= authors
        and at
        and latest
        and latest <= at
        and (snapshot_time is None or at <= snapshot_time)
    )


def _consensus(a: Mapping[str, Any], snapshot_time: datetime | None) -> tuple[str, str]:
    """Return the column cell and the sentence for the detail panel."""
    sampled = _count(a.get("n_sampled"))
    cutoff, latest = _time(a.get("as_of")), _time(a.get("latest_post_at"))
    scored = f" {_plural(sampled, 'post')} found were scored." if sampled is not None else ""
    through = (
        f" Posts were available through {_time_html(cutoff, date_only=True)}." if cutoff else ""
    )
    if _has_estimate(a, snapshot_time):
        p, authors = _prob(a.get("p_yes")), _count(a.get("n_authors"))
        posts = _count(a.get("n_posts"))
        cell = f"<b>{_pct(p)}</b><small>{_plural(authors, 'account')}</small>"
        age = _age((cutoff - latest).total_seconds())
        text = (
            f"<b>{_pct(p)} YES</b> from {_plural(authors, 'account')} and {_plural(posts, 'post')}. "
            f"The latest post that counted is from {_time_html(latest, date_only=True)}, {age} "
            f"before the posts cutoff.{through}{scored}"
        )
        return cell, text
    status = _text(a.get("status"))
    if status == "historical_estimate":
        reason = "No dated estimate with a contributing account is available."
    else:
        reason = STATUS_TEXT.get(status or "", STATUS_TEXT["unavailable"])
    cell = '<span class="oq-nil" aria-hidden="true">–</span><span class="oq-sr">none</span>'
    return cell, f"No tweet consensus. {reason}{through}{scored}"


# ---------------------------------------------------------------- question


def _row(c: Mapping[str, Any], as_of: datetime | None, *, near: bool) -> str:
    title = _e(_text(c.get("title")) or "Untitled question")
    venues = [_venue(_map(v), as_of) for v in _list(c.get("venues"))]
    venues.sort(
        key=lambda v: VENUES.index(v["platform"]) if v["platform"] in VENUES else len(VENUES)
    )
    cells = []
    for platform in VENUES:
        mine = [v["cell"] for v in venues if v["platform"] == platform]
        value = (
            "<br>".join(mine)
            if mine
            else '<span class="oq-nil" aria-hidden="true">–</span><span class="oq-sr">not listed</span>'
        )
        label = PLATFORMS[platform][0]
        cells.append(f'<span class="oq-cell"><span class="oq-sr">{label}: </span>{value}</span>')
    tc_cell, tc_text = _consensus(_map(c.get("archive")), as_of)
    difference = ""
    if near:
        reason = _text(c.get("rule_difference")) or "The specific rule difference is unavailable."
        difference = f'<span class="oq-diff"><b>Rules differ.</b> {_e(reason)}</span>'

    meta: list[str] = []
    domain = _text(c.get("domain"))
    if domain:
        meta.append(_e(DOMAINS.get(domain, domain.replace("_", " ").capitalize())))
    closes = _time(c.get("closes_at"))
    if closes is not None:
        passed = as_of is not None and closes <= as_of
        verb = "First venue closed " if passed else "First venue closes "
        meta.append(verb + _time_html(closes, date_only=True))
    cond = _text(c.get("yes_condition"))
    label = "The question the tweet consensus answers" if near else "What counts as YES"
    cond_html = (
        f'<p class="oq-cond"><strong>{label}.</strong> {_e(cond)}</p>'
        if cond
        else '<p class="oq-cond">No reviewed YES condition was recorded.</p>'
    )
    review = c.get("review")
    review_txt = _text(review) or (
        _text(_map(review).get("note")) if isinstance(review, Mapping) else None
    )
    if near and review_txt == _text(c.get("rule_difference")):
        review_txt = None
    review_html = (
        '<details class="oq-hist"><summary>How the listings were matched</summary>'
        f"<p>{_e(review_txt)}</p></details>"
        if review_txt
        else ""
    )
    table = (
        '<table class="oq-vtable"><thead><tr><th scope="col">Venue</th>'
        '<th scope="col" class="oq-r">Price</th><th scope="col">Details</th></tr></thead>'
        f"<tbody>{''.join(v['row'] for v in venues)}</tbody></table>"
        if venues
        else '<p class="oq-none">No venue listings were recorded.</p>'
    )
    meta_html = f'<p class="oq-meta">{" · ".join(meta)}</p>' if meta else ""
    return (
        '<li class="oq-q"><details class="oq-question"><summary>'
        f'<span class="oq-identity"><span class="oq-title">{title}</span>{difference}</span>'
        f'{"".join(cells)}<span class="oq-cell oq-tc"><span class="oq-sr">Tweet consensus: </span>'
        f'{tc_cell}</span></summary><div class="oq-detail">{meta_html}{cond_html}{table}'
        '<p class="oq-tcline"><span class="oq-tckey" aria-hidden="true"></span><span>'
        f"<strong>Tweet consensus.</strong> {tc_text}</span></p>"
        f"{''.join(v['history'] for v in venues)}{review_html}</div></details></li>"
    )


def _columns() -> str:
    heads = "".join(f'<span class="oq-c">{_shape(p)}{PLATFORMS[p][0]}</span>' for p in VENUES)
    return (
        '<div class="oq-cols" aria-hidden="true"><span>Question</span>'
        f'{heads}<span class="oq-c oq-c-tc">Tweet consensus</span></div>'
    )


def _rows(items: list[tuple[Mapping[str, Any], bool]], as_of: datetime | None) -> str:
    return (
        '<ol class="oq-list">' + "".join(_row(c, as_of, near=near) for c, near in items) + "</ol>"
    )


def _grouped(items: list[tuple[Mapping[str, Any], bool]], as_of: datetime | None) -> str:
    same = [(c, n) for c, n in items if not n]
    differ = [(c, n) for c, n in items if n]
    out = ""
    if same and differ:
        out += '<h3 class="oq-group">Same rules on every venue</h3>'
    if same:
        out += _rows(same, as_of)
    if differ:
        out += '<h3 class="oq-group">Similar questions with different rules</h3>' + _rows(
            differ, as_of
        )
    return out


def _selection(snap: Mapping[str, Any]) -> str:
    info = _map(snap.get("discovery"))
    parts: list[str] = [
        (
            "<p>Each price is the chance of YES for the question as worded here, under that "
            "venue's own rules. Where a venue asks the opposite question, its price is turned "
            "around (100% minus the price). Prices observed more than 7 days before the snapshot "
            "are marked.</p>"
        )
    ]
    scope = _text(snap.get("discovery")) or _text(info.get("scope"))
    reviewed, included = _count(info.get("reviewed")), _count(info.get("included"))
    found = ""
    if reviewed is not None and included is not None:
        found = (
            f"This snapshot includes {included} of {reviewed} reviewed questions with the same "
            "rules"
        )
        near_reviewed = _count(info.get("near_reviewed"))
        near_included = _count(info.get("near_included"))
        if near_reviewed is not None and near_included is not None:
            found += (
                f" and {near_included} of {near_reviewed} reviewed questions whose rules differ"
            )
        found += ". "
    ranking = _text(info.get("ranking")) or ""
    if "24-hour" in ranking:
        ranking = (
            "They are ordered by recent trading: each listing's 24-hour volume is ranked against "
            "the other listings on its venue, and the ranks are averaged."
        )
    elif "lifetime" in ranking.lower() and "percentile" in ranking.lower():
        ranking = (
            "They are ordered by lifetime trading volume relative to the other listings on each "
            "venue, averaged across venues."
        )
    if scope and "rank" in scope.lower():
        ranking = ""
    text = " ".join(_e(t) for t in (scope, ranking) if t)
    if found or text:
        parts.append(f"<p>{_e(found)}{text}</p>")
    run = _map(snap.get("archive_run"))
    window, limit = _count(run.get("window_days")), _count(run.get("sample_limit"))
    if window and limit:
        sampling = (
            f"For the tweet consensus, each search covers up to {window} days of posts and scores "
            f"up to {limit} of them."
        )
        if run.get("embargo_seconds") == 3600:
            sampling += " Posts from the last hour are left out."
        prior, weight = _prob(run.get("prior_probability")), run.get("prior_weight")
        if prior is not None and isinstance(weight, (int, float)) and not isinstance(weight, bool):
            sampling += (
                f" It starts at {_pct(prior)}, as if {weight:g} people had said {_pct(prior)}, so "
                "a few posts move it only a little, and old posts less."
            )
        parts.append(
            f"<p>{sampling} It is shown only when at least one account's posts counted. "
            '<a href="method.html#consensus">How the tweet consensus is built</a></p>'
        )
    exclusions = []
    for item in _list(info.get("exclusions")):
        row = _map(item)
        event, reason = _text(row.get("event")), _text(row.get("reason"))
        if event and reason:
            exclusions.append(f"<li><strong>{_e(event)}.</strong> {_e(reason)}</li>")
    if exclusions:
        parts.append(
            f"<h3>Left out because the venues settle differently</h3><ul>{''.join(exclusions)}</ul>"
        )
    return (
        '<details class="oq-about"><summary>How these questions were chosen</summary>'
        f"{''.join(parts)}</details>"
    )


def render_open_questions(snapshot: dict | None) -> str:
    """Return the Open questions page body as escaped HTML (no scripts)."""
    snap = _map(snapshot)
    claims = [_map(c) for c in _list(snap.get("claims")) if isinstance(c, Mapping)]
    near = [_map(c) for c in _list(snap.get("near_matches")) if isinstance(c, Mapping)]
    as_of, arch = _time(snap.get("as_of")), _time(snap.get("archive_as_of"))
    head = (
        '<section class="oq" id="open-questions" aria-labelledby="oq-h">'
        '<header class="pg-head"><h1 id="oq-h">Open questions</h1>'
    )
    download = '<a href="open-questions.json" download>Download the snapshot</a> (JSON)'
    if not claims and not near:
        reason = (
            "This snapshot contains no reviewed open questions."
            if snap
            else "The open-market snapshot is unavailable."
        )
        meta = f'<p class="pg-meta">{download}</p>' if snap else ""
        return head + f'<p class="pg-lede">{reason}</p>{meta}</header></section>'

    items = [(c, False) for c in claims] + [(c, True) for c in near]
    total = len(items)
    with_tc = [(c, n) for c, n in items if _has_estimate(_map(c.get("archive")), as_of)]
    without = [(c, n) for c, n in items if not _has_estimate(_map(c.get("archive")), as_of)]
    on = f" on {_date(as_of)}" if as_of else ""
    lede = (
        f"Market prices{on} for {_plural(total, 'question')} that have not been settled, next to "
        "the tweet consensus where posts gave one."
    )
    if arch is not None:
        lede += f" Posts gave a tweet consensus for {len(with_tc)} of the {total}."
    times = [
        f"Prices observed by {_time_html(as_of)}."
        if as_of
        else "The market snapshot time is unavailable.",
        f"Posts available through {_time_html(arch, date_only=True)}."
        if arch
        else "The posts cutoff is unavailable.",
    ]
    header = (
        head
        + f'<p class="pg-lede">{lede}</p><p class="pg-meta">{" ".join(times)} {download}</p>'
        + "</header>"
    )
    if with_tc and without:
        word = "question has" if len(without) == 1 else "questions have"
        board = (
            _columns()
            + _grouped(with_tc, as_of)
            + f'<details class="oq-more"><summary>{len(without)} more {word} no tweet consensus '
            "yet</summary>" + _columns() + _grouped(without, as_of) + "</details>"
        )
    else:
        note = (
            '<p class="oq-meta">No question has a tweet consensus yet.</p>'
            if not with_tc and arch is not None
            else ""
        )
        board = note + _columns() + _grouped(items, as_of)
    return header + f'<div class="oq-board">{board}</div>' + _selection(snap) + "</section>"


OPEN_QUESTIONS_CSS = r"""
.oq { max-width: 1120px; }
.oq-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.oq-board { margin-top: 1.5rem; }
.oq-cols, .oq-question > summary {
  display: grid; grid-template-columns: minmax(0, 1fr) repeat(3, 6.5rem) 8.5rem;
  gap: .5rem 1rem; align-items: baseline;
}
.oq-cols {
  padding: 0 2.25rem .5rem .5rem; border-bottom: 1px solid var(--ink);
  font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); line-height: 1.3;
}
.oq-c { text-align: right; white-space: nowrap; }
.oq-c-tc { color: var(--tc); }
.oq-shape { width: 9px; height: 9px; margin-right: .35rem; fill: var(--ink); }
.oq-list { list-style: none; margin: 0; padding: 0; }
.oq-q { border-bottom: 1px solid var(--rule); }
.oq-question > summary { list-style: none; cursor: pointer; padding: .75rem 2.25rem .75rem .5rem; position: relative; }
.oq-question > summary::-webkit-details-marker { display: none; }
.oq-question > summary::after {
  content: ""; position: absolute; right: .85rem; top: 1.05rem; width: .4rem; height: .4rem;
  border-right: 1.5px solid var(--ink-3); border-bottom: 1.5px solid var(--ink-3); transform: rotate(45deg);
}
.oq-question[open] > summary::after { transform: rotate(225deg); top: 1.25rem; }
.oq-question > summary:hover { background: var(--hover); }
.oq-question[open] > summary { background: var(--tint); }
.oq-title { font-family: var(--sans); font-weight: 600; line-height: 1.4; color: var(--ink); }
.oq-diff { display: block; margin-top: .25rem; font-size: var(--fs-sm); line-height: 1.45; color: var(--ink-2); max-width: 68ch; }
.oq-diff b { font-weight: 600; color: var(--ink); }
.oq-cell { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.4; }
.oq-cell small { display: block; font-size: var(--fs-xs); font-weight: 400; color: var(--ink-3); white-space: nowrap; }
.oq-tc b { color: var(--tc); font-weight: 700; }
.oq-nil { color: var(--rule-strong); font-weight: 400; }
.oq-none { color: var(--ink-3); font-weight: 400; }
.oq-old, .oq-cell small.oq-old { color: var(--flag); font-weight: 600; white-space: nowrap; }
.oq-icon { width: 12px; height: 12px; margin-right: .25rem; vertical-align: -1px; }
.oq-group {
  font-family: var(--sans); font-size: var(--fs-sm); font-weight: 600; color: var(--ink-2);
  margin: 1.25rem 0 0; padding: 0 .5rem .4rem; border-bottom: 1px solid var(--rule-strong);
}

.oq-detail { padding: .5rem 2.25rem 1.25rem .5rem; font-size: var(--fs-sm); color: var(--ink-2); }
.oq-detail p { max-width: 75ch; margin: .5rem 0; }
.oq-meta { font-size: var(--fs-sm); color: var(--ink-3); }
.oq-cond strong, .oq-tcline strong { color: var(--ink); font-weight: 600; }
.oq-vtable { border-collapse: collapse; width: 100%; margin: .75rem 0; font-variant-numeric: tabular-nums; }
.oq-vtable th, .oq-vtable td { padding: .45rem .75rem .45rem 0; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }
.oq-vtable thead th { font-size: var(--fs-xs); font-weight: 600; color: var(--ink-3); border-bottom-color: var(--rule-strong); }
.oq-vtable tbody th { font-weight: 600; color: var(--ink); width: 16rem; }
.oq-vtable tbody th small { display: block; font-weight: 400; color: var(--ink-3); font-size: var(--fs-xs); margin-top: .1rem; }
.oq-vtable td.oq-r { white-space: nowrap; color: var(--ink); font-weight: 600; width: 6rem; }
.oq-r { text-align: right; }
.oq-tcline { display: flex; gap: .55rem; align-items: baseline; }
.oq-tcline b { color: var(--tc); }
.oq-tckey { width: 8px; height: 8px; flex: none; background: var(--tc); transform: rotate(45deg); }
.oq-hist { margin: .4rem 0; font-size: var(--fs-sm); }
.oq-hist summary, .oq-about > summary, .oq-more > summary { cursor: pointer; width: fit-content; color: var(--ink-2); }
.oq-hist summary:hover, .oq-about > summary:hover, .oq-more > summary:hover { color: var(--ink); }
.oq-hist table { border-collapse: collapse; margin-top: .25rem; font-variant-numeric: tabular-nums; }
.oq-hist th, .oq-hist td { padding: .15rem 1.25rem .15rem 0; border-bottom: 1px solid var(--rule); text-align: left; font-weight: 400; }
.oq-hist .oq-r { text-align: right; }

.oq-more { margin-top: 1.5rem; }
.oq-more > summary { font-weight: 600; font-size: var(--fs-md); color: var(--ink); padding: .5rem .5rem; }
.oq-more[open] > summary { margin-bottom: .75rem; }
.oq-about { margin: 2.5rem 0 0; padding-top: 1rem; border-top: 1px solid var(--rule); font-size: var(--fs-sm); color: var(--ink-2); }
.oq-about > summary { font-weight: 600; }
.oq-about p, .oq-about li { max-width: 75ch; }
.oq-about h3 { font-family: var(--sans); font-size: var(--fs-sm); font-weight: 600; color: var(--ink); margin: 1rem 0 .25rem; }
.oq-about ul { padding-left: 1.1rem; margin: 0; }
.oq-about li { margin: .3rem 0; }

@media (max-width: 760px) {
  .oq-cols { display: none; }
  .oq-question > summary { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .oq-identity { grid-column: 1 / -1; }
  .oq-cell { text-align: left; }
  .oq-cell .oq-sr {
    position: static; width: auto; height: auto; overflow: visible; clip-path: none; display: block;
    font-size: var(--fs-xs); font-weight: 400; color: var(--ink-3);
  }
  .oq-detail { padding-right: .5rem; }
}
"""
