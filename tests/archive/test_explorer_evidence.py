import json
from datetime import timedelta

import httpx
import pytest

from idea_markets.contracts import CandidateTweet, MarketListing, SpeechAct
from idea_markets.pipeline import _listing_to_claim_rule
from idea_markets.signal.aggregator import EXPLORER_EVIDENCE_POLICY, aggregate
from idea_markets.stance.jev import ACTS, VERSION, JevScorer, state_for, stub_response

from .support import T, claim_checkpoint
from .test_math import golden_judgments


def test_scored_claim_identifies_named_yes_and_keeps_future_fields_out():
    listing = MarketListing(
        listing_key="kalshi:ipo-a",
        platform="kalshi",
        native_id="ipo-a",
        title="Which company will IPO first? (Company A)",
        description="Company A",
        rules_text="A later editor added a settlement update here.",
        actual_close_ts=T + timedelta(hours=2),
        outcome_type="binary",
        open_ts=T - timedelta(days=20),
        scheduled_close_ts=T + timedelta(days=1),
        fetched_at=T,
    )
    rule = _listing_to_claim_rule(listing, "ipo")
    assert rule.canonical_question.count("Company A") == 1
    bare = listing.model_copy(update={"title": "Which company will IPO first?"})
    assert _listing_to_claim_rule(bare, "ipo").native_question == rule.native_question
    assert rule.canonical_question.endswith("will pay YES.")
    assert rule.negated_question == rule.canonical_question.replace("will pay YES.", "will pay NO.")
    row = CandidateTweet(
        checkpoint_id="cp",
        claim_id=rule.claim_id,
        tweet_id="1",
        account_id="a",
        created_at=T,
        full_text="@author I put A first.",
        parent_text="For quality or flotation?",
        parent_created_at=T - timedelta(hours=1),
        quoted_text="Quality, of course.",
    )
    state = state_for(rule, row)
    assert state["post_date_utc"] == T.date().isoformat()
    # The resolved venue's current close-time field can reflect early settlement.
    assert listing.scheduled_close_ts.date().isoformat() not in json.dumps(state)
    assert state["reply_context"] == row.parent_text and state["quote_context"] == row.quoted_text
    assert "@author" not in state["tweet"] and "later editor" not in json.dumps(state)
    assert set(ACTS) == set(SpeechAct)


@pytest.mark.parametrize(
    "change",
    [
        {"rel": 0.49},
        {"act": "question", "act_probs": {"question": 0.6, "own_forecast": 0.4}},
        {"already_done": 0.5},
        {"direction": 0},
    ],
)
def test_explorer_excludes_ineligible_posts_before_copy_dedup(change):
    _, cp = claim_checkpoint()
    first, second = golden_judgments()[:2]
    first = first.model_copy(update={**change, "copy_cluster_id": "copy"})
    second = second.model_copy(update={"copy_cluster_id": "copy", "rel": 0.5})
    frozen = aggregate(cp, [first])
    empty = aggregate(cp, [first], evidence_policy=EXPLORER_EVIDENCE_POLICY)
    result = aggregate(cp, [first, second], evidence_policy=EXPLORER_EVIDENCE_POLICY)
    assert frozen.n_tweets_used == 1
    assert empty.n_tweets_used == empty.n_authors == 0 and empty.p_tw == 0.5
    assert empty.config_hash != frozen.config_hash
    assert result.n_tweets_used == 1 and result.max_tweet_ts == second.tweet_created_at
    assert result.p_tw > 0.5


def test_jev_retries_transient_failure_and_caches_only_validated_answers(tmp_path, monkeypatch):
    claim, cp = claim_checkpoint()
    row = CandidateTweet(
        checkpoint_id=cp.checkpoint_id,
        claim_id=claim.claim_id,
        tweet_id="1",
        account_id="a",
        created_at=T - timedelta(hours=2),
        full_text="I expect a launch.",
    )
    statuses = iter([429, 503, 200])
    delays = []

    def reply(req):
        status = next(statuses)
        state = json.loads(req.content)["state"]
        return httpx.Response(status, headers={"Retry-After": "3"}, json=stub_response(state))

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only")
    scorer = JevScorer(tmp_path, transport=httpx.MockTransport(reply), sleep=delays.append)
    try:
        first = scorer.score(claim, cp, [row])
        assert first == scorer.score(claim, cp, [row])
        assert first[0].question_version == VERSION
        assert delays == [3, 3]
    finally:
        scorer.close()


def test_confirmation_is_opt_in_independent_and_separately_cached(tmp_path, monkeypatch):
    from idea_markets.signal.aggregator import DIRECT_FORECAST_POLICY, direct_exclusion
    from idea_markets.stance import confirmation

    claim, cp = claim_checkpoint()
    claim.native_question = "Will Acme ship?"
    rows = [
        CandidateTweet(
            checkpoint_id=cp.checkpoint_id,
            claim_id=claim.claim_id,
            tweet_id=str(i),
            account_id=str(i),
            created_at=T - timedelta(hours=3),
            full_text=body,
        )
        for i, body in enumerate(("Yes, I expect it will ship.", "No, never.", "Observed details."))
    ]
    questions = []

    def reply(req):
        payload = json.loads(req.content)
        state = payload["state"]
        questions.append(set(payload["questions"]))
        if "position" in payload["questions"]:
            assert set(state) == {
                "market_question",
                "native_yes",
                "tweet",
                "reply_context",
                "quote_context",
                "post_date",
                "instructions",
            }
            assert state["market_question"] == claim.native_question
            data = confirmation.stub_response(state)
        else:
            data = stub_response(state)
            if state["tweet"] == "Observed details.":
                data["answers"]["act"]["choice"] = "primary_evidence"
                data["answers"]["act"]["probabilities"] = {
                    k: float(k == "primary_evidence") for k in ACTS
                }
        return httpx.Response(200, json=data)

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only")
    first = JevScorer(tmp_path, transport=httpx.MockTransport(reply))
    broad = first.score(claim, cp, rows)
    first.close()
    assert all(j.confirmation is None for j in broad) and len(questions) == 3
    assert aggregate(cp, broad, evidence_policy=DIRECT_FORECAST_POLICY).n_tweets_used == 0
    scorer = JevScorer(tmp_path, transport=httpx.MockTransport(reply), confirm_forecasts=True)
    try:
        confirmed = scorer.score(claim, cp, rows)
        assert confirmed == scorer.score(claim, cp, rows)
        assert sum("position" in q for q in questions) == 2
        yes, no, observation = confirmed
        assert (yes.confirmation.position, no.confirmation.position) == ("yes", "no")
        assert direct_exclusion(yes) is None and direct_exclusion(no) is None
        assert observation.confirmation is None
        assert aggregate(cp, confirmed, evidence_policy=DIRECT_FORECAST_POLICY).n_tweets_used == 2
        assert direct_exclusion(yes.model_copy(update={"direction": -1})) == "direction disagrees"
        assert (
            direct_exclusion(yes.model_copy(update={"confirmation": None}))
            == "confirmation missing"
        )
        assert (
            direct_exclusion(
                yes.model_copy(
                    update={
                        "confirmation": yes.confirmation.model_copy(
                            update={
                                "voice": "other",
                                "voice_probs": {"other": 0.9, "forecast": 0.1},
                            }
                        )
                    }
                )
            )
            == "author forecast unconfirmed"
        )
        assert (
            direct_exclusion(
                yes.model_copy(
                    update={
                        "confirmation": yes.confirmation.model_copy(
                            update={
                                "position_probs": {"yes": 0.69, "no": 0.11, "insufficient": 0.20}
                            }
                        )
                    }
                )
            )
            == "contract position unclear"
        )
    finally:
        scorer.close()
