import re

import pytest

from idea_markets.retrieval.election import election_position_pattern

HOUSE = "Will the Democratic Party control the House after the 2026 Midterm elections?"
SENATE = HOUSE.replace("House", "Senate")
TRUMP = "Will Donald Trump win the 2024 US Presidential Election?"
VOTES = "Kamala Harris wins the popular vote?"


@pytest.mark.parametrize(
    "title,text,expected",
    [
        (HOUSE, "More gerrymandering, but Dems still retake the house", True),
        (HOUSE, "Republicans will probably hold their majority in the House", True),
        (HOUSE, "Democrats are going to win the White House", False),
        (HOUSE, "I read the bill that House Democrats passed", False),
        (SENATE, "I’ve seen enough. Dems are winning the Senate.", True),
        (SENATE, "Dems are probably going to win the House and Senate", True),
        (SENATE, "Dems are winning the Michigan Senate race", False),
        (SENATE, "The Senate will stay red", True),
        (TRUMP, "I still kinda believe that Trump will lose", True),
        (TRUMP, "Trump is gonna be the president I think", True),
        (TRUMP, "Trump will win Iowa", False),
        (TRUMP, "Trump will win 20% of the vote in Manhattan", False),
        (TRUMP, "Strump will win.", False),
        (VOTES, "I think Trump will win the popular vote but won't flip VA", True),
        (VOTES, "Who wins the presidency?", False),
    ],
)
def test_election_position_priority(title, text, expected):
    assert bool(re.search(election_position_pattern(title), text)) is expected


def test_unrelated_markets_keep_their_original_query():
    assert election_position_pattern("Will rates fall?") is None
