"""The Open questions page: current venue prices beside the tweet consensus for unsettled questions.

Static, escaped HTML with no scripts. Market quotes and the tweet consensus come from different
dates and are never subtracted. Questions with the same rules on every venue come first, then
similar questions whose rules differ. Within each group, questions with a tweet consensus come
first and the rest sit behind one disclosure. Venue prices sit in fixed columns (Polymarket,
Kalshi, Manifold) so they scan down a column. Each question opens onto a venue table (price with
its bid–ask range, recent prices drawn as a small line, closing date, 24-hour trading) and the
tweet consensus with how recent its newest counted post is. Public names:
``OPEN_QUESTIONS_CSS``, ``render_open_questions`` and ``price_basis_note``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from typing import Any
from urllib.parse import urlsplit

__all__ = ["OPEN_QUESTIONS_CSS", "price_basis_note", "render_open_questions"]

OLD_QUOTE_DAYS = 7.0
LONG_TITLE = 90
VENUES = ("polymarket", "kalshi", "manifold")
PLATFORMS = {
    "polymarket": ("Polymarket", ("polymarket.com",)),
    "kalshi": ("Kalshi", ("kalshi.com",)),
    "manifold": ("Manifold", ("manifold.markets",)),
}
# Venue hue tokens (DESIGN.md: Polymarket blue ●, Kalshi green ▲, Manifold violet ■).
TONES = {"polymarket": "--venue-1", "kalshi": "--venue-2", "manifold": "--venue-3"}
SHAPES = {
    "polymarket": '<circle cx="5" cy="5" r="4.2"/>',
    "kalshi": '<path d="M5 .8 9.4 9H.6z"/>',
    "manifold": '<rect x="1" y="1" width="8" height="8"/>',
}
# Official marks, unaltered, beside the column names only (site/logos/TERMS.md). Kalshi
# offers only a wordmark, which stands in for its name with clear space around it.
LOGOS = {
    "polymarket": ("logos/polymarket.svg", 14, 14),
    "kalshi": ("logos/kalshi.svg", 41, 12),
    "manifold": ("logos/manifold.svg", 14, 14),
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
# The same bases as a word or two under a price.
BASIS_SHORT = {
    "last trade": "last trade",
    "midpoint of bid and ask": "midpoint",
    "best ask": "best ask",
    "best bid": "best bid",
    "venue's displayed chance": "shown chance",
}
STATUS_TEXT = {
    "no_qualifying_evidence": "None of the posts found was a forecast that counts.",
    "opened_after_archive": "Trading opened after the latest available posts.",
    "embargoed": "Trading opened within an hour of the latest available posts.",
    "unavailable": "No estimate was recorded for this question.",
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
# Review notes in the snapshot use trading jargon. These rewrites keep their meaning in plain
# words; the snapshot file itself is published unchanged.
REWRITES: tuple[tuple[re.Pattern[str], Any], ...] = (
    (
        re.compile(
            r"The Manifold contract identifies this source event; its title and deadline select "
            r"this constituent\."
        ),
        "Manifold's question links to this market.",
    ),
    (
        re.compile(
            r"Each group ranks native 24-hour activity against other included legs on the same "
            r"venue\."
        ),
        (
            "Within each group, questions that traded more in the last 24 hours, compared with "
            "others on the same venue, come first."
        ),
    ),
    (
        re.compile(
            r"settles a (?:withdrawn campaign|campaign withdrawal) No even if the candidate later "
            r"re-enters and (accepts|wins)"
        ),
        lambda m: (
            "settles NO if the candidate withdraws, even if they later re-enter and " + m[1][:-1]
        ),
    ),
    (
        re.compile(r"^Reviewed open questions found through "),
        "We reviewed open questions found through ",
    ),
    (re.compile(r"\bconstituents\b"), "markets"),
    (re.compile(r"\bconstituent\b"), "market"),
    (re.compile(r"\blegs\b"), "markets"),
    (re.compile(r"\bleg\b"), "market"),
)
TICKER = re.compile(r"\bKX[A-Z0-9]+-\d+[A-Z0-9]*\b")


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


def _plain(value: Any) -> str | None:
    text = _text(value)
    if text is None:
        return None
    for pattern, repl in REWRITES:
        text = pattern.sub(repl, text)
    return text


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


def _short_date(dt: datetime, with_year: bool = True) -> str:
    return f"{dt:%b} {dt.day}, {dt.year}" if with_year else f"{dt:%b} {dt.day}"


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _time_html(dt: datetime | None, date_only: bool = False) -> str:
    if dt is None:
        return "unknown"
    label = _date(dt) if date_only else f"{_date(dt)}, {dt:%H:%M} UTC"
    return f'<time datetime="{_stamp(dt)}">{label}</time>'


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


def _bare(p: float) -> str:
    """A percent without its sign, for the low end of a range (``5–6%``)."""
    return _pct(p).removesuffix("%")


def _age(seconds: float) -> str:
    hours = seconds / 3600
    if hours < 1:
        return "under 1 hour"
    if hours < 48:
        return _plural(int(hours), "hour")
    return _plural(round(hours / 24), "day")


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {many or word + 's'}"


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


def _short_title(title: str) -> tuple[str, bool]:
    """A venue's own long listing title, cut at its first clause or a word boundary."""
    if len(title) <= LONG_TITLE:
        return title, False
    head = title.split(";", 1)[0].strip()
    if len(head) > LONG_TITLE:
        head = head[:LONG_TITLE].rsplit(" ", 1)[0]
    return head.rstrip(" ,;:") + "…", True


def price_basis_note(snapshot: Any) -> str:
    """One sentence on how each venue's open price is taken, from the snapshot's quotes."""
    bases: dict[str, Counter[str]] = {}
    for group in ("claims", "near_matches"):
        for claim in _list(_map(snapshot).get(group)):
            for venue in _list(_map(claim).get("venues")):
                venue = _map(venue)
                platform = _text(venue.get("platform"))
                basis = _text(_map(venue.get("quote")).get("basis"))
                if platform in PLATFORMS and basis:
                    bases.setdefault(platform, Counter())[_basis(basis)] += 1
    if not bases:
        return ""
    by_basis: dict[str, list[str]] = {}
    for platform in VENUES:
        if platform in bases:
            label = bases[platform].most_common(1)[0][0]
            by_basis.setdefault(label, []).append(PLATFORMS[platform][0])
    phrases = {
        "midpoint of bid and ask": "the midpoint of the best bid and ask",
        "venue's displayed chance": "the chance it shows",
    }
    parts = []
    for label, names in by_basis.items():
        who = " and ".join(names) + (" prices are" if len(names) > 1 else "'s price is")
        parts.append(f"{who} {phrases.get(label, 'the ' + label)}")
    return "; ".join(parts) + "."


# ---------------------------------------------------------------- venues


def _points(raw: list[Any], polarity: Any, as_of: datetime | None) -> list[tuple[datetime, float]]:
    pts: list[tuple[datetime, float]] = []
    for item in raw:
        item = _map(item)
        t, p = _time(item.get("t")), _prob(item.get("p"))
        y = _to_yes(p, polarity) if p is not None else None
        if t is not None and y is not None and (as_of is None or t <= as_of):
            pts.append((t, y))
    return sorted(pts, key=lambda x: x[0])


SPARK_W, SPARK_H = 88, 22
SPARK_MIN_SPAN = 0.10


def _spark(pts: list[tuple[datetime, float]], platform: str) -> str:
    """Recent chance of YES as a small line, labelled with its lowest and highest values.

    The line spans at least 10 points of probability, so a move of 1 or 2 points stays flat
    instead of filling the box.
    """
    if len(pts) < 2:
        return '<span class="oq-none">–</span>'
    t0, t1 = pts[0][0].timestamp(), pts[-1][0].timestamp()
    span = (t1 - t0) or 1.0
    lo, hi = min(p for _, p in pts), max(p for _, p in pts)
    height = max(hi - lo, SPARK_MIN_SPAN)
    bottom = min(max(0.0, (lo + hi) / 2 - height / 2), 1.0 - height)
    pad = 3.0

    def xy(t: datetime, p: float) -> tuple[float, float]:
        x = pad + (t.timestamp() - t0) / span * (SPARK_W - 2 * pad)
        y = pad + (1 - (p - bottom) / height) * (SPARK_H - 2 * pad)
        return round(x, 1), round(y, 1)

    coords = [xy(t, p) for t, p in pts]
    line = " ".join(f"{x},{y}" for x, y in coords)
    ex, ey = coords[-1]
    end = {
        "polymarket": f'<circle cx="{ex}" cy="{ey}" r="2.4"/>',
        "kalshi": f'<path d="M{ex} {ey - 2.8}l2.6 4.6h-5.2z"/>',
        "manifold": f'<rect x="{ex - 2.2}" y="{ey - 2.2}" width="4.4" height="4.4"/>',
    }.get(platform, f'<circle cx="{ex}" cy="{ey}" r="2.2"/>')
    span_txt = _pct(lo) if _pct(lo) == _pct(hi) else f"{_bare(lo)}–{_pct(hi)}"
    spoken = span_txt.replace("&lt;", "under ").replace("&gt;", "over ")
    label = (
        f"Chance of YES from {_short_date(pts[0][0], False)} to {_short_date(pts[-1][0])}: "
        f"between {spoken}, {_pct(pts[-1][1]).replace('&lt;', 'under ')} at the end"
    )
    tone = TONES.get(platform, "--ink-3")
    return (
        f'<span class="oq-spark"><svg viewBox="0 0 {SPARK_W} {SPARK_H}" width="{SPARK_W}" '
        f'height="{SPARK_H}" role="img" aria-label="{_e(label)}" style="--tone: var({tone})">'
        f'<polyline points="{line}"/>{end}</svg>'
        f'<small aria-hidden="true">{span_txt}</small></span>'
    )


def _volume(v: Mapping[str, Any]) -> str:
    amount, unit = v.get("volume_24h"), _text(v.get("volume_unit"))
    if (
        isinstance(amount, (int, float))
        and not isinstance(amount, bool)
        and math.isfinite(amount)
        and amount >= 0
        and unit
    ):
        return f"${amount:,.0f}" if unit == "USD" else f"{amount:,.0f} {_e(unit)}"
    return '<span class="oq-none">–</span>'


def _venue(v: Mapping[str, Any], as_of: datetime | None) -> dict[str, Any]:
    """A venue's column cell, its row in the detail table and its daily prices."""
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
    old = False
    if native is None:
        price = '<span class="oq-none">No price recorded</span>'
        cell = '<span class="oq-none">No quote</span>'
    elif observed is None or (as_of is not None and observed > as_of):
        yes = None
        price = '<span class="oq-none">No dated quote at the snapshot</span>'
        cell = '<span class="oq-none">No quote</span>'
    elif yes is None:
        price = cell = '<span class="oq-none">Not shown</span>'
        notes.append("Its direction could not be checked against the question.")
    else:
        price = f"<b>{_pct(yes)} YES</b>"
        cell = _pct(yes)
        if polarity == -1:
            notes.append(f"Asks the opposite question. Its own price: {_pct(native)}.")
        if as_of is not None and observed is not None:
            old = (as_of - observed).total_seconds() > OLD_QUOTE_DAYS * 86400
        basis = BASIS_SHORT.get(_basis(quote.get("basis")))
        bid, ask = _prob(quote.get("bid")), _prob(quote.get("ask"))
        spread = ""
        if bid is not None and ask is not None and bid <= ask:
            low, high = (1 - ask, 1 - bid) if polarity == -1 else (bid, ask)
            spread = f"{_bare(low)}–{_pct(high)}"
        if basis == "midpoint" and spread:
            price += f'<small aria-hidden="true">midpoint of {spread}</small>'
        elif basis or spread:
            shown = " · ".join(x for x in (basis, spread and "bid–ask " + spread) if x)
            price += f'<small aria-hidden="true">{shown}</small>'
        if spread:
            price += f'<span class="oq-sr">. YES bid {_pct(low)}, ask {_pct(high)}.</span>'
        if old:
            age = _age((as_of - observed).total_seconds())  # type: ignore[operator]
            cell += f'<small class="oq-old">{ICON_OLD}{age} old</small>'

    seen = '<span class="oq-none">–</span>'
    if native is not None and observed is not None:
        same_day = as_of is not None and observed.date() == as_of.date()
        when = f"{observed:%H:%M} UTC" if same_day else _short_date(observed)
        seen = f'<time datetime="{_stamp(observed)}">{when}</time>'
        if as_of is not None and observed > as_of:
            seen += "<small>after the snapshot</small>"
        elif old:
            seen += f'<small class="oq-old">{ICON_OLD}older than 7 days</small>'
        trade = _time(quote.get("last_trade_at"))
        if trade and (as_of is None or trade <= as_of):
            seen += f'<small>last trade <time datetime="{_stamp(trade)}">{_short_date(trade)}</time></small>'

    closes = _time(v.get("closes_at"))
    close_html = '<span class="oq-none">–</span>'
    if closes is not None:
        close_html = f'<time datetime="{_stamp(closes)}">{_short_date(closes)}</time>'
        if as_of is not None and closes <= as_of:
            close_html = "closed " + close_html

    own_title = _text(v.get("title"))
    listed = ""
    if own_title:
        shown, cut = _short_title(own_title)
        tip = f' title="{_e(own_title)}"' if cut else ""
        listed = f'<small{tip}>Listed as "{_e(shown)}"</small>'
        if cut:
            listed += f"<small>({name}'s title, shortened)</small>"
    extra = "".join(f"<small>{n}</small>" for n in notes)
    pts = _points(_list(v.get("history")), polarity, as_of)
    tone = f' style="--tone: var({TONES[platform]})"' if platform else ""
    row = (
        f'<tr><th scope="row"><span class="oq-vname"{tone}>{_shape(platform)}{name_html}</span>'
        f"{listed}{extra}</th>"
        f'<td class="oq-r oq-price">{price}</td>'
        f"<td>{_spark(pts, platform or '')}</td>"
        f'<td>{close_html}</td><td class="oq-r">{_volume(v)}</td><td class="oq-seen">{seen}</td></tr>'
    )
    return {"platform": platform or "", "name": name, "cell": cell, "row": row, "points": pts}


def _daily(venues: list[dict[str, Any]]) -> str:
    """Every recorded daily price, one column per venue, newest first."""
    shown = [v for v in venues if len(v["points"]) >= 2]
    if not shown:
        return ""
    days: dict[Any, dict[str, float]] = {}
    for i, v in enumerate(shown):
        for t, p in v["points"]:
            days.setdefault(t.date(), {})[str(i)] = p
    heads = "".join(f'<th scope="col" class="oq-r">{v["name"]}</th>' for v in shown)
    rows = "".join(
        f'<tr><th scope="row"><time datetime="{day.isoformat()}">'
        f"{_short_date(datetime(day.year, day.month, day.day))}</time></th>"
        + "".join(
            f'<td class="oq-r">{_pct(vals[str(i)]) if str(i) in vals else "–"}</td>'
            for i in range(len(shown))
        )
        + "</tr>"
        for day, vals in sorted(days.items(), reverse=True)
    )
    return (
        '<details class="oq-hist"><summary>Daily prices</summary>'
        f'<table><thead><tr><th scope="col">Date</th>{heads}</tr></thead>'
        f"<tbody>{rows}</tbody></table></details>"
    )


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


def _people(n: int) -> str:
    return _plural(n, "person", "people")


def _recency(latest: datetime, end: datetime) -> str:
    """The newest counted post, the end of the posts and the days between, as a strip."""
    days = _age((end - latest).total_seconds())
    return (
        '<span class="oq-recency">'
        f'<span><time datetime="{_stamp(latest)}">{_short_date(latest, latest.year != end.year)}</time>'
        "<small>newest post that counted</small></span>"
        f'<span class="oq-recency-gap" aria-hidden="true"><i></i><small>{days}</small></span>'
        f'<span><time datetime="{_stamp(end)}">{_short_date(end)}</time><small>posts end</small></span>'
        f'<span class="oq-sr">, {days} before the posts end</span></span>'
    )


def _consensus(a: Mapping[str, Any], snapshot_time: datetime | None) -> tuple[str, str]:
    """Return the column cell and the line for the detail panel."""
    sampled = _count(a.get("n_sampled"))
    end, latest = _time(a.get("as_of")), _time(a.get("latest_post_at"))
    read = f"{_plural(sampled, 'post')} read" if sampled is not None else ""
    if _has_estimate(a, snapshot_time):
        p, authors = _prob(a.get("p_yes")), _count(a.get("n_authors"))
        posts = _count(a.get("n_posts"))
        cell = f"<b>{_pct(p)}</b><small>{_people(authors)}</small>"  # type: ignore[arg-type]
        chips = [_people(authors), f"{_plural(posts, 'post')} counted"]  # type: ignore[arg-type]
        if read:
            chips.append(read)
        text = (
            f"<strong>Tweet consensus</strong> <b>{_pct(p)} YES</b>"  # type: ignore[arg-type]
            f'<span class="oq-chips">{" · ".join(chips)}</span>' + _recency(latest, end)  # type: ignore[arg-type]
        )
        return cell, text
    status = _text(a.get("status"))
    if status == "historical_estimate":
        reason = "No dated estimate with a contributing person is available."
    else:
        reason = STATUS_TEXT.get(status or "", STATUS_TEXT["unavailable"])
    through = f" Posts through {_time_html(end, date_only=True)}." if end else ""
    count = f" {read}." if read else ""
    cell = '<span class="oq-nil" aria-hidden="true">–</span><span class="oq-sr">none</span>'
    return cell, (
        f'<strong>No tweet consensus.</strong> <span class="oq-quiet">{reason}{count}{through}</span>'
    )


# ---------------------------------------------------------------- question


def _anchor(c: Mapping[str, Any]) -> str:
    raw = _text(c.get("id")) or _text(c.get("title")) or "question"
    return "q-" + re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")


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
        reason = _plain(c.get("rule_difference")) or "The specific rule difference is unavailable."
        difference = f'<span class="oq-diff">{_e(reason)}</span>'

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
    cond_html = (
        f'<p class="oq-cond"><strong>What counts as YES.</strong> {_e(cond)}</p>'
        if cond
        else '<p class="oq-cond">No reviewed YES condition was recorded.</p>'
    )
    review = c.get("review")
    review_txt = _plain(review) or (
        _plain(_map(review).get("note")) if isinstance(review, Mapping) else None
    )
    if near and review_txt == _plain(c.get("rule_difference")):
        review_txt = None
    review_html = (
        '<details class="oq-hist"><summary>How the listings were matched</summary>'
        f"<p>{_e(review_txt)}</p></details>"
        if review_txt
        else ""
    )
    table = (
        '<div class="oq-vwrap"><table class="oq-vtable"><thead><tr><th scope="col">Venue</th>'
        '<th scope="col" class="oq-r">Chance of YES</th>'
        '<th scope="col">Daily prices</th><th scope="col">Closes</th>'
        '<th scope="col" class="oq-r">Traded, 24 h</th><th scope="col">Price taken</th>'
        f"</tr></thead><tbody>{''.join(v['row'] for v in venues)}</tbody></table></div>"
        if venues
        else '<p class="oq-none">No venue listings were recorded.</p>'
    )
    meta_html = f'<p class="oq-meta">{" · ".join(meta)}</p>' if meta else ""
    return (
        f'<li class="oq-q" id="{_e(_anchor(c))}"><details class="oq-question"><summary>'
        f'<span class="oq-identity"><span class="oq-title">{title}</span>{difference}</span>'
        f'{"".join(cells)}<span class="oq-cell oq-tc"><span class="oq-sr">Tweet consensus: </span>'
        f'{tc_cell}</span></summary><div class="oq-detail">{meta_html}{cond_html}{table}'
        '<p class="oq-tcline"><span class="oq-tckey" aria-hidden="true"></span>'
        f"{tc_text}</p>"
        f"{_daily(venues)}{review_html}</div></details></li>"
    )


def _column_head(platform: str) -> str:
    name = PLATFORMS[platform][0]
    src, w, h = LOGOS[platform]
    if platform == "kalshi":
        # The wordmark is the name; it keeps its own colour and clear space (TERMS.md).
        mark = f'<img class="oq-wordmark" src="{src}" width="{w}" height="{h}" alt="{name}">'
        return f'<span class="oq-c">{mark}</span>'
    mark = f'<img class="oq-logo" src="{src}" width="{w}" height="{h}" alt="">'
    return f'<span class="oq-c">{mark}<span>{name}</span></span>'


def _columns() -> str:
    heads = "".join(_column_head(p) for p in VENUES)
    return (
        '<div class="oq-cols" aria-hidden="true"><span>Question</span>'
        f'{heads}<span class="oq-c oq-c-tc">Tweet consensus</span></div>'
    )


def _rows(items: list[tuple[Mapping[str, Any], bool]], as_of: datetime | None) -> str:
    return (
        '<ol class="oq-list">' + "".join(_row(c, as_of, near=near) for c, near in items) + "</ol>"
    )


def _covered(c: Mapping[str, Any], as_of: datetime | None) -> bool:
    return _has_estimate(_map(c.get("archive")), as_of)


def _group(items: list[tuple[Mapping[str, Any], bool]], as_of: datetime | None) -> str:
    """One group's questions. When only some have a tweet consensus, the rest sit behind one
    disclosure at the end of the group, so a group never hides behind the one after it."""
    shown = [(c, n) for c, n in items if _covered(c, as_of)]
    rest = [(c, n) for c, n in items if not _covered(c, as_of)]
    if not (shown and rest):
        return _rows(items, as_of)
    word = "question has" if len(rest) == 1 else "questions have"
    return (
        _rows(shown, as_of)
        + f'<details class="oq-more"><summary>{len(rest)} more {word} no tweet consensus '
        "yet</summary>" + _columns() + _rows(rest, as_of) + "</details>"
    )


def _board(
    same: list[tuple[Mapping[str, Any], bool]],
    differ: list[tuple[Mapping[str, Any], bool]],
    as_of: datetime | None,
) -> str:
    """Questions with the same rules first, then similar ones whose rules differ."""
    out = _columns()
    if same and differ:
        out += '<h2 class="oq-group">Same rules on every venue</h2>'
    if same:
        out += _group(same, as_of)
    if differ:
        out += '<h2 class="oq-group">Similar questions with different rules</h2>' + _group(
            differ, as_of
        )
    return out


def _start(run: Mapping[str, Any]) -> str | None:
    """Where this run's tweet consensus starts and how much that start weighs."""
    prior, weight = _prob(run.get("prior_probability")), run.get("prior_weight")
    if (
        prior is None
        or not isinstance(weight, (int, float))
        or isinstance(weight, bool)
        or not math.isfinite(weight)
    ):
        return None
    return f"{_pct(prior)}, weighted as {weight:g} {'voice' if weight == 1 else 'voices'}"


def _forecasts_only(run: Mapping[str, Any]) -> bool:
    """Whether the run counts only posts confirmed as the author's own forecast."""
    return (_text(run.get("policy")) or "").startswith("explorer-direct-forecasts-")


def _settings(snap: Mapping[str, Any]) -> str:
    """The settings this snapshot's tweet consensus was built with, as one labelled row."""
    run = _map(snap.get("archive_run"))
    items: list[tuple[str, str]] = []
    start = _start(run)
    if start:
        items.append(("Starts at", start))
    if _forecasts_only(run):
        items.append(("Posts counted", "own forecasts only"))
    window = _count(run.get("window_days"))
    if window:
        items.append(("Posts searched", f"the {window} days before"))
    limit = _count(run.get("sample_limit"))
    if limit:
        items.append(("Posts read", f"up to {limit} per question"))
    embargo = _count(run.get("embargo_seconds"))
    if embargo:
        age = (
            _plural(embargo // 3600, "hour") if embargo % 3600 == 0 else _plural(embargo, "second")
        )
        items.append(("Posts at least", f"{age} old"))
    model = _text(run.get("model"))
    if model:
        items.append(("Read by", f"<code>{_e(model)}</code>"))
    if not items:
        return ""
    specs = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in items)
    return (
        '<div class="oq-spec"><p class="oq-spec-title">Tweet consensus settings for these '
        f'questions</p><dl>{specs}</dl><p class="oq-spec-link"><a href="method.html#settings">'
        "How they differ from the study</a></p></div>"
    )


def _shown_above(event: str, near: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Near-match questions whose Kalshi listing belongs to a ticker the exclusion names."""
    tickers = TICKER.findall(event)
    found = []
    for c in near:
        ids = [
            _text(_map(v).get("native_id")) or ""
            for v in _list(c.get("venues"))
            if _map(v).get("platform") == "kalshi"
        ]
        if any(i == t or i.startswith(t + "-") for t in tickers for i in ids):
            found.append(c)
    return found


def _consensus_note(run: Mapping[str, Any]) -> str:
    """How this run's tweet consensus is built, where it differs from the study's recipe."""
    sentences = []
    if _forecasts_only(run):
        sentences.append(
            "For these questions, a post counts only if a second check confirms it is the "
            "author's own forecast."
        )
    start = _start(run)
    shown = "shown only when at least 1 person's posts counted"
    sentences.append(
        f"The tweet consensus starts at {start}, and is {shown}."
        if start
        else f"The tweet consensus is {shown}."
    )
    return (
        f'<p id="oq-consensus">{" ".join(sentences)} '
        '<a href="method.html#consensus">How the study builds its tweet consensus</a></p>'
    )


def _selection(snap: Mapping[str, Any], near: list[Mapping[str, Any]]) -> str:
    info = _map(snap.get("discovery"))
    basis = price_basis_note(snap)
    parts: list[str] = [
        (
            "<p>Each price is the chance of YES for the question as worded here, under that "
            "venue's own rules. Where a venue asks the opposite question, its price is turned "
            f"around (100% minus the price). {_e(basis)} Prices taken more than 7 days before "
            "the snapshot are marked.</p>"
        )
    ]
    scope = _plain(snap.get("discovery")) or _plain(info.get("scope"))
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
            found += f" and {near_included} of {near_reviewed} whose rules differ"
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
    if scope and ("rank" in scope.lower() or "come first" in scope):
        ranking = ""
    text = " ".join(_e(t) for t in (scope, ranking) if t)
    if found or text:
        parts.append(f"<p>{_e(found)}{text}</p>")
    run = _map(snap.get("archive_run"))
    if run:
        parts.append(_consensus_note(run))
    exclusions = []
    linked = False
    for item in _list(info.get("exclusions")):
        row = _map(item)
        event, reason = _text(row.get("event")), _plain(row.get("reason"))
        if not (event and reason):
            continue
        above = _shown_above(event, near)
        where = ""
        if above:
            linked = True
            links = ", ".join(
                f'<a href="#{_e(_anchor(c))}">{_e(_text(c.get("title")) or "question")}</a>'
                for c in above
            )
            where = f' <span class="oq-above">Shown above: {links}</span>'
        exclusions.append(f"<li><strong>{_e(event)}.</strong> {_e(reason)}{where}</li>")
    if exclusions:
        cross = (
            '<p>Some appear above under "Similar questions with different rules".</p>'
            if linked
            else ""
        )
        parts.append(
            f"<h3>Left out of the questions with the same rules</h3>{cross}"
            f"<ul>{''.join(exclusions)}</ul>"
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

    same, differ = [(c, False) for c in claims], [(c, True) for c in near]
    total = len(same) + len(differ)
    with_tc = sum(_covered(c, as_of) for c in claims + near)
    on = f" on {_date(as_of)}" if as_of else ""
    noun = "unsettled question" if total == 1 else "unsettled questions"
    lede = f"Market prices for {total:,} {noun}{on}."
    if arch is not None:
        if total == 1:
            lede += f" Posts gave {'a' if with_tc else 'no'} tweet consensus for it."
        elif not with_tc:
            lede += " Posts gave a tweet consensus for none of them."
        else:
            lede += f" Posts gave a tweet consensus for {with_tc} of them."
    facts = [
        ("Prices taken", _time_html(as_of) if as_of else "unknown"),
        ("Posts through", _time_html(arch, date_only=True) if arch else "unknown"),
        ("Snapshot", '<a href="open-questions.json" download>Download (JSON)</a>'),
    ]
    facts_html = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
    header = (
        head
        + f'<p class="pg-lede">{lede}</p></header>'
        + f'<dl class="oq-facts">{facts_html}</dl>'
        + _settings(snap)
    )
    note = (
        '<p class="oq-meta">No question has a tweet consensus yet.</p>'
        if not with_tc and arch is not None
        else ""
    )
    board = note + _board(same, differ, as_of)
    return header + f'<div class="oq-board">{board}</div>' + _selection(snap, near) + "</section>"


OPEN_QUESTIONS_CSS = r"""
.oq { max-width: 1120px; }
.oq-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.oq code { font-family: var(--mono); font-size: var(--fs-xs); }

.oq-facts { display: flex; flex-wrap: wrap; gap: .35rem 2rem; margin: .5rem 0 0; font-size: var(--fs-sm); }
.oq-facts div { display: flex; gap: .5rem; align-items: baseline; }
.oq-facts dt { color: var(--ink-3); }
.oq-facts dd { margin: 0; color: var(--ink); }
.oq-spec {
  display: flex; flex-wrap: wrap; align-items: baseline; gap: .3rem 1.25rem; margin: 1rem 0 0;
  padding: .55rem .75rem; border: 1px solid var(--rule); border-radius: var(--radius);
  font-size: var(--fs-xs); color: var(--ink-2); width: fit-content; max-width: 100%;
}
.oq-spec-title { margin: 0; font-weight: 600; color: var(--ink); }
.oq-spec dl { display: contents; }
.oq-spec dl div { display: flex; gap: .35rem; }
.oq-spec dt { color: var(--ink-3); }
.oq-spec dd { margin: 0; color: var(--ink); font-weight: 600; }
.oq-spec-link { margin: 0; }

.oq-board { margin-top: 1.75rem; }
.oq-cols, .oq-question > summary {
  display: grid; grid-template-columns: minmax(0, 1fr) repeat(3, 7.25rem) 8.5rem;
  gap: .5rem 1rem; align-items: baseline;
}
.oq-cols {
  padding: 0 2.25rem .5rem .5rem; border-bottom: 1px solid var(--ink); align-items: center;
  font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); line-height: 1.3;
}
.oq-c { display: flex; justify-content: flex-end; align-items: center; gap: .4rem; white-space: nowrap; }
.oq-logo { display: block; width: 14px; height: 14px; }
.oq-wordmark { display: block; width: 41px; height: 12px; margin: 0 0 0 8px; }
.oq-c-tc { color: var(--tc); }
.oq-shape { width: 9px; height: 9px; margin-right: .35rem; fill: var(--tone, var(--ink)); flex: none; }
.oq-list { list-style: none; margin: 0; padding: 0; }
.oq-q { border-bottom: 1px solid var(--rule); scroll-margin-top: 1rem; }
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
.oq-cell { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.4; }
.oq-cell small { display: block; font-size: var(--fs-xs); font-weight: 400; color: var(--ink-3); white-space: nowrap; }
.oq-tc b { color: var(--tc); font-weight: 700; }
.oq-nil { color: var(--rule-strong); font-weight: 400; }
.oq-none { color: var(--ink-3); font-weight: 400; }
.oq-old, .oq-cell small.oq-old { color: var(--flag); font-weight: 600; white-space: nowrap; }
.oq-icon { width: 12px; height: 12px; margin-right: .25rem; vertical-align: -1px; }
.oq-group {
  font-family: var(--sans); font-size: var(--fs-sm); font-weight: 600; color: var(--ink-2); line-height: 1.4;
  margin: 1.25rem 0 0; padding: 0 .5rem .4rem; border-bottom: 1px solid var(--rule-strong);
}

.oq-detail { padding: .5rem 2.25rem 1.25rem .5rem; font-size: var(--fs-sm); color: var(--ink-2); }
.oq-detail p { max-width: 75ch; margin: .5rem 0; }
.oq-meta { font-size: var(--fs-sm); color: var(--ink-3); }
.oq-cond strong, .oq-tcline strong { color: var(--ink); font-weight: 600; }
.oq-vwrap { overflow-x: auto; margin: .75rem 0; }
.oq-vtable { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
.oq-vtable th, .oq-vtable td { padding: .5rem 1.25rem .5rem 0; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }
.oq-vtable th:last-child, .oq-vtable td:last-child { padding-right: 0; }
.oq-vtable thead th { font-size: var(--fs-xs); font-weight: 600; color: var(--ink-3); border-bottom-color: var(--rule-strong); white-space: nowrap; }
.oq-vtable tbody th { font-weight: 400; color: var(--ink-3); width: 15rem; }
.oq-vtable small { display: block; font-size: var(--fs-xs); font-weight: 400; color: var(--ink-3); margin-top: .1rem; }
.oq-vname { display: inline-flex; align-items: center; font-weight: 600; color: var(--tone, var(--ink)); }
.oq-vname a { color: inherit; }
.oq-vtable td { color: var(--ink); white-space: nowrap; }
.oq-price b { font-weight: 700; }
.oq-r { text-align: right; }
.oq-vtable th.oq-r, .oq-vtable td.oq-r { text-align: right; }
.oq-spark { display: inline-flex; align-items: center; gap: .5rem; }
.oq-spark svg { display: block; overflow: visible; }
.oq-spark polyline { fill: none; stroke: var(--tone); stroke-width: 1.5; stroke-linejoin: round; stroke-linecap: round; }
.oq-spark svg > circle, .oq-spark svg > path, .oq-spark svg > rect { fill: var(--tone); }
.oq-spark small { display: inline; margin: 0; color: var(--ink-3); }
.oq-seen small { white-space: nowrap; }

.oq-tcline { display: flex; flex-wrap: wrap; gap: .35rem .65rem; align-items: baseline; margin: .9rem 0 .5rem; }
.oq-tcline b { color: var(--tc); font-weight: 700; }
.oq-tckey { width: 8px; height: 8px; flex: none; background: var(--tc); transform: rotate(45deg); align-self: center; }
.oq-chips { color: var(--ink-2); }
.oq-quiet { color: var(--ink-2); }
.oq-recency { display: inline-flex; align-items: flex-start; gap: .5rem; margin-left: .5rem; }
.oq-recency > span { display: grid; line-height: 1.3; }
.oq-recency time { color: var(--ink); font-weight: 600; }
.oq-recency small { font-size: var(--fs-xs); color: var(--ink-3); }
.oq-recency-gap { min-width: 6rem; text-align: center; padding-top: .55rem; }
.oq-recency-gap i { display: block; height: 0; border-top: 1.5px dashed var(--rule-strong); margin-bottom: .1rem; }
.oq-hist { margin: .4rem 0; font-size: var(--fs-sm); }
.oq-hist summary, .oq-about > summary, .oq-more > summary { cursor: pointer; width: fit-content; color: var(--ink-2); }
.oq-hist summary:hover, .oq-about > summary:hover, .oq-more > summary:hover { color: var(--ink); }
.oq-hist table { border-collapse: collapse; margin-top: .25rem; font-variant-numeric: tabular-nums; }
.oq-hist th, .oq-hist td { padding: .15rem 1.25rem .15rem 0; border-bottom: 1px solid var(--rule); text-align: left; font-weight: 400; }
.oq-hist thead th { font-size: var(--fs-xs); font-weight: 600; color: var(--ink-3); }
.oq-hist .oq-r { text-align: right; }

.oq-more { margin-top: 1.5rem; }
.oq-more > summary { font-weight: 600; font-size: var(--fs-md); color: var(--ink); padding: .5rem .5rem; }
.oq-more[open] > summary { margin-bottom: .75rem; }
.oq-about { margin: 2.5rem 0 0; padding-top: 1rem; border-top: 1px solid var(--rule); font-size: var(--fs-sm); color: var(--ink-2); }
.oq-about > summary { font-weight: 600; }
.oq-about p, .oq-about li { max-width: 75ch; }
.oq-about h3 { font-family: var(--sans); font-size: var(--fs-sm); font-weight: 600; color: var(--ink); margin: 1.25rem 0 .25rem; }
.oq-about ul { padding-left: 1.1rem; margin: 0; }
.oq-about li { margin: .4rem 0; }
.oq-above { display: block; color: var(--ink-3); }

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
  .oq-recency { margin-left: 0; }
}
"""
