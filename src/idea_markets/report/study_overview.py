"""Study-wide overview fragment for the Community Archive x prediction-market explorer.

Renders the frozen-default T−7d paired comparison (accuracy, archive coverage, timing,
domain and venue breakdowns) as static, escaped HTML with native-CSS graphics and no
scripts. Public names: ``OVERVIEW_CSS`` and ``render_study_overview``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from typing import Any

__all__ = ["OVERVIEW_CSS", "render_study_overview"]

TIE_EPS = 1e-10
VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
VENUE_ORDER = ("polymarket", "kalshi", "manifold")
COUNT_KEYS = (
    "n", "archive_closer", "market_closer", "ties", "no_signal",
    "archive_correct", "market_correct", "archive_undecided", "market_undecided",
)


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


def _stats(raw: Any) -> dict[str, Any]:
    r = _map(raw)
    out: dict[str, Any] = {k: _int(r.get(k)) for k in COUNT_KEYS}
    out["archive_brier"] = _num(r.get("archive_brier"))
    out["market_brier"] = _num(r.get("market_brier"))
    return out


def _paired(s: Mapping[str, Any]) -> bool:
    return bool(s.get("n")) and s.get("archive_brier") is not None and s.get("market_brier") is not None


# ---------------------------------------------------------------- formatting

def _q(n: int) -> str:
    return f"{n} question" if n == 1 else f"{n} questions"


def _na(v: int | None) -> str:
    return "n/a" if v is None else str(v)


def _num_html(text: str) -> str:
    return f'<span class="so-num">{text}</span>'


def _gap(d: float) -> str:
    a = abs(d)
    if a <= TIE_EPS:
        return "0"
    return "<0.001" if a < 0.0005 else f"{a:.3f}"


def _days(d: float) -> str:
    a = abs(d)
    if a == 0:
        return "0 days"
    return "less than 0.1 days" if a < 0.05 else f"{a:.1f} days"


def _pct(p: float | None) -> str | None:
    if p is None or not 0.0 < p < 1.0:
        return None
    x = p * 100
    return f"{round(x)}%" if abs(x - round(x)) < 1e-9 else f"{x:.1f}%"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _pos(v: float, hi: float) -> float:
    return max(0.0, min(100.0, v / hi * 100.0))


# ---------------------------------------------------------------- opening

def _headline(h: Mapping[str, Any]) -> str:
    if not _paired(h):
        return "No paired forecasts a week out"
    gap = h["archive_brier"] - h["market_brier"]
    if abs(gap) <= TIE_EPS:
        return "Markets and the archive had the same average error a week out"
    if gap > 0:
        return "Market prices had lower average error a week out"
    return "Archive estimates had lower average error a week out"


def _dek(h: Mapping[str, Any], n_claims: int | None) -> str:
    if not _paired(h):
        return "No question had both a market price and an archive estimate seven days before its study endpoint."
    n = h["n"]
    sample_size = f"{n} of {_q(n_claims)}" if n_claims and n < n_claims else _q(n)
    ties = h["ties"]
    tie = f" They tied on {ties}." if ties else ""
    mean_advantage = h["archive_brier"] - h["market_brier"]
    wins_advantage = h["market_closer"] - h["archive_closer"]
    difference = (
        " The average favors the other source because larger misses count more."
        if abs(mean_advantage) > TIE_EPS and mean_advantage * wins_advantage < 0 else ""
    )
    return (
        f"We compared market prices with estimates from archived Twitter posts on {sample_size}. "
        f"A week before the study endpoint, prices were closer on {_num_html(str(h['market_closer']))} "
        f"and the archive on {_num_html(str(h['archive_closer']))}.{tie}{difference}"
    )


# ---------------------------------------------------------------- accuracy panel

def _scale(hi: float) -> str:
    step = 0.1 if hi <= 0.4 else 0.2 if hi <= 0.8 else 0.25
    ticks, t = [], 0.0
    while t <= hi + 1e-9:
        if abs(t - 0.25) >= 0.12 * hi:
            ticks.append(round(t, 2))
        t += step
    spans = [
        f'<span class="so-tick{" so-tick-end" if _pos(v, hi) > 96 else ""}" '
        f'style="left:{_pos(v, hi):.2f}%">{v:g}</span>'
        for v in ticks
    ]
    ref = f"{_pos(0.25, hi):.2f}"
    spans.append(f'<span class="so-tick so-tick-ref" style="left:{ref}%">0.25</span>')
    spans.append(f'<span class="so-reflab" style="left:{ref}%">always 50%</span>')
    return f'<div class="so-scale" aria-hidden="true">{"".join(spans)}</div>'


def _split(s: Mapping[str, Any]) -> str:
    n, ac, mc, ties = s["n"], s["archive_closer"], s["market_closer"], s["ties"]
    if ac is None or mc is None:
        return ""
    segs = [(ac, "so-c-a"), (ties or 0, "so-c-t"), (mc, "so-c-m")]
    bar = "".join(
        f'<span class="{cls}" style="flex:{c} 1 0"></span>' for c, cls in segs if c > 0
    )
    tie_txt = f" · tied {ties}" if ties is not None else ""
    return (
        f'<div class="so-split" aria-hidden="true">{bar}</div>'
        f'<p class="so-split-t">Closer to the outcome: archive {ac}{tie_txt} · market {mc}, of {n}</p>'
    )


def _dumbbell(label: str, s: Mapping[str, Any], hi: float) -> str:
    if not _paired(s):
        note = "none in this sample" if s.get("n") == 0 else "no paired scores"
        return (f'<li class="so-row"><span class="so-row-l">{label}</span>'
                f'<span class="so-row-v">{note}</span></li>')
    n, a, m = s["n"], s["archive_brier"], s["market_brier"]
    pa, pm = _pos(a, hi), _pos(m, hi)
    gap = a - m
    diff = ("Same mean" if abs(gap) <= TIE_EPS
            else f"Market mean lower by {_gap(gap)}" if gap > 0
            else f"Archive mean lower by {_gap(gap)}")
    return (
        f'<li class="so-row"><span class="so-row-l">{label} <span class="so-n">n = {n}</span></span>'
        f'<span class="so-row-v"><span class="so-key so-key-m" aria-hidden="true"></span>Market '
        f'{_num_html(f"{m:.3f}")} <span class="so-key so-key-a" aria-hidden="true"></span>Archive '
        f'{_num_html(f"{a:.3f}")}<span class="so-diff">{diff}</span></span>'
        f'<div class="so-track" aria-hidden="true">'
        f'<span class="so-ref" style="left:{_pos(0.25, hi):.2f}%"></span>'
        f'<span class="so-link" style="left:{min(pa, pm):.2f}%;width:{abs(pa - pm):.2f}%"></span>'
        f'<span class="so-mk so-mk-m" style="left:{pm:.2f}%"></span>'
        f'<span class="so-mk so-mk-a" style="left:{pa:.2f}%"></span></div>'
        f"{_split(s)}</li>"
    )


def _direction_table(s: Mapping[str, Any]) -> str:
    n = s["n"]
    vals = [s["market_correct"], s["market_undecided"], s["archive_correct"], s["archive_undecided"]]
    if not n or any(v is None for v in vals):
        return ""
    mc, mu, ac, au = vals
    mw, aw = n - mc - mu, n - ac - au
    if mw < 0 or aw < 0:
        return ""
    return (
        '<table class="so-mini"><caption>'
        f"Which side each source favored across {_q(n)}."
        '</caption><thead><tr><th scope="col">Source</th><th scope="col">Correct side</th>'
        '<th scope="col">Wrong side</th><th scope="col">At 50%</th></tr></thead><tbody>'
        f'<tr><th scope="row">Market prices</th><td>{mc}</td><td>{mw}</td><td>{mu}</td></tr>'
        f'<tr><th scope="row">Archived posts</th><td>{ac}</td><td>{aw}</td><td>{au}</td></tr>'
        "</tbody></table>"
    )


def _accuracy_panel(h: Mapping[str, Any], cov: Mapping[str, Any]) -> str:
    head = ('<section class="so-panel" aria-labelledby="so-acc-h">'
            '<h2 id="so-acc-h">How accurate were the forecasts?</h2>'
            '<p class="so-cap">Each point shows mean Brier score, the average squared gap between a forecast '
            "and the outcome. A score of 0 is perfect. Always guessing 50% scores 0.25. "
            "Lower scores mean forecasts were closer to "
            "the outcome.</p>")
    if not _paired(h):
        return head + '<p class="so-answer">No paired scores to plot.</p></section>'
    vals = [h["archive_brier"], h["market_brier"]]
    if _paired(cov):
        vals += [cov["archive_brier"], cov["market_brier"]]
    hi = min(1.0, max(0.3, math.ceil(max(vals) * 20 + 1e-9) / 20))
    if max(vals) > hi - 0.01 and hi < 1.0:
        hi = min(1.0, hi + 0.05)
    rows = [_dumbbell("All paired questions", h, hi)]
    if cov["n"] is not None:
        rows.append(_dumbbell("With at least one contributing account", cov, hi))
    n, ns = h["n"], h["no_signal"]
    if ns is None:
        prior = ""
    elif ns == 0:
        prior = f"Posts contributed to all {n} archive estimates."
    else:
        prior = (f"{ns} of {n} had no contributing posts a week out. Their archive estimate stayed "
                 f"at its 50% starting value.")
    prior_html = f'<p class="so-note">{prior}</p>' if prior else ""
    return (head + _scale(hi) + f'<ul class="so-rows">{"".join(rows)}</ul>'
            + prior_html + _direction_table(h) + "</section>")


# ---------------------------------------------------------------- timing panel

def _timing(t: Mapping[str, Any]) -> tuple[str | None, str]:
    tn, both = _int(t.get("n")), _int(t.get("both_reached"))
    af, mf, sc = (_int(t.get(k)) for k in ("archive_first", "market_first", "same_checkpoint"))
    ao, mo, ne = (_int(t.get(k)) for k in ("archive_only", "market_only", "neither"))
    thr = _num(t.get("threshold"))
    thr_txt = _pct(thr)
    confidence = f"at least {thr_txt}" if thr_txt else "the threshold probability"
    title = f"Who reached {thr_txt or 'the threshold'} first?"
    cap = (f"We check when each source first assigned {confidence} "
           "to the outcome that eventually happened. The time between checkpoints limits the precision.")
    head = (f'<section class="so-panel" aria-labelledby="so-time-h"><h2 id="so-time-h">'
            f'{title}</h2><p class="so-cap">{cap}</p>')
    if not tn:
        return None, head + '<p class="so-answer">No question had both forecasts at a sampled checkpoint.</p></section>'

    cats = [(af, "so-c-a", "Archived posts first"), (sc, "so-c-t", "Same checkpoint"),
            (mf, "so-c-m", "Market prices first"), (ao, "so-c-ao", "Only archived posts reached it"),
            (mo, "so-c-mo", "Only market prices reached it"), (ne, "so-c-ne", "Neither reached it")]
    strip = "".join(f'<span class="{cls}" style="flex:{c} 1 0"></span>' for c, cls, _ in cats if c)

    def item(c: int | None, cls: str, label: str) -> str:
        return (f'<li><span><span class="so-key {cls}" aria-hidden="true"></span>{label}</span>'
                f"{_num_html(_na(c))}</li>")

    sub = "".join(item(*c) for c in cats[:3])
    rest = "".join(item(*c) for c in cats[3:])
    listing = (f'<ul class="so-tl"><li class="so-tl-g"><span>Both reached it</span>'
               f'{_num_html(_na(both))}<ul>{sub}</ul></li>{rest}</ul>'
               f'<p class="so-split-t">{_q(tn)} with market prices at a sampled checkpoint.</p>')

    sources = [("Market prices", (both or 0) + (mo or 0)),
               ("archive estimates", (both or 0) + (ao or 0))]
    sources.sort(key=lambda item: item[1], reverse=True)
    (first, first_count), (second, second_count) = sources
    coverage = (f"{first.capitalize()} put {confidence} on the eventual outcome "
                f"in {_num_html(str(first_count))} of {tn} questions, "
                f"{second.lower()} in {_num_html(str(second_count))}.")
    med = _num(t.get("median_signed_lead_days"))
    if not both or med is None:
        lead = " No question reached that level in both series, so there is no paired lead in days."
    elif med == 0:
        lead = f" Across the {_q(both)} where both did, the median gap was {_num_html('0 days')}."
    else:
        who = "archive estimates" if med > 0 else "prices"
        lead = (f" Across the {_q(both)} where both did, {who} reached it "
                f"{_num_html(_days(med))} earlier at the median.")
    lead = coverage + lead
    body = ""
    if strip:
        body += f'<div class="so-strip" aria-hidden="true">{strip}</div>'
    return lead, head + body + listing + "</section>"


# ---------------------------------------------------------------- breakdown table

def _ordered(raw: Mapping[str, Any], order: list[str]) -> list[str]:
    keys = [k for k in order if k in raw]
    return keys + sorted(str(k) for k in raw if k not in keys)


def _trow(label_html: str, s: Mapping[str, Any], gmax: float) -> str:
    a, m = s["archive_brier"], s["market_brier"]
    gap = a - m
    w = f"{min(100.0, abs(gap) / gmax * 100):.1f}%"
    left = right = "0%"
    if abs(gap) <= TIE_EPS:
        txt = "Same"
    elif gap > 0:
        right, txt = w, f"Market by {_gap(gap)}"
    else:
        left, txt = w, f"Archive by {_gap(gap)}"
    closer = f"{_na(s['archive_closer'])} / {_na(s['ties'])} / {_na(s['market_closer'])}"
    return (
        f'<tr><th scope="row">{label_html}</th><td class="so-r">{s["n"]}</td>'
        f'<td class="so-r">{m:.3f}</td><td class="so-r">{a:.3f}</td>'
        f'<td><span class="so-db" aria-hidden="true"><span class="so-db-l"><span class="so-c-a" '
        f'style="width:{left}"></span></span><span class="so-db-r"><span class="so-c-m" '
        f'style="width:{right}"></span></span></span><span class="so-db-t">{txt}</span></td>'
        f'<td class="so-r">{closer}</td></tr>'
    )


def _breakdown(res: Mapping[str, Any], summ: Mapping[str, Any], h: Mapping[str, Any]) -> str:
    dom_raw, ven_raw = _map(res.get("domains")), _map(res.get("venues"))
    labels: dict[str, str] = {}
    for d in summ.get("domains") or []:
        d = _map(d)
        if d.get("key") is not None:
            labels[str(d["key"])] = str(d.get("label") or d["key"])
    def keys(raw: Mapping[str, Any], expected: list[str]) -> list[str]:
        # Expected groups absent from a non-empty result map are listed as left out, not dropped.
        return _ordered(raw, expected)

    groups = [
        ("domain", "Domains", "one domain per question",
         [(k, labels.get(k, k), _stats(dom_raw.get(k))) for k in keys(dom_raw, list(labels))]),
        ("venue", "Venues", "questions can appear under several venues",
         [(k, VENUE_LABELS.get(k, k), _stats(ven_raw.get(k)))
          for k in keys(ven_raw, list(VENUE_ORDER))]),
    ]
    shown = [s for *_, rows in groups for _, _, s in rows if _paired(s)]
    if not shown:
        return ""
    gmax = max([0.02] + [abs(s["archive_brier"] - s["market_brier"]) for s in shown + [h] if _paired(s)])

    body: list[str] = []
    if _paired(h):
        body.append('<tbody>' + _trow('<a href="#questions" data-study-sample="week">All paired questions</a>', h, gmax) + "</tbody>")
    empty: list[str] = []
    for kind, title, note, rows in groups:
        live = [(k, lab, s) for k, lab, s in rows if _paired(s)]
        empty += [f"{_e(lab)} ({kind})" for k, lab, s in rows if not _paired(s)]
        if not live:
            continue
        trs = "".join(
            _trow(f'<a href="#questions" data-study-sample="week" data-study-{kind}="{_e(k)}" '
                  f'aria-label="Explore {_e(lab)} questions">{_e(lab)}</a>', s, gmax)
            for k, lab, s in live
        )
        body.append(f'<tbody><tr class="so-gh"><th colspan="6" scope="rowgroup">{title} '
                    f'<span>{note}</span></th></tr>{trs}</tbody>')

    empty_html = (f'<p class="so-note">No paired scores a week out for {_join(empty)}.</p>'
                  if empty else "")
    return (
        '<section class="so-break" aria-labelledby="so-break-h">'
        '<h2 id="so-break-h">By domain and venue</h2>'
        '<p class="so-cap">Each domain compares the archive with the average market price. '
        "Each venue uses its own price for contracts with the same settled outcome. "
        "Select a group to inspect its questions.</p>"
        '<div class="so-tablewrap" role="region" aria-labelledby="so-break-h" tabindex="0">'
        '<table class="so-table"><thead><tr><th scope="col">Group</th>'
        '<th scope="col" class="so-r">Questions</th><th scope="col" class="so-r">Market</th>'
        '<th scope="col" class="so-r">Archive</th><th scope="col">Lower mean error</th>'
        '<th scope="col" class="so-r">Closer: archive / tied / market</th></tr></thead>'
        f'{"".join(body)}</table></div>{empty_html}</section>'
    )


# ---------------------------------------------------------------- about

def _venue_timing(res: Mapping[str, Any]) -> str:
    target = _pct(_num(_map(res.get("timing")).get("threshold"))) or "the threshold"
    groups = _map(res.get("venue_timing"))
    rows = []
    for key in _ordered(groups, list(VENUE_ORDER)):
        data = _map(groups[key])
        g = {field: _int(data.get(field)) for field in (
            "n", "both_reached", "archive_first", "market_first", "same_checkpoint"
        )}
        if not g["n"] or any(value is None for value in g.values()):
            continue
        median = _num(data.get("median_signed_lead_days"))
        if median is None:
            gap = "No paired lead"
        elif median == 0:
            gap = "0 days"
        else:
            source = "Archive" if median > 0 else "Market"
            gap = f"{source} by {_e(_days(median))}"
        rows.append(
            f'<tr><th scope="row"><a href="#questions" data-study-sample="timing" data-study-venue="{_e(key)}">'
            f'{_e(VENUE_LABELS.get(key, key))}</a></th><td class="so-r">{g["n"]}</td>'
            f'<td class="so-r">{g["both_reached"]}</td><td class="so-r">{g["archive_first"]}</td>'
            f'<td class="so-r">{g["same_checkpoint"]}</td><td class="so-r">{g["market_first"]}</td>'
            f'<td>{gap}</td></tr>'
        )
    if not rows:
        return ""
    return (
        '<section class="so-break" aria-labelledby="so-venue-time"><h2 id="so-venue-time">Timing by venue</h2>'
        '<p class="so-cap">Each comparison uses checkpoints with a fresh price on that venue. '
        f'The median includes only questions where both the venue and the archive reached {target}.</p>'
        '<div class="so-tablewrap" role="region" aria-labelledby="so-venue-time" tabindex="0">'
        '<table class="so-table"><thead><tr><th scope="col">Venue</th>'
        f'<th scope="col" class="so-r">Questions</th><th scope="col" class="so-r">Both reached {target}</th>'
        '<th scope="col" class="so-r">Archive first</th><th scope="col" class="so-r">Same checkpoint</th>'
        '<th scope="col" class="so-r">Market first</th><th scope="col">Median lead</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></section>'
    )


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


def _about(res: Mapping[str, Any], summary: Mapping[str, Any]) -> str:
    subset = _stats(res.get("post_release"))
    headline = _stats(res.get("headline"))
    n, total = subset.get("n"), headline.get("n")
    if not total or n is None:
        return ""
    release = study_date(summary.get("jev_release_utc"))
    when = f" on {release}" if release else ""
    note = (f"{n} of {total} seven-day comparisons fall on or after the stance scorer's release{when}. "
            f"The other {total - n} predate it.")
    if _paired(subset):
        note += (f" Mean error in the later sample was {subset['market_brier']:.3f} for markets "
                 f"and {subset['archive_brier']:.3f} for the archive.")
    return f'<details class="so-about"><summary>After the scorer was released</summary><p>{note}</p></details>'


def render_study_overview(results: dict, summary: dict) -> str:
    """Return the study overview as an HTML fragment (one h1, no scripts, escaped data)."""
    res, summ = _map(results), _map(summary)
    h, cov = _stats(res.get("headline")), _stats(res.get("covered"))
    lead, timing_html = _timing(_map(res.get("timing")))
    run_date = study_date(summ.get("generated_at"))
    return "".join([
        '<section class="so" id="study-overview" aria-labelledby="so-title"><header class="so-head">',
        f'<h1 id="so-title">{_e(_headline(h))}</h1>',
        '<div class="so-intro">',
        f'<p class="so-dek">{_dek(h, _int(summ.get("n_claims")))}</p>',
        f'<p class="so-dek">{lead}</p>' if lead else "",
        f'<p class="so-note">Study scored {run_date}</p>' if run_date else "",
        '<a class="so-explore" href="#questions">Explore the questions</a></div></header>',
        f'<div class="so-answers">{_accuracy_panel(h, cov)}{timing_html}</div>',
        _breakdown(res, summ, h),
        _venue_timing(res),
        _about(res, summ),
        "</section>",
    ])


OVERVIEW_CSS = r"""
.so { padding: 1.5rem 0 1.25rem; border-bottom: 1px solid var(--rule, #DDD7CB); color: var(--ink, #171715); }
.so-head { max-width: 76ch; }
.so h1 {
  font-family: var(--serif, "Newsreader", Georgia, serif); font-weight: 600;
  font-size: clamp(1.65rem, 1.1rem + 2.3vw, 2.6rem); line-height: 1.12; letter-spacing: -0.018em;
  margin: 0 0 .65rem; max-width: 30ch; text-wrap: balance;
}
.so-dek {
  font-family: var(--serif, "Newsreader", Georgia, serif); font-size: clamp(1.02rem, .95rem + .3vw, 1.15rem);
  line-height: 1.55; color: var(--ink-2, #44413B); margin: 0 0 .55rem; max-width: 70ch;
}
.so-meta { font-size: .8rem; line-height: 1.45; color: var(--ink-3, #635E55); margin: 0; max-width: 78ch; }
.so-explore { margin: .65rem 0 0; font-size: .88rem; color: var(--ink-2, #44413B); }
.so-explore a { font-weight: 600; }
.so-num {
  font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); font-variant-numeric: tabular-nums;
  font-size: .92em; font-weight: 600; color: var(--ink, #171715); white-space: nowrap;
}
.so-answers {
  display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  margin-top: 1.15rem; border-top: 1.5px solid var(--ink, #171715);
}
.so-panel { padding: .9rem 1.5rem 1rem 0; min-width: 0; }
.so-panel + .so-panel { padding: .9rem 0 1rem 1.5rem; border-left: 1px solid var(--rule, #DDD7CB); }
.so h2 {
  font-family: var(--serif, "Newsreader", Georgia, serif); font-size: 1.18rem; font-weight: 600;
  line-height: 1.25; margin: 0 0 .3rem; text-wrap: balance;
}
.so-cap { font-size: .8rem; line-height: 1.45; color: var(--ink-3, #635E55); margin: 0 0 .75rem; max-width: 64ch; }
.so-answer { font-family: var(--serif, "Newsreader", Georgia, serif); font-size: 1.04rem; line-height: 1.5; margin: 0 0 .75rem; }
.so-note { font-size: .82rem; line-height: 1.45; color: var(--ink-2, #44413B); margin: .7rem 0 0; max-width: 64ch; }

/* Shared Brier scale and paired dumbbells */
.so-scale {
  position: relative; height: 1.95rem; margin: 0 7px;
  font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); font-size: .68rem; color: var(--ink-3, #635E55);
}
.so-tick { position: absolute; top: 0; transform: translateX(-50%); white-space: nowrap; }
.so-tick:first-child { transform: none; }
.so-tick-end { transform: translateX(-100%); }
.so-tick-ref { color: var(--ink, #171715); font-weight: 700; }
.so-reflab {
  position: absolute; top: .95rem; transform: translateX(-50%); white-space: nowrap;
  font-family: var(--sans, "IBM Plex Sans", sans-serif); font-size: .68rem;
}
.so-rows { list-style: none; margin: 0; padding: 0; }
.so-row {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .15rem .75rem;
  padding: .55rem 0 .6rem; border-top: 1px solid var(--rule, #DDD7CB);
}
.so-row-l { font-size: .86rem; font-weight: 600; }
.so-n { font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); font-weight: 400; font-size: .76rem; color: var(--ink-3, #635E55); white-space: nowrap; }
.so-row-v { font-size: .8rem; text-align: right; font-variant-numeric: tabular-nums; }
.so-diff { display: block; font-size: .74rem; color: var(--ink-3, #635E55); }
.so-track { grid-column: 1 / -1; position: relative; height: 22px; margin: .2rem 7px 0; }
.so-track::before { content: ""; position: absolute; left: 0; right: 0; top: 50%; border-top: 1px solid var(--rule, #DDD7CB); }
.so-ref { position: absolute; top: 0; bottom: 0; border-left: 1px dashed var(--rule-strong, #B8B0A0); }
.so-link { position: absolute; top: 50%; height: 3px; margin-top: -1.5px; background: var(--ink-3, #635E55); opacity: .4; }
.so-mk { position: absolute; top: 50%; width: 12px; height: 12px; margin: -6px 0 0 -6px; box-sizing: border-box; }
.so-mk-m { border-radius: 50%; background: var(--ink, #171715); }
.so-mk-a { transform: rotate(45deg) scale(.9); border: 2px solid var(--twitter, #0F5C54); background: var(--paper, #F8F6F1); }
.so-key { display: inline-block; width: .7em; height: .7em; margin: 0 .32em 0 .12em; vertical-align: -.02em; box-sizing: border-box; }
.so-key-m { border-radius: 50%; background: var(--ink, #171715); }
.so-key-a { transform: rotate(45deg) scale(.85); border: 2px solid var(--twitter, #0F5C54); background: var(--paper, #F8F6F1); }

/* Fills: archive is striped teal, market is solid ink, so they differ without color */
.so-c-a { background: repeating-linear-gradient(135deg, var(--twitter, #0F5C54) 0 3px, #7FB1A9 3px 4.5px); }
.so-c-m { background: var(--ink, #171715); }
.so-c-t { background: var(--rule-strong, #B8B0A0); }
.so-c-ao { background: var(--paper, #F8F6F1); box-shadow: inset 0 0 0 2px var(--twitter, #0F5C54); }
.so-c-mo { background: var(--paper, #F8F6F1); box-shadow: inset 0 0 0 2px var(--ink, #171715); }
.so-c-ne { background: var(--paper-tint, #F1EDE4); outline: 1px dashed var(--rule-strong, #B8B0A0); outline-offset: -1px; }
.so-split { grid-column: 1 / -1; display: flex; gap: 2px; height: 6px; margin: .45rem 0 0; }
.so-split > span, .so-strip > span { min-width: 2px; }
.so-split-t { grid-column: 1 / -1; font-size: .74rem; color: var(--ink-2, #44413B); margin: .3rem 0 0; font-variant-numeric: tabular-nums; }
.so-mini { border-collapse: collapse; margin-top: .85rem; font-size: .78rem; font-variant-numeric: tabular-nums; width: 100%; }
.so-mini caption { caption-side: top; text-align: left; font-size: .76rem; color: var(--ink-3, #635E55); padding-bottom: .35rem; line-height: 1.4; }
.so-mini th, .so-mini td { padding: .28rem .4rem .28rem 0; border-bottom: 1px solid var(--rule, #DDD7CB); text-align: right; font-weight: 400; }
.so-mini th:first-child { text-align: left; font-weight: 600; }
.so-mini thead th { color: var(--ink-2, #44413B); font-weight: 600; border-bottom-color: var(--rule-strong, #B8B0A0); }

/* Timing */
.so-strip { display: flex; gap: 2px; height: 14px; margin: .1rem 0 .7rem; }
.so-tl, .so-tl ul { list-style: none; margin: 0; padding: 0; }
.so-tl li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .5rem; align-items: baseline; font-size: .82rem; padding: .22rem 0; border-top: 1px solid var(--rule, #DDD7CB); }
.so-tl-g { font-weight: 600; }
.so-tl-g > ul { grid-column: 1 / -1; font-weight: 400; margin-left: 1rem; }
.so-tl-g > ul > li:first-child { border-top: 0; }

/* Breakdown table */
.so-break { padding-top: 1rem; border-top: 1px solid var(--rule, #DDD7CB); }
.so-tablewrap { overflow-x: auto; }
.so-tablewrap:focus-visible { outline: 2px solid var(--twitter, #0F5C54); outline-offset: 2px; }
.so-table { width: 100%; min-width: 33rem; border-collapse: collapse; font-size: .8rem; font-variant-numeric: tabular-nums; border-top: 1.5px solid var(--ink, #171715); border-bottom: 1.5px solid var(--ink, #171715); }
.so-table th, .so-table td { padding: .38rem .45rem; border-bottom: 1px solid var(--rule, #DDD7CB); text-align: left; vertical-align: middle; }
.so-table thead th { font-size: .72rem; font-weight: 600; color: var(--ink-2, #44413B); border-bottom-color: var(--rule-strong, #B8B0A0); }
.so-table tbody th { font-weight: 500; position: sticky; left: 0; background: var(--paper, #F8F6F1); }
.so-table td.so-r, .so-table th.so-r { text-align: right; font-family: var(--mono, "IBM Plex Mono", ui-monospace, monospace); white-space: nowrap; }
.so-table thead th.so-r { font-family: inherit; }
.so-gh th { padding-top: .75rem; font-weight: 600; color: var(--ink, #171715); border-bottom-color: var(--rule-strong, #B8B0A0); }
.so-gh span { font-weight: 400; color: var(--ink-3, #635E55); font-size: .74rem; }
.so-db { display: inline-flex; width: 6.5rem; height: 8px; vertical-align: middle; margin-right: .5rem; border-left: 0; }
.so-db-l, .so-db-r { flex: 1 1 0; display: flex; }
.so-db-l { justify-content: flex-end; border-right: 1px solid var(--ink-3, #635E55); }
.so-db-t { font-size: .76rem; white-space: nowrap; }
.so-about { margin-top: 1rem; font-size: .78rem; line-height: 1.45; color: var(--ink-3, #635E55); max-width: 78ch; }
.so-about p { margin: 0 0 .3rem; }

@media (max-width: 860px) {
  .so-answers { grid-template-columns: minmax(0, 1fr); }
  .so-panel { padding-right: 0; }
  .so-panel + .so-panel { border-left: 0; border-top: 1px solid var(--rule, #DDD7CB); padding-left: 0; }
}
@media (max-width: 480px) {
  .so-row { grid-template-columns: minmax(0, 1fr); }
  .so-row-v { text-align: left; }
  .so-tl-g > ul { margin-left: .6rem; }
}
"""

OVERVIEW_CSS += """
.so-head { display:grid; grid-template-columns:minmax(0, 1fr) minmax(0, .93fr); align-items:center; gap:1.6rem 3rem; max-width:none; padding:.65rem 0 1rem; }
.so h1 { max-width:22ch; font-size:clamp(2rem, 3.7vw, 3.8rem); line-height:1.03; letter-spacing:-.032em; margin:0; }
.so-dek { font-size:1.1rem; line-height:1.46; max-width:56ch; margin:0 0 .45rem; }
.so-explore { display:inline-block; margin:.35rem 0 0; font:600 .9rem var(--sans); }
.so h2 { font-size:1.42rem; }
.so-about summary { color:var(--ink-2); font:600 .86rem var(--sans); cursor:pointer; }
.so-about p { margin:.45rem 0 0; }
.so-break { margin-top:.65rem; }
@media(max-width:720px) {
  .so-head { grid-template-columns:1fr; gap:.7rem; padding:0; }
  .so-dek { font-size:1rem; }
  .so h1 { max-width:25ch; }
}
"""

OVERVIEW_CSS += """
.so-cap, .so-note, .so-split-t, .so-diff, .so-scale, .so-n, .so-mini caption, .so-gh span,
.so-table thead th, .so-about { font-size:max(.8rem, 12px); }
"""
