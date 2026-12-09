import json

import numpy as np
import pytest

from idea_markets.report.consensus import epoch_ms, pool, published
from idea_markets.report.study_results import (
    BOOTSTRAP_DRAWS,
    _family_means,
    domain_label,
    study_results,
)


def claim(qid, y, market, archive, *, authors=1, posts=2, label="T-7d", family=None):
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
    result = {
        "id": qid,
        "title": f"Question {qid}",
        "domain": "test",
        "y": y,
        "venues": [],
        "headline": checkpoint,
        "checkpoints": [checkpoint],
    }
    if family is not None:
        result["family_key"] = family
    return result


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
        "domain_label": "Test",
        "y": 1,
        "p_market": 0.30,
        "p_archive": 0.55,
        "p_outcome_market": 0.30,
        "p_outcome_archive": 0.55,
        "n_authors": 1,
        "n_contributing_posts": 2,
        "after_release": False,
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
        "archive_closer_with_posts": 0,
        "archive_closer_without_posts": 0,
    }
    assert json.loads(json.dumps(synthesis, allow_nan=False)) == synthesis


def two_families():
    # Family A: three questions the market gets nearly right and the consensus leaves at 50%.
    # Family B: one question the market gets wrong and the consensus leans right on.
    return [
        claim("a1", 1, 0.9, 0.5, family="A"),
        claim("a2", 1, 0.9, 0.5, family="A"),
        claim("a3", 1, 0.9, 0.5, family="A"),
        claim("b1", 0, 0.6, 0.3, family="B"),
    ]


def test_skill_is_question_weighted_with_a_family_bootstrap():
    results = study_results(two_families())
    skill = results["skill"]
    assert skill["n"] == 4 and skill["n_families"] == 2 and skill["reason"] is None
    assert skill["draws"] == BOOTSTRAP_DRAWS
    # Point estimates weight questions: market Brier (3 * 0.01 + 0.36) / 4 = 0.0975.
    assert skill["market"]["value"] == pytest.approx(1 - 0.0975 / 0.25)
    assert skill["market"]["value"] == pytest.approx(1 - results["headline"]["market_brier"] / 0.25)
    assert skill["archive"]["value"] == pytest.approx(1 - 0.21 / 0.25)
    assert skill["difference"]["value"] == pytest.approx(0.61 - 0.16)
    # Resampling whole families draws AA, AB or BB, so the bounds are the one-family skills.
    # A question-level bootstrap would put the market's lower bound near -0.09 instead.
    assert skill["market"]["lo"] == pytest.approx(1 - 0.36 / 0.25)
    assert skill["market"]["hi"] == pytest.approx(1 - 0.01 / 0.25)
    assert skill["archive"]["lo"] == pytest.approx(0.0)
    assert skill["archive"]["hi"] == pytest.approx(1 - 0.09 / 0.25)
    assert skill["difference"]["lo"] == pytest.approx(-1.08)
    assert skill["difference"]["hi"] == pytest.approx(0.96)
    assert study_results(two_families())["skill"] == skill
    assert json.loads(json.dumps(results, allow_nan=False)) == results


def test_family_means_resample_whole_families_deterministically():
    families = ["A", "A", "A", "B"]
    values = [1.0, 1.0, 1.0, 0.0]
    (means,) = _family_means(families, values)
    assert means.shape == (BOOTSTRAP_DRAWS,)
    assert set(np.round(means, 12)) == {0.0, 0.75, 1.0}
    np.testing.assert_array_equal(means, _family_means(families, values)[0])


def test_domain_and_venue_rows_carry_a_label_and_a_family_interval():
    claims = two_families()
    for item in claims:
        item["domain_label"] = "Test topic"
        item["venues"] = [{"platform": "kalshi", "is_exact": True, "y": item["y"]}]
        item["headline"]["venue_p"] = {"kalshi": item["headline"]["p_market"]}
    results = study_results(claims)
    domain, venue = results["domains"]["test"], results["venues"]["kalshi"]
    assert domain["label"] == "Test topic" and venue["label"] == "Kalshi"
    for row in (domain, venue):
        assert row["n"] == 4 and row["n_families"] == 2
        assert row["diff"] == pytest.approx(row["market_brier"] - row["archive_brier"])
        assert row["diff"] == pytest.approx(0.0975 - 0.21)
        assert row["diff_lo"] == pytest.approx(0.01 - 0.25)  # family A alone
        assert row["diff_hi"] == pytest.approx(0.36 - 0.09)  # family B alone


def test_domain_and_venue_rows_carry_the_chance_given_to_what_happened():
    claims = two_families()
    for item in claims:
        item["venues"] = [{"platform": "kalshi", "is_exact": True, "y": item["y"]}]
        item["headline"]["venue_p"] = {"kalshi": item["headline"]["p_market"]}
    results = study_results(claims)
    for row in (results["domains"]["test"], results["venues"]["kalshi"], results["headline"]):
        # Family A gives what happened 90% (markets) and 50%; family B 40% and 70%.
        assert row["market_mean_p_outcome"] == pytest.approx((3 * 0.9 + 0.4) / 4)
        assert row["archive_mean_p_outcome"] == pytest.approx((3 * 0.5 + 0.7) / 4)
        assert row["archive_minus_market_p_outcome"] == pytest.approx(0.55 - 0.775)
        # Resampling whole families: family A alone, then family B alone.
        assert row["archive_minus_market_p_outcome_lo"] == pytest.approx(0.5 - 0.9)
        assert row["archive_minus_market_p_outcome_hi"] == pytest.approx(0.7 - 0.4)
        assert row["market_mean_p_outcome_lo"] == pytest.approx(0.4)
        assert row["market_mean_p_outcome_hi"] == pytest.approx(0.9)
        assert row["archive_mean_p_outcome_lo"] == pytest.approx(0.5)
        assert row["archive_mean_p_outcome_hi"] == pytest.approx(0.7)
    assert json.loads(json.dumps(results, allow_nan=False)) == results


def test_one_family_has_chance_figures_but_no_intervals():
    results = study_results([claim("only", 1, 0.8, 0.6)])
    row = results["domains"]["test"]
    assert row["market_mean_p_outcome"] == pytest.approx(0.8)
    assert row["archive_minus_market_p_outcome"] == pytest.approx(-0.2)
    assert row["archive_minus_market_p_outcome_lo"] is None
    assert row["archive_minus_market_p_outcome_hi"] is None


@pytest.mark.parametrize(
    ("key", "label", "expected"),
    [
        ("macro_finance", "Macro & Fed", "Fed and economy"),
        ("us_politics", "US Politics", "US politics"),
        ("ai_ml", None, "AI and models"),
        ("bio_tech", "Bio & Tech", "Bio and tech"),
        ("space_travel", None, "Space travel"),
    ],
)
def test_topic_names_are_sentence_case(key, label, expected):
    assert domain_label(key, label) == expected


def test_topic_rows_use_sentence_case_names():
    item = claim("q", 1, 0.8, 0.6)
    item.update(domain="science_health", domain_label="Science & Health")
    results = study_results([item])
    assert results["domains"]["science_health"]["label"] == "Science and health"
    assert results["synthesis"]["per_question"][0]["domain_label"] == "Science and health"


@pytest.mark.parametrize(
    "claims",
    [
        [claim("only", 1, 0.8, 0.6)],
        [claim(f"q{i}", i % 2, 0.7, 0.5, family="same") for i in range(3)],
    ],
    ids=["one question", "one family"],
)
def test_too_few_families_return_a_reason_instead_of_figures(claims):
    results = study_results(claims)
    skill = results["skill"]
    assert skill["reason"]
    for block in ("market", "archive", "difference"):
        assert skill[block] == {"value": None, "lo": None, "hi": None}
    domain = results["domains"]["test"]
    assert domain["diff"] is not None
    assert domain["diff_lo"] is None and domain["diff_hi"] is None
    assert results["robustness"] == []  # these fixtures carry no scored posts
    assert json.loads(json.dumps(results, allow_nan=False)) == results


def test_empty_study_has_no_skill():
    skill = study_results([])["skill"]
    assert skill["n"] == 0 and skill["reason"] == "No paired questions."


def checkpoint(label, t, market, archive, *, days_before=None):
    return {
        "t": t,
        "label": label,
        "days_before": days_before,
        "p_market": market,
        "p_tw_noecho": archive,
        "n_authors": 1,
        "venue_p": {},
    }


def test_by_checkpoint_runs_in_time_order_on_pairs_priced_at_each_label():
    first = claim("first", 1, 0.8, 0.6)
    first["checkpoints"] = [
        first["headline"],
        checkpoint("90% life", "2026-01-28T00:00:00+00:00", 0.9, 0.7, days_before=4.0),
        checkpoint("25% life", "2026-01-01T00:00:00+00:00", 0.6, 0.5, days_before=31.0),
    ]
    second = claim("second", 0, 0.3, 0.4)
    second["checkpoints"] = [
        checkpoint("90% life", "2026-01-12T00:00:00+00:00", 0.2, None, days_before=12.0),
        checkpoint("25% life", "2026-01-01T00:00:00+00:00", 0.4, 0.5, days_before=33.0),
        second["headline"],
    ]
    rows = study_results([first, second])["by_checkpoint"]
    assert [row["label"] for row in rows] == ["25% life", "90% life", "T-7d"]
    early, late, headline = rows
    assert early["n"] == 2 and late["n"] == 1 and headline["n"] == 2
    assert early["market_brier"] == pytest.approx((0.16 + 0.16) / 2)
    assert early["archive_brier"] == pytest.approx(0.25)
    assert early["market_mean_p_outcome"] == pytest.approx(0.6)
    assert early["archive_skill"] == pytest.approx(0.0)
    assert early["median_days_before"] == pytest.approx(32.0)
    assert late["market_skill"] == pytest.approx(1 - 0.01 / 0.25)
    assert headline["median_days_before"] is None
    assert headline["archive_mean_p_outcome"] == pytest.approx((0.6 + 0.6) / 2)
    assert (early["clock"], early["life_share"], early["days"]) == ("life", 0.25, None)
    assert (headline["clock"], headline["life_share"], headline["days"]) == ("days", None, 7.0)
    # Two questions from two families: the interval runs between the one-question figures.
    assert early["n_families"] == 2
    assert early["market_mean_p_outcome_lo"] == pytest.approx(0.6)
    assert early["market_mean_p_outcome_hi"] == pytest.approx(0.6)
    assert late["market_mean_p_outcome_lo"] is None  # one family priced at 90% of life


def test_by_checkpoint_puts_life_shares_first_then_days_from_most_to_fewest():
    item = claim("weekly", 1, 0.8, 0.6)
    labels = ["T-7d", "T-21d", "75% life", "T-14d", "25% life", "later"]
    item["checkpoints"] = [
        checkpoint(label, "2026-01-01T00:00:00+00:00", 0.7, 0.5) for label in labels
    ]
    rows = study_results([item])["by_checkpoint"]
    assert [row["label"] for row in rows] == [
        "25% life",
        "75% life",
        "T-21d",
        "T-14d",
        "T-7d",
        "later",
    ]
    assert [row["days"] for row in rows[2:5]] == [21.0, 14.0, 7.0]
    assert rows[-1]["clock"] is None


def test_calibration_bins_are_left_closed_and_keep_empty_bins():
    claims = [
        claim("zero", 0, 0.0, 0.5),
        claim("edge", 1, 0.2, 0.5),
        claim("inside", 0, 0.39, 0.5),
        claim("upper", 1, 0.6, 0.5),
        claim("one", 1, 1.0, 0.5),
    ]
    bins = study_results(claims)["calibration"]
    market = bins["market"]
    assert [(b["lo"], b["hi"]) for b in market] == [
        (0.0, 0.2),
        (0.2, 0.4),
        (0.4, 0.6),
        (0.6, 0.8),
        (0.8, 1.0),
    ]
    assert [b["n"] for b in market] == [1, 2, 0, 1, 1]
    assert market[1]["mean_forecast"] == pytest.approx(0.295)
    assert market[1]["observed_rate"] == pytest.approx(0.5)
    assert market[2] == {
        "lo": 0.4,
        "hi": 0.6,
        "n": 0,
        "mean_forecast": None,
        "observed_rate": None,
        "band_lo": None,
        "band_hi": None,
    }
    assert [b["n"] for b in bins["archive"]] == [0, 0, 5, 0, 0]
    assert bins["archive"][2]["observed_rate"] == pytest.approx(0.6)


@pytest.mark.parametrize(
    ("n", "p", "band"),
    [
        # The binomial 5th and 95th percentiles of the count of YES, divided by n, as checked
        # with exact fractions. Summing from (1 - p) ** n in floats underflows at n = 500.
        (500, 0.9, (439 / 500, 461 / 500)),
        (100, 0.496, (0.41, 0.58)),
        (53, 0.08, (1 / 53, 8 / 53)),
        (10, 0.3, (0.1, 0.5)),
        (1, 1.0, (1.0, 1.0)),
    ],
)
def test_calibration_band_is_the_middle_90_percent_at_the_mean_forecast(n, p, band):
    claims = [claim(f"q{i}", i % 2, p, 0.5) for i in range(n)]
    (filled,) = [b for b in study_results(claims)["calibration"]["market"] if b["n"]]
    assert filled["n"] == n and filled["mean_forecast"] == pytest.approx(p)
    assert (filled["band_lo"], filled["band_hi"]) == pytest.approx(band)


def test_archive_closer_splits_by_contributing_posts():
    synthesis = study_results(
        [
            claim("posts", 1, 0.30, 0.55),  # closer, with posts
            claim("prior", 0, 0.70, 0.5, authors=0, posts=0),  # closer at the 50% prior
            claim("market", 1, 0.90, 0.60),  # market closer
        ]
    )["synthesis"]
    assert synthesis["archive_closer"] == 2
    assert synthesis["archive_closer_with_posts"] == 1
    assert synthesis["archive_closer_without_posts"] == 1


POST_FIELDS = (
    "tweet_id",
    "account_id",
    "created_at",
    "conversation_id",
    "is_thread_child",
    "rel",
    "own_forecast_prob",
    "primary_evidence_prob",
    "cond",
    "direction",
    "context_tier",
)

# Scored posts behind two published headlines (polymarket:540881 and polymarket:500325),
# with IDs replaced. The first mixes standalone and context-tier-2 posts; the second has
# threads, including a reply from a second author.
PUBLISHED = [
    (
        "gta",
        0,
        "2026-03-11T00:00:38+00:00",
        0.0175,
        0.4931,
        [
            ("t1", "a1", "2025-05-03T11:27:17", "t1", False, 0.28, 0.0, 0.0, 0.14, -0.22, 1),
            ("t2", "a2", "2025-10-22T13:53:47", None, False, 0.84, 1.0, 0.0, 0.3, -0.5975, 2),
            ("t3", "a1", "2025-11-01T21:48:19", None, False, 0.15, 0.45, 0.01, 0.27, 0.02, 2),
            ("t4", "a3", "2025-11-06T21:27:05", "t4", False, 0.95, 0.01, 0.04, 0.09, -0.7025, 1),
            ("t5", "a4", "2025-11-07T08:32:42", "t5", False, 0.66, 0.8, 0.01, 0.09, -0.065, 1),
            ("t6", "a5", "2026-02-21T03:42:42", None, False, 0.59, 0.98, 0.0, 0.07, -0.4275, 2),
        ],
    ),
    (
        "lebanon",
        0,
        "2024-04-19T00:00:02+00:00",
        0.081,
        0.47,
        [
            ("t1", "a1", "2024-03-31T11:00:03", "t1", False, 0.57, 0.59, 0.03, 0.17, 0.065, 1),
            ("t2", "a1", "2024-03-31T12:44:51", "t1", False, 0.06, 0.01, 0.04, 0.1, 0.0, 1),
            ("t3", "a1", "2024-03-31T12:47:30", "t1", True, 0.05, 0.01, 0.09, 0.09, -0.0225, 1),
            ("t4", "a1", "2024-03-31T13:06:53", "t1", False, 0.05, 0.01, 0.04, 0.09, -0.0225, 1),
            ("t5", "a1", "2024-03-31T13:12:57", "t1", False, 0.05, 0.0, 0.02, 0.1, -0.0175, 1),
            ("t6", "a1", "2024-03-31T15:33:48", "t1", False, 0.08, 0.02, 0.0, 0.13, -0.0275, 1),
            ("t7", "a1", "2024-03-31T15:35:11", "t1", False, 0.11, 0.03, 0.1, 0.16, -0.0775, 1),
            ("t8", "a1", "2024-03-31T15:36:07", "t1", True, 0.08, 0.01, 0.02, 0.18, -0.0225, 1),
            ("t9", "a2", "2024-04-13T19:06:43", "t9", False, 0.18, 0.94, 0.01, 0.52, -0.03, 1),
            ("t10", "a2", "2024-04-13T19:15:22", "t9", False, 0.49, 0.56, 0.01, 0.63, -0.165, 1),
            ("t11", "a2", "2024-04-13T19:32:44", "t9", True, 0.17, 0.67, 0.02, 0.31, -0.185, 1),
            ("t12", "a2", "2024-04-15T16:01:56", "t12", False, 0.13, 0.21, 0.03, 0.41, -0.0375, 1),
            ("t13", "a2", "2024-04-15T16:03:41", "t12", False, 0.24, 0.33, 0.01, 0.44, -0.0225, 1),
            ("t14", "a3", "2024-04-15T16:20:24", "t12", False, 0.77, 0.72, 0.01, 0.16, -0.4475, 1),
        ],
    ),
]


def published_claims():
    claims = []
    for qid, y, t, market, archive, rows in PUBLISHED:
        posts = [
            {**dict(zip(POST_FIELDS, row, strict=True)), "created_at": row[2] + "+00:00"}
            for row in rows
        ]
        item = claim(qid, y, market, archive, authors=2)
        item["headline"].update(t=t, tweets=posts)
        claims.append(item)
    return claims


def test_default_preset_reproduces_the_published_tweet_consensus():
    claims = published_claims()
    for item in claims:
        headline = item["headline"]
        pooled = pool(headline["tweets"], epoch_ms(headline["t"]))
        assert published(pooled["p"]) == headline["p_tw_noecho"]
        assert abs(pooled["p"] - headline["p_tw_noecho"]) < 5e-5
        assert pooled["n_authors"] == 2
    results = study_results(claims)
    rows = {row["setting"]: row for row in results["robustness"]}
    assert [row["setting"] for row in results["robustness"][:3]] == ["frozen", "moderate", "raw"]
    assert len(rows) == 3 + 12
    default = rows["frozen"]
    assert default["kind"] == "preset" and default["label"] == "Cautious (default)"
    assert default["n"] == results["headline"]["n"] == 2
    assert default["archive_brier"] == results["headline"]["archive_brier"]
    assert default["market_brier"] == results["headline"]["market_brier"]
    assert default["archive_closer"] == results["headline"]["archive_closer"]
    assert default["archive_mean_p_outcome"] == results["synthesis"]["mean_p_outcome"]["archive"]
    assert default["archive_skill"] == pytest.approx(1 - default["archive_brier"] / 0.25)
    assert rows["grid-k0-2-hl-30"]["archive_brier"] == default["archive_brier"]
    # Letting replies in and dropping the relevance floor moves both questions toward NO.
    assert rows["moderate"]["params"]["tierMode"] == "all"
    assert rows["moderate"]["archive_brier"] == pytest.approx((0.4227**2 + 0.4457**2) / 2)
    assert rows["raw"]["archive_brier"] == pytest.approx((0.3475**2 + 0.4137**2) / 2)
    # Nothing is withheld here, so every rerun is complete.
    assert not default["rebuilt"] and rows["moderate"]["rebuilt"]
    assert {row["incomplete_questions"] for row in rows.values()} == {0}
    assert json.loads(json.dumps(results, allow_nan=False)) == results


PUBLISHED_SETTINGS = ("frozen", "grid-k0-2-hl-30")


def test_published_setting_keeps_the_frozen_scores_when_posts_are_withheld():
    claims = published_claims()
    # A published build drops one contributor's post that is no longer public.
    headline = claims[1]["headline"]
    kept = [tw for tw in headline["tweets"] if tw["account_id"] != "a3"]
    headline.update(tweets=kept, withheld_posts=len(headline["tweets"]) - len(kept))
    # Rebuilt from what is left, the default setting would move 0.47 to the wrong side of 50%.
    assert published(pool(kept, epoch_ms(headline["t"]))["p"]) == 0.5042
    results = study_results(claims)
    rows = {row["setting"]: row for row in results["robustness"]}
    for setting in PUBLISHED_SETTINGS:
        row = rows[setting]
        assert not row["rebuilt"] and row["incomplete_questions"] == 0
        assert row["archive_brier"] == results["headline"]["archive_brier"]
        assert row["archive_brier"] == pytest.approx((0.4931**2 + 0.47**2) / 2)
        assert row["archive_closer"] == results["headline"]["archive_closer"]
        assert row["archive_mean_p_outcome"] == results["synthesis"]["mean_p_outcome"]["archive"]
    others = [row for setting, row in rows.items() if setting not in PUBLISHED_SETTINGS]
    assert len(others) == 13
    assert all(row["rebuilt"] and row["incomplete_questions"] == 1 for row in others)


DAY_MS = 86_400_000


def day(n):
    return f"2026-01-{1 + n:02d}T00:00:00+00:00"


def post(tid, created, rel):
    return {
        "tweet_id": tid,
        "account_id": f"account-{tid}",
        "created_at": created,
        "conversation_id": tid,
        "is_thread_child": False,
        "rel": rel,
        "own_forecast_prob": 0.9,
        "primary_evidence_prob": 0.0,
        "cond": 0.0,
        "direction": 0.5,
        "context_tier": 1,
    }


def life_claim():
    """Ten days from opening to the outcome becoming clear, one venue, two scored dates."""
    start = epoch_ms(day(0))
    quotes = [
        [start, 0.40, start + 3 * DAY_MS],  # holds for three days
        [start + 5 * DAY_MS, 0.60, start + 6 * DAY_MS],
    ]
    week = {
        **checkpoint("T-7d", day(3), 0.40, 0.50),
        "n_authors": 0,
        "clean": True,
        "tweets": [],
    }
    half = {
        **checkpoint("50% life", day(5), 0.60, 0.55),
        "n_authors": 1,
        "tweets": [post("counted", day(2), 0.9), post("off-topic", day(1), 0.1)],
    }
    return {
        **claim("life", 1, 0.40, 0.50),
        "title": "Will it happen?  (Cuts)",
        "domain": "macro_finance",
        "domain_label": "Macro & Fed",
        "open_ts": day(0),
        "t_star": day(10),
        "venues": [
            {
                "platform": "polymarket",
                "grade": "anchor",
                "is_exact": True,
                "y": 1,
                "quotes": quotes,
            },
            # Not the same rules: left out of the average.
            {
                "platform": "manifold",
                "is_exact": False,
                "y": 1,
                "quotes": [[start, 0.99, start + DAY_MS]],
            },
        ],
        "headline": week,
        "checkpoints": [half, week],
    }


def test_series_draws_each_question_on_its_market_life():
    (entry,) = study_results([life_claim()])["series"]
    assert entry == {
        "id": "life",
        "title": "Will it happen?",
        "domain": "macro_finance",
        "domain_label": "Fed and economy",
        "y": 1,
        "after_release": True,
        "people": 0,
        "week": 300,
        # 40% until the quote lapses, then a gap (None) until the 60% quote, which lapses a
        # day later; no price is carried past the point where every quote has gone stale.
        "market": [[0, 400], [325, None], [500, 600], [625, None], [1000, None]],
        "tc": [[300, 500, 0], [500, 550, 1]],
        # Only the on-topic post counted; it was written two days in.
        "posts": [200],
    }


def test_series_keeps_the_scored_market_price_at_scored_dates():
    item = life_claim()
    item["checkpoints"][0]["p_market"] = 0.65
    (entry,) = study_results([item])["series"]
    assert [500, 650] in entry["market"]


def test_series_skips_questions_without_a_market_life():
    assert study_results([claim("no-dates", 1, 0.8, 0.6)])["series"] == []


def test_pool_names_the_posts_that_counted():
    posts = [post("counted", day(2), 0.9), post("off-topic", day(1), 0.1)]
    assert pool(posts, epoch_ms(day(5)))["counted"] == ["counted"]
    assert pool([], epoch_ms(day(5)))["counted"] == []
