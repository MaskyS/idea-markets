"""Archived positives and near-misses for the supplementary per-coin price search."""

import re

import pytest

from idea_markets.retrieval.price_targets import price_target_pattern

ETH = "Ethereum all time high in 2024?"
BTC = "Will Bitcoin reach $200,000 by December 31, 2025?"


@pytest.mark.parametrize(
    ("claim", "post"),
    [
        (ETH, "$ETH. I'm expecting nearly 3x this year $8k & 10x to $32k cycle peak late 2025"),
        (ETH, "Bitcoin to $100k and ETH to $5k is the pessimistic scenario IMO."),
        (ETH, "In which case my target for ETH will be $5-7k."),
        (BTC, "prediction: btc flat for 5-7 months then climbs to 220k +-30k in 2-4 months."),
        (BTC, "BTC will not drop below 89,450."),
        (BTC, "I expect Bitcoin to reach $1 million."),
        (BTC, "My personal moon number is $500,000 per bitcoin."),
    ],
)
def test_asset_price_language(claim, post):
    assert re.search(price_target_pattern(claim), post)


@pytest.mark.parametrize(
    ("claim", "post"),
    [
        (BTC, "USG owns 200k BTC; its value is $20B."),
        (BTC, "The US will buy 1 million Bitcoin for the strategic reserve."),
        (ETH, "That 5k ETH vault scared me off."),
        (ETH, "Ethereum shipping 4844 reduced gas fees."),
        (ETH, "ETH gas fees could climb to $8k in congested periods."),
        (ETH, "ETH is fine. Bitcoin to $8k looks plausible."),
        (BTC, "We expect the cost of an Ethereum validator to reach $200K."),
        (ETH, "ETH supply ATH almost exactly on Christmas."),
    ],
)
def test_other_units_or_assets(claim, post):
    assert not re.search(price_target_pattern(claim), post)


@pytest.mark.parametrize(
    "claim",
    [
        "Will Ethereum ETF inflows exceed $1 billion?",
        "Will Bitcoin's market cap hit $2 trillion?",
        "Will the US buy $5 billion of Bitcoin?",
        "Will thieves steal $20 million worth of Bitcoin?",
        "Will Bitcoin outperform Ethereum?",
        "Saudi Aramco over $2 trillion?",
    ],
)
def test_other_market_types(claim):
    assert price_target_pattern(claim) is None
