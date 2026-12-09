"""The Method page: how the tweet consensus is built, how accuracy is measured, and checks.

Every result comes from ``study_results`` (``results``), the study ``summary``, the scoring
``controls`` or the open-question snapshot; this module lays them out and never recomputes one.
The chart of people against the tweet consensus runs ``consensus.pool`` on made-up posts, so it
follows the published settings. The search and sampling text reads only the summary's fields,
and says nothing about a setting the summary doesn't record. Public names: ``render_method``,
``METHOD_CSS`` and ``METHOD_JS``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

from idea_markets.frame.outcomes import T_STAR_HI, T_STAR_LO
from idea_markets.report.consensus import DEFAULT_PARAMS, epoch_ms, pool
from idea_markets.report.open_questions import price_basis_note
from idea_markets.report.site_shell import long_date, safe_json
from idea_markets.report.study_results import BASELINE_BRIER
from idea_markets.signal.aggregator import (
    DIRECT_FORECAST_POLICY,
    ELECTION_DIRECT_FORECAST_POLICY,
    GROUNDED_DIRECT_FORECAST_POLICY,
    REVIEWED_FORECAST_POLICY,
)

__all__ = ["METHOD_CSS", "METHOD_JS", "render_method"]

TYPESAFE_DOCS = "https://docs.typesafe.ai/api"
REPO = "https://github.com/MaskyS/idea-markets/blob/main/"
EXAMPLE_PEOPLE = (1, 2, 10)
MOST_PEOPLE = 10
# Scoring policies that drop posts not confirmed as the author's own forecast
# (`aggregator.direct_exclusion`). The open snapshot names its policy in `archive_run`.
DIRECT_FORECAST_POLICIES = frozenset(
    {
        DIRECT_FORECAST_POLICY,
        GROUNDED_DIRECT_FORECAST_POLICY,
        ELECTION_DIRECT_FORECAST_POLICY,
        REVIEWED_FORECAST_POLICY,
    }
)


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


def _quoted(names: list[str]) -> str:
    label = "Setting" if len(names) == 1 else "Settings"
    return f'<span class="mt-setting">{label} {", ".join(f"&quot;{_e(n)}&quot;" for n in names)}</span>'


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


def _ceiling(params: Mapping[str, Any]) -> float:
    """The most a crowd of posts without a stated number can reach."""
    return 1 / (1 + math.exp(-params["aExt"] * params["directionLogitScale"]))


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


# ---------------------------------------------------------------- search and sampling text


def _sample_text(summary: Mapping[str, Any]) -> list[str]:
    """How many posts each scored date takes, from the summary's sampling fields."""
    window = _int(summary.get("bin_width_days"))
    windows = f"{window}-day windows" if window else "windows"
    mode = summary.get("budget_mode")
    per_date = _int(summary.get("max_tweets_per_checkpoint")) or _int(
        summary.get("max_tweets_per_claim")
    )
    ceiling = _int(summary.get("window_ceiling"))
    if mode == "ceiling" and ceiling is None:
        ceiling = _int(summary.get("pool_per_window"))
    out = []
    if mode == "ceiling":
        cap = f", up to {ceiling} per window" if ceiling else ""
        each = f"each {window}-day window" if window else "each window"
        out.append(
            f"At each date the study scores, it reads every matching post in {each} of the year "
            f"before{cap}."
        )
    elif per_date:
        if summary.get("sampling_scheme") == "per_claim":
            out.append(
                f"For each question it takes up to {per_date} posts from {windows} across the year "
                "before the comparison date. Earlier dates reuse them, keeping only posts written "
                "by then."
            )
        else:
            out.append(
                f"At each date the study scores, it takes up to {per_date} posts from {windows} "
                "across the year before."
            )
        if mode == "adaptive":
            out.append(
                "Each window then also takes half of its remaining matches, up to twice its share."
            )
    if summary.get("allocation") == "carry-forward":
        out.append(
            "Quiet windows pass their unused places to later ones, and a third of the places are "
            "kept for bursts of posts."
        )
    if summary.get("lexical_ranking") == "event-recency":
        out.append("Posts that use more words about the event come first, then the newest.")
    return out


def _search_text(summary: Mapping[str, Any]) -> str:
    routes = "It matches words, links to the market, and replies in the same thread"
    if summary.get("semantic_search"):
        routes += ", and finds posts close in meaning"
        days = _int(summary.get("semantic_window_days"))
        if days:
            routes += f" from the {days} days before"
    parts = [
        "A search looks for posts about the question by people in Community Archive.",
        routes + ".",
    ]
    if summary.get("standalone_subjects"):
        parts.append(
            "A post that names a distinctive subject, such as a versioned model name, can match "
            "without naming the event."
        )
    if summary.get("supplemental_subjects"):
        parts.append(
            "Questions about a distinctive named subject get an extra search on that name."
        )
    if summary.get("election_candidates"):
        extra = (
            ", which can also take in posts that clearly back a side"
            if summary.get("directional_overflow")
            else ""
        )
        parts.append(
            f"Election questions get an extra search on the contest and its candidates{extra}."
        )
    parts += _sample_text(summary)
    if summary.get("weekly_dates"):
        parts.append(
            "The study scores every week from the market's opening until the outcome became clear."
        )
    parts.append("A post has to be at least an hour old to count.")
    return " ".join(parts)


def _reading_text(summary: Mapping[str, Any], params: Mapping[str, Any]) -> str:
    model = _e(summary.get("jev_model") or "a pinned AI model")
    parts = [
        (
            f"An AI model, <code>{model}</code>, reads each post next to the question. It judges "
            "whether the post is about the question, how far it leans YES or NO, and whether it's "
            f"the author's own forecast. A post that only gives evidence counts "
            f"{_share(params['evidenceWeight'])} as much as a forecast."
        )
    ]
    if summary.get("relevance_gate"):
        if summary.get("gate_backend") == "jev":
            parts.append(
                "Before that, the same model answers one yes-or-no question about each post, "
                "whether it is about this question, and posts that fail are dropped."
            )
        else:
            parts.append("Before that, a quick check drops posts that aren't about the question.")
    parts.append(
        f"Posts the model judges less than {_pct(params['minRel'])} likely to be about the "
        "question are dropped."
    )
    if params["echoMode"] == "noecho":
        parts.append("So are posts that repeat market odds.")
    if params["tierMode"] == "tier1":
        parts.append("A reply counts only if it makes sense without the post it answers.")
    if summary.get("confirm_forecasts"):
        parts.append(
            "A second check confirms that a post is its author's own forecast for this question."
        )
    if summary.get("election_contest"):
        parts.append("For elections, another check confirms which contest a forecast is about.")
    if summary.get("clause_grounding"):
        parts.append(
            "Another flags numbers with no stated subject and views the author credits to others."
        )
    parts.append("The model never sees the market price or the outcome.")
    return " ".join(parts)


# ---------------------------------------------------------------- sections


def _steps(results, summary) -> str:
    params = dict(DEFAULT_PARAMS)
    half, stale = params["halfLifeDays"], params["staleHalfLifeDays"]
    ceiling = _pct(_ceiling(params))
    headline = _map(results.get("headline"))
    silent, n = _int(headline.get("no_signal")), _int(headline.get("n"))
    stays = ""
    if silent is not None and n:
        stays = (
            f'<p class="mt-after">Where no post counts, the tweet consensus stays at 50%. A week before the '
            f"outcome became clear, that was true for {silent} of {_plural(n, 'question')}.</p>"
        )
    reading = [PARAM_TEXT[k](params[k]) for k in ("minRel", "tierMode", "echoMode")]
    voices = [
        f"{_plural(n, 'person', 'people')} sure of YES: {_pct(_example(n, params))}"
        for n in EXAMPLE_PEOPLE
    ]
    return f"""
<section class="mt-sec" id="consensus" aria-labelledby="mt-consensus">
  <h2 id="mt-consensus">From posts to a probability</h2>
  <ol class="mt-steps">
    <li><div><h3>Find posts</h3><p>{_search_text(summary)}</p></div></li>
    <li><div><h3>Read each post {_quoted(reading)}</h3><p>{_reading_text(summary, params)}</p></div></li>
    <li><div><h3>One vote per person</h3><p>Each person's posts are combined into one view, and
    nobody counts for more than one vote however often they post. People replying in the same
    conversation count as less than fully independent. Likes and follower counts are ignored.</p></div></li>
    <li><div><h3>Start at 50% {_quoted([PARAM_TEXT["k0"](params["k0"])])}</h3><p>Every question
    starts at 50%, and each person who agrees moves it less than the one before. Posts that don't
    name a probability can't move it past {ceiling}.</p>
    <figure class="mt-figure mt-voices">
      <div id="mt-voices" class="mt-chart" role="img" aria-label="Tweet consensus by the number of people sure of YES. {"; ".join(voices)}. Ceiling without a stated number: {ceiling}."></div>
    </figure></div></li>
    <li><div><h3>Older posts fade {_quoted([PARAM_TEXT["halfLifeDays"](half)])}</h3><p>A post's
    weight halves every {_clean(half)} days, so recent posts count for more. When even the newest
    post is old, the posts together count as fewer voices: their combined weight halves every
    {_clean(stale)} days after that post, so the consensus moves less far from 50%.</p></div></li>
  </ol>
  {stays}
</section>"""


def _voice_data() -> dict[str, Any]:
    params = dict(DEFAULT_PARAMS)
    return {
        "voices": [{"n": n, "p": round(_example(n, params), 4)} for n in range(MOST_PEOPLE + 1)],
        "voices_marked": list(EXAMPLE_PEOPLE),
        "ceiling": round(_ceiling(params), 4),
    }


def _settings(summary: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str:
    """The study's settings next to the open-question snapshot's, row by row."""
    params = dict(DEFAULT_PARAMS)
    run = _map(snapshot.get("archive_run"))
    has_open = bool(run)
    rows: list[tuple[str, str, str]] = []

    weight = _num(run.get("prior_weight"))
    prior = _num(run.get("prior_probability"))
    open_start = "–"
    if weight is not None:
        voices = f"{_clean(weight)} {'voice' if weight == 1 else 'voices'}"
        open_start = voices if prior in (None, 0.5) else f"{voices} at {_pct(prior)}"
    k0 = params["k0"]
    rows.append(
        ("Weight of the 50% start", f"{_clean(k0)} {'voice' if k0 == 1 else 'voices'}", open_start)
    )
    rows.append(("A post's weight halves every", f"{_clean(params['halfLifeDays'])} days", "–"))

    window = _int(summary.get("bin_width_days"))
    mode = summary.get("budget_mode")
    searched = (
        f"{window}-day windows across the year before each scored date"
        if window
        else "the year before each scored date"
    )
    open_window = _int(run.get("window_days"))
    rows.append(
        ("Posts searched", searched, f"the {open_window} days before" if open_window else "–")
    )

    per_date = _int(summary.get("max_tweets_per_checkpoint")) or _int(
        summary.get("max_tweets_per_claim")
    )
    ceiling = _int(summary.get("window_ceiling"))
    if mode == "ceiling" and ceiling is None:
        ceiling = _int(summary.get("pool_per_window"))
    if mode == "ceiling":
        read = f"every match, up to {ceiling} per window" if ceiling else "every match"
    elif per_date:
        each = (
            "per question" if summary.get("sampling_scheme") == "per_claim" else "per scored date"
        )
        read = f"up to {per_date} {each}"
        if mode == "adaptive":
            read += ", plus half of each window's remaining matches"
    else:
        read = "–"
    limit = _int(run.get("sample_limit"))
    rows.append(("Posts read", read, f"up to {limit} per question" if limit else "–"))

    def on(key: str, detail: str = "") -> str:
        return ("on" + (f", {detail}" if detail else "")) if summary.get(key) else "off"

    if "semantic_search" in summary:
        days = _int(summary.get("semantic_window_days"))
        rows.append(
            (
                "Search by meaning",
                on("semantic_search", f"the {days} days before" if days else ""),
                "–",
            )
        )
    if "relevance_gate" in summary:
        backend = (
            "a yes-or-no question to the same model" if summary.get("gate_backend") == "jev" else ""
        )
        rows.append(("Relevance check before reading", on("relevance_gate", backend), "–"))
    if "election_candidates" in summary:
        side = (
            "with extra posts that clearly back a side"
            if summary.get("directional_overflow")
            else ""
        )
        rows.append(("Extra search for elections", on("election_candidates", side), "–"))
    if "supplemental_subjects" in summary:
        rows.append(("Extra search on a named subject", on("supplemental_subjects"), "–"))
    # Every direct-forecast policy counts only posts confirmed as the author's own forecast.
    open_confirms = "on" if str(run.get("policy")) in DIRECT_FORECAST_POLICIES else "–"
    if "confirm_forecasts" in summary or open_confirms != "–":
        study_confirms = on("confirm_forecasts") if "confirm_forecasts" in summary else "–"
        rows.append(
            ("Check that a post is its author's own forecast", study_confirms, open_confirms)
        )
    if "weekly_dates" in summary:
        rows.append(
            (
                "Weekly scored dates",
                on("weekly_dates", "from opening until the outcome became clear"),
                "–",
            )
        )

    embargo = _int(run.get("embargo_seconds"))
    open_age = "–"
    if embargo:
        open_age = (
            _plural(embargo // 3600, "hour") if embargo % 3600 == 0 else _plural(embargo, "second")
        )
    rows.append(("Posts must be at least", "1 hour old", f"{open_age} old" if embargo else "–"))
    model = summary.get("jev_model")
    open_model = run.get("model")
    rows.append(
        (
            "AI model",
            f"<code>{_e(model)}</code>" if model else "–",
            f"<code>{_e(open_model)}</code>" if open_model else "–",
        )
    )
    study_end = long_date(summary.get("archive_cutoff_utc")) or "–"
    open_end = long_date(snapshot.get("archive_as_of")) or "–"
    rows.append(("Posts available through", study_end, open_end))

    open_head = '<th scope="col"><a href="open.html">Open questions</a></th>' if has_open else ""
    body = "".join(
        f'<tr><th scope="row">{label}</th><td>{study}</td>'
        + (f"<td>{open_}</td>" if has_open else "")
        + "</tr>"
        for label, study, open_ in rows
    )
    lede = (
        "The open questions were scored separately, with the settings in the right-hand column. "
        "Their tweet consensus starts from a heavier weight at 50%, so the same posts move it less."
        if has_open and weight is not None and weight > k0
        else ""
    )
    if has_open and not lede:
        lede = (
            "The open questions were scored separately, with the settings in the right-hand column."
        )
    return f"""
<section class="mt-sec" id="settings" aria-labelledby="mt-settings">
  <h2 id="mt-settings">Settings</h2>
  {f'<p class="mt-lede">{lede}</p>' if lede else ""}
  <div class="mt-tablewrap"><table class="mt-table mt-spec">
    <thead><tr><th scope="col"><span class="mt-sr">Setting</span></th>
    <th scope="col">Resolved questions (the study)</th>{open_head}</tr></thead>
    <tbody>{body}</tbody>
  </table></div>
</section>"""


def _week_before() -> tuple[str, dict[str, Any]]:
    """An annotated example of the comparison date, and the illustration's points."""
    hi, lo = T_STAR_HI, T_STAR_LO
    # An illustrative price: it touches the band once and falls back, then enters it for good.
    path = [
        (0, 0.40), (3, 0.44), (6, 0.41), (9, 0.47), (12, 0.52), (15, 0.50), (18, 0.57),
        (21, 0.63), (24, 0.60), (27, 0.68), (30, 0.74), (33, 0.80), (35, 0.85), (37, 0.88),
        (39, 0.975), (40, 0.93), (42, 0.95), (44, 0.978), (46, 0.985), (48, 0.981),
        (50, 0.99), (52, 0.992), (54, 0.995), (56, 0.997),
    ]  # fmt: skip
    clear = next(d for i, (d, p) in enumerate(path) if all(q >= hi for _, q in path[i:]))
    data = {
        "series": [{"d": d, "p": p} for d, p in path],
        "hi": hi,
        "lo": lo,
        "clear": clear,
        "compare": clear - 7,
        "settle": path[-1][0] + 2,
    }
    html = f"""
<section class="mt-sec" id="week-before" aria-labelledby="mt-week">
  <h2 id="mt-week">When the sources are compared</h2>
  <figure class="mt-figure">
    <div id="mt-week-chart" class="mt-chart" role="img" aria-label="An example market price rising toward 100%. It first touches {_pct(hi)} and falls back, then stays above {_pct(hi)} from day {clear}: the outcome became clear then. The comparison falls 7 days earlier. The market settles later."></div>
    <figcaption>An example market, drawn for illustration.</figcaption>
  </figure>
  <p>We compare a week before the outcome became clear. That's when the market settled, or
  earlier if its price stayed above {_pct(hi)} or below {_pct(lo)} from then on.</p>
</section>"""
    return html, data


def _calibration_bins(results: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    return [
        b
        for b in (_map(results.get("calibration")).get(key) or [])
        if isinstance(b, Mapping)
        and _int(b.get("n"))
        and _num(b.get("mean_forecast")) is not None
        and _num(b.get("observed_rate")) is not None
    ]


def _skill_gap(skill: Mapping[str, Any]) -> str:
    """The distance between the two skill scores, with its interval, in neutral words."""
    diff = _map(skill.get("difference"))
    value, low, high = _num(diff.get("value")), _num(diff.get("lo")), _num(diff.get("hi"))
    if value is None:
        return ""
    text = f"Gap between them: {abs(round(value * 100))} points"
    if low is not None and high is not None:
        # The interval of the gap's size, whichever way round the pipeline states it.
        a, b = (low, high) if value >= 0 else (-high, -low)
        text += f" (95% interval {round(a * 100)} to {round(b * 100)})"
    return text + "."


def _accuracy(results: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    data: dict[str, Any] = {}
    panels = []
    for key, name in (("market", "Prediction markets"), ("archive", "Tweet consensus")):
        if _calibration_bins(results, key):
            panels.append(
                f'<div class="mt-panel"><h4>{name}</h4>'
                f'<div class="mt-chart" id="mt-cal-{key}" role="img" aria-label="How often YES '
                f'happened at each chance of YES {name.lower()} gave"></div></div>'
            )
    calibration = ""
    if panels:
        data["calibration"] = {
            k: [dict(b) for b in _calibration_bins(results, k)] for k in ("market", "archive")
        }
        calibration = f"""
  <h3 id="calibration">How often YES happened at each chance given</h3>
  <p>Questions are grouped by the chance of YES each source gave. A source whose chances were
  right lands on the dashed line. The grey bar shows where it would land 9 times in 10 if the
  questions in a group were independent and each resolved YES at the group's average chance.</p>
  <div class="mt-panels">{"".join(panels)}</div>"""
    skill = _map(results.get("skill"))
    has_skill = any(
        _num(_map(skill.get(k)).get("value")) is not None for k in ("market", "archive")
    )
    reference = _num(skill.get("baseline_brier")) or BASELINE_BRIER
    compared = ""
    if has_skill:
        data["skill"] = {
            k: {f: _num(_map(skill.get(k)).get(f)) for f in ("value", "lo", "hi")}
            for k in ("market", "archive")
        }
        gap = _skill_gap(skill)
        compared = f"""
  <h3 id="skill">Compared with always guessing 50%</h3>
  <p>The Brier skill score: how much smaller a source's squared error was than that of someone
  who always says 50%. 0 is no better than that, and 100% is perfect.</p>
  <div class="mt-chart" id="mt-skill" role="img" aria-label="Brier skill of markets and the tweet consensus, with 95% intervals"></div>
  {f'<p class="mt-note">{gap}</p>' if gap else ""}"""
    if not (calibration or compared):
        return "", data
    terms = [
        (
            "Brier score",
            (
                "The squared gap between a forecast and what happened (1 for YES, 0 for NO), averaged "
                f"over questions. 0 is perfect; always saying 50% scores {reference:g}."
            ),
        ),
        (
            "Brier skill",
            (
                "1 minus a source's Brier score divided by "
                f"{reference:g}. 0 is no better than always saying 50%; below 0 is worse."
            ),
        ),
    ]
    defs = "".join(f"<dt>{t}</dt><dd>{_e(d)}</dd>" for t, d in terms)
    html = f"""
<section class="mt-sec" id="accuracy" aria-labelledby="mt-accuracy">
  <h2 id="mt-accuracy">Measuring accuracy</h2>
  <p class="mt-lede">Both charts use each source's chance a week before the outcome became clear.</p>
  {calibration}
  {compared}
  <dl class="mt-defs">{defs}</dl>
</section>"""
    return html, data


def _robust_section(results) -> tuple[str, dict[str, Any]]:
    rows = _robustness(results)
    head = (
        '<section class="mt-sec" id="robustness" aria-labelledby="mt-robust">'
        '<h2 id="mt-robust">Results under other settings</h2>'
    )
    if not rows:
        return (
            head + '<p class="mt-lede">This build has no reruns with other settings.</p></section>',
            {},
        )
    synthesis = _map(results.get("synthesis"))
    market = _num(_map(synthesis.get("mean_p_outcome")).get("market"))
    counts = {_int(r.get("n")) for r in rows}
    same_n = len(counts) == 1 and None not in counts
    market_comparable = market is not None and same_n and _int(synthesis.get("n")) in counts
    market_briers = {round(b, 6) for r in rows if (b := _num(r.get("market_brier"))) is not None}
    values = [v for r in rows if (v := _num(r.get("archive_mean_p_outcome"))) is not None]
    lede = f"We scored the study again under {_plural(len(rows), 'setting')}."
    if any(r.get("kind") == "grid" for r in rows):
        lede += " They include every pairing of the voices and memory settings above."
    # Reruns read only the posts still public; the published settings keep the study's scores.
    incomplete = max((_int(r.get("incomplete_questions")) or 0 for r in rows), default=0)
    missing = ""
    if incomplete:
        of = (
            f"{incomplete} of the {next(iter(counts))} questions"
            if same_n
            else _plural(incomplete, "question")
        )
        missing = (
            f'<p class="mt-note">For {of}, some posts the study read are no longer public. '
            "Reruns under other settings go without them; the published settings keep the "
            "study's own figures.</p>"
        )
    title = ""
    if values:
        low, high = _pct(min(values)), _pct(max(values))
        spread = f"{low} to {high}" if low != high else low
        title = (
            f"Across {_plural(len(rows), 'setting')}, the tweet consensus gave what actually "
            f"happened {spread} on average."
        )
        if market_comparable:
            title += f" Markets gave it {_pct(market)}."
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
    for kind, group_title in (("preset", "Preset settings"), ("grid", "Voices × memory")):
        members = [r for r in rows if r.get("kind") == kind]
        if members:
            groups.append((group_title, members))
    leftovers = [r for r in rows if r.get("kind") not in ("preset", "grid")]
    if leftovers:
        groups.append(("Other settings", leftovers))
    chart = {
        "groups": [
            {
                "title": group_title,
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
            for group_title, members in groups
        ],
        "market": market if market_comparable else None,
    }
    head_cells = (
        '<th scope="col">Setting</th>'
        + ("" if same_n else '<th scope="col">Questions</th>')
        + '<th scope="col">Chance on what happened</th>'
        + '<th scope="col"><a href="#accuracy">Brier score</a>, tweet consensus</th>'
        + (
            ""
            if len(market_briers) == 1
            else '<th scope="col"><a href="#accuracy">Brier score</a>, markets</th>'
        )
        + '<th scope="col"><a href="#skill">Brier skill</a>, tweet consensus</th>'
        + '<th scope="col">Closer: tweet consensus / markets</th>'
    )
    figure_title = f'<p class="mt-figtitle">{title}</p>' if title else ""
    html = (
        head
        + f"""
  <p class="mt-lede">{lede}</p>
  {missing}
  <figure class="mt-figure">
    {figure_title}
    <div id="mt-robust-chart" class="mt-chart" role="img" aria-label="Average chance the tweet consensus gave to what actually happened under each of {len(rows)} settings, next to the markets"></div>
    <figcaption>Further right is closer to what actually happened.</figcaption>
  </figure>
  <details class="mt-more"><summary>The {_plural(len(rows), "setting")} as a table</summary>
  <p class="mt-note">{" ".join(notes)}</p>
  <div class="mt-tablewrap"><table class="mt-table">
    <thead><tr>{head_cells}</tr></thead>
    <tbody>{"".join(body)}</tbody>
  </table></div></details>
</section>"""
    )
    return html, chart


RELEASE_MEASURES = (
    ("Tweet consensus closer", "Tweet consensus closer to what happened", "archive", "archive_closer"),
    ("Markets closer", "Markets closer to what happened", "market", "market_closer"),
    ("Tweet consensus leaned the right way", "Tweet consensus leaned the right way", "archive", "archive_correct"),
    ("Markets leaned the right way", "Markets leaned the right way", "market", "market_correct"),
    ("No post counted", "No post counted (tweet consensus at 50%)", "archive", "no_signal"),
)  # fmt: skip


def _release(results, summary) -> tuple[str, dict[str, Any]]:
    whole, later = _map(results.get("headline")), _map(results.get("post_release"))
    n, k = _int(whole.get("n")), _int(later.get("n"))
    if not n or k is None:
        return "", {}
    model = _e(summary.get("jev_model") or "The scoring model")
    released = long_date(summary.get("jev_release_utc"))
    when = f" was released on {released}" if released else " has a release date"
    lede = (
        f"<code>{model}</code>{when}. It could have learned how earlier questions turned out during "
        f"training. For {k} of the {n} questions, the comparison date came after the release, so the "
        "model could not have known the outcome."
    )

    def cell(stats, key, total=False):
        v = _int(stats.get(key))
        if v is None:
            return "–"
        return f"{v} of {_int(stats.get('n'))}" if total else str(v)

    chart_rows = []
    for short, _, source, key in RELEASE_MEASURES:
        a, b = _int(whole.get(key)), _int(later.get(key))
        if a is None or b is None or not k:
            continue
        chart_rows.append(
            {
                "label": short,
                "source": source,
                "all": a / n,
                "after": b / k,
                "all_text": f"{a} of {n}",
                "after_text": f"{b} of {k}",
            }
        )
    measures = [
        (long, lambda s, key=key: cell(s, key, True)) for _, long, _, key in RELEASE_MEASURES
    ]
    measures += [
        ("Brier score, tweet consensus", lambda s: _brier(_num(s.get("archive_brier")))),
        ("Brier score, markets", lambda s: _brier(_num(s.get("market_brier")))),
    ]
    rows = "".join(
        f'<tr><th scope="row">{label}</th><td>{fn(whole)}</td><td>{fn(later)}</td></tr>'
        for label, fn in measures
    )
    after = f"After the release ({_plural(k, 'question')})"
    small = f"With {k} questions, the later group is small." if 0 < k < 30 else ""
    chart = ""
    if chart_rows:
        described = "; ".join(
            f"{r['label']}: {r['all_text']} of all, {r['after_text']} after the release"
            for r in chart_rows
        )
        chart = f"""
  <figure class="mt-figure">
    <div id="mt-release-chart" class="mt-chart" role="img" aria-label="{_e(described)}"></div>
    {f"<figcaption>{small}</figcaption>" if small else ""}
  </figure>"""
    elif small:
        chart = f'<p class="mt-note">{small}</p>'
    html = f"""
<section class="mt-sec" id="release" aria-labelledby="mt-release">
  <h2 id="mt-release">Before and after the model's release</h2>
  <p class="mt-lede">{lede}</p>
  {chart}
  <details class="mt-more"><summary>As a table, with Brier scores</summary>
  <div class="mt-tablewrap"><table class="mt-table mt-pair">
    <thead><tr><th scope="col"><span class="mt-sr">Measure</span></th>
    <th scope="col">All {_plural(n, "question")}</th><th scope="col">{after}</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div></details>
</section>"""
    data = {"rows": chart_rows, "n_all": n, "n_after": k}
    return html, data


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


def _bullet(value: float, tol: float, passed: bool) -> str:
    """The measured value against what is allowed, on one short scale."""
    top = max(value, tol) * 1.5 or 1.0
    at, ok = 100 * value / top, 100 * tol / top
    state = "is-pass" if passed else "is-flag"
    return (
        f'<div class="mt-bullet {state}" aria-hidden="true">'
        f'<span class="mt-bullet-ok" style="width:{ok:.2f}%"></span>'
        f'<span class="mt-bullet-tol" style="left:{ok:.2f}%"><small>{tol:g} allowed</small></span>'
        f'<span class="mt-bullet-val" style="left:{at:.2f}%"><small>{value:.2f}</small></span>'
        "</div>"
    )


def _check(control: Mapping[str, Any]) -> str:
    name = control.get("control_name")
    passed = bool(control.get("passed"))
    value = _num(control.get("observed_value"))
    details = _map(control.get("details"))
    extra = ""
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
        found += f"; we allow {tol:g}." if tol is not None else "."
        if value is not None and tol is not None:
            extra = _bullet(abs(value), tol, passed)
    else:
        title = str(name or "Check").replace("_", " ").capitalize()
        what = str(control.get("threshold_desc") or "")
        found = f"Measured {value:g}." if value is not None else ""
    status = "Passed" if passed else "Flagged"
    icon = ICON_PASS if passed else ICON_FLAG
    return (
        f'<li class="mt-check {"is-pass" if passed else "is-flag"}"><p class="mt-status">{icon}'
        f"<span>{status}</span></p><div><h3>{_e(title)}</h3><p>{_e(what)}</p>"
        f'<p class="mt-found">{_e(found)}</p>{extra}</div></li>'
    )


def _checks(controls) -> str:
    items = [_map(c) for c in controls or [] if isinstance(c, Mapping)]
    if not items:
        return ""
    lede = "Both checks ran on one sampled question." if len(items) == 2 else ""
    return f"""
<section class="mt-sec" id="checks" aria-labelledby="mt-checks">
  <h2 id="mt-checks">Checks on the scoring</h2>
  {f'<p class="mt-lede">{lede}</p>' if lede else ""}
  <ul class="mt-checks">{"".join(_check(c) for c in items)}</ul>
</section>"""


def _dates(summary: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str:
    """The study's dates in order, so posts, prices and the model's release read as one line."""
    events = [
        (summary.get("jev_release_utc"), "The AI model that reads the posts was released"),
        (summary.get("archive_cutoff_utc"), "Posts for the study end"),
        (snapshot.get("archive_as_of"), "Posts for the open questions end"),
        (snapshot.get("as_of"), "Open-question prices taken"),
    ]
    rows = []
    for value, label in events:
        if not isinstance(value, str):
            continue
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        rows.append((moment, label))
    if len(rows) < 2:
        return ""
    rows.sort(key=lambda r: r[0])
    items = "".join(
        f'<li><time datetime="{m.astimezone(UTC):%Y-%m-%d}">{long_date(m.isoformat())}</time>'
        f"<span>{label}</span></li>"
        for m, label in rows
    )
    return f'<h3 class="mt-sub">Dates</h3><ol class="mt-dates">{items}</ol>'


def _notes(results, summary, snapshot) -> str:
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
                    "list them and by trading volume on each venue. We also picked questions that people "
                    "in Community Archive discussed."
                ),
            )
        )
    notes.append(
        (
            "Market prices",
            (
                "The market figure averages the venues with the same rules. A venue's price counts "
                "only if it changed in the 7 days before the date scored; on Kalshi, a trade or a new "
                "bid or ask also counts. Where a venue asks the opposite question, its price "
                "is turned around (100% minus the price). Markets on different venues that copy or "
                "settle on each other count as one question."
            ),
        )
    )
    basis = price_basis_note(snapshot)
    if basis:
        notes.append(("Open-question prices", f"On the Open questions page, {basis}"))
    notes.append(
        (
            "Closer, and leaning the right way",
            (
                "A source is closer when its squared gap to what actually happened is smaller; equal "
                "gaps count as a tie. A source leaned the right way when it put more than 50% on what "
                "actually happened."
            ),
        )
    )
    items = "".join(f"<li><strong>{t}.</strong> {_e(d)}</li>" for t, d in notes)
    return f"""
<section class="mt-sec" id="data" aria-labelledby="mt-data">
  <h2 id="mt-data">Data and coverage</h2>
  <ul class="mt-notes">{items}</ul>
  {_dates(summary, snapshot)}
</section>"""


def _scorer(summary) -> str:
    model = _e(summary.get("jev_model") or "unrecorded")
    released = long_date(summary.get("jev_release_utc"))
    when = f", a TypeSafe Jev model released {released}" if released else ", a TypeSafe Jev model"
    return f"""
<section class="mt-sec" id="scorer" aria-labelledby="mt-scorer">
  <h2 id="mt-scorer">The AI model and the data</h2>
  <p>Every post was read by <code>{model}</code>{when}. One fixed version read every post, so
  scores don't change between runs. <a href="{TYPESAFE_DOCS}">TypeSafe API documentation</a></p>
  <ul class="mt-links">
    <li><a href="explorer_data.json" download>Study data</a> (JSON)</li>
    <li><a href="open-questions.json" download>Open-question snapshot</a> (JSON)</li>
    <li><a href="previous-study.html">Earlier study</a></li>
    <li><a href="{REPO}STUDY_SPEC.md">Study specification</a></li>
    <li><a href="{REPO}site/multivenue_audit.md">How markets were matched across venues</a></li>
    <li><a href="{REPO}RETRIEVAL_AUDIT.md">Audit of the search</a></li>
    <li><a href="{REPO}STANCE_AUDIT.md">Audit of the model's readings</a></li>
  </ul>
</section>"""


TOC = (
    ("consensus", "From posts to a probability"),
    ("settings", "Settings"),
    ("week-before", "When the sources are compared"),
    ("accuracy", "Measuring accuracy"),
    ("robustness", "Results under other settings"),
    ("release", "Before and after the model's release"),
    ("checks", "Checks on the scoring"),
    ("data", "Data and coverage"),
    ("scorer", "The AI model and the data"),
)


def render_method(
    results: dict,
    summary: dict,
    *,
    controls: list | None = None,
    open_snapshot: Mapping[str, Any] | None = None,
) -> str:
    """Return the Method page body (one h1; ``METHOD_JS`` draws the charts from #method-data)."""
    res, summ, snap = _map(results), _map(summary), _map(open_snapshot)
    week_html, week = _week_before()
    accuracy_html, accuracy = _accuracy(res)
    robust_html, robust = _robust_section(res)
    release_html, release = _release(res, summ)
    sections = [
        _steps(res, summ),
        _settings(summ, snap),
        week_html,
        accuracy_html,
        robust_html,
        release_html,
        _checks(controls),
        _notes(res, summ, snap),
        _scorer(summ),
    ]
    data = {**robust, **_voice_data(), "week": week, **accuracy}
    if release.get("rows"):
        data["release"] = release
    body = "".join(sections)
    toc = "".join(
        f'<li><a href="#{key}">{label}</a></li>' for key, label in TOC if f'id="{key}"' in body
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
  <script type="application/json" id="method-data">{safe_json(data)}</script>
</div>"""


METHOD_CSS = r"""
.mt-layout { display: grid; grid-template-columns: 13rem minmax(0, 1fr); gap: 0 3.5rem; align-items: start; }
.mt-toc { position: sticky; top: 1.25rem; padding-top: 2.4rem; font-size: var(--fs-sm); }
.mt-toc ol { list-style: none; margin: 0; padding: 0; border-left: 1px solid var(--rule); }
.mt-toc li { margin: 0; }
.mt-toc a { display: block; padding: .3rem 0 .3rem .9rem; color: var(--ink-2); text-decoration: none; line-height: 1.35; }
.mt-toc a:hover { color: var(--ink); background: var(--hover); }
.mt-body { max-width: 860px; }
.mt-sec { padding: 2.25rem 0 .5rem; scroll-margin-top: 1rem; }
.mt-sec + .mt-sec { border-top: 1px solid var(--rule); margin-top: 1.5rem; }
.mt h2 { font-family: var(--sans); font-size: var(--fs-lg); font-weight: 700; line-height: 1.3; margin: 0 0 .75rem; }
.mt h3 { font-family: var(--sans); font-size: var(--fs-md); font-weight: 600; line-height: 1.35; margin: 0 0 .25rem; scroll-margin-top: 1rem; }
.mt-sec > h3 { margin-top: 1.75rem; }
.mt h4 { font-family: var(--sans); font-size: var(--fs-sm); font-weight: 600; margin: 0 0 .25rem; }
.mt p, .mt li, .mt dd { max-width: 68ch; }
.mt p { margin: 0 0 .75rem; }
.mt code { font-family: var(--mono); font-size: var(--fs-sm); color: var(--ink); }
.mt-lede { color: var(--ink-2); }
.mt-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.mt-steps h3 { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: .6rem; }
.mt-setting { font-size: var(--fs-sm); font-weight: 400; color: var(--ink-3); }

.mt-steps { list-style: none; counter-reset: step; margin: 0 0 1rem; padding: 0; }
.mt-steps > li { counter-increment: step; display: grid; grid-template-columns: 2rem minmax(0, 1fr); column-gap: .5rem; padding: .9rem 0; border-top: 1px solid var(--rule); }
.mt-steps > li::before {
  content: counter(step); font-weight: 700; color: var(--tc); font-size: var(--fs-md); line-height: 1.35;
}
.mt-steps p { margin: 0; color: var(--ink-2); }
.mt-voices { margin: 1rem 0 .25rem; }

.mt-figure { margin: 1.25rem 0 1.5rem; }
.mt-figure figcaption { font-size: var(--fs-sm); color: var(--ink-3); margin-top: .35rem; }
.mt-figtitle { font-weight: 600; color: var(--ink); margin: 0 0 .5rem; }
.mt-chart { min-height: 4rem; }
.mt-chart svg { overflow: visible; font-family: var(--sans); display: block; }
.mt-chart-group { margin: .75rem 0 0; font-size: var(--fs-xs); font-weight: 600; color: var(--ink-2); }
.mt-chart-group:first-child { margin-top: 0; }
.mt-panels { display: grid; grid-template-columns: repeat(auto-fit, minmax(17rem, 1fr)); gap: 1.5rem 2.5rem; margin: 1rem 0 1.75rem; }
.mt-panel h4 { margin-left: 44px; }
#mt-skill { margin: .75rem 0 .25rem; }
.mt-note { font-size: var(--fs-sm); color: var(--ink-3); }
.mt-after { color: var(--ink-2); }
.mt-more { margin: .5rem 0 0; font-size: var(--fs-sm); }
.mt-more > summary { cursor: pointer; width: fit-content; color: var(--ink-2); font-weight: 600; }
.mt-more > summary:hover { color: var(--ink); }
.mt-more[open] > summary { margin-bottom: .5rem; }
.mt-table tr.is-published { background: var(--tc-tint); }
.mt-tablewrap { overflow-x: auto; }
.mt-table { width: 100%; border-collapse: collapse; font-size: var(--fs-sm); font-variant-numeric: tabular-nums; border-top: 1px solid var(--ink); }
.mt-table th, .mt-table td { padding: .5rem .6rem; border-bottom: 1px solid var(--rule); text-align: right; vertical-align: top; }
.mt-table th:first-child { text-align: left; padding-left: 0; }
.mt-table thead th { font-weight: 600; color: var(--ink-2); font-size: var(--fs-xs); line-height: 1.35; vertical-align: bottom; }
.mt-table thead th a { color: inherit; }
.mt-table tbody th { font-weight: 600; }
.mt-table tbody th small { display: block; font-weight: 400; color: var(--ink-3); font-size: var(--fs-xs); margin-top: .1rem; }
.mt-pair { max-width: 640px; }
.mt-pair td { width: 9.5rem; }
.mt-spec th, .mt-spec td { text-align: left; }
.mt-spec tbody th { font-weight: 400; color: var(--ink-2); width: 34%; }
.mt-spec td { color: var(--ink); width: 33%; }
.mt-spec code { font-size: var(--fs-xs); }

.mt-checks { list-style: none; margin: 0; padding: 0; }
.mt-check { display: grid; grid-template-columns: 7rem minmax(0, 1fr); gap: 1rem; padding: 1rem 0; border-top: 1px solid var(--rule); }
.mt-status { display: flex; align-items: center; gap: .45rem; font-weight: 600; margin: 0; line-height: 1.35; }
.mt-icon { width: 16px; height: 16px; flex: none; }
.mt-check.is-pass .mt-status { color: var(--ink); }
.mt-check.is-flag .mt-status { color: var(--flag); }
.mt-check p { margin: 0 0 .25rem; color: var(--ink-2); }
.mt-check .mt-found { color: var(--ink); }
.mt-bullet { position: relative; height: 8px; max-width: 22rem; margin: .9rem 0 1.9rem; background: var(--hover); border-radius: 4px; }
.mt-bullet-ok { position: absolute; left: 0; top: 0; bottom: 0; background: var(--rule); border-radius: 4px 0 0 4px; }
.mt-bullet-tol { position: absolute; top: -4px; height: 16px; border-left: 2px solid var(--ink-2); }
.mt-bullet-val { position: absolute; top: -2px; width: 12px; height: 12px; margin-left: -6px; border-radius: 50%; background: var(--ink); border: 2px solid var(--paper); }
.mt-bullet.is-flag .mt-bullet-val { background: var(--flag); }
.mt-bullet small { position: absolute; top: 18px; white-space: nowrap; font-size: var(--fs-xs); color: var(--ink-3); }
.mt-bullet-tol small { left: 0; transform: translateX(-50%); }
.mt-bullet-val small { left: 50%; transform: translateX(-50%); color: var(--ink); font-weight: 600; }

.mt-notes { list-style: none; margin: 0; padding: 0; }
.mt-notes li { padding: .6rem 0; border-top: 1px solid var(--rule); color: var(--ink-2); }
.mt-notes strong { color: var(--ink); font-weight: 600; }
.mt h3.mt-sub { margin-top: 1.75rem; }
.mt-dates { list-style: none; margin: .5rem 0 0; padding: 0; }
.mt-dates li { display: grid; grid-template-columns: 11rem minmax(0, 1fr); gap: 1rem; padding: .35rem 0; border-top: 1px solid var(--rule); font-size: var(--fs-sm); }
.mt-dates time { font-weight: 600; color: var(--ink); }
.mt-dates span { color: var(--ink-2); }
.mt-defs { margin: 1.5rem 0 0; padding-top: .5rem; border-top: 1px solid var(--rule); font-size: var(--fs-sm); }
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

# Draws the Method charts from #method-data with Observable Plot. Figures come from the
# pipeline (and the consensus port, for the people chart); the script only lays them out.
# The tables in the disclosures carry the same numbers without JS. The calibration and
# "compared with 50%" charts were ported from the Study page's script.
METHOD_JS = r"""
(() => {
  const source = document.getElementById("method-data");
  if (!source || !window.Plot || !window.d3) return;
  let data;
  try {
    data = JSON.parse(source.textContent);
  } catch (err) {
    return;
  }
  const css = getComputedStyle(document.documentElement);
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  const INK = token("--market", "#18181B");
  const TC = token("--tc", "#0F5C54");
  const TC_TINT = token("--tc-tint", "#E6F0EE");
  const INK2 = token("--ink-2", "#3F3F46");
  const MUTED = token("--ink-3", "#566780");
  const RULE = token("--rule", "#E4E4E7");
  const GUIDE = token("--rule-strong", "#A1A1AA");
  const PAPER = token("--paper", "#FFFFFF");
  const TINT = token("--hover", "#F4F4F5");

  const num = (x) => typeof x === "number" && Number.isFinite(x);
  const pct = (x) => `${Math.round(x * 100)}%`;
  const signedPct = (x) => {
    const v = Math.round(x * 100);
    return `${v < 0 ? "−" : ""}${Math.abs(v)}%`;
  };
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const style = { fontFamily: "var(--sans)", fontSize: "12px", color: MUTED, fontVariantNumeric: "tabular-nums", overflow: "visible" };
  const tipStyle = { lineHeight: 1.35, fontSize: 12, fontFamily: "var(--sans)" };

  // Draw each chart at its host's width and redraw when the width changes.
  function mount(id, draw) {
    const host = document.getElementById(id);
    if (!host) return;
    let last = 0;
    let frame = 0;
    const render = () => {
      const width = Math.floor(host.clientWidth);
      if (!width || width === last) return;
      last = width;
      host.replaceChildren();
      try {
        draw(host, width);
      } catch (err) {
        host.replaceChildren();
        console.error(err);
      }
    };
    render();
    new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(render);
    }).observe(host);
  }

  // ------------------------------------------------------------ people against the consensus

  function drawVoices(host, fullWidth) {
    const pts = (data.voices || []).filter((d) => num(d.n) && num(d.p));
    if (pts.length < 2) return;
    const width = Math.min(fullWidth, 620);
    const most = d3.max(pts, (d) => d.n);
    const marked = new Set(data.voices_marked || []);
    const marks = [Plot.ruleY([0.5], { stroke: GUIDE, strokeDasharray: "3,3" })];
    if (num(data.ceiling)) {
      marks.push(
        Plot.ruleY([data.ceiling], { stroke: TC, strokeDasharray: "5,4", strokeOpacity: 0.7 }),
        Plot.text([data.ceiling], {
          x: 0, y: (d) => d, dy: -9, textAnchor: "start", fill: TC,
          text: (d) => `${pct(d)}: the most posts without a stated number can reach`,
        }),
      );
    }
    marks.push(
      Plot.line(pts, { x: "n", y: "p", stroke: TC, strokeWidth: 2, curve: "step-after" }),
      Plot.dot(pts, { x: "n", y: "p", r: 3.5, fill: TC, stroke: PAPER, strokeWidth: 1 }),
      Plot.text(pts.filter((d) => marked.has(d.n) && d.n < most), {
        x: "n", y: "p", dy: -12, dx: -4, textAnchor: "end", text: (d) => pct(d.p), fill: TC, fontWeight: 700,
      }),
      Plot.text(pts.filter((d) => marked.has(d.n) && d.n === most), {
        x: "n", y: "p", dx: 9, textAnchor: "start", text: (d) => pct(d.p), fill: TC, fontWeight: 700,
      }),
      Plot.text(pts.filter((d) => d.n === 0), {
        x: "n", y: "p", dy: 13, textAnchor: "start", text: () => "starts at 50%", fill: MUTED,
      }),
    );
    host.append(Plot.plot({
      width, height: 240, marginLeft: 40, marginRight: 40, marginTop: 16, marginBottom: 44, style,
      x: { domain: [0, most], ticks: d3.range(0, most + 1), label: "People sure of YES", labelAnchor: "center", labelOffset: 36 },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: null, grid: true },
      marks,
    }));
  }

  // ------------------------------------------------------------ the comparison date, illustrated

  function drawWeek(host, fullWidth) {
    const w = data.week;
    if (!w || !Array.isArray(w.series)) return;
    const width = Math.min(fullWidth, 760);
    const phone = width < 560;
    const end = w.settle + 1;
    const at = (d) => (w.series.find((s) => s.d === d) || {}).p;
    const top = 1.09;
    host.append(Plot.plot({
      width, height: 300, marginLeft: 40, marginRight: 20, marginTop: 52, marginBottom: 16, style,
      x: { domain: [0, end], axis: null },
      y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: null, grid: true },
      marks: [
        Plot.rect([{ y1: w.hi, y2: 1 }, { y1: 0, y2: w.lo }], { x1: 0, x2: end, y1: "y1", y2: "y2", fill: TINT }),
        Plot.text([w.hi], { x: 0, y: (d) => d, dx: 4, dy: 9, textAnchor: "start", fill: MUTED, text: () => `price stays above ${pct(w.hi)}` }),
        Plot.text([w.lo], { x: 0, y: (d) => d, dx: 4, dy: -9, textAnchor: "start", fill: MUTED, text: () => `or below ${pct(w.lo)}` }),
        Plot.ruleX([w.clear], { y1: 0, y2: top, stroke: INK2, strokeDasharray: "4,3" }),
        Plot.ruleX([w.compare], { y1: 0, y2: top, stroke: INK, strokeWidth: 1.5 }),
        Plot.line(w.series, { x: "d", y: "p", stroke: INK, strokeWidth: 1.75 }),
        Plot.text([w.series[0]], { x: "d", y: "p", dy: 14, textAnchor: "start", fill: INK, fontWeight: 600, text: () => "market price" }),
        Plot.dot([{ d: w.compare, p: at(w.compare) }].filter((d) => num(d.p)), { x: "d", y: "p", r: 4, fill: INK, stroke: PAPER, strokeWidth: 1.5 }),
        Plot.link([{ x1: w.compare, x2: w.clear }], { x1: "x1", x2: "x2", y1: top, y2: top, stroke: INK, strokeWidth: 1.25 }),
        Plot.text([(w.compare + w.clear) / 2], { x: (d) => d, y: top, dy: -9, fill: INK, fontWeight: 600, text: () => "a week" }),
        Plot.text([w.compare], { x: (d) => d, y: top, dx: -8, textAnchor: "end", fill: INK, fontWeight: 700, text: () => (phone ? "we compare" : "we compare here") }),
        Plot.text([w.clear], { x: (d) => d, y: top, dx: 8, textAnchor: "start", fill: INK2, fontWeight: 600, text: () => "outcome became clear" }),
        Plot.dot([{ d: w.settle, p: 1 }], { x: "d", y: "p", r: 5.5, symbol: "diamond", fill: INK }),
        Plot.text([{ d: w.settle, p: 1 }], { x: "d", y: "p", dy: 16, textAnchor: "end", fill: INK, text: () => "settled: Resolved YES" }),
      ],
    }));
  }

  // ------------------------------------------------------------ calibration

  // The grey bars are the pipeline's band_lo and band_hi; a bin without them gets no bar.
  const banded = (b) => num(b.band_lo) && num(b.band_hi);
  const calibration = data.calibration || {};
  const calBins = (key) => (calibration[key] || []).filter(
    (b) => b && num(b.n) && b.n > 0 && num(b.mean_forecast) && num(b.observed_rate),
  );
  const largestBin = d3.max(["market", "archive"].flatMap((k) => calBins(k).map((b) => b.n))) || 1;

  function drawCalibration(key, color) {
    return (host, fullWidth) => {
      const size = Math.min(fullWidth, 400);
      const m = { left: 44, right: 16, top: 30, bottom: 44 };
      const inner = size - m.left - m.right;
      const radius = d3.scaleSqrt().domain([0, largestBin]).range([0, 14]);
      const bins = calBins(key).map((b) => {
        const rad = Math.max(3, radius(b.n));
        return { ...b, rad, labelX: b.mean_forecast + (rad + 5) / inner };
      });
      host.append(Plot.plot({
        width: size, height: size, marginLeft: m.left, marginRight: m.right, marginTop: m.top, marginBottom: m.bottom, style,
        ariaLabel: bins.map((b) => `Given ${pct(b.mean_forecast)}: ${pct(b.observed_rate)} resolved YES (${plural(b.n, "question", "questions")})`).join("; "),
        x: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "Chance of YES given →", labelAnchor: "right", labelOffset: 36, grid: true },
        y: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: "↑ Share that resolved YES", labelAnchor: "top", labelOffset: 40, grid: true },
        r: { type: "identity" },
        marks: [
          Plot.line([[0, 0], [1, 1]], { stroke: GUIDE, strokeDasharray: "4,4" }),
          Plot.ruleX(bins.filter(banded), { x: "mean_forecast", y1: "band_lo", y2: "band_hi", stroke: RULE, strokeWidth: 10 }),
          Plot.dot(bins, {
            x: "mean_forecast", y: "observed_rate", r: "rad", fill: color, fillOpacity: 0.85, stroke: PAPER, strokeWidth: 1,
            channels: {
              Given: (d) => pct(d.mean_forecast), "Resolved YES": (d) => pct(d.observed_rate),
              Questions: "n", "Expected range": (d) => (banded(d) ? `${pct(d.band_lo)}–${pct(d.band_hi)}` : "–"),
            },
            tip: { ...tipStyle, format: { x: false, y: false, r: false } },
          }),
          Plot.text(bins, { x: "labelX", y: "observed_rate", text: (d) => String(d.n), textAnchor: "start", fill: INK2, fontWeight: 600 }),
        ],
      }));
    };
  }

  // ------------------------------------------------------------ compared with always 50%

  function drawSkill(host, fullWidth) {
    const skill = data.skill || {};
    const rows = [["market", "Prediction markets", INK], ["archive", "Tweet consensus", TC]]
      .map(([key, name, color]) => ({ key, name, color, ...(skill[key] || {}) }))
      .filter((d) => num(d.value));
    if (!rows.length) return;
    const width = Math.min(fullWidth, 760);
    const phone = width < 600;
    const lows = rows.map((d) => (num(d.lo) ? d.lo : d.value));
    const left = Math.min(-0.25, Math.floor((d3.min(lows) - 0.05) * 4) / 4);
    const ticks = d3.range(left, 1.0001, 0.25);
    const ranged = rows.filter((d) => num(d.lo) && num(d.hi));
    host.append(Plot.plot({
      width, height: 40 + rows.length * 56 + 28,
      marginLeft: phone ? 124 : 140, marginRight: 24, marginTop: 40, marginBottom: 28, style,
      ariaLabel: rows.map((d) => `${d.name}: ${signedPct(d.value)}` + (num(d.lo) && num(d.hi) ? ` (95% interval ${signedPct(d.lo)} to ${signedPct(d.hi)})` : "")).join("; "),
      color: { type: "identity" },
      x: { domain: [left, 1], ticks, tickFormat: signedPct, label: null },
      y: { domain: rows.map((d) => d.name), axis: null, padding: 0.3 },
      marks: [
        Plot.ruleX([1], { stroke: RULE }),
        Plot.ruleX([0], { stroke: GUIDE }),
        Plot.text([0], { x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "middle", fill: MUTED, text: () => "no better than 50/50" }),
        Plot.text([1], { x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "end", fill: MUTED, text: () => "perfect" }),
        Plot.ruleY(ranged, { y: "name", x1: "lo", x2: "hi", stroke: "color", strokeWidth: 2 }),
        Plot.tickX(ranged, { x: "lo", y: "name", stroke: "color", strokeWidth: 2, insetTop: 11, insetBottom: 11 }),
        Plot.tickX(ranged, { x: "hi", y: "name", stroke: "color", strokeWidth: 2, insetTop: 11, insetBottom: 11 }),
        Plot.dot(rows, { x: "value", y: "name", r: 6, fill: "color", stroke: PAPER, strokeWidth: 1.5 }),
        Plot.text(rows, { x: "value", y: "name", dy: -16, text: (d) => signedPct(d.value), fill: "color", fontWeight: 700 }),
        Plot.text(ranged, { x: "value", y: "name", dy: 17, text: (d) => `${signedPct(d.lo)} to ${signedPct(d.hi)}`, fill: MUTED }),
        Plot.text(rows, {
          y: "name", frameAnchor: "left", dx: -16, textAnchor: "end", text: "name", fill: "color",
          fontWeight: 600, fontSize: phone ? 12 : 14,
        }),
      ],
    }));
  }

  // ------------------------------------------------------------ results under other settings

  function drawRobust(host, fullWidth) {
    const groups = (data.groups || []).map((g) => ({ ...g, rows: g.rows.filter((d) => num(d.p)) })).filter((g) => g.rows.length);
    if (!groups.length) return;
    const width = Math.min(fullWidth, 860);
    const labels = groups.flatMap((g) => g.rows.map((d) => d.label));
    const values = groups.flatMap((g) => g.rows.map((d) => d.p));
    const lo = d3.min(values), hi = d3.max(values);
    const marginLeft = Math.min(300, Math.max(150, d3.max(labels, (s) => s.length) * 6.6));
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
        Plot.rectX([{ x1: lo, x2: hi }], { x1: "x1", x2: "x2", fill: TC_TINT }),
        Plot.ruleY(group.rows, { y: "label", stroke: RULE }),
        Plot.ruleX([0.5], { stroke: GUIDE, strokeDasharray: "3,3" }),
      ];
      if (first) {
        marks.push(Plot.text([(lo + hi) / 2], {
          x: (d) => d, frameAnchor: "top", dy: -14, textAnchor: "middle", fill: TC, fontWeight: 600,
          text: () => (pct(lo) === pct(hi) ? pct(lo) : `${Math.round(lo * 100)}–${pct(hi)}`),
        }));
      }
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
        Plot.dot(plain, { x: "p", y: "label", r: 4, fill: TC, stroke: PAPER, strokeWidth: 1 }),
        Plot.dot(marked, { x: "p", y: "label", r: 6, fill: TC, stroke: PAPER, strokeWidth: 1.2 }),
        Plot.text(plain, { x: "p", y: "label", dx: 9, textAnchor: "start", text: (d) => pct(d.p), fill: TC }),
        Plot.text(marked, { x: "p", y: "label", dx: 11, textAnchor: "start", text: (d) => pct(d.p), fill: TC, fontWeight: 700 }),
      );
      const top = first ? 30 : 6;
      const bottom = last ? 30 : 6;
      nodes.push(Plot.plot({
        width, height: group.rows.length * 24 + top + bottom, marginLeft, marginRight: 40, marginTop: top, marginBottom: bottom, style,
        x: { domain: [0, 1], tickFormat: pct, ticks: [0, 0.25, 0.5, 0.75, 1], label: null, axis: last ? "bottom" : null },
        y: { domain: group.rows.map((d) => d.label), label: null, tickSize: 0 },
        marks,
      }));
    });
    host.append(...nodes);
  }

  // ------------------------------------------------------------ before and after the release

  function drawRelease(host, fullWidth) {
    const r = data.release || {};
    const rows = (r.rows || []).filter((d) => num(d.all) && num(d.after));
    if (!rows.length) return;
    const width = Math.min(fullWidth, 760);
    const color = (d) => (d.source === "market" ? INK : TC);
    const marginLeft = Math.min(270, Math.max(150, d3.max(rows, (d) => d.label.length) * 6.9));
    const allLeft = rows.filter((d) => d.all <= d.after);
    const allRight = rows.filter((d) => d.all > d.after);
    const head = rows[0];
    const headAllLeft = head.all <= head.after;
    host.append(Plot.plot({
      width, height: rows.length * 40 + 64, marginLeft, marginRight: 64, marginTop: 36, marginBottom: 28, style,
      x: { domain: [0, 1], ticks: [0, 0.25, 0.5, 0.75, 1], tickFormat: pct, label: null },
      y: { domain: rows.map((d) => d.label), label: null, tickSize: 0, padding: 0.4 },
      marks: [
        Plot.ruleY(rows, { y: "label", stroke: RULE }),
        Plot.link(rows, { x1: "all", x2: "after", y1: "label", y2: "label", stroke: color, strokeWidth: 2, strokeOpacity: 0.45 }),
        Plot.dot(rows, { x: "all", y: "label", r: 5.5, fill: color, stroke: PAPER, strokeWidth: 1.25 }),
        Plot.dot(rows, { x: "after", y: "label", r: 5, fill: PAPER, stroke: color, strokeWidth: 2 }),
        Plot.text(allLeft, { x: "all", y: "label", dx: -11, textAnchor: "end", text: (d) => pct(d.all), fill: color, fontWeight: 700 }),
        Plot.text(allLeft, { x: "after", y: "label", dx: 11, textAnchor: "start", text: (d) => pct(d.after), fill: color }),
        Plot.text(allRight, { x: "all", y: "label", dx: 11, textAnchor: "start", text: (d) => pct(d.all), fill: color, fontWeight: 700 }),
        Plot.text(allRight, { x: "after", y: "label", dx: -11, textAnchor: "end", text: (d) => pct(d.after), fill: color }),
        Plot.text([head], { x: "all", y: "label", dy: -16, textAnchor: headAllLeft ? "end" : "start", fill: INK2, fontWeight: 600, text: () => `All ${r.n_all}` }),
        Plot.text([head], { x: "after", y: "label", dy: -16, textAnchor: headAllLeft ? "start" : "end", fill: INK2, text: () => `After the release (${r.n_after})` }),
      ],
    }));
  }

  mount("mt-voices", drawVoices);
  mount("mt-week-chart", drawWeek);
  mount("mt-cal-market", drawCalibration("market", INK));
  mount("mt-cal-archive", drawCalibration("archive", TC));
  mount("mt-skill", drawSkill);
  mount("mt-robust-chart", drawRobust);
  mount("mt-release-chart", drawRelease);
})();
"""
