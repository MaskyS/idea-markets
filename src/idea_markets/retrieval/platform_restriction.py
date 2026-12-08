"""Vocabulary for market questions about prohibiting distribution of a named app."""

import re

# Both routes retain the distinction between a prediction and advocacy for the scorer.
TIKTOK_NAMES = ("tiktok", "tik tok", "bytedance", "tik-tok", "byte dance", "clock app")
REGULATED_PLATFORMS = (
    TIKTOK_NAMES,
    ("wechat", "we chat", "weixin"),
    ("telegram",),
    ("instagram",),
    ("facebook",),
    ("whatsapp", "whats app"),
    ("youtube", "you tube"),
    ("twitter",),
)
RESTRICTION_EVENTS = (
    "banned",
    "ban",
    "bans",
    "banning",
    "divest",
    "divests",
    "divested",
    "divesting",
    "divestment",
    "divestiture",
    "sell or ban",
    "forced sale",
    "force a sale",
    "forcing the sale",
    "national security",
    "bill",
    "legislation",
    "unconstitutional",
    "first amendment",
    "app stores",
    "app store",
    "shut down",
    "shutdown",
    "go dark",
    "taken down",
    "illegal",
    "blocked",
    "outlawed",
    "congress",
    "supreme court",
    "appeals court",
    "injunction",
)

# Use the platform name and ordinary policy language available from the listing.
# A forecast phrase must occur near the action.
_NAME = r"(?:tik[ ._-]?tok|byte[ -]?dance|clock app)"
_ACTION = r"(?:ban(?:s|ned|ning)?|divest(?:ed|ing|iture|ment)?|sell|sold|sale|shut down|go dark)"
_EXPECTATION = (
    r"(?:will|won['’]t|never|gonna|going to|likely|unlikely|probably|doubt|"
    r"expect|inevitable|about to|guess|predict|before|deadline|after the election)"
)
_POSITION = rf"(?:{_EXPECTATION}.{{0,60}}{_ACTION}|{_ACTION}.{{0,60}}{_EXPECTATION})"


def platform_position_pattern(names):
    if names == TIKTOK_NAMES:
        name = _NAME
    else:
        aliases = "|".join(re.escape(alias).replace(r"\ ", "[ -]+") for alias in names)
        name = f"(?:{aliases})"
    return (
        r"(?is)(?:^|[^a-z0-9_])(?:"
        rf"{name}.{{0,110}}{_POSITION}|{_POSITION}.{{0,110}}{name}|"
        rf"{_EXPECTATION}.{{0,45}}{name}.{{0,45}}{_ACTION}|"
        rf"{_ACTION}.{{0,45}}{name}.{{0,45}}{_EXPECTATION}"
        r")(?:$|[^a-z0-9_])"
    )


# A semantic neighbour can describe the policy without using a lexical event
# alias. The app name alone also appears in millions of unrelated videos.
POLICY_CONTEXT = (
    "sale",
    "sold",
    "selling",
    "buyer",
    "ownership",
    "takeover",
    "acquisition",
    "government",
    "legislative",
    "lawsuit",
    "court",
    "law",
    "senators",
    "congressman",
    "congresswoman",
    "representatives",
    "amendment",
    "free speech",
    "distribution",
    "disappear",
    "disappears",
    "gone",
    "going away",
    "stay online",
    "unavailable",
    "regulation",
    "regulate",
    "regulators",
    "prohibition",
    "veto",
    "deadline",
    "enforcement",
    "bill passes",
    "vote against",
    "shutting down",
    "pulled",
)
