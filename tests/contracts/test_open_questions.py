"""The open-market snapshot must distinguish quote time, archive evidence, and polarity."""

import re
from html.parser import HTMLParser

import pytest

from idea_markets.report.open_questions import render_open_questions


class ReadableSection(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.words = []
        self.links = []
        self.times = []
        self.ids = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a":
            self.links.append(fields.get("href"))
        if tag == "time":
            self.times.append(fields.get("datetime"))
        if "id" in fields:
            self.ids.append(fields["id"])

    def handle_data(self, data):
        self.words.append(data)

    @property
    def visible(self):
        return " ".join(" ".join(self.words).split())


@pytest.fixture
def snapshot():
    return {
        "as_of": "2026-12-09T06:00:00Z",
        "archive_as_of": "2026-12-08T07:00:45Z",
        "claims": [{
            "id": "launch", "title": "Will the launch happen?", "domain": "tech_startups",
            "yes_condition": "A public launch by the deadline.", "closes_at": "2027-01-01T00:00:00Z",
            "venues": [
                {"platform": "polymarket", "polarity": 1, "url": "https://polymarket.com/event/launch",
                 "quote": {"probability": 0.19, "observed_at": "2026-12-09T05:30:00Z",
                           "basis": "order_book_midpoint"}},
                {"platform": "kalshi", "polarity": -1, "url": "https://kalshi.com/markets/launch",
                 "quote": {"probability": 0.23, "observed_at": "2026-11-29T06:00:00Z",
                           "basis": "last_trade"}},
            ],
            "archive": {
                "status": "historical_estimate", "p_yes": 0.34, "n_authors": 3, "n_posts": 5,
                "n_sampled": 14, "as_of": "2026-12-08T07:00:45Z",
                "latest_post_at": "2026-12-01T15:20:00Z",
            },
        }],
    }


def test_quotes_share_yes_polarity_and_show_dates_and_sources(snapshot):
    view = ReadableSection(render_open_questions(snapshot))
    assert "open-questions" in view.ids
    assert "open-questions.json" in view.links
    assert all(venue["url"] in view.links for venue in snapshot["claims"][0]["venues"])
    for pct in (19, 77, 34):
        assert re.search(rf"\b{pct}(?:\.0+)?\s*%", view.visible)
    assert re.search(r"\b3\s+(accounts?|authors?)", view.visible, re.IGNORECASE)
    assert len(view.times) >= 4
    assert any("2026-12-09" in t for t in view.times if t)
    assert any("2026-12-01" in t for t in view.times if t)
    assert any(s in view.visible.lower() for s in ("stale", "older than", "days old", "days before"))


@pytest.mark.parametrize("status,authors", [
    ("historical_estimate", 0), ("unavailable", None),
    ("no_qualifying_evidence", 0), ("opened_after_archive", None), ("embargoed", 0),
])
def test_missing_evidence_never_shows_a_prior_forecast(snapshot, status, authors):
    claim = snapshot["claims"][0]
    claim["archive"].update(status=status, n_authors=authors, p_yes=0.53)
    claim["venues"][0].update(url="javascript:alert(1)")
    claim["venues"][1].update(url="https://kalshi.com@outside.invalid/launch")
    claim["title"] = '<iframe src="bad">Title & <claim>'
    out = render_open_questions(snapshot)
    view = ReadableSection(out)
    assert "53%" not in view.visible and "53.0%" not in view.visible
    assert "<iframe" not in out and "Title & <claim>" in view.visible
    assert not any(url and ("javascript:" in url or "outside.invalid" in url) for url in view.links)


def test_missing_snapshot_and_empty_snapshot_have_readable_empty_states():
    for snapshot in [None, {}, {"as_of": "2026-12-09T06:00:00Z", "claims": []}]:
        view = ReadableSection(render_open_questions(snapshot))
        assert "open-questions" in view.ids
        assert "question" in view.visible.lower() or "market" in view.visible.lower()
        assert "%" not in view.visible


def test_undated_and_future_quotes_stay_out_of_snapshot(snapshot):
    c = snapshot["claims"][0]
    for v, observed in zip(c["venues"], [None, "2026-12-10T00:00:00Z"], strict=True):
        v["quote"]["observed_at"] = observed
        v["history"] = [{"t": "2026-12-10T00:00:00Z", "p": 0.99}]
    c["archive"]["as_of"] = "2026-12-10T00:00:00Z"
    text = ReadableSection(render_open_questions(snapshot)).visible
    assert not re.search(r"\b(?:19|77|34|99)(?:\.0+)?%", text)
    assert "No quote" in text and "No estimate" in text


def test_reversed_book_spread_is_sorted_and_zero_percent_is_valid(snapshot):
    venue = snapshot["claims"][0]["venues"][1]
    venue["quote"].update(probability=1.0, bid=0.4, ask=0.6)
    text = ReadableSection(render_open_questions(snapshot)).visible
    assert re.search(r"\b0%\s+YES", text)
    assert re.search(r"YES bid 40(?:\.0+)?%, ask 60(?:\.0+)?%", text)


def test_every_reviewed_question_remains_visible(snapshot):
    original = snapshot["claims"][0]
    snapshot["claims"] = [{**original, "id": str(i), "title": f"Another example {i}?"}
                          for i in range(45)]
    html = render_open_questions(snapshot)
    view = ReadableSection(html)
    assert "Another example 44?" in view.visible
    assert html.count('<details class="oq-question">') == 45


def test_near_matches_follow_exact_and_show_rule_before_expanding(snapshot):
    exact = snapshot["claims"][0]
    near = {**exact, "id": "similar", "title": "Does approval happen?",
            "rule_difference": "A & B disagree about a temporary approval <extension>."}
    snapshot["near_matches"] = [near]
    html = render_open_questions(snapshot)
    assert html.index(exact["title"]) < html.index("Similar questions with different rules") < html.index(near["title"])
    summary = html[html.index(near["title"]):].split("</summary>", 1)[0]
    assert "temporary approval &lt;extension&gt;" in summary
    assert "Polymarket" in summary and "Kalshi" in summary
    assert "Qualifying posts supplied an estimate for 2 of 2 questions." in html
    assert html.count('class="oq-strip"') == 1
    snapshot["claims"] = []
    assert near["title"] in render_open_questions(snapshot)
