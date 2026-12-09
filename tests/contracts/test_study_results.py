import json

import pytest

from idea_markets.report.study_results import study_results


def claim(qid, y, market, archive, *, authors=1, posts=2, label="T-7d"):
    checkpoint = {
        "t": "2026-01-25T00:00:00+00:00",
        "label": label,
        "p_market": market,
        "p_tw_noecho": archive,
        "n_authors": authors,
        "n_tweets": posts,
        "clean": False,
        "venue_p": {},
    }
    return {
        "id": qid,
        "title": f"Question {qid}",
        "domain": "test",
        "y": y,
        "venues": [],
        "headline": checkpoint,
        "checkpoints": [checkpoint],
    }


def test_flipped_winner_counts_archive_closer_with_market_on_wrong_side():
    results = study_results(
        [
            claim("flip", 1, 0.30, 0.55),  # market wrong, archive right and closer
            claim("easy", 0, 0.10, 0.40),  # both right, market closer
        ]
    )
    synthesis = results["synthesis"]
    flip, easy = synthesis["per_question"]
    assert flip == {
        "id": "flip",
        "title": "Question flip",
        "domain": "test",
        "domain_label": "test",
        "y": 1,
        "p_market": 0.30,
        "p_archive": 0.55,
        "p_outcome_market": 0.30,
        "p_outcome_archive": 0.55,
        "n_authors": 1,
        "n_contributing_posts": 2,
    }
    assert easy["p_outcome_market"] == pytest.approx(0.90)
    assert easy["p_outcome_archive"] == pytest.approx(0.60)
    assert synthesis["quadrants"] == {"both": 1, "market_only": 0, "archive_only": 1, "neither": 0}
    assert synthesis["archive_closer"] == results["headline"]["archive_closer"] == 1
    assert synthesis["archive_closer_market_wrong_side"] == 1
    assert synthesis["mean_p_outcome"] == pytest.approx({"market": 0.60, "archive": 0.575})
    assert synthesis["archive_outcome_probability_range"] == pytest.approx(
        {"min": 0.55, "max": 0.60}
    )


def test_archive_at_half_is_not_on_the_right_side():
    claims = [
        claim("prior", 1, 0.80, 0.5, authors=0, posts=0),
        claim("balanced", 0, 0.60, 0.5, authors=2),
        claim("lean", 0, 0.30, 0.45),
    ]
    results = study_results(claims)
    synthesis = results["synthesis"]
    assert synthesis["quadrants"] == {"both": 1, "market_only": 1, "archive_only": 0, "neither": 1}
    assert synthesis["no_contributing_posts"] == results["headline"]["no_signal"] == 1
    assert synthesis["archive_outcome_probability_range"] == pytest.approx(
        {"min": 0.5, "max": 0.55}
    )
    # The 60% market on a NO outcome scores 0.36; the 50% archive scores 0.25.
    assert synthesis["archive_closer"] == results["headline"]["archive_closer"] == 1
    assert synthesis["archive_closer_market_wrong_side"] == 1
    headline = results["headline"]
    quadrants = synthesis["quadrants"]
    assert quadrants["both"] + quadrants["archive_only"] == headline["archive_correct"]
    assert quadrants["both"] + quadrants["market_only"] == headline["market_correct"]


def test_sampled_posts_without_a_contribution_count_as_no_contributing_posts():
    sampled = claim("sampled", 1, 0.70, 0.5, authors=0, posts=0)
    sampled["headline"]["tweets"] = [{"tweet_id": str(i)} for i in range(5)]  # scored, none counted
    results = study_results([sampled, claim("counted", 1, 0.70, 0.60, authors=1, posts=1)])
    synthesis = results["synthesis"]
    assert synthesis["per_question"][0]["n_contributing_posts"] == 0
    assert synthesis["no_contributing_posts"] == results["headline"]["no_signal"] == 1


@pytest.mark.parametrize(
    "claims",
    [[], [claim("unpriced", 1, 0.7, 0.6, label="90% life")]],
    ids=["no claims", "no headline checkpoint"],
)
def test_empty_sample_returns_empty_synthesis(claims):
    synthesis = study_results(claims)["synthesis"]
    assert synthesis == {
        "n": 0,
        "per_question": [],
        "mean_p_outcome": {"market": None, "archive": None},
        "no_contributing_posts": 0,
        "quadrants": {"both": 0, "market_only": 0, "archive_only": 0, "neither": 0},
        "archive_outcome_probability_range": {"min": None, "max": None},
        "archive_closer": 0,
        "archive_closer_market_wrong_side": 0,
    }
    assert json.loads(json.dumps(synthesis, allow_nan=False)) == synthesis
