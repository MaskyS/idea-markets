import json
import re

import pytest

from idea_markets.report.shared_explorer import render_explorer_html
from idea_markets.report.study_results import with_study_results


@pytest.mark.parametrize(
    ("prices", "winner"),
    [
        ([0.9, 0.8], "Market prices had lower average error"),
        ([0.1], "Archive estimates had lower average error"),
        ([0.6], "Markets and the archive had the same average error"),
        ([], "No paired forecasts"),
    ],
)
def test_synthesis_uses_scored_rows_instead_of_cached_winner(prices, winner):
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
    html = render_explorer_html(payload)
    assert winner in re.search(r"<h1[^>]*>(.*?)</h1>", html)[1]
    assert "released January 2, 2027" in html
    embedded = json.loads(re.search(r'id="explorer-data">(.*?)</script>', html, re.DOTALL)[1])
    assert embedded["study_results"] == with_study_results(payload)["study_results"]
    assert (
        embedded["summary"]["n_claims"] == embedded["study_results"]["headline"]["n"] == len(prices)
    )
