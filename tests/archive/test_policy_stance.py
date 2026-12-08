import pytest

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import CandidateTweet, sha256_canonical
from idea_markets.stance import confirmation, policy
from idea_markets.stance.jev import QUESTIONS, VERSION, JevScorer, state_for

from .support import T, claim_checkpoint


@pytest.mark.parametrize(
    ("question", "operative"),
    [
        ("Will France prohibit plastic bags by June?", True),
        ("Will the EU distribution ban take effect in April?", True),
        ("Will a US app store be banned from distributing ClipApp?", True),
        ("Will Parliament pass a bill prohibiting plastic bags?", False),
        ("Will Congress approve a ban on the service?", False),
        ("Will a court uphold the ban?", False),
        ("Will the US ban on plastic bags be lifted by May?", False),
        ("Will the company go public by June?", False),
    ],
)
def test_policy_event_scope(question, operative):
    assert bool(policy.implementation_reading(question)) == operative


def test_conditional_is_distinct_from_likelihood_and_start_time():
    assert not policy.clause_reading("If they prohibit it, I will move.")
    assert policy.clause_reading("In the unlikely event they prohibit it, I will move.")
    assert policy.clause_reading("The transport ban takes effect in February.")
    assert not policy.clause_reading("They say debate starts in February.")


def test_scoped_request_hash_preserves_other_contracts(tmp_path):
    claim, cp = claim_checkpoint()
    row = CandidateTweet(
        checkpoint_id=cp.checkpoint_id,
        claim_id=claim.claim_id,
        tweet_id="5",
        account_id="7",
        created_at=T,
        full_text="I expect legal sales to continue this year.",
    )
    s = JevScorer(tmp_path, offline=True)
    try:
        normal = state_for(claim, row)
        assert "policy_implementation" not in normal
        assert "policy_implementation" not in confirmation.state_for(
            claim.canonical_question, normal
        )
        key, _ = s._response(normal)
        assert key == sha256_canonical([PINNED_JEV_MODEL, VERSION, QUESTIONS, normal])
        claim.native_question = "Will New Zealand ban petrol vehicle sales by June?"
        amended = state_for(claim, row)
        assert (
            confirmation.state_for(claim.native_question, amended)["policy_implementation"]
            == (amended["policy_implementation"])
        )
        key, _ = s._response(amended)
        assert key == sha256_canonical(
            [PINNED_JEV_MODEL, VERSION, policy.questions_for(QUESTIONS), amended]
        )
        assert policy.questions_for(QUESTIONS)["done"] != QUESTIONS["done"]
    finally:
        s.close()


def test_recorded_live_controls_match_the_current_scoring_payload():
    import json
    from pathlib import Path

    fixture = json.loads(
        (Path(__file__).parents[2] / "fixtures/archive/policy_stance_audit.json").read_text()
    )
    assert fixture["model_id"] == PINNED_JEV_MODEL
    rule, cp = claim_checkpoint()
    rule.native_question = fixture["question"]
    rule.canonical_question = fixture["canonical_question"]
    rule.negated_question = fixture["negated_question"]
    for case in fixture["cases"]:
        row = CandidateTweet(
            checkpoint_id=cp.checkpoint_id,
            claim_id=rule.claim_id,
            tweet_id="1",
            account_id="1",
            created_at=fixture["published"],
            full_text=case["text"],
        )
        state = state_for(rule, row)
        assert case["request_sha256"] == sha256_canonical(
            [PINNED_JEV_MODEL, VERSION, policy.questions_for(QUESTIONS), state]
        ), case["label"]
        if case["confirmation_sha256"]:
            conf = confirmation.state_for(rule.native_question, state)
            assert case["confirmation_sha256"] == sha256_canonical(
                [
                    PINNED_JEV_MODEL,
                    confirmation.VERSION,
                    policy.questions_for(confirmation.QUESTIONS),
                    conf,
                ]
            )
        assert (case["direct_exclusion"] is None) == (case["expected_direct"] is not None)
        if case["expected_direct"]:
            assert case["observed_position"] == case["expected_direct"]
        assert (case["already_done"] >= 0.5) == (case["label"] == "in_force")
