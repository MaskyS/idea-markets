import copy
import re

import pytest

from idea_markets.report.study_overview import HERO_JS, OVERVIEW_CSS, render_study_overview

SUMMARY = {
    "generated_at": "2026-12-09T05:55:13+00:00",
    "jev_release_utc": "2026-10-14T00:00:00Z",
    "archive_cutoff_utc": "2026-11-22T07:11:27Z",
    "corpus_stats": {"accounts": 2730},
    "domains": [{"key": "us_politics", "label": "US Politics"}],
}
OPEN = {"as_of": "2026-12-09T06:38:21Z", "archive_as_of": "2026-12-08T07:00:45Z"}


def question(qid, y, market, archive, authors, *, after_release=False):
    return {
        "id": qid,
        "title": f"Question {qid}",
        "domain": "us_politics",
        "domain_label": "US politics",
        "y": y,
        "p_market": market,
        "p_archive": archive,
        "p_outcome_market": market if y else 1 - market,
        "p_outcome_archive": archive if y else 1 - archive,
        "n_authors": authors,
        "n_contributing_posts": authors * 2,
        "after_release": after_release,
    }


def group(label, n, market, archive, lo, hi):
    return {
        "label": label,
        "n": n,
        "market_mean_p_outcome": market,
        "archive_mean_p_outcome": archive,
        "archive_minus_market_p_outcome": archive - market,
        "archive_minus_market_p_outcome_lo": lo,
        "archive_minus_market_p_outcome_hi": hi,
    }


def checkpoint(label, clock, market, archive, n, median_days, **where):
    return {
        "label": label,
        "clock": clock,
        "n": n,
        "market_mean_p_outcome": market,
        "archive_mean_p_outcome": archive,
        "median_days_before": median_days,
        **where,
    }


def series(qid, domain, label, y, people):
    return {
        "id": qid,
        "title": f"Series {qid}",
        "domain": domain,
        "domain_label": label,
        "y": y,
        "after_release": False,
        "people": people,
        "week": 900,
        "market": [[0, 500], [1000, 900]],
        "tc": [[250, 500, 0]],
        "posts": [],
    }


RESULTS = {
    "headline": {"n": 110, "market_brier": 0.1074, "archive_brier": 0.2431},
    "post_release": {"n": 14},
    "synthesis": {
        "n": 110,
        "per_question": [
            question("a", 1, 0.9, 0.6, 2, after_release=True),
            question("b", 0, 0.7, 0.5, 0),
        ],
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
        "market": {"value": 0.5705, "lo": 0.4271, "hi": 0.6954},
        "archive": {"value": 0.0276, "lo": -0.0055, "hi": 0.0612},
        "difference": {"value": 0.5429, "lo": 0.3944, "hi": 0.6694},
    },
    "calibration": {
        "market": [{"lo": 0.0, "hi": 0.2, "n": 53, "mean_forecast": 0.08, "observed_rate": 0.075}],
        "archive": [],
    },
    "by_checkpoint": [
        checkpoint("25% life", "life", 0.643, 0.508, 102, 40.9, life_share=0.25),
        checkpoint("50% life", "life", 0.69, 0.506, 108, 29.8, life_share=0.5),
        checkpoint("90% life", "life", 0.769, 0.509, 110, 6.7, life_share=0.9),
        checkpoint("T-7d", "days", 0.761, 0.509, 110, 7.0, days=7.0),
    ],
    "timing": {
        "archive_first": 2,
        "archive_only": 1,
        "market_first": 3,
        "market_only": 90,
        "same_checkpoint": 2,
        "neither": 12,
        "n": 110,
        "threshold": 0.6,
    },
    "domains": {
        "us_politics": group("US politics", 45, 0.717, 0.505, -0.27, -0.15),
        "entertainment": group("Entertainment", 1, 0.745, 0.5, None, None),
    },
    "venues": {"polymarket": group("Polymarket", 100, 0.752, 0.511, -0.28, -0.19)},
    "series": [
        series("polymarket:1", "us_politics", "US politics", 1, 2),
        series("kalshi:A&B", "us_politics", "US politics", 0, 7),
        series("polymarket:3", "geopolitics", "Geopolitics", 0, 0),
    ],
}


def render(results=RESULTS, summary=SUMMARY, open_snapshot=OPEN):
    return render_study_overview(copy.deepcopy(results), summary, open_snapshot=open_snapshot)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))


def test_page_runs_from_the_life_chart_to_the_links():
    html = render()
    assert html.count("<h1") == 1
    assert re.search(r"<h1[^>]*>(.*?)</h1>", html)[1] == (
        "Did tweets point to outcomes earlier than prediction markets?"
    )
    order = [
        'id="study-life"',
        'id="study-grid"',
        'id="hero-rows"',
        'id="hero-scatter"',
        'class="so-release"',
        'id="study-groups"',
        'class="so-timeline"',
        'class="so-links"',
    ]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    body = text(html)
    assert "110 resolved questions · Polymarket" in body
    assert "A week before the outcome became clear" in body
    assert "By topic and venue" in body
    assert 'href="questions.html"' in html and 'href="method.html"' in html


def test_lede_reads_accuracy_over_the_market_life_and_which_source_was_earlier():
    body = text(render())
    assert (
        "Market prices came closer to what actually happened as each market's life went on: "
        "they put an average 64% on it at 25% of each market's life and 77% at 90%." in body
    )
    assert "The tweet consensus put 51% on it at every one of those points." in body
    assert (
        "It gave what happened 60% or more earlier than markets on 3 of the 110 questions; "
        "markets did so earlier on 93." in body
    )


def test_lede_names_a_range_when_the_tweet_consensus_moves():
    results = copy.deepcopy(RESULTS)
    results["by_checkpoint"][1]["archive_mean_p_outcome"] = 0.55
    assert "The tweet consensus put between 51% and 55%." in text(render(results))


def test_lede_falls_back_to_the_week_before_without_life_points():
    results = copy.deepcopy(RESULTS)
    results["by_checkpoint"] = [r for r in results["by_checkpoint"] if r["clock"] == "days"]
    html = render(results)
    assert 'id="study-life"' not in html
    assert (
        "A week before each outcome became clear, market prices put an average "
        "<strong>76%</strong> on what actually happened." in html
    )


def test_checkpoints_without_a_clock_field_are_read_from_their_labels():
    results = copy.deepcopy(RESULTS)
    for row in results["by_checkpoint"]:
        for key in ("clock", "life_share", "days"):
            row.pop(key, None)
    body = text(render(results))
    assert "they put an average 64% on it at 25% of each market's life and 77% at 90%." in body


def test_calibration_and_skill_charts_are_left_to_the_method_page():
    html = render()
    for gone in ("study-skill", "study-cal-market", "study-time", "Compared with always"):
        assert gone not in html
    assert "Markets ahead" not in html and "ahead by" not in HERO_JS


def test_method_details_stay_off_the_study_page():
    html = render()
    assert "After the scorer was released" not in html
    assert "<details" not in html
    assert "<table" not in html


def test_grid_groups_tiles_by_topic_and_links_each_question():
    html = render()
    groups = re.findall(
        r'<section class="so-group" style="--n:(\d+)"[^>]*><h3[^>]*>(.*?)</h3>', html
    )
    assert [(n, text(label)) for n, label in groups] == [
        ("2", "US politics 2"),
        ("1", "Geopolitics 1"),
    ]
    tiles = re.findall(r'<a class="so-tile" href="([^"]+)">', html)
    # The most discussed question in a topic comes first.
    assert tiles == [
        "questions.html?q=kalshi%3AA%26B",
        "questions.html?q=polymarket%3A1",
        "questions.html?q=polymarket%3A3",
    ]
    assert 'data-q="kalshi:A&amp;B"' in html
    assert "All 3 questions" in text(html)
    assert text(html).count("Resolved NO.") == 2
    # The annotated example is the most discussed question.
    assert re.search(r'id="study-key" data-q="([^"]+)"', html)[1] == "kalshi:A&amp;B"


def test_missing_series_leaves_the_grid_out():
    results = {k: v for k, v in RESULTS.items() if k != "series"}
    assert 'id="study-grid"' not in render(results)


def test_week_section_keeps_every_question_and_names_the_quiet_ones():
    body = text(render())
    assert (
        "Market prices put an average 76% on what actually happened. The tweet consensus put "
        "51%; on 34 questions, no post counted toward it, so it sat at 50%." in body
    )


def test_scatter_side_text_splits_closer_questions_by_posts():
    body = text(render())
    assert "The tweet consensus came closer on 16 of the 110 questions." in body
    assert "In all 16, the market leaned the wrong way." in body
    assert "5 of the 16 had no post counted and sat at 50%." in body


def test_release_bar_counts_comparison_dates_before_and_after_the_model():
    html = render()
    assert '<span class="so-bar-before" style="flex:96"><b>96</b> before' in html
    assert '<span class="so-bar-after" style="flex:14"><b>14</b> after</span>' in html
    assert (
        "The AI model that read the posts came out on October 14, 2026, after 96 of these 110 "
        "dates, so it may have known those outcomes. Rings in the chart above mark the 14 "
        "dates after its release." in text(html)
    )
    assert "after_release" in HERO_JS


def test_timeline_orders_the_study_dates_and_merges_same_day_events():
    html = render()
    items = re.findall(
        r'<li class="(is-start|is-end)" style="--at:([\d.]+)%;--lane:(\d)">(.*?)</li>', html
    )
    assert [text(body) for _, _, _, body in items] == [
        "October 14, 2026The AI model that read the posts came out",
        "November 22, 2026Last posts used for resolved questions",
        "December 8, 2026Last posts used for open questions",
        "December 9, 2026Study scoredPrices for open questions observed",
    ]
    assert items[0][:2] == ("is-start", "0.00") and items[-1][:2] == ("is-end", "100.00")
    # The last two days sit close together, so the later one drops to another lane.
    assert items[2][2] != items[3][2]


def test_timeline_without_the_open_snapshot_keeps_the_summary_dates():
    html = render(open_snapshot=None)
    assert "Last posts used for open questions" not in html
    assert "November 22, 2026" in text(html) and "Study scored" in text(html)


def test_groups_need_chance_on_what_happened_for_every_group():
    html = render()
    assert 'id="study-groups" data-intervals="1"' in html
    assert "Faded: fewer than 5 questions." in text(html)
    results = copy.deepcopy(RESULTS)
    del results["domains"]["us_politics"]["market_mean_p_outcome"]
    assert 'id="study-groups"' not in render(results)


def test_groups_without_intervals_say_so_to_the_script():
    results = copy.deepcopy(RESULTS)
    for block in ("domains", "venues"):
        for entry in results[block].values():
            entry["archive_minus_market_p_outcome_lo"] = None
            entry["archive_minus_market_p_outcome_hi"] = None
    assert 'id="study-groups" data-intervals=""' in render(results)


def test_empty_study_has_a_title_and_no_charts():
    html = render({}, {}, None)
    assert html.count("<h1") == 1
    assert "No question had both a market price and a tweet consensus" in html
    assert "so-chart" not in html and "so-timeline" not in html


def test_script_reads_the_embedded_study_data():
    assert 'document.getElementById("study-data")' in HERO_JS
    assert "JSON.parse(source.textContent)" in HERO_JS
    assert HERO_JS.rstrip().endswith("})();")
    hosts = ("study-life", "study-key", "study-grid", "hero-rows", "hero-scatter", "study-groups")
    for host in hosts:
        assert f'"{host}"' in HERO_JS


def test_questions_without_counted_posts_are_named_as_such():
    # Posts were often found and scored without counting, so "no posts" would be wrong.
    html = render()
    assert "no posts" not in html and "no posts" not in HERO_JS
    assert "no post counted" in html
    assert "where no post counted, all at 50%" in HERO_JS


@pytest.mark.parametrize("word", ["ahead", "beat", "wins", "race"])
def test_copy_avoids_race_framing(word):
    assert not re.search(rf"\b{word}\b", text(render()), re.IGNORECASE)


def test_css_uses_the_shared_tokens():
    assert ":root" not in OVERVIEW_CSS
    sizes = set(re.findall(r"font-size:\s*([^;]+);", OVERVIEW_CSS))
    assert sizes <= {f"var(--fs-{s})" for s in ("xs", "sm", "md", "lg", "xl", "2xl")}
    assert set(re.findall(r"font-weight:\s*(\d+)", OVERVIEW_CSS)) <= {"400", "600", "700"}
