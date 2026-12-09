import json
import math
import re
from datetime import datetime

from idea_markets.report.shared_explorer import (
    DATA_ELEMENT_ID,
    _pooled_inputs,
    questions_data,
    render_explorer_html,
    render_questions_parts,
)
from idea_markets.report.study_results import with_study_results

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
    assert "<script" not in html and "<h1>Resolved questions</h1>" in html
    for control in ('id="qx-search"', 'id="qx-domain"', 'id="qx-venue"', 'id="qx-sort"'):
        assert control in html
    for key in ("discussed", "gap", "tc", "market", "resolved", "az"):
        assert f'<option value="{key}">' in html
    assert '<option value="macro_finance">Fed and economy (1)</option>' in html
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
    assert (
        q["stops"][-1]["headline"]
        and q["stops"][-1]["label"] == "A week before the outcome became clear"
    )
    assert q["stops"][0]["label"] == "50% of the market's life"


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


def test_venues_link_to_market_pages_not_api_records():
    data_json = render_questions_parts(payload())["data_json"]
    assert "gamma-api" not in data_json and "trade-api" not in data_json
    markets = json.loads(data_json)["questions"][0]["markets"]
    assert markets[1]["url"] == "https://kalshi.com/markets/kxtest"
    assert markets[1]["reversed"] and markets[1]["rules"] == "same"
    assert markets[0]["volume"] == "$1.2M" and markets[1]["volume"] == "12.0k contracts"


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
