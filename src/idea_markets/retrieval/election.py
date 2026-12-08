"""Outcome language for ranking election posts. These patterns never assign a contract side."""

import re

# Keep boundaries explicit so the regex also survives ClickHouse's tab-separated
# HTTP parameter decoder (which turns a literal backslash-b into a backspace).
START = r"(?:^|[^a-z0-9_])"
END = r"(?:$|[^a-z0-9_])"
PARTY = r"(?:dems?|democrats?|democratic party|gop|republicans?|red team|blue team)"
MODAL = (
    r"(?:(?:(?:will|won.t|can.t|cannot|might|should|would|could|going to|gonna|likely to|"
    r"(?:is|are) (?:gonna|going to|set to|likely to|unlikely to)) +)"
    r"(?:(?:not|probably|definitely|still|easily|narrowly) +)?|)"
)
ACTION = r"(?:win(?:s|ning)?|los(?:e|es|ing)|retak(?:e|es|ing)|tak(?:e|es|ing)|flip(?:s|ping)?|hold(?:s|ing)?|keep(?:s|ing)?|sweep(?:s|ing)?|control(?:s|ling)?)"
WON_LOST = r"(?:win(?:s|ning)?|los(?:e|es|ing)|carry|take)"
ARTICLE = r"(?:(?:a|the|both|their|its|our) +)?"
LEADING = r"(?:(?:are|is|still|probably|likely|definitely|never|clearly) +){0,3}"
MAJORITY = r"(?:(?:control|(?:a |the |their )?majority) (?:of|in) (?:the )?)?"


def _chamber(chamber: str) -> str:
    other = "house" if chamber == "senate" else "senate"
    target = rf"(?:(?:{other} +(?:and|&) +(?:the +)?)?{chamber}|both chambers)"
    # E.g. "Dems retake the House", "Senate will stay red", "House flips to D".
    return (
        rf"{PARTY} +{LEADING}{MODAL}{ACTION} +{ARTICLE}{MAJORITY}{target}"
        rf"|{chamber} +{LEADING}{MODAL}(?:go(?:es)?|stay(?:s)?|flip(?:s)?|lean(?:s)?) "
        r"+(?:to +|with +)?(?:red|blue|democratic|republican|dems|gop|d|r)"
    )


def election_position_pattern(title: str) -> str | None:
    """Return a ClickHouse/Python-compatible regex for an opening election question."""
    title = title.casefold()
    if "popular vote" in title:
        # The opposing side can express the same outcome. The named vote, not a
        # future nominee roster, supplies the anchor for this ranking channel.
        pattern = (
            rf"{WON_LOST} +{ARTICLE}(?:national +)?popular vote"
            r"|(?:national +)?popular vote +(?:will +)?(?:go(?:es)?|lean(?:s)?) +"
            r"(?:to +)?(?:the +)?(?:dems|democrats|gop|republicans|red|blue)"
        )
    elif "midterm" in title and "control" in title and any(c in title for c in ("house", "senate")):
        pattern = _chamber("house" if "house" in title else "senate")
    elif "presidential election" in title:
        # Only the candidate explicitly named in the opening market title is used.
        name = re.search(r"\bwill (.+?) win (?:the |a )?", title)
        if not name:
            return None
        surname = name[1].split()[-1]
        if not surname.isalpha():
            return None
        # Permit sentence-ending "Trump will lose" but not "Trump will win Iowa"
        # or a prediction of vote share and primaries. RE2 has no lookahead.
        predicate = (
            r"(?:win|lose)(?:[.!?,;:]|$| +(?:in (?:a landslide|november)|"
            r"(?:this|the) (?:election|presidency|white house)|now|again|because|"
            r"imo|i think|but|and))|be (?:the )?(?:next )?president"
        )
        pattern = rf"{surname} +{LEADING}{MODAL}(?:{predicate})"
    else:
        return None
    return rf"(?i){START}(?:{pattern}){END}"
