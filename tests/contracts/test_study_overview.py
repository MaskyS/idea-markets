import copy
import re

import pytest

from idea_markets.report.study_overview import HERO_JS, OVERVIEW_CSS, render_study_overview

SUMMARY = {
    "generated_at": "2026-12-09T05:55:13+00:00",
    "corpus_stats": {"accounts": 2730},
    "domains": [{"key": "us_politics", "label": "US Politics"}],
}


def question(qid, y, market, archive, authors):
    return {
        "id": qid,
        "title": f"Question {qid}",
        "domain": "us_politics",
        "domain_label": "US Politics",
        "y": y,
        "p_market": market,
        "p_archive": archive,
        "p_outcome_market": market if y else 1 - market,
        "p_outcome_archive": archive if y else 1 - archive,
        "n_authors": authors,
        "n_contributing_posts": authors * 2,
    }


def group(label, n, diff, lo, hi, **extra):
    return {
        "label": label,
        "n": n,
        "market_brier": 0.11,
        "archive_brier": 0.11 - diff,
        "diff": diff,
        "diff_lo": lo,
        "diff_hi": hi,
        **extra,
    }


RESULTS = {
    "headline": {"n": 110, "market_brier": 0.1074, "archive_brier": 0.2431},
    "post_release": {"n": 14},
    "synthesis": {
        "n": 110,
        "per_question": [question("a", 1, 0.9, 0.6, 2), question("b", 0, 0.7, 0.5, 0)],
        "mean_p_outcome": {"market": 0.761, "archive": 0.509},
        "no_contributing_posts": 34,
        "quadrants": {"both": 35, "market_only": 59, "archive_only": 7, "neither": 9},
        "archive_outcome_probability_range": {"min": 0.38, "max": 0.65},
        "archive_closer": 16,
        "archive_closer_market_wrong_side": 16,
        "archive_closer_with_posts": 11,
        "archive_closer_without_posts": 5,
    },
    "skill": {
        "reason": None,
        "baseline_brier": 0.25,
        "market": {"value": 0.5705, "lo": 0.4271, "hi": 0.6954},
        "archive": {"value": 0.0276, "lo": -0.0055, "hi": 0.0612},
        "difference": {"value": 0.5429, "lo": 0.3944, "hi": 0.6694},
    },
    "by_checkpoint": [
        {
            "label": "25% life",
            "n": 102,
            "market_mean_p_outcome": 0.64,
            "archive_mean_p_outcome": 0.51,
        },
        {"label": "T-7d", "n": 110, "market_mean_p_outcome": 0.76, "archive_mean_p_outcome": 0.51},
    ],
    "calibration": {
        "market": [{"lo": 0.0, "hi": 0.2, "n": 53, "mean_forecast": 0.08, "observed_rate": 0.075}],
        "archive": [
            {"lo": 0.0, "hi": 0.2, "n": 0, "mean_forecast": None, "observed_rate": None},
            {"lo": 0.4, "hi": 0.6, "n": 100, "mean_forecast": 0.496, "observed_rate": 0.33},
        ],
    },
    # As the pipeline states it: market Brier minus tweet consensus Brier.
    "domains": {
        "us_politics": group("US Politics", 45, -0.12, -0.17, -0.06),
        "entertainment": group("Entertainment", 1, -0.18, None, None),
    },
    "venues": {"polymarket": group("Polymarket", 100, -0.126, -0.16, -0.086)},
}


def render(results=RESULTS, summary=SUMMARY):
    return render_study_overview(copy.deepcopy(results), summary)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))


def test_page_lays_out_every_block_from_the_results():
    html = render()
    assert re.search(r"<h1[^>]*>(.*?)</h1>", html)[1] == (
        "Tweets and prediction markets on 110 resolved questions"
    )
    assert html.count("<h1") == 1
    body = text(html)
    assert "market prices put an average 76% chance on what actually happened" in body
    assert "The tweet consensus put 51%. On 34 questions, no post counted toward it." in body
    for host in (
        "hero-rows",
        "hero-scatter",
        "study-skill",
        "study-time",
        "study-cal-market",
        "study-cal-archive",
        "study-groups",
    ):
        assert f'id="{host}"' in html
    assert "Compared with always guessing 50%" in body
    assert "Accuracy over time" in body
    assert "By topic and venue" in body
    assert "For 96 of the 110 questions, the comparison date falls before" in body
    assert 'href="questions.html"' in html and 'href="method.html"' in html


def test_method_details_stay_off_the_study_page():
    html = render()
    assert "After the scorer was released" not in html
    assert "<details" not in html
    assert "<table" not in html


def test_scatter_side_text_splits_closer_questions_by_posts():
    body = text(render())
    assert "The tweet consensus came closer on 16 of the 110 questions." in body
    assert "In all 16, the market leaned the wrong way." in body
    assert "On 5 of them, no post counted: the tweet consensus sat at 50%." in body
    assert "Posts counted on the other 11." in body


@pytest.mark.parametrize("flip", [False, True])
def test_skill_gap_reads_the_difference_either_way_round(flip):
    results = copy.deepcopy(RESULTS)
    if flip:
        d = results["skill"]["difference"]
        d["value"], d["lo"], d["hi"] = -d["value"], -d["hi"], -d["lo"]
    body = text(render(results))
    assert "Markets ahead by 54 points; 95% interval 39 to 67 points." in body


def test_skill_gap_says_when_the_interval_includes_no_difference():
    results = copy.deepcopy(RESULTS)
    results["skill"]["market"]["value"] = 0.05
    results["skill"]["difference"] = {"value": 0.0224, "lo": -0.04, "hi": 0.09}
    body = text(render(results))
    assert (
        "Markets ahead by 2 points; 95% interval −4 to 9 points, which includes no "
        "difference." in body
    )


def test_skill_reason_replaces_the_chart():
    results = copy.deepcopy(RESULTS)
    empty = {"value": None, "lo": None, "hi": None}
    results["skill"] = {
        "reason": "Needs questions from at least 2 <families>.",
        "market": empty,
        "archive": dict(empty),
        "difference": dict(empty),
    }
    html = render(results)
    assert 'id="study-skill"' not in html
    assert "Needs questions from at least 2 &lt;families&gt;." in html


def test_missing_blocks_leave_their_cards_out():
    results = {k: RESULTS[k] for k in ("headline", "synthesis")}
    html = render(results)
    assert 'id="hero-rows"' in html and 'id="hero-scatter"' in html
    for host in ("study-skill", "study-time", "study-cal-market", "study-groups"):
        assert f'id="{host}"' not in html


def test_calibration_panels_skip_sources_with_only_empty_bins():
    results = copy.deepcopy(RESULTS)
    results["calibration"]["archive"] = [
        {"lo": 0.0, "hi": 0.2, "n": 0, "mean_forecast": None, "observed_rate": None}
    ]
    html = render(results)
    assert 'id="study-cal-market"' in html
    assert 'id="study-cal-archive"' not in html


@pytest.mark.parametrize(("flip", "sign"), [(False, "1"), (True, "-1")])
def test_group_intervals_are_turned_so_positive_favours_the_tweet_consensus(flip, sign):
    results = copy.deepcopy(RESULTS)
    if flip:
        for block in ("domains", "venues"):
            for entry in results[block].values():
                if entry["diff_lo"] is not None:
                    entry["diff_lo"], entry["diff_hi"] = -entry["diff_hi"], -entry["diff_lo"]
    html = render(results)
    assert f'data-diff-sign="{sign}"' in html


def test_groups_use_chance_on_what_happened_when_every_group_has_it():
    html = render()
    assert 'data-measure="error"' in html
    assert "Average error of each source" in text(html)
    results = copy.deepcopy(RESULTS)
    for block in ("domains", "venues"):
        for entry in results[block].values():
            entry.update(market_mean_p_outcome=0.76, archive_mean_p_outcome=0.51)
    html = render(results)
    assert 'data-measure="chance"' in html
    assert "Average chance each source gave to what actually happened" in text(html)


def test_groups_without_intervals_draw_no_interval_panel():
    results = copy.deepcopy(RESULTS)
    for block in ("domains", "venues"):
        for entry in results[block].values():
            entry["diff_lo"] = entry["diff_hi"] = None
    html = render(results)
    assert 'data-diff-sign=""' in html
    assert "95% interval" not in re.search(r'id="so-groups".*', html, re.DOTALL)[0]


def test_empty_study_has_a_title_and_no_charts():
    html = render({}, {})
    assert "<h1" in html and "Tweets and prediction markets</h1>" in html
    assert "No question had both a market price and a tweet consensus" in html
    assert "so-chart" not in html


def test_script_reads_the_embedded_study_data():
    assert 'document.getElementById("study-data")' in HERO_JS
    assert "JSON.parse(source.textContent)" in HERO_JS
    assert HERO_JS.rstrip().endswith("})();")
    for host in ("hero-rows", "hero-scatter", "study-skill", "study-time", "study-groups"):
        assert f'"{host}"' in HERO_JS


def test_questions_without_counted_posts_are_named_as_such():
    # Posts were often found and scored without counting, so "no posts" would be wrong.
    html = render()
    assert "no posts" not in html and "no posts" not in HERO_JS
    assert "hollow: no post counted" in html
    assert "hollow: no post counted" in HERO_JS


def test_css_uses_the_shared_tokens():
    assert ":root" not in OVERVIEW_CSS
    sizes = set(re.findall(r"font-size:\s*([^;]+);", OVERVIEW_CSS))
    assert sizes <= {f"var(--fs-{s})" for s in ("xs", "sm", "md", "lg", "xl", "2xl")}
    assert set(re.findall(r"font-weight:\s*(\d+)", OVERVIEW_CSS)) <= {"400", "600", "700"}
