import json
import re

import pytest

from idea_markets.report.shared_explorer import render_explorer_html
from idea_markets.report.study_overview import render_study_overview
from idea_markets.report.study_results import with_study_results


@pytest.mark.parametrize(
    ("prices", "count", "lede"),
    [
        (
            [0.9, 0.8],
            "2 resolved questions",
            "market prices put an average <strong>85%</strong>",
        ),
        (
            [0.1],
            "1 resolved question",
            "market prices put an average <strong>10%</strong>",
        ),
        (
            [],
            None,
            "No question had both a market price and a tweet consensus",
        ),
    ],
)
def test_synthesis_uses_scored_rows_instead_of_cached_winner(prices, count, lede):
    claims = []
    for price in prices:
        checkpoint = {
            "t": "2027-04-15T00:00:00Z",
            "label": "T-7d",
            "p_market": price,
            "p_tw_noecho": 0.6,
            "n_authors": 1,
            "clean": True,
            "venue_p": {},
            "tweets": [],
        }
        claims.append(
            {
                "domain": "test",
                "y": 1,
                "venues": [],
                "tweets": [],
                "headline": checkpoint,
                "checkpoints": [checkpoint],
            }
        )
    payload = {
        "summary": {
            "n_claims": 999,
            "jev_model": "next-model",
            "jev_release_utc": "2027-01-02T00:00:00Z",
        },
        "study_results": {"headline": {"market_closer": 999}},
        "claims": claims,
    }
    published = with_study_results(payload)
    html = render_study_overview(published["study_results"], published["summary"])
    assert re.search(r"<h1[^>]*>(.*?)</h1>", html)[1] == (
        "Did tweets point to outcomes earlier than prediction markets?"
    )
    dateline = re.search(r'<p class="so-dateline">(.*?)</p>', html)
    assert (dateline[1].split(" · ")[0] if dateline else None) == count
    assert lede in html
    if prices:
        assert 'The tweet consensus put <strong class="so-tc">60%</strong>' in html
        assert 'id="hero-rows"' in html
    # The Questions page lists the same scored rows and names the pinned scorer.
    page = render_explorer_html(payload)
    assert "released January 2, 2027" in page and 'src="vendor/plot.umd.min.js"' in page
    embedded = json.loads(re.search(r'id="questions-data">(.*?)</script>', page, re.DOTALL)[1])
    rows = published["study_results"]["synthesis"]["per_question"]
    assert (
        published["summary"]["n_claims"]
        == published["study_results"]["headline"]["n"]
        == len(prices)
    )
    assert [q["mo"] for q in embedded["questions"]] == [r["p_outcome_market"] for r in rows]
    assert [q["to"] for q in embedded["questions"]] == [r["p_outcome_archive"] for r in rows]
