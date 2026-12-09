"""Regression checks for the prospective archive adapter."""

from datetime import UTC, datetime, timedelta
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from idea_markets.retrieval.query import ClaimQuery

NOW = datetime(2026, 12, 8, 7, tzinfo=UTC)


@pytest.fixture
def scoring(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("score_open_archive")


def sample():
    return {
        "id": "polymarket:open",
        "title": "Will the United States take control of the Panama Canal?",
        "yes_condition": "US government takes control of a section before 2029.",
        "search_terms": ["Panama Canal"],
        "venues": [{"opened_at": "2026-01-01T00:00:00Z"}, {"opened_at": "2026-12-01T00:00:00Z"}],
        "quote": {"probability": 0.9999},
        "outcome": "must-never-reach-the-model",
    }


def test_required_subject_and_clock(scoring):
    store = object.__new__(scoring.PublicPosts)
    store.db = duckdb.connect()
    try:
        store.db.execute(
            "CREATE TABLE posts(tweet_id VARCHAR, full_text VARCHAR, created_at TIMESTAMPTZ)"
        )
        store.db.executemany(
            "INSERT INTO posts VALUES (?,?,?)",
            [
                ("1", "United States technology", NOW),
                ("2", "The canal in Panama may change hands.", NOW),
                ("3", "The Panama Canal is open.", NOW + timedelta(hours=1)),
            ],
        )
        store.aliases = ["Panama Canal"]
        query = ClaimQuery((("united",), ("states",)), 2, "US control")
        assert store.claim_lexical(query, NOW - timedelta(hours=2), NOW, 96) == (["2"], 1)
    finally:
        store.close()


def test_newer_venue_must_be_open_before_embargo(scoring):
    claim = sample()
    claim["venues"][1]["opened_at"] = (NOW + timedelta(days=1)).isoformat()
    result = scoring.score_claim(claim, None, None, NOW)
    assert result["status"] == "opened_after_archive" and result["n_sampled"] is None
    claim["venues"][1]["opened_at"] = (NOW - timedelta(minutes=45)).isoformat()
    result = scoring.score_claim(claim, None, None, NOW)
    assert result["status"] == "embargoed" and result["p_yes"] is None


@pytest.mark.parametrize("authors,expected", [(0, None), (1, 0.5)])
def test_estimate_requires_contributors_and_only_rules_reach_scorer(
    scoring, monkeypatch, authors, expected
):
    claim = sample()
    row = SimpleNamespace(created_at=NOW - timedelta(hours=2))

    def retrieve(rule, cp, times, store, semantic, budget):
        assert rule.open_ts == datetime(2026, 12, 1, tzinfo=UTC)
        assert cp.embargo_seconds == 3600
        return [row], {"bins": [{"lexical_matches": 1}]}

    def score(rule, cp, candidates):
        assert rule.native_question == claim["title"]
        assert rule.scheduled_deadline_ts is None
        assert scoring.REVIEWED_YES_CONDITIONS[rule.claim_id] == claim["yes_condition"]
        assert "must-never-reach-the-model" not in str(rule) and "0.9999" not in str(rule)
        return []

    monkeypatch.setattr(scoring, "_retrieve_evidence", retrieve)
    monkeypatch.setattr(
        scoring,
        "aggregate",
        lambda *a, **kw: SimpleNamespace(
            p_tw=0.5,
            n_authors=authors,
            n_tweets_used=authors,
            max_tweet_ts=row.created_at if authors else None,
        ),
    )
    result = scoring.score_claim(claim, SimpleNamespace(), SimpleNamespace(score=score), NOW)
    assert result["p_yes"] == expected
    assert result["n_sampled"] == 1
    assert result["status"] == ("historical_estimate" if authors else "no_qualifying_evidence")
    assert "tweet_id" not in result and "account_id" not in result
    assert claim["id"] not in scoring.REVIEWED_YES_CONDITIONS


def test_near_matches_use_the_explicit_shared_event(scoring, monkeypatch):
    shared = "San Antonio wins the 2027 NBA championship."
    near = {
        **sample(),
        "id": "near-spurs",
        "shared_yes_condition": shared,
        "yes_condition": "VENUE-CANCELLATION-FALLBACK",
        "title": "Will San Antonio win?",
        "search_terms": ["San Antonio Spurs"],
    }
    cases = scoring.study_questions({"claims": [sample()], "near_matches": [near]})
    assert [k for _, k in cases] == ["yes_condition", "shared_yes_condition"]
    row = SimpleNamespace(created_at=NOW - timedelta(hours=2))
    monkeypatch.setattr(
        scoring, "_retrieve_evidence", lambda *args: ([row], {"bins": [{"lexical_matches": 1}]})
    )

    def check_inputs(rule, checkpoint, posts):
        assert scoring.REVIEWED_YES_CONDITIONS[rule.claim_id] == shared
        assert "FALLBACK" not in str(rule)
        return []

    result = scoring.score_claim(
        near,
        SimpleNamespace(),
        SimpleNamespace(score=check_inputs),
        NOW,
        condition_field=cases[1][1],
    )
    assert result["p_yes"] is None
    with pytest.raises(ValueError, match="Duplicate"):
        scoring.study_questions({"claims": [near], "near_matches": [near]})
    del near["shared_yes_condition"]
    with pytest.raises(ValueError, match="shared_yes_condition"):
        scoring.study_questions({"near_matches": [near]})
