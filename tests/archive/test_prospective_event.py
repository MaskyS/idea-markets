from datetime import date

import pytest

from idea_markets.stance.prospective_event import dated_premise, family

ETF_TITLE = "Ethereum ETF approved by May 31?"
ETF_TERMS = "The US SEC approves any spot Ethereum ETF by May 31, 2024 at 11:59 PM ET."
LEGAL_TITLE = "Will Alex Taylor be convicted of a felony before the election?"


@pytest.mark.parametrize(
    ("title", "body", "result"),
    [
        (LEGAL_TITLE, "I think the jury will find Taylor guilty.", "criminal verdict"),
        ("Will Taylor win the election?", "I think the jury will find Taylor guilty.", None),
        (LEGAL_TITLE, "The jury could find Taylor guilty.", None),
        (LEGAL_TITLE, "The paper says the jury will find Taylor guilty.", None),
        (ETF_TITLE, "ETH ETF denial in May will trigger a selloff.", "spot ETF decision"),
        (ETF_TITLE, "If ETH ETF denial happens in May it will trigger a selloff.", None),
        (ETF_TITLE, "BTC ETF denial in May will matter.", None),
        ("Will ETH hit a new price high?", "ETH ETF denial in May will trigger a selloff.", None),
    ],
)
def test_question_and_author_must_both_describe_the_event(title, body, result):
    assert family(title, ETF_TERMS, body) == result


@pytest.mark.parametrize(
    ("terms", "text", "side"),
    [
        (ETF_TERMS, "@reader ETH ETF denial in May will spook sellers. Up only from there.", "no"),
        (ETF_TERMS, "Ethereum spot ETF approval in May will transform the market.", "yes"),
        (ETF_TERMS, "If ETH ETF denial in May happens, it will hurt.", None),
        (ETF_TERMS, "ETH ETF denial in June will hurt sellers.", None),
        (ETF_TERMS, "BTC ETF denial in May will hurt ETH.", None),
        (ETF_TERMS, "Janus ETH ETF denial in May will hurt its holders.", None),
        (ETF_TERMS, "ETH futures ETF denial in May will hurt sellers.", None),
        (ETF_TERMS.replace("approves", "denies"), "ETH ETF denial in May will hurt sellers.", None),
        (
            ETF_TERMS.replace("approves", "fails to approve"),
            "ETH ETF denial in May will hurt sellers.",
            None,
        ),
        (
            ETF_TERMS.replace("any spot", "the Janus spot"),
            "ETH ETF denial in May will hurt sellers.",
            None,
        ),
        (
            ETF_TERMS,
            "ETH ETF approval in May will lead to gains. I don’t expect that to happen.",
            None,
        ),
        (ETF_TERMS, "ETH ETF denial in May will never happen.", None),
        (ETF_TERMS.replace("May 31", "May 10"), "ETH ETF denial in May will hurt sellers.", None),
        (ETF_TERMS.replace("2024", "2026"), "ETH ETF denial in May will hurt sellers.", None),
    ],
)
def test_literal_class_wide_disposition_needs_the_contract_month(terms, text, side):
    value = dated_premise(terms, text, date(2024, 4, 28))
    assert (value["disposition_side"] if value else None) == side
