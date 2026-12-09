from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from idea_markets.contracts import CandidateTweet
from idea_markets.contracts.schemas import ForecastReview
from idea_markets.signal.aggregator import accepted_review
from idea_markets.stance import nomination

from .support import claim_checkpoint


def test_state_requires_prior_timed_majority_for_exact_cycle_and_party():
    t = datetime(2024, 6, 1, tzinfo=UTC)
    title = "Will Elise Rivera win the 2024 Democratic Presidential Nomination?"
    first = {
        "candidate": "Elise Rivera",
        "party": "Democratic",
        "cycle": 2024,
        "available_utc": t.isoformat(),
        "status": "pledged_majority_formal_vote_pending",
    }
    ended = {
        **first,
        "available_utc": (t + timedelta(days=4)).isoformat(),
        "status": "formal_vote_complete",
    }
    assert nomination.phase_for(title, t - timedelta(milliseconds=1), [first]) is None
    assert nomination.phase_for(title, t, [first, ended]) == first
    assert nomination.phase_for(title, t + timedelta(days=4), [first, ended]) is None
    assert nomination.phase_for(title, t + timedelta(days=15), [first]) is None
    for other in [
        title.replace("2024", "2028"),
        title.replace("Democratic", "Republican"),
        title.replace("Elise", "Evan"),
    ]:
        assert nomination.phase_for(other, t, [first]) is None


@pytest.mark.parametrize(
    "body",
    [
        "A Rivera will be the nominee.",
        "The Rivera family is going to be replaced.",
        "Eric Rivera won't drop out.",
        "Marin Rivera will not step aside.",
        "Why would they replace Hunter? The Rivera family is well connected.",
        "Delegates are pledged to Rivera. She has the votes.",
        "I wouldn't be so sure that Rivera won't bow out.",
        "The bookmaker is trading at 72%. Rivera won't drop out.",
        "Rivera will step down as president after the inauguration.",
        "Rivera will step aside after the formal nomination.",
        'Another delegate says "Rivera will not step aside".',
    ],
)
def test_unbound_subject_odds_report_and_completed_vote_abstain(body):
    assert not nomination.anchored_clauses(
        "Will Elise Rivera win the 2024 Democratic Presidential Nomination?", body
    )


def test_context_is_stripped_before_certifying_reply(tmp_path, monkeypatch):
    claim, cp = claim_checkpoint()
    claim.native_question = "Will Elise Rivera win the 2024 Democratic Presidential Nomination?"
    t = datetime(2024, 7, 12, tzinfo=UTC)
    row = CandidateTweet(
        checkpoint_id=cp.checkpoint_id,
        claim_id=claim.claim_id,
        tweet_id="1",
        account_id="a",
        created_at=t,
        full_text="Rivera won't step aside.",
        parent_text="Provided by another speaker",
        quoted_text="Another speaker's opinion",
        context_tier=2,
        is_reply=True,
    )
    phase = {
        "description": "The candidate holds a majority of pledged delegates; the vote remains ahead."
    }
    monkeypatch.setattr(nomination, "phase_for", lambda *args: phase)
    observed = []

    def observe(scorer, obs, questions):
        observed.append(obs)
        if questions is nomination.ACT:
            choice = "stays"
        else:
            choice = "implied_yes"
        criteria = next(iter(questions.values()))["criteria"]
        probs = {c: float(c == choice) for c in criteria}
        return {"choice": choice, "probabilities": probs, "request_sha256": "a" * 64}, {
            "input_tokens": 1,
            "output_tokens": 1,
        }

    monkeypatch.setattr(nomination, "query", observe)
    receipt = nomination.read(SimpleNamespace(offline=False), claim, row)
    assert receipt["side"] == "yes"
    assert all(o["parent"] == o["quote"] == "" for o in observed)
    assert all("another speaker" not in str(o).lower() for o in observed)


def test_receipts_validate_decisions_and_fail_closed_on_other_versions():
    base = {
        "version": nomination.VERSION,
        "input_sha256": "a" * 64,
        "side": "yes",
        "basis": "explicit nomination",
        "checks": {
            "author": {"choice": "yes", "probabilities": {"yes": 1.0}, "request_sha256": "b" * 64}
        },
        "direct_direction": 0.5,
        "direct_relevance": 0.9,
        "direct_act_weight": 0.8,
        "input_tokens": 10,
        "output_tokens": 3,
    }
    ready = ForecastReview.model_validate(base)
    assert accepted_review(SimpleNamespace(forecast_review=ready, echo_tier="none")) == ready
    for update in [
        {"side": "no"},
        {"direct_direction": None},
        {"direct_act_weight": 0},
        {"direct_direction": 0},
        {"direct_relevance": None},
        {"checks": {}},
        {"side": None},
    ]:
        with pytest.raises(ValidationError):
            ForecastReview.model_validate({**base, **update})
    stale = ForecastReview.model_validate({**base, "version": "obsolete"})
    assert accepted_review(SimpleNamespace(forecast_review=stale, echo_tier="none")) is None
    assert (
        accepted_review(SimpleNamespace(forecast_review=ready, echo_tier="X2_attributed_odds"))
        is None
    )
