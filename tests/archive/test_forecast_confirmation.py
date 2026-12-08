import json
from datetime import timedelta

import httpx
import pytest

from idea_markets.contracts import CandidateTweet, EchoTier
from idea_markets.signal.aggregator import direct_exclusion
from idea_markets.stance import confirmation
from idea_markets.stance.jev import JevScorer, stub_response

from .support import T, claim_checkpoint


@pytest.mark.parametrize(
    ("market", "post", "parent", "limited"),
    [
        ("Who wins the popular vote?", "Silva will win the election!", "", True),
        ("Who wins the popular vote?", "Silva will get more total votes.", "", False),
        ("Who wins the popular vote?", "We're winning the popular vote", "", True),
        ("Who wins the popular vote?", "Yes, absolutely.", "Will Silva win nationwide?", False),
        ("Who wins?", "75% chance Blue wins https://t.co/abc", "", True),
        ("Who wins?", "I give Blue a 75% chance https://t.co/abc", "", False),
        ("Who wins?", "A will win -Jones", "", True),
        ("Who wins?", "“A will win!” What a fine source.", "", True),
        ("Who wins?", "“A will win!” I expect B to win.", "", False),
        ("Who wins?", "A would win if the incumbent hadn't run.", "", True),
        ("Who wins?", "A would win if the incumbent hadn't run. I think B will win.", "", False),
        ("Who wins?", "A will be president unless B wins the election", "", True),
        ("Who wins?", "A will win unless unemployment rises above 10%.", "", False),
        ("Value at market close on IPO day?", "My offer price forecast is $40.", "", True),
        ("Value at market close on IPO day?", "My closing price forecast is $50.", "", False),
    ],
)
def test_reading_specific_contract_and_voice(market, post, parent, limited):
    state = {"tweet": post, "reply_context": parent, "quote_context": ""}
    assert bool(confirmation.textual_limitation(market, state)) is limited


def test_calendar_reading_only_compares_strict_local_days():
    s = {
        "tweet": "Between 2 and 4 days until Luma ships.",
        "post_date_utc": "2025-03-01",
        "reply_context": "",
        "quote_context": "",
        "calendar_arithmetic": "2025-03-03T12:00 to 2025-03-05T12:00",
        "native_yes_condition": "Luma ships by March 6, 2025.",
    }
    before = confirmation.state_for("Will Luma ship?", s)
    assert "All the dates are before March 6, 2025" in before["calendar_reading"]
    assert "calendar_reading" not in confirmation.legacy_state(before)
    s["native_yes_condition"] = "Luma ships by March 5, 2025."
    assert "All the dates" not in confirmation.state_for("Will Luma ship?", s)["calendar_reading"]


def test_review_odds_before_lineage_and_standalone_context(tmp_path, monkeypatch):
    claim, cp = claim_checkpoint()
    claim.native_question = "Will Acme ship?"
    rows = [
        CandidateTweet(
            checkpoint_id=cp.checkpoint_id,
            claim_id=cp.claim_id,
            tweet_id=str(i),
            account_id=str(i),
            created_at=T - timedelta(hours=6 - i / 10),
            full_text=text,
            **fields,
        )
        for i, (text, fields) in enumerate(
            [
                ("Yes, personal allocation is 50/50.", {}),
                ("Yes, I expect it.", {"parent_tweet_id": "0"}),
                ("Yes, the market quotes 60% odds.", {}),
                ("Yes, agreed.", {"parent_tweet_id": "2"}),
                ("Yes, Acme will ship.", {"is_reply": True, "context_tier": 2}),
                (
                    "Yes, Acme will ship.",
                    {"is_reply": True, "context_tier": 2, "quoted_tweet_id": "99"},
                ),
                ("Yes, personal allocation remains 70/30.", {"echo_tier": EchoTier.X1_EXPLICIT}),
            ]
        )
    ]

    def respond(req):
        payload = json.loads(req.content)
        state = payload["state"]
        if "basis" in payload["questions"]:
            data = confirmation.stub_response(state)
            ans = data["answers"]["odds_source"]
            choice = "non_odds" if "allocation" in state["tweet"] else "external"
            ans.update(
                choice=choice, probabilities={x: float(x == choice) for x in ans["probabilities"]}
            )
        else:
            data = stub_response(state)
            data["answers"]["attr"]["noul"] = float(
                "allocation" in state["tweet"] or "market" in state["tweet"]
            )
        return httpx.Response(200, json=data)

    monkeypatch.setenv("TYPESAFE_API_KEY", "stub")
    scorer = JevScorer(tmp_path, transport=httpx.MockTransport(respond), confirm_forecasts=True)
    try:
        js = scorer.score(claim, cp, rows)
    finally:
        scorer.close()
    assert [j.echo_tier for j in js[:4]] == [
        EchoTier.NONE,
        EchoTier.NONE,
        EchoTier.X2_ATTRIBUTED_ODDS,
        EchoTier.X4_EXPOSED_GRAPH,
    ]
    assert js[4].standalone_context and not js[5].standalone_context
    assert js[6].echo_tier == EchoTier.X1_EXPLICIT
    assert direct_exclusion(js[4]) is None
    js[4].confirmation.basis = "scenario"
    assert direct_exclusion(js[4]) == "contract basis scenario"


def test_only_unattributed_linked_bulletin_reaction_is_limited():
    market = "Will Acme launch in May?"
    examples = [
        ("Acme in early June, will merge two services. Can't wait! https://t.co/a", True),
        ("I expect Acme in early June, will merge two services. Can't wait! https://t.co/a", False),
        ("Acme will launch in early June. Can't wait! https://t.co/a", False),
    ]
    for post, expected in examples:
        s = {"tweet": post, "reply_context": "", "quote_context": ""}
        assert bool(confirmation.textual_limitation(market, s)) == expected


def test_standalone_sentence_does_not_strip_condition_or_source():
    market = "Will Luma-7 launch by October?"
    assert (
        confirmation.standalone_sentence(
            market, "Its cover looks odd. Luma7 will arrive in November."
        )
        == "Luma7 will arrive in November."
    )
    assert (
        confirmation.standalone_sentence(market, "Suppose they win. Luma7 will arrive in November.")
        is None
    )
    assert (
        confirmation.standalone_sentence(market, 'My source: "Luma7 will arrive in November."')
        is None
    )
    assert (
        confirmation.standalone_sentence(market, "Its cover looks odd. It will arrive in November.")
        is None
    )


def test_complete_price_reply_needs_its_own_horizon():
    market = "Will Ethereum reach $8,000 in 2024?"
    assert confirmation.standalone_horizon_missing(market, "Nah, ETH is going to $8K.")
    assert confirmation.standalone_horizon_missing(market, "ETH to $8K. I graduated in 2005.")
    assert not confirmation.standalone_horizon_missing(market, "ETH to $8K by the end of the year.")
    assert not confirmation.standalone_horizon_missing(market, "$8K EOY for ETH.")
    assert not confirmation.standalone_horizon_missing("Will Ethereum reach $8,000?", "ETH to $8K.")


def test_report_of_wager_is_distinct_from_asset_allocation_or_abstract_market_discussion():
    assert confirmation.explicit_market_position(
        "My prediction market results include holding YES shares on replication."
    )
    assert confirmation.explicit_market_position("In betting markets I bought NO at 40 cents.")
    assert not confirmation.explicit_market_position(
        "I would allocate my crypto portfolio 50-50 between BTC and ETH."
    )
    assert not confirmation.explicit_market_position(
        "These prediction markets will have high volume."
    )
