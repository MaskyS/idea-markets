"""The Method page: how the tweet consensus is built, how robust the results are, and checks.

Every result comes from ``study_results`` (``results``), the study ``summary`` or the scoring
``controls``; this module lays them out and never recomputes one. The worked examples in "From
posts to a probability" run ``consensus.pool`` on made-up posts so the text follows the published
settings. Public names: ``render_method``, ``METHOD_CSS`` and ``METHOD_JS``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

from idea_markets.report.consensus import DEFAULT_PARAMS, epoch_ms, pool
from idea_markets.report.site_shell import long_date, safe_json
from idea_markets.report.study_results import BASELINE_BRIER

__all__ = ["METHOD_CSS", "METHOD_JS", "render_method"]

TYPESAFE_DOCS = "https://docs.typesafe.ai/api"
REPO = "https://github.com/MaskyS/idea-markets/blob/main/"
EXAMPLE_PEOPLE = (1, 2, 10)


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _int(value: Any) -> int | None:
    v = _num(value)
    return int(v) if v is not None and v.is_integer() and v >= 0 else None


def _pct(p: float | None) -> str:
    return "–" if p is None else f"{round(p * 100)}%"


def _brier(x: float | None) -> str:
    return "–" if x is None else f"{x:.3f}"


def _skill(x: float | None) -> str:
    return "–" if x is None else f"{x:+.3f}".replace("-", "−")


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _clean(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _share(x: float) -> str:
    return {0.5: "half", 0.25: "a quarter"}.get(x, f"{round(x * 100)}%")


def _robustness(results: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = results.get("robustness")
    return [_map(r) for r in rows if isinstance(r, Mapping)] if isinstance(rows, list) else []


def _is_published(row: Mapping[str, Any]) -> bool:
    params = _map(row.get("params"))
    return bool(params) and all(params.get(k) == v for k, v in DEFAULT_PARAMS.items())


def _example(people: int, params: Mapping[str, Any]) -> float:
    """The tweet consensus when ``people`` accounts each post one sure YES forecast an hour ago."""
    at = datetime(2026, 1, 1, tzinfo=UTC)
    made = (at - timedelta(hours=1, minutes=1)).isoformat()
    posts = [
        {
            "tweet_id": f"example-{i}",
            "account_id": f"person-{i}",
            "created_at": made,
            "context_tier": 1,
            "rel": 1.0,
            "own_forecast_prob": 1.0,
            "primary_evidence_prob": 0.0,
            "cond": 0.0,
            "direction": 1.0,
        }
        for i in range(people)
    ]
    return pool(posts, epoch_ms(at.isoformat()), dict(params))["p"]


# ---------------------------------------------------------------- sections


def _steps(results, summary) -> str:
    params = dict(DEFAULT_PARAMS)
    k0, half, stale = params["k0"], params["halfLifeDays"], params["staleHalfLifeDays"]
    examples = [(n, _pct(_example(n, params))) for n in EXAMPLE_PEOPLE]
    moves = (
        ", ".join(f"{'one person' if n == 1 else f'{n} people'} to {p}" for n, p in examples[:-1])
        + f" and {examples[-1][0]} people to {examples[-1][1]}"
    )
    ceiling = _pct(1 / (1 + math.exp(-params["aExt"] * params["directionLogitScale"])))
    model = _e(summary.get("jev_model") or "a pinned AI model")
    per_date = _int(summary.get("max_tweets_per_checkpoint")) or _int(
        summary.get("max_tweets_per_claim")
    )
    window = _int(summary.get("bin_width_days"))
    sample = ""
    if per_date:
        sample = f" At each date the study scores, it samples up to {per_date} posts"
        sample += (
            f" from {window}-day windows across the year before."
            if window
            else " from the year before."
        )
    routes = "words in the post, links to the market and the conversations posts belong to"
    if summary.get("semantic_search"):
        routes += ", plus posts close in meaning"
    rules = [
        f"Posts the model judges less than {_pct(params['minRel'])} likely to be about the question are dropped."
    ]
    if params["echoMode"] == "noecho":
        rules.append("So are posts that repeat market odds.")
    if params["tierMode"] == "tier1":
        rules.append("A reply counts only if it makes sense without the post it answers.")
    headline = _map(results.get("headline"))
    silent, n = _int(headline.get("no_signal")), _int(headline.get("n"))
    stays = ""
    if silent is not None and n:
        stays = (
            f'<p class="mt-after">Where no post counts, the tweet consensus stays at 50%. A week before the '
            f"outcome became clear, that was true for {silent} of {_plural(n, 'question')}.</p>"
        )
    voices = f"{_clean(k0)} {'voice' if k0 == 1 else 'voices'} to move off 50%"
    return f"""
<section class="mt-sec" id="consensus" aria-labelledby="mt-consensus">
  <h2 id="mt-consensus">From posts to a probability</h2>
  <ol class="mt-steps">
    <li><h3>Find posts</h3><p>A search looks for posts about the question by accounts in Community
    Archive, matching {routes}.{sample} A post has to be at least an hour old to count.</p></li>
    <li><h3>Read each post</h3><p>An AI model, <code>{model}</code>, reads each post next to the question.
    It judges whether the post is about the question, how far it leans YES or NO, and whether it is the
    author's own forecast. A post that only gives evidence counts {_share(params["evidenceWeight"])} as
    much as a forecast. {" ".join(rules)} The model never sees the market price or the outcome.</p></li>
    <li><h3>One vote per person</h3><p>Each person's posts are combined into one view, and nobody counts
    for more than one vote however often they post. People replying in the same conversation count as
    less than fully independent. Likes and follower counts are ignored.</p></li>
    <li><h3>Start at 50%</h3><p>Every question starts at 50%, and agreement moves it step by step. People
    sure of YES move it as follows: {moves}. Posts that don't name a probability can't move it past
    {ceiling}. Below, this setting is called “{voices}”.</p></li>
    <li><h3>Older posts fade</h3><p>A post's weight halves every {_clean(half)} days, so recent posts count
    for more. When even the newest post is old, the whole consensus eases back toward 50%, by half every
    {_clean(stale)} days. Below, this setting is called “{_clean(half)}-day memory”.</p></li>
  </ol>
  {stays}
</section>"""


PARAM_TEXT = {
    "k0": lambda v: f"{_clean(v)} {'voice' if v == 1 else 'voices'} to move off 50%",
    "halfLifeDays": lambda v: f"{_clean(v)}-day memory",
    "tierMode": lambda v: (
        "replies without context included" if v == "all" else "self-contained posts only"
    ),
    "minRel": lambda v: "no relevance floor" if v == 0 else f"relevance floor {_pct(v)}",
    "echoMode": lambda v: (
        "posts repeating market odds included" if v != "noecho" else "market odds left out"
    ),
}


def _changes(params: Mapping[str, Any]) -> str:
    """The settings a row changes from the published ones, in words."""
    parts = []
    for key, value in params.items():
        if key in DEFAULT_PARAMS and value != DEFAULT_PARAMS[key]:
            describe = PARAM_TEXT.get(key)
            parts.append(describe(value) if describe else f"{key} {value}")
    return ", ".join(parts)


def _robust_section(results) -> str:
    rows = _robustness(results)
    head = (
        '<section class="mt-sec" id="robustness" aria-labelledby="mt-robust">'
        '<h2 id="mt-robust">Results under other settings</h2>'
    )
    if not rows:
        return (
            head + '<p class="mt-lede">This build has no reruns with other settings.</p></section>'
        )
    synthesis = _map(results.get("synthesis"))
    market = _num(_map(synthesis.get("mean_p_outcome")).get("market"))
    counts = {_int(r.get("n")) for r in rows}
    same_n = len(counts) == 1 and None not in counts
    market_comparable = market is not None and same_n and _int(synthesis.get("n")) in counts
    market_briers = {round(b, 6) for r in rows if (b := _num(r.get("market_brier"))) is not None}
    values = [v for r in rows if (v := _num(r.get("archive_mean_p_outcome"))) is not None]
    lede = (
        f"The study was scored again under {_plural(len(rows), 'setting')}: the site's other preset "
        "settings, and every pairing of the two settings above."
    )
    if values:
        low, high = _pct(min(values)), _pct(max(values))
        spread = f"between {low} and {high}" if low != high else f"{low}"
        lede += f" Under every one, the tweet consensus gave what actually happened an average of {spread}."
        if market_comparable:
            lede += f" Markets gave it {_pct(market)}."
    notes = []
    if same_n:
        notes.append(f"Each row covers the same {_plural(next(iter(counts)), 'question')}.")
    if len(market_briers) == 1:
        notes.append(
            f"The markets' Brier score is {_brier(next(iter(market_briers)))} in every row."
        )
    body = []
    for r in rows:
        published = _is_published(r)
        name = (
            "Published settings"
            if published and r.get("kind") == "preset"
            else (r.get("label") or r.get("setting") or "Setting")
        )
        changes = (
            _changes(_map(r.get("params"))) if r.get("kind") == "preset" and not published else ""
        )
        detail = f"<small>{_e(changes)}</small>" if changes else ""
        if published and r.get("kind") != "preset":
            detail = "<small>Same as the published settings</small>"
        closer = (
            f"{_int(r.get('archive_closer'))} / {_int(r.get('market_closer'))}"
            if _int(r.get("archive_closer")) is not None
            and _int(r.get("market_closer")) is not None
            else "–"
        )
        cls = ' class="is-published"' if published and r.get("kind") == "preset" else ""
        market_cell = (
            "" if len(market_briers) == 1 else f"<td>{_brier(_num(r.get('market_brier')))}</td>"
        )
        n_cell = (
            ""
            if same_n
            else f"<td>{_int(r.get('n')) if _int(r.get('n')) is not None else '–'}</td>"
        )
        body.append(
            f'<tr{cls}><th scope="row">{_e(name)}{detail}</th>{n_cell}'
            f"<td>{_pct(_num(r.get('archive_mean_p_outcome')))}</td>"
            f"<td>{_brier(_num(r.get('archive_brier')))}</td>{market_cell}"
            f"<td>{_skill(_num(r.get('archive_skill')))}</td><td>{closer}</td></tr>"
        )
    groups = []
    for kind, title in (("preset", "Preset settings"), ("grid", "Voices × memory")):
        members = [r for r in rows if r.get("kind") == kind]
        if members:
            groups.append((title, members))
    leftovers = [r for r in rows if r.get("kind") not in ("preset", "grid")]
    if leftovers:
        groups.append(("Other settings", leftovers))
    chart = {
        "groups": [
            {
                "title": title,
                "rows": [
                    {
                        "label": "Published settings"
                        if _is_published(r) and r.get("kind") == "preset"
                        else str(r.get("label") or r.get("setting") or ""),
                        "published": _is_published(r),
                        "p": _num(r.get("archive_mean_p_outcome")),
                    }
                    for r in members
                ],
            }
            for title, members in groups
        ],
        "market": market if market_comparable else None,
    }
    head_cells = (
        '<th scope="col">Setting</th>'
        + ("" if same_n else '<th scope="col">Questions</th>')
        + '<th scope="col">Chance on what happened</th><th scope="col">Brier, tweet consensus</th>'
        + ("" if len(market_briers) == 1 else '<th scope="col">Brier, markets</th>')
        + '<th scope="col">Skill, tweet consensus</th><th scope="col">Closer: tweet consensus / markets</th>'
    )
    return (
        head
        + f"""
  <p class="mt-lede">{lede}</p>
  <figure class="mt-figure">
    <div id="mt-robust-chart" class="mt-chart" role="img" aria-label="Average chance the tweet consensus gave to what actually happened under each of {len(rows)} settings, next to the markets"></div>
    <figcaption>Average chance given to what actually happened, by setting. Further right is closer to the outcome.</figcaption>
  </figure>
  <script type="application/json" id="method-data">{safe_json(chart)}</script>
  <p class="mt-note">{" ".join(notes)}</p>
  <div class="mt-tablewrap"><table class="mt-table">
    <thead><tr>{head_cells}</tr></thead>
    <tbody>{"".join(body)}</tbody>
  </table></div>
</section>"""
    )


def _release(results, summary) -> str:
    whole, later = _map(results.get("headline")), _map(results.get("post_release"))
    n, k = _int(whole.get("n")), _int(later.get("n"))
    if not n or k is None:
        return ""
    model = _e(summary.get("jev_model") or "The scoring model")
    released = long_date(summary.get("jev_release_utc"))
    when = f" was released on {released}" if released else " has a release date"
    lede = (
        f"<code>{model}</code>{when}. It could have learned how earlier questions turned out during "
        f"training. For {k} of the {n} questions, the comparison date came after the release, so the "
        "model could not have known the outcome."
    )
    if 0 < k < 30:
        lede += f" With {k} questions, the later group is small."

    def cell(stats, key, total=False):
        v = _int(stats.get(key))
        if v is None:
            return "–"
        return f"{v} of {_int(stats.get('n'))}" if total else str(v)

    measures = [
        ("Tweet consensus closer to what happened", lambda s: cell(s, "archive_closer", True)),
        ("Markets closer to what happened", lambda s: cell(s, "market_closer", True)),
        ("Tweet consensus leaned the right way", lambda s: cell(s, "archive_correct", True)),
        ("Markets leaned the right way", lambda s: cell(s, "market_correct", True)),
        ("No post counted (tweet consensus at 50%)", lambda s: cell(s, "no_signal", True)),
        ("Brier score, tweet consensus", lambda s: _brier(_num(s.get("archive_brier")))),
        ("Brier score, markets", lambda s: _brier(_num(s.get("market_brier")))),
    ]
    rows = "".join(
        f'<tr><th scope="row">{label}</th><td>{fn(whole)}</td><td>{fn(later)}</td></tr>'
        for label, fn in measures
    )
    after = f"After the release ({_plural(k, 'question')})"
    return f"""
<section class="mt-sec" id="release" aria-labelledby="mt-release">
  <h2 id="mt-release">Before and after the scoring model's release</h2>
  <p class="mt-lede">{lede}</p>
  <div class="mt-tablewrap"><table class="mt-table mt-pair">
    <thead><tr><th scope="col"><span class="mt-sr">Measure</span></th>
    <th scope="col">All {_plural(n, "question")}</th><th scope="col">{after}</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div>
</section>"""


ICON_PASS = (
    '<svg class="mt-icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" '
    'fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M4.8 8.3l2.1 2.1 4.3-4.6" '
    'fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
ICON_FLAG = (
    '<svg class="mt-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.6 15 14H1z" fill="none" '
    'stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M8 6v3.6" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="11.8" r=".95" fill="currentColor"/></svg>'
)


def _tolerance(text: Any) -> float | None:
    match = re.search(r"<=\s*([0-9]*\.?[0-9]+)", str(text or ""))
    return float(match[1]) if match else None


def _check(control: Mapping[str, Any]) -> str:
    name = control.get("control_name")
    passed = bool(control.get("passed"))
    value = _num(control.get("observed_value"))
    details = _map(control.get("details"))
    if name == "physical_truncation":
        title = "Future posts removed"
        what = (
            "We deleted posts written after the date being scored and scored it again. "
            "The result has to stay exactly the same."
        )
        found = "The result was identical." if passed else "The result changed."
    elif name == "negation_flip":
        title = "Question reversed"
        what = (
            "We asked the model about the opposite question. Each post's lean should flip, so the "
            "two scores should add up to 0."
        )
        tol = _tolerance(control.get("threshold_desc"))
        posts = _int(details.get("n"))
        across = f"Across {_plural(posts, 'post')}, the" if posts else "The"
        found = (
            f"{across} largest sum was {value:.2f}" if value is not None else "No sum was recorded"
        )
        if tol is not None:
            found += f", {'within' if passed else 'above'} the {tol:g} tolerance."
        else:
            found += "."
    else:
        title = str(name or "Check").replace("_", " ").capitalize()
        what = str(control.get("threshold_desc") or "")
        found = f"Measured {value:g}." if value is not None else ""
    status = "Passed" if passed else "Flagged"
    icon = ICON_PASS if passed else ICON_FLAG
    return (
        f'<li class="mt-check {"is-pass" if passed else "is-flag"}"><p class="mt-status">{icon}'
        f"<span>{status}</span></p><div><h3>{_e(title)}</h3><p>{_e(what)}</p>"
        f'<p class="mt-found">{_e(found)}</p></div></li>'
    )


def _checks(controls) -> str:
    items = [_map(c) for c in controls or [] if isinstance(c, Mapping)]
    if not items:
        return ""
    return f"""
<section class="mt-sec" id="checks" aria-labelledby="mt-checks">
  <h2 id="mt-checks">Checks on the scoring</h2>
  <p class="mt-lede">Both checks ran on one sampled question.</p>
  <ul class="mt-checks">{"".join(_check(c) for c in items)}</ul>
</section>"""


def _notes(results, summary) -> str:
    stats = _map(summary.get("corpus_stats"))
    accounts, posts = _int(stats.get("accounts")), _int(stats.get("total_tweets"))
    cutoff = long_date(summary.get("archive_cutoff_utc"))
    who = "Posts come from accounts that opted in to Community Archive"
    if accounts:
        who += f": {accounts:,} accounts"
        if posts:
            who += (
                f" and {posts / 1e6:.1f} million posts" if posts >= 1e6 else f" and {posts:,} posts"
            )
    who += ". They are a self-selected group, not a sample of everyone who posts."
    if cutoff:
        who += f" The study used posts available through {cutoff}."
    notes = [("Who is in the data", who)]
    if summary.get("cohort_mode") == "reviewed_shared":
        notes.append(
            (
                "Which questions",
                (
                    "The questions are settled markets on Polymarket, Kalshi or Manifold, reviewed by hand "
                    "so that each venue's version settles the same way. They were ranked by how many venues "
                    "list them and by trading volume on each venue. Discussion in the archive also informed "
                    "the choice."
                ),
            )
        )
    notes += [
        (
            "When the sources are compared",
            (
                "A week before the outcome became clear: the earlier of the market's settlement and "
                "the first time its price stayed above 97% or below 3% until settlement."
            ),
        ),
        (
            "Market prices",
            (
                "The market figure averages the venues with the same rules, using prices that changed "
                "within the preceding seven days. Where a venue asks the opposite question, its price "
                "is turned around (100% minus the price). Markets on different venues that copy or "
                "settle on each other count as one question."
            ),
        ),
        (
            "Closer and the right side",
            (
                "A source is closer when its squared gap to what actually happened is smaller; equal "
                "gaps count as a tie. A source leaned the right way when it put more than 50% on what "
                "actually happened."
            ),
        ),
    ]
    reference = _num(_map(results.get("skill")).get("baseline_brier")) or BASELINE_BRIER
    terms = [
        (
            "Brier score",
            (
                "The squared gap between a forecast and what happened (1 for YES, 0 for NO), averaged "
                f"over questions. 0 is perfect; always saying 50% scores {reference:g}."
            ),
        ),
        (
            "Skill",
            (
                "How much a Brier score improves on always saying 50%: 1 minus the Brier score divided "
                f"by {reference:g}. 0 is no better than a coin flip; below 0 is worse."
            ),
        ),
    ]
    items = "".join(f"<li><strong>{t}.</strong> {_e(d)}</li>" for t, d in notes)
    defs = "".join(f"<dt>{t}</dt><dd>{_e(d)}</dd>" for t, d in terms)
    return f"""
<section class="mt-sec" id="data" aria-labelledby="mt-data">
  <h2 id="mt-data">Data and coverage</h2>
  <ul class="mt-notes">{items}</ul>
  <h3 class="mt-sub">Scores used on this page</h3>
  <dl class="mt-defs">{defs}</dl>
</section>"""


def _scorer(summary) -> str:
    model = _e(summary.get("jev_model") or "unrecorded")
    released = long_date(summary.get("jev_release_utc"))
    when = f", released {released}," if released else ""
    return f"""
<section class="mt-sec" id="scorer" aria-labelledby="mt-scorer">
  <h2 id="mt-scorer">Scorer and data</h2>
  <p>Every post was read by <code>{model}</code>{when} a TypeSafe Jev model. The same version is pinned
  for the whole study, so scores don't drift between runs.
  <a href="{TYPESAFE_DOCS}">TypeSafe API documentation</a></p>
  <ul class="mt-links">
    <li><a href="explorer_data.json" download>Study data</a> (JSON)</li>
    <li><a href="open-questions.json" download>Open-question snapshot</a> (JSON)</li>
    <li><a href="previous-study.html">Earlier study</a></li>
    <li><a href="{REPO}STUDY_SPEC.md">Study specification</a></li>
    <li><a href="{REPO}site/multivenue_audit.md">How markets were matched across venues</a></li>
    <li><a href="{REPO}RETRIEVAL_AUDIT.md">Search audit</a></li>
    <li><a href="{REPO}STANCE_AUDIT.md">Audit of the model's readings</a></li>
  </ul>
</section>"""


def render_method(results: dict, summary: dict, *, controls: list | None = None) -> str:
    """Return the Method page body (one h1; the robustness chart is drawn by ``METHOD_JS``)."""
    res, summ = _map(results), _map(summary)
    sections = [
        _steps(res, summ),
        _robust_section(res),
        _release(res, summ),
        _checks(controls),
        _notes(res, summ),
        _scorer(summ),
    ]
    toc_items = [
        ("consensus", "From posts to a probability"),
        ("robustness", "Results under other settings"),
        ("release", "Before and after the model's release"),
        ("checks", "Checks on the scoring"),
        ("data", "Data and coverage"),
        ("scorer", "Scorer and data"),
    ]
    body = "".join(sections)
    toc = "".join(
        f'<li><a href="#{key}">{label}</a></li>'
        for key, label in toc_items
        if f'id="{key}"' in body
    )
    return f"""
<div class="mt">
  <header class="pg-head">
    <h1>How the tweet consensus is built</h1>
    <p class="pg-lede">The tweet consensus turns posts by people who opted in to Community Archive into a
    chance of YES for each question. An AI model reads each post, and a few fixed rules pool what it
    finds.</p>
  </header>
  <div class="mt-layout">
    <nav class="mt-toc" aria-label="On this page"><ol>{toc}</ol></nav>
    <div class="mt-body">{body}</div>
  </div>
</div>"""


METHOD_CSS = r"""
.mt-layout { display: grid; grid-template-columns: 13rem minmax(0, 1fr); gap: 0 3.5rem; align-items: start; }
.mt-toc { position: sticky; top: 1.25rem; padding-top: 2.4rem; font-size: var(--fs-sm); }
.mt-toc ol { list-style: none; margin: 0; padding: 0; border-left: 1px solid var(--rule); }
.mt-toc li { margin: 0; }
.mt-toc a { display: block; padding: .3rem 0 .3rem .9rem; color: var(--ink-2); text-decoration: none; line-height: 1.35; }
.mt-toc a:hover { color: var(--ink); background: var(--hover); }
.mt-body { max-width: 860px; }
.mt-sec { padding: 2.25rem 0 .5rem; }
.mt-sec + .mt-sec { border-top: 1px solid var(--rule); margin-top: 1.5rem; }
.mt h2 { font-family: var(--sans); font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0 0 .75rem; }
.mt h3 { font-family: var(--sans); font-size: var(--fs-md); font-weight: 600; line-height: 1.35; margin: 0 0 .25rem; }
.mt p, .mt li, .mt dd { max-width: 68ch; }
.mt p { margin: 0 0 .75rem; }
.mt code { font-family: var(--mono); font-size: var(--fs-sm); color: var(--ink); }
.mt-lede { color: var(--ink-2); }
.mt-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

.mt-steps { list-style: none; counter-reset: step; margin: 0 0 1rem; padding: 0; }
.mt-steps li { counter-increment: step; display: grid; grid-template-columns: 2rem minmax(0, 1fr); column-gap: .5rem; padding: .9rem 0; border-top: 1px solid var(--rule); }
.mt-steps li::before {
  content: counter(step); grid-row: span 2; font-weight: 700; color: var(--tc);
  font-size: var(--fs-md); line-height: 1.35;
}
.mt-steps p { margin: 0; color: var(--ink-2); }

.mt-figure { margin: 1.25rem 0 1.5rem; }
.mt-figure figcaption { font-size: var(--fs-sm); color: var(--ink-3); margin-top: .35rem; }
.mt-chart { min-height: 4rem; }
.mt-chart svg { overflow: visible; font-family: var(--sans); display: block; }
.mt-chart-group { margin: .75rem 0 0; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); }
.mt-chart-group:first-child { margin-top: 0; }
.mt-note { font-size: var(--fs-sm); color: var(--ink-3); }
.mt-after { color: var(--ink-2); }
.mt-table tr.is-published { background: var(--tc-tint); }
.mt-tablewrap { overflow-x: auto; }
.mt-table { width: 100%; border-collapse: collapse; font-size: var(--fs-sm); font-variant-numeric: tabular-nums; border-top: 1px solid var(--ink); }
.mt-table th, .mt-table td { padding: .5rem .6rem; border-bottom: 1px solid var(--rule); text-align: right; vertical-align: top; }
.mt-table th:first-child { text-align: left; padding-left: 0; }
.mt-table thead th { font-weight: 600; color: var(--ink-2); font-size: var(--fs-xs); line-height: 1.35; vertical-align: bottom; }
.mt-table tbody th { font-weight: 600; }
.mt-table tbody th small { display: block; font-weight: 400; color: var(--ink-3); font-size: var(--fs-xs); margin-top: .1rem; }
.mt-pair { max-width: 640px; }
.mt-pair td { width: 9.5rem; }
.mt-tag { font-size: var(--fs-xs); font-weight: 600; color: var(--tc); border: 1px solid currentColor; border-radius: 4px; padding: 0 .3rem; margin-left: .35rem; white-space: nowrap; }

.mt-checks { list-style: none; margin: 0; padding: 0; }
.mt-check { display: grid; grid-template-columns: 7rem minmax(0, 1fr); gap: 1rem; padding: 1rem 0; border-top: 1px solid var(--rule); }
.mt-status { display: flex; align-items: center; gap: .45rem; font-weight: 600; margin: 0; line-height: 1.35; }
.mt-icon { width: 16px; height: 16px; flex: none; }
.mt-check.is-pass .mt-status { color: var(--ink); }
.mt-check.is-flag .mt-status { color: var(--flag); }
.mt-check p { margin: 0 0 .25rem; color: var(--ink-2); }
.mt-check .mt-found { color: var(--ink); }

.mt-notes { list-style: none; margin: 0; padding: 0; }
.mt-notes li { padding: .6rem 0; border-top: 1px solid var(--rule); color: var(--ink-2); }
.mt-notes strong { color: var(--ink); font-weight: 600; }
.mt h3.mt-sub { margin-top: 1.75rem; }
.mt-defs { margin: 0; }
.mt-defs dt { font-weight: 600; margin-top: .6rem; }
.mt-defs dd { margin: .1rem 0 0; color: var(--ink-2); }
.mt-links { margin: .5rem 0 0; padding-left: 1.1rem; }
.mt-links li { margin: .25rem 0; }

@media (max-width: 1000px) {
  .mt-layout { grid-template-columns: minmax(0, 1fr); }
  .mt-toc { display: none; }
  .mt-check { grid-template-columns: minmax(0, 1fr); gap: .35rem; }
}
"""

# Draws the robustness dot plot from #method-data with Observable Plot. Figures come from the
# pipeline; the script only lays them out. The table above carries the same numbers without JS.
METHOD_JS = r"""
(() => {
  const host = document.getElementById("mt-robust-chart");
  const source = document.getElementById("method-data");
  if (!host || !source || !window.Plot) return;
  const data = JSON.parse(source.textContent);
  const groups = data.groups.map((g) => ({ ...g, rows: g.rows.filter((d) => d.p != null) })).filter((g) => g.rows.length);
  if (!groups.length) return;
  const css = getComputedStyle(document.documentElement);
  const INK = css.getPropertyValue("--ink").trim() || "#18181B";
  const TC = css.getPropertyValue("--tc").trim() || "#0F5C54";
  const GUIDE = css.getPropertyValue("--rule-strong").trim() || "#A1A1AA";
  const MUTED = css.getPropertyValue("--ink-3").trim() || "#566780";
  const RULE = css.getPropertyValue("--rule").trim() || "#E4E4E7";
  const pct = (x) => `${Math.round(x * 100)}%`;
  const labels = groups.flatMap((g) => g.rows.map((d) => d.label));
  function draw() {
    const width = Math.min(host.clientWidth || 760, 860);
    const marginLeft = Math.min(300, Math.max(150, Math.max(...labels.map((s) => s.length)) * 6.6));
    const nodes = [];
    groups.forEach((group, i) => {
      const first = i === 0;
      const last = i === groups.length - 1;
      const title = document.createElement("p");
      title.className = "mt-chart-group";
      title.textContent = group.title;
      title.style.paddingLeft = `${marginLeft}px`;
      nodes.push(title);
      const marks = [
        Plot.ruleY(group.rows, { y: "label", stroke: RULE }),
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
      ];
      if (data.market != null) {
        marks.push(Plot.ruleX([data.market], { stroke: INK, strokeWidth: 1.5 }));
        if (first) {
          marks.push(Plot.text([data.market], { x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "middle",
            text: (d) => `Markets ${pct(d)}`, fill: INK, fontWeight: 600 }));
        }
      }
      const plain = group.rows.filter((d) => !d.published);
      const marked = group.rows.filter((d) => d.published);
      marks.push(
        Plot.dot(plain, { x: "p", y: "label", r: 4, fill: TC, stroke: "white", strokeWidth: 1 }),
        Plot.dot(marked, { x: "p", y: "label", r: 6, fill: TC, stroke: "white", strokeWidth: 1.2 }),
        Plot.text(plain, { x: "p", y: "label", dx: 9, textAnchor: "start", text: (d) => pct(d.p), fill: TC }),
        Plot.text(marked, { x: "p", y: "label", dx: 11, textAnchor: "start", text: (d) => pct(d.p), fill: TC, fontWeight: 700 }),
      );
      const top = first ? 30 : 6;
      const bottom = last ? 30 : 6;
      nodes.push(Plot.plot({
        width, height: group.rows.length * 24 + top + bottom, marginLeft, marginRight: 40, marginTop: top, marginBottom: bottom,
        style: { fontFamily: "var(--sans)", fontSize: "12px", color: MUTED, overflow: "visible" },
        x: { domain: [0, 1], tickFormat: pct, ticks: [0, 0.25, 0.5, 0.75, 1], label: null, axis: last ? "bottom" : null },
        y: { domain: group.rows.map((d) => d.label), label: null, tickSize: 0 },
        marks,
      }));
    });
    host.replaceChildren(...nodes);
  }
  draw();
  let last = host.clientWidth;
  new ResizeObserver(() => { if (host.clientWidth !== last) { last = host.clientWidth; draw(); } }).observe(host);
})();
"""
