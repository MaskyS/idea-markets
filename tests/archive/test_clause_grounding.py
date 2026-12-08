import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import CandidateTweet, ClauseGrounding, sha256_canonical
from idea_markets.signal.aggregator import (
    DIRECT_FORECAST_POLICY,
    GROUNDED_DIRECT_FORECAST_POLICY,
    aggregate,
    direct_exclusion,
)
from idea_markets.stance import grounded_clauses as clauses
from idea_markets.stance.jev import JevScorer

from .support import T, claim_checkpoint


def test_replay_recorded_attribution_and_quantity_controls(tmp_path, monkeypatch):
    fixture = json.loads(
        (Path(__file__).parents[2] / "fixtures/archive/clause_grounding_controls.json").read_text()
    )
    assert fixture["model"] == PINNED_JEV_MODEL and fixture["version"] == clauses.VERSION
    scorer = JevScorer(tmp_path)
    requested = set()

    def replay(state, questions):
        key = sha256_canonical([PINNED_JEV_MODEL, clauses.VERSION, questions, state])
        assert ("reported_words" in state) != ("remaining_author_text" in state)
        requested.add(key)
        return fixture["responses"][key]

    monkeypatch.setattr(scorer, "_request", replay)
    base, cp = claim_checkpoint()
    try:
        for item in fixture["cases"]:
            rule = base.model_copy(update={"native_question": item["title"]})
            row = CandidateTweet(
                checkpoint_id=cp.checkpoint_id,
                claim_id=rule.claim_id,
                tweet_id="1",
                account_id="a",
                full_text=item["body"],
                parent_text=item["parent"] or None,
                created_at=datetime.fromisoformat(fixture["post_date"]).replace(tzinfo=UTC),
            )
            first = ClauseGrounding.model_validate(clauses.assess(scorer, rule, row))
            assert bool(first.veto) is item["expected"], item["label"]
            assert first.scope == item["scope"] and first.input_sha256 == item["input_sha256"]
            assert first == ClauseGrounding.model_validate(clauses.assess(scorer, rule, row))
        assert requested == fixture["responses"].keys()
    finally:
        scorer.close()


def test_policies_and_missing_receipts(tmp_path):
    rule, cp = claim_checkpoint()
    rule.native_question = "Will Acme pass 50 million users?"
    row = CandidateTweet(
        checkpoint_id=cp.checkpoint_id,
        claim_id=rule.claim_id,
        tweet_id="1",
        account_id="a",
        full_text="Yes, Acme will do it.",
        created_at=T - timedelta(hours=4),
    )
    one = JevScorer(tmp_path, offline=True, confirm_forecasts=True)
    two = JevScorer(tmp_path, offline=True, confirm_forecasts=True, ground_direct_clauses=True)
    try:
        old = one.score(rule, cp, [row])[0]
        new = two.score(rule, cp, [row])[0]
    finally:
        one.close()
        two.close()
    assert old.request_sha256 == new.request_sha256
    assert direct_exclusion(old) is None and direct_exclusion(new) is None
    assert direct_exclusion(old, require_clause_grounding=True) == "contract clause check missing"
    assert (
        direct_exclusion(new, require_clause_grounding=True)
        == "numerical forecast lacks a referent"
    )
    assert aggregate(cp, [new], evidence_policy=DIRECT_FORECAST_POLICY).n_tweets_used == 1
    assert aggregate(cp, [new], evidence_policy=GROUNDED_DIRECT_FORECAST_POLICY).n_tweets_used == 0
