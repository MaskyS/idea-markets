"""The page shell, the site writer, the Method page and the search audit pages."""

import json
import re
from html.parser import HTMLParser

import pytest

from idea_markets.report import shared_explorer, study_overview
from idea_markets.report.consensus import DEFAULT_PARAMS
from idea_markets.report.explorer import render_explorer_html
from idea_markets.report.method import METHOD_JS, _ceiling, _example, render_method
from idea_markets.report.pages import write_site
from idea_markets.report.search_matches import audit_filename, clean_title, render_matches
from idea_markets.report.site_shell import SHELL_CSS, page
from idea_markets.report.study_results import with_study_results
from idea_markets.report.tokens import TOKENS_CSS

SUMMARY = {
    "jev_model": "jev-9.9.9",
    "jev_release_utc": "2027-01-02T00:00:00Z",
    "archive_cutoff_utc": "2027-02-01T00:00:00Z",
    "corpus_stats": {"accounts": 12, "total_tweets": 3_400_000},
    "cohort_mode": "reviewed_shared",
    "max_tweets_per_claim": 28,
    "bin_width_days": 30,
}


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links, self.current, self.words, self.title = [], [], [], ""
        self._in_title = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a":
            self.links.append(fields.get("href"))
            if fields.get("aria-current") == "page":
                self.current.append(fields.get("href"))
        self._in_title = tag == "title"

    def handle_endtag(self, tag):
        self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        self.words.append(data)

    @property
    def visible(self):
        return " ".join(" ".join(self.words).split())


def _claims(prices):
    claims = []
    for i, price in enumerate(prices):
        checkpoint = {
            "t": "2027-04-15T00:00:00Z",
            "label": "T-7d",
            "p_market": price,
            "p_tw_noecho": 0.6,
            "n_authors": 1,
            "clean": i == 0,
            "venue_p": {},
            "tweets": [],
        }
        claims.append(
            {
                "id": f"polymarket:{i}",
                "title": f"Question {i}?",
                "domain": "test",
                "y": 1,
                "venues": [],
                "tweets": [],
                "headline": checkpoint,
                "checkpoints": [checkpoint],
            }
        )
    return claims


@pytest.fixture
def public():
    return with_study_results(
        {"summary": dict(SUMMARY), "claims": _claims([0.9, 0.8]), "controls": []}
    )


@pytest.fixture
def stubs(monkeypatch):
    monkeypatch.setattr(
        shared_explorer,
        "render_questions_parts",
        lambda payload: {
            "html": "<h1>Questions</h1>",
            "css": ".q{}",
            "js": "void 0;",
            "data_json": json.dumps(
                {"claims": [c["id"] for c in payload["claims"]], "text": "</script>"}
            ),
        },
        raising=False,
    )
    monkeypatch.setattr(
        study_overview,
        "render_study_overview",
        lambda results, summary, **_: f"<h1>Study of {results['headline']['n']}</h1>",
    )
    monkeypatch.setattr(study_overview, "OVERVIEW_CSS", ".so{}")
    monkeypatch.setattr(study_overview, "HERO_JS", "void DATA;")


# ---------------------------------------------------------------- shell


def test_shell_puts_tokens_first_and_marks_the_current_page():
    html = page(
        title="A <title>",
        description='Says "hello"',
        body="<p>Body</p>",
        css=".mine{}",
        active="method",
        breadcrumb=[("Questions", "questions.html"), ("Q & A", "q.html"), ("Audit", None)],
        data_scripts={"payload": {"text": "</script><b>"}},
        scorer=SUMMARY,
    )
    style = html[html.index("<style>") : html.index("</style>")]
    assert style.index(TOKENS_CSS[:40]) < style.index(SHELL_CSS[:40]) < style.index(".mine{}")
    view = Page(html)
    assert view.title == "A <title> · Community Archive"
    assert 'content="Says &quot;hello&quot;"' in html
    assert "Community Archive / Prediction markets" in view.visible
    for href in ("index.html", "questions.html", "open.html", "method.html", "explorer_data.json"):
        assert href in view.links
    assert view.current == ["method.html"]
    crumbs = html[html.index('class="site-crumbs"') :]
    assert '<li aria-current="page">Audit</li>' in crumbs and "Q &amp; A" in crumbs
    assert "Posts read by the AI model jev-9.9.9 (released January 2, 2027)" in view.visible
    assert "About the model" in view.visible and "pinned" not in view.visible
    payload = re.search(r'id="payload">(.*?)</script>', html, re.DOTALL)[1]
    assert json.loads(payload) == {"text": "</script><b>"}
    assert "vendor/plot.umd.min.js" not in html
    assert "vendor/plot.umd.min.js" in page(title="t", description="d", body="", charts=True)


# ---------------------------------------------------------------- site


def test_write_site_writes_every_page_with_nav_and_calm_titles(tmp_path, public, stubs):
    snapshot = {"as_of": "2027-05-01T00:00:00Z", "claims": []}
    previous = render_explorer_html({"summary": {}, "claims": [], "controls": []})
    written = write_site(tmp_path, public, snapshot, previous_study=previous, n_previous=70)
    expected = {
        "index.html",
        "questions.html",
        "open.html",
        "method.html",
        "previous-study.html",
        "explorer_data.json",
        "open-questions.json",
    }
    assert set(written) == expected
    assert {p.name for p in tmp_path.iterdir()} >= expected
    current = {
        "index.html": "index.html",
        "questions.html": "questions.html",
        "open.html": "open.html",
        "method.html": "method.html",
    }
    for name, href in current.items():
        view = Page((tmp_path / name).read_text())
        assert view.current == [href], name
        assert "method.html" in view.links and "explorer_data.json" in view.links
        assert view.title.endswith("· Community Archive")
        assert not re.search(r"earlier or more accurate|\bTwitter\b", view.title, re.IGNORECASE)
    # The Study page's browser title repeats its h1.
    assert Page((tmp_path / "index.html").read_text()).title == "Study of 2 · Community Archive"

    index = (tmp_path / "index.html").read_text()
    data = json.loads(re.search(r'id="study-data">(.*?)</script>', index, re.DOTALL)[1])
    assert data == {"study_results": public["study_results"], "summary": public["summary"]}
    assert index.index('id="study-data"') < index.index("window.DATA") < index.index("void DATA;")
    head = index[: index.index("</head>")]
    assert '"questions": "questions.html"' in head and "polymarket:1" in head

    questions = (tmp_path / "questions.html").read_text()
    embedded = re.search(r'id="questions-data">(.*?)</script>', questions, re.DOTALL)[1]
    assert json.loads(embedded)["text"] == "</script>"
    assert questions.index("vendor/plot.umd.min.js") < questions.index("void 0;")

    assert (
        json.loads((tmp_path / "explorer_data.json").read_text())["study_results"]
        == public["study_results"]
    )
    assert json.loads((tmp_path / "open-questions.json").read_text()) == snapshot


def test_previous_study_gets_the_shell_and_a_banner(tmp_path, public, stubs):
    previous = render_explorer_html({"summary": {}, "claims": [], "controls": []})
    write_site(tmp_path, public, None, previous_study=previous, n_previous=70)
    html = (tmp_path / "previous-study.html").read_text()
    view = Page(html)
    assert (
        "This is the earlier 70-question study, kept as published, in its original design."
        in view.visible
    )
    assert "The current study covers 2 questions" in view.visible and "index.html" in view.links
    assert "earlier or more accurate" not in view.title.lower()
    h1 = re.search(r"<h1>(.*?)</h1>", html)[1]
    assert h1 == "Earlier study: tweets and prediction markets on 70 resolved questions"
    assert 'href="https://maskys.github.io/idea-markets/previous-study.html"' in html
    assert html.index(":root, .site-chrome {") < html.index("<style>\n  @font-face")


# ---------------------------------------------------------------- method

ROBUSTNESS = [
    {
        "kind": "preset",
        "setting": "frozen",
        "label": "Cautious (default)",
        "params": dict(DEFAULT_PARAMS),
        "n": 110,
        "archive_brier": 0.2431,
        "archive_skill": 0.0276,
        "market_brier": 0.1074,
        "archive_closer": 16,
        "market_closer": 94,
        "archive_mean_p_outcome": 0.509,
    },
    {
        "kind": "preset",
        "setting": "moderate",
        "label": "Balanced",
        "params": {**DEFAULT_PARAMS, "k0": 1.0, "tierMode": "all", "minRel": 0.0},
        "n": 110,
        "archive_brier": 0.2407,
        "archive_skill": 0.037,
        "market_brier": 0.1074,
        "archive_closer": 17,
        "market_closer": 93,
        "archive_mean_p_outcome": 0.514,
    },
    {
        "kind": "grid",
        "setting": "grid-k0-10-hl-7",
        "label": "10 voices to move off 50%, 7-day memory",
        "params": {**DEFAULT_PARAMS, "k0": 10.0, "halfLifeDays": 7.0},
        "n": 110,
        "archive_brier": 0.2471,
        "archive_skill": 0.012,
        "market_brier": 0.1074,
        "archive_closer": 16,
        "market_closer": 94,
        "archive_mean_p_outcome": 0.503,
    },
]
CONTROLS = [
    {
        "control_name": "physical_truncation",
        "passed": True,
        "observed_value": 1.0,
        "threshold_desc": "identical serialized SignalPoint after removing at least one future row",
    },
    {
        "control_name": "negation_flip",
        "passed": False,
        "observed_value": 0.0975,
        "threshold_desc": "absolute direction sum <= 0.05",
        "details": {"n": 3},
    },
]


def _results():
    return {
        "headline": {
            "n": 110,
            "archive_closer": 16,
            "market_closer": 94,
            "archive_correct": 42,
            "market_correct": 94,
            "no_signal": 34,
            "archive_brier": 0.2431,
            "market_brier": 0.1074,
        },
        "post_release": {
            "n": 14,
            "archive_closer": 3,
            "market_closer": 11,
            "archive_correct": 5,
            "market_correct": 11,
            "no_signal": 3,
            "archive_brier": 0.2579,
            "market_brier": 0.1998,
        },
        "synthesis": {"n": 110, "mean_p_outcome": {"market": 0.761, "archive": 0.509}},
        "skill": {
            "baseline_brier": 0.25,
            "market": {"value": 0.570, "lo": 0.427, "hi": 0.695},
            "archive": {"value": 0.028, "lo": -0.006, "hi": 0.061},
            "difference": {"value": 0.543, "lo": 0.394, "hi": 0.669},
        },
        "calibration": {
            "market": [
                {"lo": 0.0, "hi": 0.2, "n": 53, "mean_forecast": 0.08, "observed_rate": 0.075},
                {"lo": 0.8, "hi": 1.0, "n": 0, "mean_forecast": None, "observed_rate": None},
            ],
            "archive": [
                {"lo": 0.4, "hi": 0.6, "n": 100, "mean_forecast": 0.496, "observed_rate": 0.33},
            ],
        },
        "robustness": ROBUSTNESS,
    }


OPEN = {
    "as_of": "2026-12-09T06:38:21Z",
    "archive_as_of": "2026-12-08T07:00:45Z",
    "archive_run": {
        "model": "jev-1.14.0",
        "window_days": 90,
        "embargo_seconds": 3600,
        "sample_limit": 96,
        "prior_probability": 0.5,
        "prior_weight": 5.0,
    },
    "claims": [
        {
            "venues": [
                {"platform": "polymarket", "quote": {"basis": "bid–ask midpoint"}},
                {"platform": "manifold", "quote": {"basis": "probability"}},
            ]
        }
    ],
}


def _method_data(html):
    return json.loads(re.search(r'id="method-data">(.*?)</script>', html, re.DOTALL)[1])


def test_method_page_lays_out_robustness_release_and_checks():
    html = render_method(_results(), SUMMARY, controls=CONTROLS)
    view = Page(html).visible
    assert html.count("<h1>") == 1
    for anchor in (
        "consensus",
        "settings",
        "week-before",
        "accuracy",
        "calibration",
        "skill",
        "robustness",
        "release",
        "checks",
        "data",
        "scorer",
    ):
        assert f'id="{anchor}"' in html, anchor
    # Step titles name their settings in straight quotes.
    assert 'Setting "2 voices to move off 50%"' in view and 'Setting "30-day memory"' in view
    assert "“" not in view and "”" not in view
    assert "halves every 30 days" in view
    assert "50% to 51% on average" in view and "Markets gave it 76%" in view
    assert "The markets' Brier score is 0.107 in every row." in view
    chart = _method_data(html)
    assert [g["title"] for g in chart["groups"]] == ["Preset settings", "Voices × memory"]
    assert chart["groups"][0]["rows"][0] == {
        "label": "Published settings",
        "published": True,
        "p": 0.509,
    }
    assert chart["market"] == 0.761
    assert html.count('class="is-published"') == 1
    assert "1 voice to move off 50%, replies without context included, no relevance floor" in view
    release = html[html.index('id="release"') : html.index('id="checks"')]
    assert "All 110 questions" in release and "After the release (14 questions)" in release
    assert "16 of 110" in release and "3 of 14" in release and "0.258" in release
    assert "With 14 questions, the later group is small." in release
    rows = {r["label"]: r for r in chart["release"]["rows"]}
    assert rows["Tweet consensus closer"]["all"] == 16 / 110
    assert rows["Tweet consensus closer"]["after"] == 3 / 14
    assert rows["No post counted"]["after_text"] == "3 of 14"
    checks = html[html.index('id="checks"') : html.index('id="data"')]
    assert checks.count('class="mt-icon"') == 2 and "Passed" in checks and "Flagged" in checks
    assert "largest sum was 0.10; we allow 0.05." in checks and "0.05 allowed" in checks
    assert "always saying 50% scores 0.25" in view and "jev-9.9.9" in view
    assert not re.search(r"archive estimate|\bTW\b|stance|canonical|pinned", view, re.IGNORECASE)


def test_method_charts_come_from_the_pipeline_and_the_consensus_port():
    html = render_method(_results(), SUMMARY, controls=CONTROLS)
    data = _method_data(html)
    # People against the consensus: the published pooling rule, not typed-in numbers.
    assert [v["n"] for v in data["voices"]] == list(range(11))
    for v in data["voices"]:
        assert v["p"] == round(_example(v["n"], DEFAULT_PARAMS), 4)
    assert data["voices"][0]["p"] == 0.5 and data["voices_marked"] == [1, 2, 10]
    assert data["ceiling"] == round(_ceiling(DEFAULT_PARAMS), 4)
    # Moved from the Study page: calibration bins (empty ones dropped) and the skill scores.
    assert [b["n"] for b in data["calibration"]["market"]] == [53]
    assert data["skill"]["market"] == {"value": 0.570, "lo": 0.427, "hi": 0.695}
    assert "Gap between them: 54 points (95% interval 39 to 67)." in Page(html).visible
    # The comparison-date illustration enters the band and stays there on its clear date.
    week = data["week"]
    assert week["compare"] == week["clear"] - 7
    after = [p["p"] for p in week["series"] if p["d"] >= week["clear"]]
    before = [p["p"] for p in week["series"] if p["d"] < week["clear"]]
    assert min(after) >= week["hi"] and before[-1] < week["hi"]


def test_method_sampling_reads_the_summary_and_the_open_snapshot():
    bare = {"jev_model": "jev-9.9.9"}
    view = Page(render_method(_results(), bare)).visible
    assert not re.search(r"\b28 posts|up to 28", view) and "takes up to" not in view
    assert "Search by meaning" not in view and "Weekly scored dates" not in view

    rerun = {
        **SUMMARY,
        "budget_mode": "ceiling",
        "window_ceiling": 200,
        "semantic_search": True,
        "semantic_window_days": 90,
        "relevance_gate": True,
        "gate_backend": "jev",
        "weekly_dates": True,
        "election_candidates": True,
        "directional_overflow": True,
        "supplemental_subjects": True,
        "confirm_forecasts": True,
        "election_contest": True,
    }
    html = render_method(_results(), rerun, controls=CONTROLS, open_snapshot=OPEN)
    view = Page(html).visible
    assert (
        "reads every matching post in each 30-day window of the year before, up to 200 per window"
        in view
    )
    assert "takes up to 28" not in view
    assert "finds posts close in meaning from the 90 days before" in view
    assert "the same model answers one yes-or-no question about each post" in view
    assert "scores every week from the market's opening" in view
    assert "Election questions get an extra search" in view and "clearly back a side" in view
    assert "confirms that a post is its author's own forecast" in view
    settings = Page(html[html.index('id="settings"') : html.index('id="week-before"')]).visible
    for words in (
        "Weight of the 50% start 2 voices 5 voices",
        "Posts read every match, up to 200 per window up to 96 per question",
        "Posts searched 30-day windows across the year before each scored date the 90 days before",
        "Search by meaning on, the 90 days before",
        "Relevance check before reading on, a yes-or-no question to the same model",
        "Posts available through February 1, 2027 December 8, 2026",
        "heavier weight at 50%",
    ):
        assert words in settings, words
    data = Page(html[html.index('id="data"') :]).visible
    assert "Polymarket's price is the midpoint of the best bid and ask" in data
    assert "Manifold's price is the chance it shows" in data
    dates = re.findall(r'<li><time datetime="([\d-]+)">', html)
    assert dates == sorted(dates) and "2026-12-08" in dates and "2027-01-02" in dates


def test_method_page_without_reruns_or_checks_still_renders():
    results = {**_results(), "robustness": []}
    html = render_method(results, SUMMARY)
    assert "no reruns with other settings" in html
    assert 'id="mt-robust-chart"' not in html and 'id="checks"' not in html
    assert "groups" not in _method_data(html)
    bare = render_method({}, {})
    assert 'id="accuracy"' not in bare and 'id="release"' not in bare
    assert _method_data(bare)["voices"]


def test_method_notes_reruns_missing_posts_that_are_no_longer_public():
    view = Page(render_method(_results(), SUMMARY)).visible
    assert "no longer public" not in view
    rows = [{**r, "incomplete_questions": 0 if r["setting"] == "frozen" else 3} for r in ROBUSTNESS]
    html = render_method({**_results(), "robustness": rows}, SUMMARY)
    section = Page(html[html.index('id="robustness"') : html.index('id="release"')]).visible
    assert (
        "For 3 of the 110 questions, some posts the study read are no longer public. Reruns "
        "under other settings go without them; the published settings keep the study's own "
        "figures."
    ) in section
    # The published row is unchanged: the pipeline gives it the frozen scores.
    assert _method_data(html)["groups"][0]["rows"][0] == {
        "label": "Published settings",
        "published": True,
        "p": 0.509,
    }


def test_method_draws_only_the_calibration_bands_the_pipeline_supplies():
    calibration = {
        "market": [
            {
                "lo": 0.8,
                "hi": 1.0,
                "n": 500,
                "mean_forecast": 0.9,
                "observed_rate": 0.89,
                "band_lo": 0.878,
                "band_hi": 0.922,
            }
        ],
        "archive": [],
    }
    html = render_method({**_results(), "calibration": calibration}, SUMMARY)
    (b,) = _method_data(html)["calibration"]["market"]
    assert (b["band_lo"], b["band_hi"]) == (0.878, 0.922)
    # No band is computed in the browser.
    assert "calibratedBand" not in METHOD_JS and "Math.pow" not in METHOD_JS
    view = Page(html).visible
    assert "if the questions in a group were independent and each resolved YES at the group's average chance" in view  # fmt: skip


def test_method_settings_show_the_open_scorer_confirms_own_forecasts():
    def confirm_row(summary, snapshot):
        html = render_method(_results(), summary, open_snapshot=snapshot)
        settings = Page(html[html.index('id="settings"') : html.index('id="week-before"')]).visible
        match = re.search(r"Check that a post is its author's own forecast (\S+) (\S+)", settings)
        return match and match.groups()

    run = {**OPEN["archive_run"], "policy": "explorer-direct-forecasts-v5"}
    assert confirm_row({**SUMMARY, "confirm_forecasts": True}, {**OPEN, "archive_run": run}) == (
        "on",
        "on",
    )
    # The study's summary doesn't record the check here; the open run's policy still does.
    assert confirm_row(SUMMARY, {**OPEN, "archive_run": run}) == ("–", "on")
    # An open run without a direct-forecast policy says nothing about the check.
    assert confirm_row({**SUMMARY, "confirm_forecasts": True}, OPEN) == ("on", "–")


def test_method_copy_states_the_staleness_and_freshness_rules():
    view = Page(render_method(_results(), SUMMARY)).visible
    # The evidence weight halves with the newest post's age, not the consensus itself.
    assert (
        "When even the newest post is old, the posts together count as fewer voices: their "
        "combined weight halves every 180 days after that post, so the consensus moves less far "
        "from 50%."
    ) in view
    # A price is fresh after a substantive update (venues/base.py `as_of_price`).
    assert (
        "A venue's price counts only if it changed in the 7 days before the date scored; on "
        "Kalshi, a trade or a new bid or ask also counts."
    ) in view


# ---------------------------------------------------------------- audit pages


def _audit_claim(claim_id):
    record = {
        "tweet_id": "101",
        "account_id": "7",
        "created_at": "2024-03-01T10:00:00",
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    }
    window = {
        "start": "2024-01-01T00:00:00",
        "cutoff": "2024-06-01T12:00:00",
        "close": "2024-07-01T00:00:00",
        "before": {"matches": 8, "scored": 2, "sample": [record]},
        "after": {"matches": 3, "scored": 0, "sample": []},
    }
    return {
        "id": claim_id,
        "title": "Will <it> happen?",
        "tweets": [{"tweet_id": "101"}],
        "headline": {"contributing_ids": ["101"]},
        "retrieval": {},
        "search_audit": window,
    }


@pytest.mark.parametrize(
    ("current", "back", "root"),
    [
        (True, "questions.html?q=kalshi%3AABC", "questions.html"),
        (False, "previous-study.html?claim=kalshi%3AABC", "previous-study.html"),
    ],
)
def test_audit_pages_lead_back_to_their_question(current, back, root):
    claim = _audit_claim("kalshi:ABC")
    ids = {"kalshi:ABC"} if current else {"other"}
    html = render_matches(
        claim, {"101": ("7", "")}, {"7": "someone"}, {"7"}, current_ids=ids, scorer=SUMMARY
    )
    view = Page(html)
    crumbs = re.findall(r'<li><a href="([^"]+)">', html[html.index('class="site-crumbs"') :])
    assert crumbs == [root, back.replace("&", "&amp;")]
    assert "Will &lt;it&gt; happen?" in html and "Posts the search found" in view.visible
    assert view.current == (["questions.html"] if current else [])
    assert ("See it in the earlier study" in view.visible) is current
    assert ("This search ran for the earlier study." in view.visible) is current
    # One bar for the matches and a date strip for the window, labelled directly.
    for words in ("2 scored", "6 not scored", "3 after the comparison date", "comparison date"):
        assert words in view.visible, words
    assert "8 posts matched by the comparison date, 2 of them scored" in view.visible
    assert 'style="flex-basis:18.182%"' in html  # 2 of the 11 matches
    assert "January 1, 2024" in view.visible and "July 1, 2024" in view.visible
    assert "cutoff" not in view.visible.lower()
    assert "Counted in the tweet consensus at the comparison date" in view.visible
    assert "@someone" in view.visible and "Community Archive / Prediction markets" in view.visible
    assert audit_filename("kalshi:ABC").startswith("search-")
    assert "./?claim=" not in html and "Return to the claim" not in html


def test_audit_titles_drop_trailing_topic_tags():
    assert clean_title("Will TikTok be banned by December 31, 2024? (Bans)") == (
        "Will TikTok be banned by December 31, 2024?"
    )
    assert clean_title("Will (it) happen by 2027?") == "Will (it) happen by 2027?"
    claim = _audit_claim("kalshi:TIK")
    claim["title"] = "Will it be banned? (Bans)"
    html = render_matches(claim, {"101": ("7", "")}, {}, {"7"}, current_ids={"kalshi:TIK"})
    assert "(Bans)" not in html and "<h1>Will it be banned?</h1>" in html
