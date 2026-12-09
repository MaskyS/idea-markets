import gzip
import json
import math
import re
from datetime import datetime
from pathlib import Path

from idea_markets.report import shared_explorer
from idea_markets.report.search_matches import audit_filename
from idea_markets.report.shared_explorer import (
    DATA_ELEMENT_ID,
    _plain_reason,
    _pooled_inputs,
    question_titles,
    questions_data,
    render_explorer_html,
    render_questions_parts,
)
from idea_markets.report.study_results import _market_at, _price_at, _prices, with_study_results

ROOT = Path(__file__).resolve().parents[2]

T7 = "2026-03-01T00:00:00+00:00"
T50 = "2026-02-01T00:00:00+00:00"


def post(tweet_id, account, created, **extra):
    row = {
        "tweet_id": tweet_id,
        "account_id": account,
        "created_at": created,
        "conversation_id": tweet_id,
        "is_thread_child": False,
        "rel": 0.9,
        "own_forecast_prob": 0.8,
        "primary_evidence_prob": 0.1,
        "explicit_prob": None,
        "cond": 0.0,
        "direction": 0.6,
        "act": "own_forecast",
        "is_echo": False,
        "context_tier": 1,
        "copy_cluster_id": tweet_id,
        "text": f"Post {tweet_id}",
        "parent_text": None,
        "username": f"user{account}",
    }
    row.update(extra)
    return row


def checkpoint(label, t, market, consensus, people, posts, venue_p):
    return {
        "label": label,
        "t": t,
        "p_market": market,
        "p_tw_noecho": consensus,
        "n_authors": people,
        "n_tweets": people,
        "clean": False,
        "venue_p": venue_p,
        "tweets": posts,
    }


def claim():
    posts = [
        post("1", "a", "2026-01-20T00:00:00+00:00"),
        post("2", "b", "2026-02-10T00:00:00+00:00", direction=-0.4),
        post("3", "c", "2026-02-11T00:00:00+00:00", context_tier=2),
        post("4", "d", "2026-02-12T00:00:00+00:00", is_echo=True),
        post("5", "e", "2026-02-13T00:00:00+00:00", rel=0.2),
        post(
            "6",
            "f",
            "2026-02-14T00:00:00+00:00",
            own_forecast_prob=0.0,
            primary_evidence_prob=0.0,
            act="irony_joke",
        ),
    ]
    open_ms = 1_767_225_600_000  # 2026-01-01
    day = 86_400_000
    quotes = [
        [open_ms + i * day, round(0.2 + i / 200, 4), open_ms + (i + 7) * day] for i in range(70)
    ]
    venues = [
        {
            "platform": "polymarket",
            "listing_key": "polymarket:42",
            "source_links": {"Market record": "https://gamma-api.polymarket.com/markets/42"},
            "question": "Will it happen? (Cuts)",
            "grade": "anchor",
            "is_exact": True,
            "polarity": 1,
            "match_reason": "",
            "outcome": "YES",
            "y": 1,
            "outcome_consistent": True,
            "volume": 1_250_000.0,
            "volume_unit": "usdc",
            "participants": None,
            "quotes": quotes,
        },
        {
            "platform": "kalshi",
            "listing_key": "kalshi:KXTEST-26MAR-T1",
            "source_links": {
                "Live market record": "https://api.elections.kalshi.com/trade-api/v2/markets/X"
            },
            "question": "Will it not happen?",
            "grade": "A_invertible",
            "is_exact": True,
            "polarity": -1,
            "match_reason": "Kalshi asks the opposite side of the same event.",
            "outcome": "YES",
            "y": 1,
            "outcome_consistent": True,
            "volume": 12_000.0,
            "volume_unit": "contracts",
            "participants": None,
            "quotes": [[open_ms, 0.3, open_ms + 90 * day]],
        },
    ]

    def as_of(at):
        venue_p = {}
        for v in venues:
            prior = [q for q in v["quotes"] if q[0] <= at]
            venue_p[v["platform"]] = prior[-1][1] if prior and at <= prior[-1][2] else None
        priced = [p for p in venue_p.values() if p is not None]
        return venue_p, sum(priced) / len(priced)

    stops = []
    for label, t in (("50% life", T50), ("T-7d", T7)):
        at = round(datetime.fromisoformat(t).timestamp() * 1000)
        sample = [p for p in posts if p["created_at"] < t]
        p, people, _ = _pooled_inputs(sample, at)
        venue_p, market = as_of(at)
        stops.append(checkpoint(label, t, market, round(p, 4), people, sample, venue_p))
    return {
        "id": "polymarket:42",
        "title": "Will it happen? (Cuts)",
        "domain": "macro_finance",
        "domain_label": "Macro & Fed",
        "platforms": ["polymarket", "kalshi"],
        "outcome": "YES",
        "y": 1,
        "open_ts": "2026-01-01T00:00:00+00:00",
        "t_star": "2026-03-08T00:00:00+00:00",
        "resolution_ts": "2026-03-10T00:00:00+00:00",
        "reviewed_yes_condition": "It happens by March 8, 2026.",
        "is_clean_post_cutoff": False,
        "cohort_rank": 3,
        "venues": venues,
        "tweets": posts,
        "checkpoints": stops,
        "headline": stops[-1],
    }


def payload():
    return {
        "summary": {"jev_model": "jev-test", "jev_release_utc": "2026-10-14T00:00:00Z"},
        "claims": [claim()],
    }


def test_parts_follow_the_page_contract():
    parts = render_questions_parts(payload())
    assert set(parts) == {"html", "css", "js", "data_json"}
    html = parts["html"]
    assert "<script" not in html and '<h1 id="qx-h1">Questions</h1>' in html
    for control in (
        'id="qx-search"',
        'id="qx-domain"',
        'id="qx-venue"',
        'id="qx-outcome"',
        'id="qx-sort"',
    ):
        assert control in html
    for key in ("discussed", "gap", "tc", "market", "resolved", "az"):
        assert f'<option value="{key}">' in html
    assert '<option value="discussed">Most people posting</option>' in html
    assert "Most discussed" not in html
    assert '<option value="macro_finance">Fed and economy (1)</option>' in html
    assert '<option value="YES">Resolved YES (1)</option>' in html
    assert '<option value="NO">Resolved NO (0)</option>' in html
    # These moved to the Method page or other pages.
    for gone in (
        "Adjust scoring assumptions",
        "Accuracy under your settings",
        "Study notes",
        "Cautious (default)",
    ):
        assert gone not in html
    assert parts["js"].lstrip().startswith("//") and "(() => {" in parts["js"]
    assert "--" in parts["css"] and ":root" not in parts["css"]
    assert json.loads(parts["data_json"])["questions"][0]["id"] == "polymarket:42"


def test_list_rows_are_written_into_the_page():
    html = render_questions_parts(payload())["html"]
    rows = re.findall(r'<li class="qr" data-id="([^"]+)">(.*?)</li>', html, re.DOTALL)
    assert [row_id for row_id, _ in rows] == ["polymarket:42"]
    row = rows[0][1]
    assert 'href="?q=polymarket%3A42"' in row
    assert '<span class="qr-title">Will it happen?</span>' in row
    assert "Fed and economy" in row and "Resolved Mar 10, 2026" in row
    # The outcome is written beside the timeline; the script draws the timeline itself.
    assert '<span class="qr-out is-yes"><span class="sr-only">Resolved </span>YES</span>' in row
    assert 'src="logos/polymarket.svg"' in row and ">Kalshi</span>" in row
    assert "logos/kalshi" not in row


def test_data_json_is_safe_inside_a_script_tag():
    data = payload()
    data["claims"][0]["tweets"][0]["text"] = "</script><b>x</b>"
    data["claims"][0]["checkpoints"][1]["tweets"][0]["text"] = "</script><b>x</b>"
    parts = render_questions_parts(data)
    assert "</script>" not in parts["data_json"]
    assert json.loads(parts["data_json"])["questions"][0]["posts"][0]["text"] == "</script><b>x</b>"


def test_list_rows_use_the_published_synthesis():
    data = payload()
    row = with_study_results(data)["study_results"]["synthesis"]["per_question"][0]
    q = questions_data(data)["questions"][0]
    assert (q["mo"], q["to"], q["n"]) == (
        row["p_outcome_market"],
        row["p_outcome_archive"],
        row["n_authors"],
    )
    assert q["title"] == "Will it happen?" and q["dlabel"] == "Fed and economy"
    assert q["closer"] in {"tc", "market", "tie"}


def test_scored_dates_keep_published_values_and_exact_prices():
    data = payload()
    q = questions_data(data)["questions"][0]
    for stop, cp in zip(q["stops"], data["claims"][0]["checkpoints"], strict=True):
        assert (stop["pm"], stop["pt"], stop["n"]) == (
            cp["p_market"],
            cp["p_tw_noecho"],
            cp["n_authors"],
        )
        for market in q["markets"]:
            drawn = [v for m, v in market["s"] if m <= stop["m"]][-1]
            expected = cp["venue_p"][market["platform"]]
            assert drawn == (None if expected is None else round(expected * 10_000))
    headline = q["stops"][-1]
    assert headline["headline"] and headline["named"]
    assert (headline["label"], headline["short"], headline["axis"]) == (
        "A week before the outcome became clear",
        "a week before",
        "Week before",
    )
    first = q["stops"][0]
    assert (first["label"], first["short"], first["axis"]) == (
        "50% of the way to the outcome",
        "50% of the way",
        "50%",
    )


DAY_MS = 86_400_000
HOUR_MS = 3_600_000


def ms(value):
    return round(datetime.fromisoformat(value).timestamp() * 1000)


def shown_at(series, minute):
    """The value a step series gives at a minute, as the page reads it."""
    return [v for m, v in series if m <= minute][-1]


def bp(p):
    return None if p is None else round(p * 10_000)


def harris_shaped():
    """A busy venue that falls from 79% to under 1% the evening before the outcome is clear.

    Shaped like Manifold on Harris winning the 2024 popular vote: a quote every two hours for
    three weeks, then the fall at 22:52 UTC on November 6, an hour before the outcome became
    clear. There are too many quotes to draw each one. A quiet venue quotes once a day, each
    quote holding two days, and misses a week.
    """
    open_ts = "2024-01-10T00:00:03+00:00"
    start, fall = ms(open_ts), ms("2024-11-06T22:52:32+00:00")
    busy = [
        [t, 0.7868, t + 7 * DAY_MS]
        for t in range(ms("2024-10-15T00:00:00+00:00"), fall - HOUR_MS, 2 * HOUR_MS)
    ]
    busy.append([fall, 0.0091, fall + 7 * DAY_MS])
    quiet = [
        [start + i * DAY_MS, 0.6001, start + (i + 2) * DAY_MS]
        for i in range(320)
        if not 200 <= i < 207
    ]
    base = claim()["venues"][0]
    venues = [
        {**base, "y": 0, "outcome": "NO", "quotes": quiet},
        {
            **base,
            "platform": "manifold",
            "listing_key": "manifold:harris",
            "grade": "A_exact",
            "y": 0,
            "outcome": "NO",
            "quotes": busy,
        },
    ]
    week_before = "2024-10-31T00:00:03+00:00"
    venue_p = {v["platform"]: _price_at(_prices(v), ms(week_before)) for v in venues}
    market = (venue_p["polymarket"] + venue_p["manifold"]) / 2
    stop = checkpoint("T-7d", week_before, market, 0.5, 0, [], venue_p)
    data = {
        **claim(),
        "y": 0,
        "outcome": "NO",
        "open_ts": open_ts,
        "t_star": "2024-11-07T00:00:03+00:00",
        "resolution_ts": "2024-11-12T10:03:19+00:00",
        "venues": venues,
        "checkpoints": [stop],
        "headline": stop,
        "tweets": [],
    }
    return {"summary": payload()["summary"], "claims": [data]}


def test_dated_prices_are_exact_as_of_prices_not_the_drawn_sample():
    data = harris_shaped()
    claim_ = data["claims"][0]
    q = questions_data(data)["questions"][0]
    quiet, busy = q["markets"]
    assert len(claim_["venues"][1]["quotes"]) > shared_explorer._SERIES_POINTS
    # As of the moment the outcome became clear, the busy venue's last quote is 0.91%.
    assert shown_at(busy["s"], q["clear"]) == 91
    marks = dict(q["asof"])
    assert marks[q["clear"]] == bp((0.6001 + 0.0091) / 2)

    # Every date the reader can land on carries each venue's exact as-of price and the market
    # price by the pipeline's rule: every whole day, the chart's events and the scored date.
    prices = [_prices(v) for v in claim_["venues"]]
    start = ms(claim_["open_ts"])
    moments = {m: start + m * 60_000 for m in range(0, q["end"] + 1, 1440)}
    moments[q["clear"]] = ms(claim_["t_star"])
    moments[q["resolved"]] = ms(claim_["resolution_ts"])
    assert set(moments) | {s["m"] for s in q["stops"]} == set(marks)
    for minute, moment in moments.items():
        for market, venue in zip(q["markets"], prices, strict=True):
            assert shown_at(market["s"], minute) == bp(_price_at(venue, moment))
        assert marks[minute] == bp(_market_at(prices, None, moment))
    stop = q["stops"][0]
    assert marks[stop["m"]] == bp(stop["pm"])

    # A quote that no longer holds gives no price: the quiet venue misses days 200 to 206.
    assert shown_at(quiet["s"], 203 * 1440) is None
    assert shown_at(quiet["s"], 199 * 1440) == 6001


def test_any_number_of_checked_dates_including_unnamed_ones():
    data = payload()
    claim = data["claims"][0]
    weekly = []
    for week in range(1, 8):
        cp = dict(claim["checkpoints"][0])
        cp["label"] = f"week {week}"
        cp["t"] = f"2026-01-{week * 3 + 1:02d}T00:00:00+00:00"
        weekly.append(cp)
    claim["checkpoints"] = weekly + claim["checkpoints"]
    q = questions_data(data)["questions"][0]
    assert len(q["stops"]) == 9
    assert [s["m"] for s in q["stops"]] == sorted(s["m"] for s in q["stops"])
    unnamed = q["stops"][0]
    assert (unnamed["label"], unnamed["short"], unnamed["axis"], unnamed["named"]) == (
        "Week 1",
        "week 1",
        "",
        False,
    )
    assert sum(s["headline"] for s in q["stops"]) == 1


def test_posts_carry_weights_that_sum_to_one_and_reasons_in_words():
    q = questions_data(payload())["questions"][0]
    rows = q["stops"][-1]["rows"]
    counted = [r for r in rows if r[2] is not None]
    assert len(counted) == 2 and math.isclose(sum(r[2] for r in counted), 1, abs_tol=1e-3)
    reasons = {q["posts"][r[0]]["id"]: r[3] for r in rows if r[3]}
    assert reasons == {
        "3": "A reply that needs the post it answers",
        "4": "Repeats market odds",
        "5": "Not clearly about this question",
        "6": "A joke, not a forecast",
    }


def test_posts_that_counted_on_any_checked_date_are_marked():
    q = questions_data(payload())["questions"][0]
    counted = {q["posts"][r[0]]["id"] for s in q["stops"] for r in s["rows"] if r[2] is not None}
    assert counted == {"1", "2"}
    assert {p["id"]: p["c"] for p in q["posts"]} == {
        "1": 1,
        "2": 1,
        "3": 0,
        "4": 0,
        "5": 0,
        "6": 0,
    }


def test_pooling_matches_the_published_formula_for_one_post():
    at = 1_767_312_000_000  # one day after the post
    p, people, status = _pooled_inputs(
        [
            post(
                "1",
                "a",
                "2026-01-01T00:00:00+00:00",
                own_forecast_prob=1.0,
                primary_evidence_prob=0.0,
                rel=1.0,
                direction=1.0,
            )
        ],
        at,
    )
    stale = 2 ** (-1 / 180)
    assert people == 1 and status["1"] == (None, 1.0)
    assert math.isclose(p, 1 / (1 + math.exp(-2 * stale / (stale + 2))), rel_tol=1e-12)
    assert _pooled_inputs([], at) == (0.5, 0, {})


def test_venues_link_to_market_pages_not_api_records(monkeypatch):
    data_json = render_questions_parts(payload())["data_json"]
    assert "gamma-api" not in data_json and "trade-api" not in data_json
    markets = json.loads(data_json)["questions"][0]["markets"]
    # A Kalshi contract nobody looked up gets no link: a series page would open another event.
    assert markets[1]["url"] is None
    page = "https://kalshi.com/markets/kxtest/test/kxtest-26mar"
    monkeypatch.setattr(shared_explorer, "_venue_urls", lambda: {"kalshi:KXTEST-26MAR-T1": page})
    assert questions_data(payload())["questions"][0]["markets"][1]["url"] == page
    assert markets[1]["reversed"] and markets[1]["rules"] == "same"
    assert markets[0]["volume"] == "$1.2M" and markets[1]["volume"] == "12.0k contracts"
    # Each venue keeps its own question text; Kalshi, which offers only a wordmark, has no logo.
    assert markets[0]["question"] == "Will it happen?"
    assert (markets[0]["logo"], markets[1]["logo"]) == ("logos/polymarket.svg", None)


def test_mirror_boilerplate_reads_as_plain_words():
    reason = (
        "Manifold directly references the original market on the other venue, with matching "
        "proposition, side and deadline: X? These are linked settlements; prices are observed on "
        "separate venues."
    )
    assert _plain_reason(reason, "Polymarket") == (
        "Manifold's question links to the Polymarket market and settles the same way."
    )
    kept = "Both ask whether Harris wins the 2024 national popular vote."
    assert _plain_reason(kept, "Polymarket") == kept


def test_search_audit_pages_are_linked_when_the_build_wrote_them():
    data = payload()
    claim = data["claims"][0]
    assert questions_data(data)["questions"][0]["audit"] == []
    claim["search_audit"] = {"before": {"matches": 3}, "after": {}, "election": {"before": {}}}
    links = questions_data(data)["questions"][0]["audit"]
    assert links == [
        {"href": audit_filename("polymarket:42"), "label": "How posts were found"},
        {
            "href": audit_filename("polymarket:42", channel="election"),
            "label": "Posts found for this election",
        },
    ]
    claim["search_audit"] = {"page": "search-abc.html", "matches": 3, "scored": 1, "later": 0}
    assert questions_data(data)["questions"][0]["audit"] == [
        {"href": "search-abc.html", "label": "How posts were found"}
    ]


def test_editorial_titles_replace_venue_titles(monkeypatch):
    monkeypatch.setattr(
        shared_explorer, "question_titles", lambda: {"polymarket:42": "Will it happen by 2026?"}
    )
    q = questions_data(payload())["questions"][0]
    assert (q["title"], q["native"]) == ("Will it happen by 2026?", "Will it happen?")
    assert q["markets"][0]["question"] == "Will it happen?"


def test_every_study_question_has_a_plain_editorial_title():
    shared = json.loads(gzip.decompress((ROOT / "site/shared-110-scores.json.gz").read_bytes()))
    titles = question_titles()
    assert set(titles) == {claim["id"] for claim in shared["claims"]}
    for claim_id, title in titles.items():
        assert title.endswith("?") and len(title) <= 95, claim_id
        assert re.search(r"\b20\d\d\b", title), claim_id
        assert not re.search(r"\bEOY\b|&| x |[\[\]()]|—|[“”’]", title), claim_id
        assert not re.search(r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b", title), (
            claim_id
        )


def test_standalone_page_embeds_the_data_and_loads_plot_first():
    html = render_explorer_html(payload())
    data = json.loads(re.search(rf'id="{DATA_ELEMENT_ID}">(.*?)</script>', html, re.DOTALL)[1])
    assert len(data["questions"]) == 1
    assert (
        html.index("vendor/d3.min.js")
        < html.index("vendor/plot.umd.min.js")
        < html.index("(() => {")
    )
    assert "released October 14, 2026" in html
    assert "Will it happen?" in html
