"""The page shell, the site writer, the Method page and the search audit pages."""

import json
import re
from html.parser import HTMLParser

import pytest

from idea_markets.report import shared_explorer, study_overview
from idea_markets.report.consensus import DEFAULT_PARAMS
from idea_markets.report.explorer import render_explorer_html
from idea_markets.report.method import _example, render_method
from idea_markets.report.pages import write_site
from idea_markets.report.search_matches import audit_filename, render_matches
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
        lambda results, summary: f"<h1>Study of {results['headline']['n']}</h1>",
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
    assert "jev-9.9.9" in view.visible and "January 2, 2027" in view.visible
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
    assert Page((tmp_path / "index.html").read_text()).title.startswith(
        "Prediction markets and the tweet consensus on 2 resolved questions"
    )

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
    assert "This is the earlier 70-question study." in view.visible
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
        "skill": {"baseline_brier": 0.25},
        "robustness": ROBUSTNESS,
    }


def test_method_page_lays_out_robustness_release_and_checks():
    html = render_method(_results(), SUMMARY, controls=CONTROLS)
    view = Page(html).visible
    assert html.count("<h1>") == 1
    for anchor in ("consensus", "robustness", "release", "checks", "data", "scorer"):
        assert f'id="{anchor}"' in html
    one = round(_example(1, DEFAULT_PARAMS) * 100)
    assert f"one person to {one}%" in view
    assert "halves every 30 days" in view and "“2 voices to move off 50%”" in view
    assert "between 50% and 51%" in view and "Markets gave it 76%" in view
    assert "The markets' Brier score is 0.107 in every row." in view
    chart = json.loads(re.search(r'id="method-data">(.*?)</script>', html, re.DOTALL)[1])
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
    checks = html[html.index('id="checks"') : html.index('id="data"')]
    assert checks.count("<svg") == 2 and "Passed" in checks and "Flagged" in checks
    assert "largest sum was 0.10, above the 0.05 tolerance" in checks
    assert "always saying 50% scores 0.25" in view and "jev-9.9.9" in view
    assert not re.search(r"archive estimate|\bTW\b|stance|canonical", view, re.IGNORECASE)


def test_method_page_without_reruns_or_checks_still_renders():
    results = {**_results(), "robustness": []}
    html = render_method(results, SUMMARY)
    assert "no reruns with other settings" in html
    assert 'id="method-data"' not in html and 'id="checks"' not in html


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
    assert "Will &lt;it&gt; happen?" in html and "Search audit" in view.visible
    assert view.current == (["questions.html"] if current else [])
    assert ("See it in the earlier study" in view.visible) is current
    assert "2 of 8 matches by the cutoff were scored (25%)." in view.visible
    assert 'role="img" aria-label="2 of 8 matches by the cutoff were scored (25%)."' in html
    assert "Counted in the tweet consensus at the comparison date" in view.visible
    assert "@someone" in view.visible and "Community Archive / Prediction markets" in view.visible
    assert audit_filename("kalshi:ABC").startswith("search-")
    assert "./?claim=" not in html and "Return to the claim" not in html
