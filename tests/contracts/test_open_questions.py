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
        "claims": [
            {
                "id": "launch",
                "title": "Will the launch happen?",
                "domain": "tech_startups",
                "yes_condition": "A public launch by the deadline.",
                "closes_at": "2027-01-01T00:00:00Z",
                "venues": [
                    {
                        "platform": "polymarket",
                        "polarity": 1,
                        "url": "https://polymarket.com/event/launch",
                        "quote": {
                            "probability": 0.19,
                            "observed_at": "2026-12-09T05:30:00Z",
                            "basis": "order_book_midpoint",
                        },
                    },
                    {
                        "platform": "kalshi",
                        "polarity": -1,
                        "url": "https://kalshi.com/markets/launch",
                        "quote": {
                            "probability": 0.23,
                            "observed_at": "2026-11-29T06:00:00Z",
                            "basis": "last_trade",
                        },
                    },
                ],
                "archive": {
                    "status": "historical_estimate",
                    "p_yes": 0.34,
                    "n_authors": 3,
                    "n_posts": 5,
                    "n_sampled": 14,
                    "as_of": "2026-12-08T07:00:45Z",
                    "latest_post_at": "2026-12-01T15:20:00Z",
                },
            }
        ],
    }


def test_quotes_share_yes_polarity_and_show_dates_and_sources(snapshot):
    view = ReadableSection(render_open_questions(snapshot))
    assert "open-questions" in view.ids
    assert "open-questions.json" in view.links
    assert all(venue["url"] in view.links for venue in snapshot["claims"][0]["venues"])
    for pct in (19, 77, 34):
        assert re.search(rf"\b{pct}(?:\.0+)?\s*%", view.visible)
    assert re.search(r"\b3\s+people\b", view.visible) and "account" not in view.visible
    assert len(view.times) >= 4
    assert any("2026-12-09" in t for t in view.times if t)
    assert any("2026-12-01" in t for t in view.times if t)
    assert any(
        s in view.visible.lower() for s in ("stale", "older than", "days old", "days before")
    )


@pytest.mark.parametrize(
    "status,authors",
    [
        ("historical_estimate", 0),
        ("unavailable", None),
        ("no_qualifying_evidence", 0),
        ("opened_after_archive", None),
        ("embargoed", 0),
    ],
)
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
    assert "No quote" in text and "No tweet consensus" in text


def test_reversed_book_spread_is_sorted_and_zero_percent_is_valid(snapshot):
    venue = snapshot["claims"][0]["venues"][1]
    venue["quote"].update(probability=1.0, bid=0.4, ask=0.6)
    text = ReadableSection(render_open_questions(snapshot)).visible
    assert re.search(r"\b0%\s+YES", text)
    assert re.search(r"YES bid 40(?:\.0+)?%, ask 60(?:\.0+)?%", text)


def test_every_reviewed_question_remains_visible(snapshot):
    original = snapshot["claims"][0]
    snapshot["claims"] = [
        {**original, "id": str(i), "title": f"Another example {i}?"} for i in range(45)
    ]
    html = render_open_questions(snapshot)
    view = ReadableSection(html)
    assert "Another example 44?" in view.visible
    assert html.count('<details class="oq-question">') == 45


def test_near_matches_follow_exact_and_show_rule_before_expanding(snapshot):
    exact = snapshot["claims"][0]
    near = {
        **exact,
        "id": "similar",
        "title": "Does approval happen?",
        "rule_difference": "A & B disagree about a temporary approval <extension>.",
    }
    snapshot["near_matches"] = [near]
    html = render_open_questions(snapshot)
    assert (
        html.index(exact["title"])
        < html.index("Similar questions with different rules")
        < html.index(near["title"])
    )
    summary = html[html.index(near["title"]) :].split("</summary>", 1)[0]
    assert "temporary approval &lt;extension&gt;" in summary
    assert "Polymarket" in summary and "Kalshi" in summary
    assert "Posts gave a tweet consensus for 2 of them." in html
    assert "Rules differ." not in html
    snapshot["claims"] = []
    assert near["title"] in render_open_questions(snapshot)


def _without_consensus(claim, i):
    return {
        **claim,
        "id": f"quiet-{i}",
        "title": f"Quiet question {i}?",
        "archive": {
            "status": "no_qualifying_evidence",
            "n_authors": 0,
            "n_posts": 0,
            "n_sampled": 4,
            "as_of": "2026-12-08T07:00:45Z",
        },
    }


def test_consensus_first_and_the_rest_behind_one_count_line(snapshot):
    estimated = snapshot["claims"][0]
    snapshot["claims"] = [
        _without_consensus(estimated, 1),
        estimated,
        _without_consensus(estimated, 2),
    ]
    html = render_open_questions(snapshot)
    assert html.count('<details class="oq-more">') == 1
    more = html.index('<details class="oq-more">')
    assert html.index(estimated["title"]) < more
    assert "2 more questions have no tweet consensus yet" in html
    assert more < html.index("Quiet question 1?") < html.index("Quiet question 2?")
    assert "Posts gave a tweet consensus for 1 of them." in html


def test_same_rules_come_first_and_coverage_orders_each_group(snapshot):
    estimated = snapshot["claims"][0]
    near = {**estimated, "id": "similar", "title": "Does approval happen?", "rule_difference": "x"}
    snapshot["claims"] = [
        _without_consensus(estimated, 1),
        estimated,
        _without_consensus(estimated, 2),
    ]
    snapshot["near_matches"] = [_without_consensus(near, 3), near]
    html = render_open_questions(snapshot)
    order = [
        estimated["title"],
        "2 more questions have no tweet consensus yet",
        "Quiet question 1?",
        "Quiet question 2?",
        "Similar questions with different rules",
        near["title"],
        "1 more question has no tweet consensus yet",
        "Quiet question 3?",
    ]
    assert [html.index(s) for s in order] == sorted(html.index(s) for s in order)
    # Each group keeps its own disclosure; the same-rules one closes before the next group.
    same = html[html.index('<details class="oq-more">') :].split(
        "Similar questions with different rules", 1
    )[0]
    assert "Quiet question 2?" in same and near["title"] not in same
    assert html.count('<details class="oq-more">') == 2

    # With no consensus among them, questions with the same rules stay open, ahead of the
    # similar ones that have one.
    snapshot["claims"] = [_without_consensus(estimated, 1)]
    html = render_open_questions(snapshot)
    assert html.count('<details class="oq-more">') == 1
    assert html.index("Quiet question 1?") < html.index('<details class="oq-more">')
    assert html.index("Quiet question 1?") < html.index(near["title"])


def test_every_question_shows_openly_when_none_has_a_consensus(snapshot):
    snapshot["claims"] = [_without_consensus(snapshot["claims"][0], i) for i in range(3)]
    html = render_open_questions(snapshot)
    assert '<details class="oq-more">' not in html
    assert "No question has a tweet consensus yet." in html
    assert html.count('<details class="oq-question">') == 3


def test_fixed_venue_columns_and_whole_percents(snapshot):
    claim = snapshot["claims"][0]
    claim["venues"] = [
        {
            "platform": "manifold",
            "polarity": 1,
            "url": "https://manifold.markets/x/launch",
            "quote": {
                "probability": 0.0362,
                "observed_at": "2026-12-09T05:00:00Z",
                "basis": "amm probability",
            },
        },
        {
            "platform": "polymarket",
            "polarity": 1,
            "url": "https://polymarket.com/event/launch",
            "quote": {"probability": 0.055, "observed_at": "2026-12-09T05:30:00Z"},
        },
    ]
    claim["archive"]["p_yes"] = 0.47585
    html = render_open_questions(snapshot)
    header = html[html.index('class="oq-cols"') :]
    assert (
        header.index("Polymarket")
        < header.index("Kalshi")
        < header.index("Manifold")
        < header.index("Tweet consensus")
    )
    summary = html[html.index('<details class="oq-question">') :].split("</summary>", 1)[0]
    cells = re.findall(
        r'<span class="oq-cell"><span class="oq-sr">(\w+): </span>(.*?)</span>(?=<span class="oq-cell)',
        summary,
    )
    assert [name for name, _ in cells] == ["Polymarket", "Kalshi", "Manifold"]
    assert (
        cells[0][1].startswith("6%")
        and "not listed" in cells[1][1]
        and cells[2][1].startswith("4%")
    )
    view = ReadableSection(html).visible
    assert "48%" in view and "47.6" not in view and "5.5%" not in view and "3.6%" not in view
    assert re.search(r"48%\s*3 people", view)
    assert 'class="oq-title"' in summary


def test_tiny_prices_never_round_to_a_false_zero(snapshot):
    snapshot["claims"][0]["venues"][0]["quote"]["probability"] = 0.003
    assert "&lt;1%" in render_open_questions(snapshot)


def test_snapshot_settings_show_as_a_labelled_row_linking_to_method(snapshot):
    snapshot["archive_run"] = {
        "model": "jev-1.14.0",
        "window_days": 90,
        "embargo_seconds": 3600,
        "sample_limit": 96,
        "prior_probability": 0.5,
        "prior_weight": 5.0,
        "policy": "explorer-direct-forecasts-v5",
    }
    html = render_open_questions(snapshot)
    spec = html[html.index('class="oq-spec"') : html.index('class="oq-board"')]
    view = ReadableSection(spec).visible
    for words in (
        "50%, weighted as 5 voices",
        "Posts counted own forecasts only",
        "the 90 days before",
        "up to 96 per question",
        "1 hour old",
        "jev-1.14.0",
    ):
        assert words in view, words
    assert "method.html#settings" in ReadableSection(spec).links
    assert "as if 5 people" not in html


def test_open_consensus_note_uses_the_snapshot_run_and_labels_the_study_link(snapshot):
    snapshot["archive_run"] = {
        "prior_probability": 0.5,
        "prior_weight": 3.0,
        "policy": "explorer-direct-forecasts-v5",
    }
    html = render_open_questions(snapshot)
    note = html[html.index('id="oq-consensus"') :].split("</p>", 1)[0]
    view = ReadableSection(note).visible
    assert "counts only if a second check confirms it is the author's own forecast" in view
    assert "starts at 50%, weighted as 3 voices" in view and "5 voices" not in view
    # The Method page's recipe is the study's, and the link says so.
    assert "How the study builds its tweet consensus" in view
    assert "method.html#consensus" in ReadableSection(note).links
    assert "How the tweet consensus is built" not in html

    # Without a forecasts-only policy or a prior, the note claims neither.
    snapshot["archive_run"] = {"model": "jev-1.14.0"}
    html = render_open_questions(snapshot)
    note = ReadableSection(html[html.index('id="oq-consensus"') :].split("</p>", 1)[0]).visible
    assert "own forecast" not in note and "voices" not in note
    assert "own forecasts only" not in html


def test_detail_columns_sparklines_and_plain_review_notes(snapshot):
    claim = snapshot["claims"][0]
    poly = claim["venues"][0]
    poly["quote"].update(bid=0.18, ask=0.20)
    poly.update(volume_24h=16423.4, volume_unit="USD", closes_at="2027-01-01T00:00:00Z")
    poly["history"] = [
        {"t": f"2026-12-0{d}T05:00:00Z", "p": p} for d, p in ((3, 0.15), (5, 0.17), (8, 0.19))
    ]
    claim["review"] = (
        "The Manifold contract identifies this source event; its title and "
        "deadline select this constituent. It resolves with Kalshi's 2026 leg."
    )
    html = render_open_questions(snapshot)
    view = ReadableSection(html).visible
    assert "midpoint of 18–20%" in view and "$16,423" in view and "Jan 1, 2027" in view
    assert (
        "Manifold's question links to this market. It resolves with Kalshi's 2026 market." in view
    )
    assert not re.search(r"\b(leg|legs|constituent)\b", view)
    spark = re.search(r'<span class="oq-spark"><svg[^>]*aria-label="([^"]*)"', html)
    assert spark and "between 15–19%" in spark[1]
    assert "Daily prices" in view and "Dec 8, 2026" in view
    # The newest counted post and the end of the posts, with the days between.
    assert "Dec 1 newest post that counted" in view and "7 days" in view and "posts end" in view


def test_left_out_pairs_point_to_the_rows_that_show_them(snapshot):
    near = {
        **snapshot["claims"][0],
        "id": "polymarket:1",
        "title": "Will Detroit win?",
        "rule_difference": "Kalshi settles a withdrawn campaign No even if the candidate "
        "later re-enters and accepts the nomination.",
        "venues": [
            {
                "platform": "kalshi",
                "native_id": "KXSB-27-DET",
                "polarity": 1,
                "quote": {"probability": 0.03, "observed_at": "2026-12-09T05:00:00Z"},
            }
        ],
    }
    snapshot["near_matches"] = [near]
    snapshot["discovery"] = {
        "exclusions": [
            {"event": "Super Bowl LXI (KXSB-27)", "reason": "Kalshi splits a cancellation."},
            {"event": "Fed meetings", "reason": "Different deadlines."},
        ]
    }
    html = render_open_questions(snapshot)
    view = ReadableSection(html)
    # Some of these pairs are on the board as similar questions, so the heading says only
    # what they were left out of.
    assert "Left out of the questions with the same rules" in view.visible
    for wrong in ("Left out because", "Not treated as the same question", "averaged"):
        assert wrong not in view.visible, wrong
    assert 'Some appear above under "Similar questions with different rules"' in view.visible
    assert "#q-polymarket-1" in view.links and 'id="q-polymarket-1"' in html
    assert view.visible.count("Shown above") == 1
    assert (
        "Kalshi settles NO if the candidate withdraws, even if they later re-enter and accept"
        in view.visible
    )
    # Group headings sit directly under the page's h1.
    assert '<h2 class="oq-group">Similar questions with different rules</h2>' in html
    assert '<h3 class="oq-group"' not in html
    # With no similar question on the board, nothing points above.
    snapshot["near_matches"] = []
    assert "Some appear above" not in ReadableSection(render_open_questions(snapshot)).visible


def test_venue_columns_carry_the_official_marks(snapshot):
    html = render_open_questions(snapshot)
    head = html[html.index('class="oq-cols"') :].split("</div>", 1)[0]
    assert 'src="logos/polymarket.svg"' in head and 'src="logos/manifold.svg"' in head
    # Kalshi's wordmark stands in for its name, unaltered (site/logos/TERMS.md).
    assert (
        '<img class="oq-wordmark" src="logos/kalshi.svg" width="41" height="12" alt="Kalshi">'
        in head
    )
