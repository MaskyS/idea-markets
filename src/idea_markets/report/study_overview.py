"""Study-wide overview fragment for the Community Archive x prediction-market explorer.

Renders the frozen-default T−7d paired comparison as escaped HTML: a title, a summary
written from the pipeline's synthesis block, two chart cards that ``HERO_JS`` draws with
Observable Plot from the same block, and the domain and venue breakdown. Public names:
``OVERVIEW_CSS``, ``HERO_JS`` and ``render_study_overview``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from html import escape
from typing import Any

__all__ = ["HERO_JS", "OVERVIEW_CSS", "render_study_overview"]

TIE_EPS = 1e-10
VENUE_LABELS = {"polymarket": "Polymarket", "kalshi": "Kalshi", "manifold": "Manifold"}
VENUE_ORDER = ("polymarket", "kalshi", "manifold")
COUNT_KEYS = (
    "n",
    "archive_closer",
    "market_closer",
    "ties",
    "no_signal",
    "archive_correct",
    "market_correct",
    "archive_undecided",
    "market_undecided",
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
    return (
        bool(s.get("n"))
        and s.get("archive_brier") is not None
        and s.get("market_brier") is not None
    )


# ---------------------------------------------------------------- formatting


def _q(n: int) -> str:
    return f"{n} question" if n == 1 else f"{n} questions"


def _na(v: int | None) -> str:
    return "n/a" if v is None else str(v)


def _gap(d: float) -> str:
    a = abs(d)
    if a <= TIE_EPS:
        return "0"
    return "<0.001" if a < 0.0005 else f"{a:.3f}"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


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
        left, txt = w, f"Tweets by {_gap(gap)}"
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
        (
            "domain",
            "Domains",
            "one domain per question",
            [(k, labels.get(k, k), _stats(dom_raw.get(k))) for k in keys(dom_raw, list(labels))],
        ),
        (
            "venue",
            "Venues",
            "questions can appear under several venues",
            [
                (k, VENUE_LABELS.get(k, k), _stats(ven_raw.get(k)))
                for k in keys(ven_raw, list(VENUE_ORDER))
            ],
        ),
    ]
    shown = [s for *_, rows in groups for _, _, s in rows if _paired(s)]
    if not shown:
        return ""
    gmax = max(
        [0.02] + [abs(s["archive_brier"] - s["market_brier"]) for s in shown + [h] if _paired(s)]
    )

    body: list[str] = []
    if _paired(h):
        body.append(
            "<tbody>"
            + _trow(
                '<a href="#questions" data-study-sample="week">All paired questions</a>', h, gmax
            )
            + "</tbody>"
        )
    empty: list[str] = []
    for kind, title, note, rows in groups:
        live = [(k, lab, s) for k, lab, s in rows if _paired(s)]
        empty += [f"{_e(lab)} ({kind})" for k, lab, s in rows if not _paired(s)]
        if not live:
            continue
        trs = "".join(
            _trow(
                f'<a href="#questions" data-study-sample="week" data-study-{kind}="{_e(k)}" '
                f'aria-label="Explore {_e(lab)} questions">{_e(lab)}</a>',
                s,
                gmax,
            )
            for k, lab, s in live
        )
        body.append(
            f'<tbody><tr class="so-gh"><th colspan="6" scope="rowgroup">{title} '
            f"<span>{note}</span></th></tr>{trs}</tbody>"
        )

    empty_html = (
        f'<p class="so-note">No paired scores a week out for {_join(empty)}.</p>' if empty else ""
    )
    return (
        '<section class="so-break" aria-labelledby="so-break-h">'
        '<h2 id="so-break-h">By domain and venue</h2>'
        '<p class="so-cap">Each domain compares the tweet consensus with the average market price. '
        "Each venue uses its own price for contracts with the same settled outcome. "
        "Select a group to inspect its questions.</p>"
        '<div class="so-tablewrap" role="region" aria-labelledby="so-break-h" tabindex="0">'
        '<table class="so-table"><thead><tr><th scope="col">Group</th>'
        '<th scope="col" class="so-r">Questions</th><th scope="col" class="so-r">Market</th>'
        '<th scope="col" class="so-r">Tweet consensus</th><th scope="col">Lower mean error</th>'
        '<th scope="col" class="so-r">Closer: tweets / tied / market</th></tr></thead>'
        f"{''.join(body)}</table></div>{empty_html}</section>"
    )


# ---------------------------------------------------------------- about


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
    note = (
        f"{n} of {total} seven-day comparisons fall on or after the stance scorer's release{when}. "
        f"The other {total - n} predate it."
    )
    if _paired(subset):
        note += (
            f" Mean error in the later sample was {subset['market_brier']:.3f} for markets "
            f"and {subset['archive_brier']:.3f} for the tweet consensus."
        )
    return f'<details class="so-about"><summary>After the scorer was released</summary><p>{note}</p></details>'


def _whole_pct(p: float) -> str:
    return f"{round(p * 100)}%"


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
        f'<h1 id="so-title">Tweets and prediction markets on {n} resolved {"question" if n == 1 else "questions"}</h1>'
        if n
        else '<h1 id="so-title">Tweets and prediction markets</h1>',
        f'<p class="so-dateline">{dateline_html}</p>' if dateline_html else "",
    ]
    mean = _map(syn.get("mean_p_outcome"))
    market, tweets = _num(mean.get("market")), _num(mean.get("archive"))
    if not n or market is None or tweets is None:
        head.append(
            '<p class="so-lede">No question had both a market price and a tweet consensus '
            "seven days before its study endpoint.</p></header>"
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

    closer = _int(syn.get("archive_closer")) or 0
    wrong = _int(syn.get("archive_closer_market_wrong_side")) or 0
    if closer and wrong == closer:
        wrong_txt = (
            f" In all {closer}, the market leaned the wrong way."
            if closer > 1
            else " The market leaned the wrong way."
        )
    elif closer:
        wrong_txt = f" In {wrong} of them, the market leaned the wrong way."
    else:
        wrong_txt = ""
    cards = [
        '<section class="so-card" aria-labelledby="so-rows-h">',
        '<h2 id="so-rows-h">Each dot is one question</h2>',
        (
            '<p class="so-sub">How much chance each source gave to what actually happened, '
            "a week before it became clear</p>"
        ),
        '<div class="so-chart" id="hero-rows"></div></section>',
        '<section class="so-card" aria-labelledby="so-scatter-h">',
        '<h2 id="so-scatter-h">Question by question: which source leaned the right way</h2>',
        (
            '<p class="so-sub">Chance each source gave to what actually happened · dot size: people whose '
            "posts counted · hollow: no post counted</p>"
        ),
        '<div class="so-scatter"><div class="so-chart" id="hero-scatter"></div><div class="so-aside">',
        (
            "<p>Further right, the market put more chance on what actually happened. "
            "Higher up, the tweet consensus did.</p>"
        ),
        f"<p>Above the dashed line: the {_q(closer)} where the tweet consensus came closer.{wrong_txt}</p>"
        if closer
        else "",
        "</div></div></section>",
    ]
    post = _int(_stats(res.get("post_release")).get("n"))
    caveat = ""
    if post is not None and n - post > 0:
        caveat = (
            f'<p class="so-caveat">For {n - post} of the {_q(n)}, the comparison date falls before '
            "the scoring model's release, so it could have learned some outcomes in training.</p>"
        )
    links = (
        f'<p class="so-links"><a href="#questions">Browse all {_q(n)}</a>'
        '<a href="#caveats">How we measured</a></p>'
    )
    return "".join(head + cards) + caveat + links


def render_study_overview(results: dict, summary: dict) -> str:
    """Return the study overview as an HTML fragment (one h1, escaped data; charts drawn by HERO_JS)."""
    res, summ = _map(results), _map(summary)
    h = _stats(res.get("headline"))
    return "".join(
        [
            '<section class="so" id="study-overview" aria-labelledby="so-title">',
            _hero(res, summ),
            _breakdown(res, summ, h),
            _about(res, summ),
            "</section>",
        ]
    )


OVERVIEW_CSS = r"""
.so { padding: 0 0 1.5rem; color: var(--ink); }
.so-head { max-width: 72ch; padding: 2.25rem 0 0; }
.so h1 {
  font-family: var(--serif); font-weight: 600; font-size: clamp(1.6rem, 1.25rem + 1.3vw, 2.15rem);
  line-height: 1.15; letter-spacing: -.015em; margin: 0 0 .45rem; text-wrap: balance;
}
.so-dateline { font-size: .875rem; line-height: 1.5; color: var(--ink-3); margin: 0 0 1.25rem; }
.so-lede {
  font-size: clamp(1.05rem, 1rem + .25vw, 1.2rem); line-height: 1.55; margin: 0 0 1.75rem;
  max-width: 64ch; text-wrap: pretty;
}
.so-lede strong { font-weight: 700; font-variant-numeric: tabular-nums; }
.so-lede .so-tc { color: var(--twitter); }

/* Chart cards */
.so-card { border: 1px solid var(--rule); border-radius: 8px; padding: 1.5rem 1.5rem 1.1rem; margin: 0 0 1.5rem; }
.so-card h2 { font-family: var(--sans); font-size: 1rem; font-weight: 700; line-height: 1.35; margin: 0; }
.so-sub { font-size: .875rem; line-height: 1.45; color: var(--ink-3); margin: .25rem 0 .9rem; }
.so-chart svg { overflow: visible; }
.so-rowlabel { display: flex; align-items: center; gap: .5rem; font-size: .875rem; font-weight: 600; margin: .6rem 0 0; }
.so-swatch { width: 10px; height: 10px; border-radius: 50%; flex: none; }
.so-rownote { font-size: .8125rem; color: var(--twitter); margin: .15rem 0 0 1.1rem; }
.so-ends { display: flex; justify-content: space-between; font-size: .8125rem; color: var(--ink-3); padding: .1rem .6rem 0; }
.so-scatter { display: flex; flex-wrap: wrap; gap: 1rem 2rem; align-items: flex-start; }
.so-scatter .so-chart { flex: 1 1 520px; min-width: 0; max-width: 720px; }
.so-aside { flex: 1 1 220px; max-width: 300px; font-size: .875rem; line-height: 1.55; color: var(--ink-2); padding-top: 2.25rem; }
.so-aside p { margin: 0 0 .75rem; }
.so-caveat { font-size: .875rem; line-height: 1.5; color: var(--ink-2); max-width: 82ch; margin: 0 0 1rem; }
.so-links { display: flex; flex-wrap: wrap; gap: .75rem 1.75rem; margin: 0 0 2rem; font-weight: 600; font-size: .9375rem; }
.so-links a::after { content: " \2192"; }

/* Breakdown table */
.so h2 { font-family: var(--sans); font-size: 1.125rem; font-weight: 700; line-height: 1.3; margin: 0 0 .3rem; }
.so-cap { font-size: max(.8rem, 12px); line-height: 1.45; color: var(--ink-3); margin: 0 0 .75rem; max-width: 64ch; }
.so-note { font-size: max(.8rem, 12px); line-height: 1.45; color: var(--ink-2); margin: .7rem 0 0; max-width: 64ch; }
.so-break { padding-top: 1.25rem; border-top: 1px solid var(--rule); }
.so-tablewrap { overflow-x: auto; }
.so-tablewrap:focus-visible { outline: 2px solid var(--twitter); outline-offset: 2px; }
.so-table {
  width: 100%; min-width: 33rem; border-collapse: collapse; font-size: .8rem; font-variant-numeric: tabular-nums;
  border-top: 1.5px solid var(--ink); border-bottom: 1.5px solid var(--ink);
}
.so-table th, .so-table td { padding: .38rem .45rem; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: middle; }
.so-table thead th { font-size: max(.8rem, 12px); font-weight: 600; color: var(--ink-2); border-bottom-color: var(--rule-strong); }
.so-table tbody th { font-weight: 500; position: sticky; left: 0; background: var(--paper); }
.so-table td.so-r, .so-table th.so-r { text-align: right; white-space: nowrap; }
.so-gh th { padding-top: .75rem; font-weight: 600; color: var(--ink); border-bottom-color: var(--rule-strong); }
.so-gh span { font-weight: 400; color: var(--ink-3); font-size: max(.8rem, 12px); }
.so-db { display: inline-flex; width: 6.5rem; height: 8px; vertical-align: middle; margin-right: .5rem; }
.so-db-l, .so-db-r { flex: 1 1 0; display: flex; }
.so-db-l { justify-content: flex-end; border-right: 1px solid var(--ink-3); }
.so-db-t { font-size: .76rem; white-space: nowrap; }
.so-c-a { background: var(--twitter); }
.so-c-m { background: var(--ink); }
.so-about { margin-top: 1rem; font-size: max(.8rem, 12px); line-height: 1.45; color: var(--ink-3); max-width: 78ch; }
.so-about summary { color: var(--ink-2); font: 600 .86rem var(--sans); cursor: pointer; }
.so-about p { margin: .45rem 0 0; }

@media (max-width: 640px) {
  .so-head { padding-top: 1.5rem; }
  .so-card { padding: 1rem .75rem .75rem; }
  .so-aside { padding-top: 0; max-width: none; }
  .so-links { flex-direction: column; }
}
"""

# Draws the two hero charts from DATA.study_results.synthesis with Observable Plot.
# Every figure comes from the pipeline; the script only lays it out.
HERO_JS = r"""
(() => {
  const rowsHost = document.getElementById("hero-rows");
  const scatterHost = document.getElementById("hero-scatter");
  const syn = DATA.study_results && DATA.study_results.synthesis;
  if (!rowsHost || !scatterHost || !syn || !syn.n || !window.Plot || !window.d3) return;
  const css = getComputedStyle(document.documentElement);
  const INK = css.getPropertyValue("--ink").trim() || "#18181B";
  const TC = css.getPropertyValue("--twitter").trim() || "#0F5C54";
  const GUIDE = css.getPropertyValue("--rule-strong").trim() || "#A1A1AA";
  const MUTED = css.getPropertyValue("--ink-3").trim() || "#566780";
  const rows = syn.per_question;
  const pct = (x) => `${Math.round(x * 100)}%`;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const tip = (d) => `${d.title || ""}\n${d.domain_label} · resolved ${d.y ? "YES" : "NO"}\n` +
    `Market ${pct(d.p_outcome_market)} · Tweet consensus ${pct(d.p_outcome_archive)} on what happened\n` +
    `${plural(d.n_authors, "person's posts", "people's posts")} counted`;

  function drawRows(width) {
    const phone = width < 600;
    const style = { fontFamily: "var(--sans)", fontSize: phone ? "11px" : "12px", color: MUTED };
    const row = (label, key, avg, color, postsOnly) => {
      const lab = document.createElement("div");
      lab.className = "so-rowlabel";
      lab.innerHTML = `<span class="so-swatch" style="background:${color}"></span>`;
      lab.append(label);
      rowsHost.append(lab);
      if (postsOnly && phone && syn.no_contributing_posts) {
        const note = document.createElement("div");
        note.className = "so-rownote";
        note.textContent = `+${syn.no_contributing_posts} where no post counted, all at 50%`;
        rowsHost.append(note);
      }
      const shown = postsOnly ? rows.filter((d) => d.n_authors > 0) : rows;
      rowsHost.append(Plot.plot({
        width, height: phone ? (postsOnly ? 230 : 190) : (postsOnly ? 190 : 150),
        marginLeft: 10, marginRight: 10, marginTop: 30, marginBottom: 28, style,
        ariaLabel: `${label}: average ${pct(avg)} on what actually happened`,
        x: { domain: [0, 1], tickFormat: pct, ticks: phone ? 5 : 10, label: null },
        marks: [
          Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
          Plot.dot(shown, Plot.dodgeY({ anchor: "middle", padding: 0.8 }, {
            x: key, r: phone ? 2.6 : 3.6, fill: color, stroke: "white", strokeWidth: 0.8, title: tip, tip: true,
          })),
          Plot.ruleX([avg], { stroke: color, strokeWidth: 2 }),
          Plot.text([avg], { x: (d) => d, frameAnchor: "top", dy: -18, dx: 6, textAnchor: "start",
            text: (d) => `average ${pct(d)}`, fill: color, fontWeight: 700 }),
          postsOnly && !phone && syn.no_contributing_posts
            ? Plot.text([0.5], { x: (d) => d, frameAnchor: "top", dy: -18, dx: -8, textAnchor: "end",
                text: () => `+${syn.no_contributing_posts} where no post counted, all at 50%`, fill: color })
            : null,
        ],
      }));
    };
    row(`Prediction markets · all ${plural(syn.n, "question", "questions")}`,
      "p_outcome_market", syn.mean_p_outcome.market, INK, false);
    row(`Tweet consensus · the ${plural(syn.n - syn.no_contributing_posts, "question", "questions")} where posts counted`,
      "p_outcome_archive", syn.mean_p_outcome.archive, TC, true);
    const ends = document.createElement("div");
    ends.className = "so-ends";
    ends.innerHTML = "<span>← confidently wrong</span><span>coin flip</span><span>confidently right →</span>";
    rowsHost.append(ends);
  }

  function drawScatter(width) {
    const phone = width < 600;
    const style = { fontFamily: "var(--sans)", fontSize: phone ? "11px" : "12px", color: MUTED };
    const q = syn.quadrants;
    const band = syn.archive_outcome_probability_range;
    const br = phone ? "\n" : " ";
    const corner = (x, y, t, anchor, line) => ({ x, y, t, anchor, line });
    const corners = [
      corner(0.98, 0.98, `Both leaned the${br}right way · ${q.both}`, "end", "top"),
      corner(0.98, 0.02, `Only the${br}market · ${q.market_only}`, "end", "bottom"),
      corner(0.02, 0.98, `Only the tweet${br}consensus · ${q.archive_only}`, "start", "top"),
      corner(0.02, 0.02, `Neither favored the${br}eventual outcome · ${q.neither}`, "start", "bottom"),
    ];
    const cornerMark = (anchor, line) => Plot.text(corners.filter((c) => c.anchor === anchor && c.line === line),
      { x: "x", y: "y", text: "t", textAnchor: anchor, lineAnchor: line, fontWeight: 700, fill: INK });
    const marks = [
      Plot.ruleX([0.5], { stroke: GUIDE }),
      Plot.ruleY([0.5], { stroke: GUIDE }),
      Plot.line([[0, 0], [1, 1]], { stroke: GUIDE, strokeDasharray: "4,4" }),
      phone ? null : Plot.text([{}], { x: 0.2, y: 0.2, dx: -6, dy: -10, rotate: -36,
        text: () => "tweet consensus closer above this line", fill: MUTED }),
      Plot.dot(rows, {
        x: "p_outcome_market", y: "p_outcome_archive", r: (d) => Math.max(d.n_authors, 0.0001),
        fill: (d) => (d.n_authors > 0 ? INK : "white"), fillOpacity: 0.78, stroke: INK, strokeWidth: 0.9,
        title: tip, tip: true,
      }),
      cornerMark("end", "top"), cornerMark("end", "bottom"), cornerMark("start", "top"), cornerMark("start", "bottom"),
    ];
    if (band && band.min != null && band.max != null) {
      marks.unshift(
        Plot.rect([band], { x1: 0, x2: 1, y1: "min", y2: "max", fill: TC, fillOpacity: 0.08 }),
        Plot.text([band], { x: phone ? 0.02 : 0.25, y: "max", dy: -8, textAnchor: phone ? "start" : "middle",
          text: (b) => `The tweet consensus never left this band (${pct(b.min)}–${pct(b.max)})`, fill: TC, fontWeight: 600 }),
      );
    }
    scatterHost.append(Plot.plot({
      width, height: Math.round(width * (phone ? 0.95 : 0.74)), marginLeft: 44, marginBottom: 44, marginTop: 30, marginRight: 14, style,
      ariaLabel: "Scatter of each question: market chance on the outcome against tweet consensus chance",
      x: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "Market →", labelAnchor: "right", labelOffset: 36 },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "↑ Tweet consensus", labelAnchor: "top", labelOffset: 40 },
      r: { type: "sqrt", domain: [0, 10], range: [2.2, phone ? 8 : 11] },
      marks,
    }));
  }

  let lastRows = 0, lastScatter = 0;
  function render() {
    const wr = Math.floor(rowsHost.clientWidth), ws = Math.floor(scatterHost.clientWidth);
    if (wr && wr !== lastRows) { rowsHost.replaceChildren(); drawRows(wr); lastRows = wr; }
    if (ws && ws !== lastScatter) { scatterHost.replaceChildren(); drawScatter(Math.min(ws, 720)); lastScatter = ws; }
  }
  render();
  let pending = 0;
  new ResizeObserver(() => { cancelAnimationFrame(pending); pending = requestAnimationFrame(render); }).observe(rowsHost);
})();
"""
