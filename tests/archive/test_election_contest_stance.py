import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import CandidateTweet, EchoTier, sha256_canonical
from idea_markets.signal.aggregator import direct_exclusion, direct_standalone_context
from idea_markets.stance import election_contest as ec
from idea_markets.stance.jev import JevScorer

from .support import T, claim_checkpoint
from .test_math import golden_judgments


def test_synthetic_contest_readings_match_frozen_observations(tmp_path, monkeypatch):
    fixture = json.loads(
        (Path(__file__).parents[2] / "fixtures/archive/election_contest_controls.json").read_text()
    )
    assert fixture["model"] == PINNED_JEV_MODEL
    scorer = JevScorer(tmp_path)
    calls = set()

    def response(state, questions):
        key = sha256_canonical([PINNED_JEV_MODEL, ec.VERSION, questions, state])
        calls.add(key)
        return fixture["responses"][key]

    monkeypatch.setattr(scorer, "_request", response)
    try:
        rule, cp = claim_checkpoint()
        for item in fixture["cases"]:
            claim = rule.model_copy(
                update={"native_question": item["title"], "canonical_question": item["title"]}
            )
            row = CandidateTweet(
                checkpoint_id=cp.checkpoint_id,
                claim_id=claim.claim_id,
                tweet_id="1",
                account_id="a",
                created_at=datetime.fromisoformat(fixture["post_date"]).replace(tzinfo=UTC),
                full_text=item["body"],
            )
            family = ec.family_for(claim)
            sign = -1 if item["expected"] == "no" else 1
            receipt = ec.literal_decision(claim, row, family, item["mode"], sign) or ec.decision(
                scorer, claim, row, family, item["mode"]
            )
            result = receipt and (receipt["veto"] or receipt["side"])
            assert result == item["expected"], item["label"]
        assert calls == fixture["responses"].keys()
    finally:
        scorer.close()


def test_rescue_requires_eligible_author_no_missing_quote_and_concordant_direction(tmp_path):
    scorer = JevScorer(
        tmp_path,
        offline=True,
        confirm_forecasts=True,
        ground_direct_clauses=True,
        check_election_contests=True,
    )
    claim, cp = claim_checkpoint()
    claim.native_question = claim.canonical_question = (
        "Will Morgan Rivera win the 2028 Democratic Presidential Nomination?"
    )
    base = golden_judgments()[0]
    cases = [
        ({}, {}, "I believe Rivera will not be the nominee.", -0.8, True),
        ({}, {}, "I believe Rivera will not be the nominee.", 0.8, False),
        ({}, {"quoted_tweet_id": "999"}, "I believe Rivera will not be the nominee.", -0.8, False),
        ({"act": "primary_evidence"}, {}, "I believe Rivera will not be the nominee.", -0.8, False),
        (
            {"echo_tier": EchoTier.X2_ATTRIBUTED_ODDS},
            {},
            "I believe Rivera will not be the nominee.",
            -0.8,
            False,
        ),
        ({"already_done": 0.9}, {}, "I believe Rivera will not be the nominee.", -0.8, False),
        ({}, {}, "If the governor runs, I believe Rivera will not be the nominee.", -0.8, False),
    ]
    try:
        for fields, extras, body, sign, allowed in cases:
            j = base.model_copy(
                update={
                    "confirmation": None,
                    "tweet_id": "1",
                    "act": "own_forecast",
                    "context_tier": 2,
                    "echo_tier": EchoTier.NONE,
                    "direction": sign,
                    "rel": 0.84,
                    "already_done": 0.02,
                    **fields,
                }
            )
            t = CandidateTweet(
                checkpoint_id=cp.checkpoint_id,
                claim_id=claim.claim_id,
                tweet_id="1",
                account_id="a",
                created_at=T - timedelta(hours=2),
                full_text=body,
                is_reply=True,
                context_tier=2,
                **extras,
            )
            ec.review_batch(scorer, claim, {"1": t}, [j])
            assert (direct_exclusion(j, require_election_contest=True) is None) == allowed
            assert direct_standalone_context(j) == allowed
            assert direct_exclusion(j) is not None and not j.standalone_context
    finally:
        scorer.close()
