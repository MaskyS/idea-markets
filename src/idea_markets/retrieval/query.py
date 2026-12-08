"""Build a reproducible search from the open-time question, without outcomes or later posts."""

import re
import unicodedata
from dataclasses import dataclass

from .climate import CLIMATE_CONTEXT_PATTERN
from .election import election_position_pattern
from .platform_restriction import (
    POLICY_CONTEXT,
    REGULATED_PLATFORMS,
    RESTRICTION_EVENTS,
    platform_position_pattern,
)
from .price_targets import price_target_pattern

# Each tuple contains interchangeable spellings for one subject or event. An alias
# can expand a term in a question, but cannot add the name of a later participant.
CLIMATE = (
    "global temperature",
    "global temperatures",
    "global mean temperature",
    "global average temperature",
    "global surface temperature",
    "temperature anomaly",
    "temperature anomalies",
    "global warming",
    "global heat",
    "hottest year",
    "warmest year",
    "temperatures",
    "temperature",
    "global heating",
    "global average",
    "climate change",
    "giss",
    "gistemp",
    "berkeley earth",
    "era5",
    "copernicus climate",
)

CLIMATE_MEASUREMENT = (
    (
        "global mean",
        "global average",
        "global surface",
        "global temperature",
        "global temperatures",
        "global warming",
        "globally averaged",
        "planetary warming",
        "warming of the planet",
        "earth’s temperature",
        "earth's temperature",
        "temperature of the earth",
        "temperature of the planet",
        "world average",
        "worldwide average",
        "preindustrial",
        "pre-industrial",
        "gistemp",
        "nasa giss",
        "berkeley earth",
        "copernicus climate",
        "c3s",
        "era5",
        "hadcrut",
        "hadcrut5",
        "noaa global",
        "global climate",
    ),
    (
        "temperature",
        "temperatures",
        "anomaly",
        "anomalies",
        "warmest",
        "hottest",
        "warmth",
        "warmer",
        "cooler",
        "warmed",
        "degrees",
        "°c",
        "record-breaking",
        "record breaking",
    ),
)

SUBJECTS = (
    ("gpt-5", "gpt 5", "gpt5", "chatgpt 5"),
    ("fable", "claude fable"),
    ("tiktok", "tik tok", "bytedance"),
    ("kamala harris", "kamala", "harris"),
    (
        "government shutdown",
        "government shuts down",
        "shut down the government",
        "federal shutdown",
        "government funding",
        "continuing resolution",
    ),
    ("senate", "senators"),
    ("house", "house of representatives", "congressional districts"),
    ("bank", "banks", "banking", "fdic"),
    ("robotaxi", "robotaxis", "robotaxies", "driverless taxi", "autonomous taxi", "cybercab"),
    ("full self driving", "full self-driving", "fsd"),
    ("lighter",),
    ("ethereum", "ether", "eth"),
    ("bitcoin", "btc", "xbt"),
    ("hurricane", "hurricanes", "tropical storm", "tropical storms", "named storms", "cyclone"),
    ("argentina", "argentine", "argentinian", "milei"),
    ("iran", "iranian", "tehran"),
    ("bolsonaro",),
    ("lk-99", "lk99", "lk 99"),
    ("warsh",),
    ("donald trump", "trump"),
    ("aramco",),
    ("likud",),
    ("serbia", "serbian", "serbs"),
    ("crude oil", "oil price", "oil prices", "barrel of oil", "wti", "brent crude"),
    ("federal reserve", "fed", "fomc", "powell"),
    ("anthropic",),
    ("openai", "open ai"),
    ("polymarket",),
)
PRICE = ("price", "prices", "bullish", "bearish", "rally", "rallies", "target", "ceiling")
BANK_FAILURE = (
    "bank failure",
    "bank failures",
    "bank failed",
    "banks failed",
    "bank fails",
    "failed bank",
    "failed banks",
    "bank collapse",
    "banks collapsing",
    "banking crisis",
    "insolvency",
    "insolvent",
    "bank run",
    "receivership",
    "bank closure",
    "troubled bank",
)

EVENTS = (
    (
        "hottest",
        "warmest",
        "record warmth",
        "temperature record",
        "temperature records",
        "warmer than",
        "cooler than",
        "coldest",
        "second warmest",
        "second hottest",
        "hotter than",
        "colder than",
        "record warm",
        "heat record",
        "record high",
        "above average",
        "below average",
        "temperature anomaly",
        "temperature anomalies",
        "degrees above",
        "degrees below",
    ),
    (
        "heat increase",
        "above preindustrial",
        "above pre-industrial",
        "degrees of warming",
        "temperature anomaly",
        "°c",
    ),
    ("popular vote", "national vote", "national polls", "vote share"),
    (
        "interest rates",
        "rate cut",
        "rate cuts",
        "rate hike",
        "rate hikes",
        "interest rate",
        "basis points",
        "bps",
        "rates steady",
        "rates unchanged",
    ),
    ("market cap", "market capitalization", "valuation", "valued", "fdv"),
    ("all time high", "all-time high", "ath", "record high", "new highs"),
    PRICE,
    ("banned", "ban", "bans", "divest", "divestiture", "sell or ban"),
    BANK_FAILURE,
    ("shutdown", "shut down", "shutdowns", "spending bill", "funding bill", "appropriations"),
    ("restored", "restore", "access", "available", "availability", "restricted"),
    ("unsupervised", "driverless", "autonomous", "autonomy", "self-driving", "self driving"),
    ("dollarize", "dollarise", "dollarization", "dollarisation", "dollarizing"),
    ("peace deal", "peace agreement", "ceasefire", "truce", "negotiations", "peace talks"),
    (
        "strikes",
        "strike",
        "struck",
        "airstrike",
        "airstrikes",
        "bomb",
        "bombing",
        "bombed",
        "attack",
        "attacks",
        "attacked",
    ),
    (
        "replicate",
        "replication",
        "replicated",
        "superconductivity",
        "superconductor",
        "superconducting",
        "diamagnetism",
    ),
    (
        "fed chair",
        "fed chairman",
        "federal reserve chair",
        "powell successor",
        "nominate",
        "nomination",
    ),
    ("ipo", "go public", "going public", "public offering", "public listing"),
    (
        "go live",
        "launch",
        "launches",
        "launched",
        "release",
        "released",
        "rollout",
        "delayed",
        "delay",
        "roll out",
    ),
    (
        "election",
        "elections",
        "electoral",
        "polls",
        "polling",
        "voters",
        "ballot",
        "seats",
        "majority",
        "democrats",
        "republicans",
    ),
    ("atlantic", "hurricane season", "seasonal forecast", "national hurricane center", "noaa"),
)
STOP_WORDS = """a an the is are was were will would can could did does do it be been to of and or by in on
at for from with as into than during this that there no not have has what which who how much more
less before after over under between reach hit end one day first next new us x win wins most
control party second largest company world close saturday monday tuesday wednesday thursday friday
sunday year month record all time high change"""
MONTH_NAMES = (
    "january february march april may june july august september october november december"
)
MONTHS = MONTH_NAMES.split()
STOP = frozenset(STOP_WORDS.split()) | frozenset(MONTHS)
WORD = re.compile(r"[^\W_]+(?:[-’'][^\W_]+)*", re.UNICODE)


def _pattern(group):
    # Python and ClickHouse's RE2 support these shared expressions. Bound acronyms
    # and numerals so SOL, ETH, etc. do not match inside unrelated longer words.
    body = "|".join(re.escape(word).replace(r"\ ", r"\s+") for word in group)
    return r"(?i)(?:^|[^\w])(?:" + body + r")(?:$|[^\w])"


def _matches(question, group):
    return bool(re.search(_pattern(group), question))


@dataclass(frozen=True)
class ClaimQuery:
    concepts: tuple[tuple[str, ...], ...]
    required_count: int
    semantic_text: str
    alternative: tuple[tuple[str, ...], ...] = ()
    named_model_mentions: bool = False
    subject_mentions: bool = False
    priority_pattern: str | None = None
    platform_restriction: bool = False

    def describe(self):
        description = {
            "concepts": [list(group) for group in self.concepts],
            "required_count": self.required_count,
            "semantic_text": self.semantic_text,
        }
        if self.named_model_mentions:
            description["named_model_mentions"] = True
        if self.subject_mentions:
            description["subject_mentions"] = True
        if self.platform_restriction:
            description["platform_restriction"] = True
        if self.priority_pattern:
            description["priority_pattern"] = self.priority_pattern
        if self.alternative:
            description["alternative_required"] = [list(group) for group in self.alternative]
        return description

    @property
    def patterns(self):
        return tuple(_pattern(group) for group in self.concepts)

    @property
    def alternative_patterns(self):
        return tuple(_pattern(group) for group in self.alternative)

    def semantic_anchor(self, text):
        # A nearest neighbour is only a candidate. Require some evidence of the subject
        # locally, even when the tweet paraphrases the event in a wholly different way.
        if self.priority_pattern and re.search(self.priority_pattern, text):
            return True
        if self.alternative and all(_matches(text, group) for group in self.alternative):
            return True
        if not _matches(text, self.concepts[0]):
            return False
        if self.platform_restriction:
            return _matches(text, RESTRICTION_EVENTS) or _matches(text, POLICY_CONTEXT)
        if self.concepts[0][0] == "global temperature" and self.required_count >= 3:
            return _matches(text, self.concepts[2]) and (
                _matches(text, self.concepts[1])
                or _matches(
                    text, ("climate forecast", "warming trend", "on track", "climate projections")
                )
            )
        return True


def _money_aliases(question):
    aliases = []
    for m in re.finditer(r"\$\s*(\d[\d,]*(?:\.\d+)?)([kmbt]?)\b", question, re.IGNORECASE):
        digits = m[1].replace(",", "")
        multiplier = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}.get(m[2].lower(), 1)
        number = float(digits) * multiplier
        aliases += [m[0].lower().replace("$", ""), f"{number:,.0f}", f"{number:.0f}"]
        for suffix, factor in (("k", 1e3), ("m", 1e6), ("b", 1e9), ("t", 1e12)):
            if 1 <= number / factor < 1000:
                aliases.append(f"{number / factor:g}{suffix}")
    return tuple(dict.fromkeys(aliases))


def build_query(claim):
    title = unicodedata.normalize("NFKC", claim.canonical_question).strip()
    generic = re.fullmatch(r'The answer to "(.*)" will be (?:YES|NO)\.', title, re.DOTALL)
    side = re.fullmatch(
        r'The YES contract is "(.*?)" for the question "(.*)"\. This contract will pay (?:YES|NO)\.',
        title,
        re.DOTALL,
    )
    if generic:
        title = generic[1]
    elif side:
        title = f"{side[2]} ({side[1]})"
    title = title.replace("–", "-").replace("’", "'")
    subjects = [g for g in SUBJECTS if _matches(title, g)]
    restriction_names = None
    if _matches(title, ("ban", "banned", "bans", "banning", "outlawed", "divestiture")):
        restriction_names = next(
            (names for names in REGULATED_PLATFORMS if _matches(title, names)), None
        )
        if restriction_names:
            subjects = [restriction_names, *(g for g in subjects if g[0] != restriction_names[0])]
    if _matches(
        title,
        (
            "global heat",
            "global warming",
            "global temperature",
            "global temperatures",
            "temperature anomaly",
        ),
    ):
        subjects.insert(0, CLIMATE)
    # Month records and annual records use the same climate vocabulary.
    if _matches(title, ("hottest", "warmest")) and _matches(title, ("record",)):
        subjects = [CLIMATE]
    if subjects and subjects[0] == CLIMATE:
        period = next((m for m in MONTHS if _matches(title, (m,))), None)
        if period:
            subjects[0] = (
                *subjects[0],
                f"warmest {period}",
                f"hottest {period}",
                f"{period} temperatures",
            )
    tokens = tuple(
        dict.fromkeys(
            w.lower()
            for w in WORD.findall(title)
            if w.lower() not in STOP and len(w) >= 2 and not w[0].isdigit()
        )
    )
    money = _money_aliases(title)
    events = [g for g in EVENTS if _matches(title, g)]
    # "GPT5 will be in September" conveys release timing without a release verb.
    # Dates count as event terms only when paired with the subject of a launch claim.
    timing = (
        "tomorrow",
        "next week",
        "this week",
        "next month",
        "this month",
        "this summer",
        "this fall",
        "this winter",
        "this spring",
        "coming soon",
        *MONTHS,
    )
    events = [(*group, *timing) if "rollout" in group else group for group in events]
    if money and subjects and subjects[0][0] in ("bitcoin", "ethereum", "crude oil"):
        events.insert(0, tuple(dict.fromkeys((*money, *PRICE))))
    if subjects and subjects[0][0] == "bank" and _matches(title, ("failure", "failures")):
        events = [BANK_FAILURE]
    if len(subjects) > 1 and _matches(title, ("or",)) and events and "ipo" in events[0]:
        subjects = [tuple(dict.fromkeys(w for group in subjects for w in group))]
    used = {w for g in (*subjects, *events) for alias in g for w in WORD.findall(alias.lower())}
    remaining = [(word,) for word in tokens if word not in used]
    # Impose both subject and event when available. Generic fallback uses two title words.
    # Distinctive named subjects help semantic recall even when a post omits the exact action.
    subject = next(iter(subjects or remaining or events), (title.lower(),))
    # A versioned model name is distinctive enough to search on its own. Keep
    # timing cues as ranking terms so novel expressions still reach the scorer.
    version = re.search(r"(?i)\b(?:chat)?gpt[- ‐‑–—]?(\d+(?:\.\d+)*[a-z]?)\b", title)
    named_model = version is not None and any("rollout" in group for group in events)
    if version is not None and named_model:
        number = version[1]
        subject = tuple(
            f"{prefix}{join}{number}"
            for prefix in ("gpt", "chatgpt")
            for join in ("-", " ", "", "‑", "–", "—", "‐")
        )
        subjects = [subject, *(g for g in subjects if g[0] != "gpt-5")]
        events = [
            (*g, "drop", "drops", "dropping", "ships", "weeks away", "right after")
            if "rollout" in g
            else g
            for g in events
        ]
    other = next((g for g in (*events, *subjects, *remaining) if g != subject), None)
    platform_restriction = restriction_names is not None and subject == restriction_names
    if platform_restriction:
        events = [RESTRICTION_EVENTS, *(g for g in events if "ban" not in g)]
        other = RESTRICTION_EVENTS
    groups = [subject] + ([other] if other else [])
    if subject[0] == "global temperature":
        # Temperature comparisons also occur in physics, computing and medicine.
        # Require a climate or calendar frame for the record or anomaly being discussed.
        groups.append(
            (
                "global",
                "worldwide",
                "climate",
                "annual",
                "year",
                "years",
                "on record",
                "preindustrial",
                "pre-industrial",
                "copernicus",
                "era5",
                "gistemp",
                "berkeley earth",
                *re.findall(r"\b(?:19|20)\d\d\b", title),
                *(m for m in MONTHS if _matches(title, (m,))),
            )
        )
    subject_mentions = subject[0] in {"lk-99", "robotaxi", "full self driving"}
    required_count = 1 if named_model or subject_mentions else len(groups)
    dates = tuple(re.findall(r"\b(?:19|20)\d\d\b", title))
    dates += tuple(m for m in MONTHS if _matches(title, (m,)))
    extras = (*subjects, *events, *remaining, money, dates)
    for group in extras:
        if group and group not in groups:
            groups.append(group)
    if subject[0] == "global temperature":
        groups.append(("global", "worldwide", "world", "earth"))
        if _matches(title, ("year",)):
            groups.append(("year", "annual", "annually", "years"))
    semantic = title
    if subject[0] == "global temperature":
        semantic = (
            "Global warming and climate records. Global mean surface temperatures, "
            "annual temperature anomalies, warmer or cooler than previous years. " + title
        )
    return ClaimQuery(
        tuple(groups),
        required_count,
        semantic,
        CLIMATE_MEASUREMENT if subject[0] == "global temperature" else (),
        named_model,
        subject_mentions,
        CLIMATE_CONTEXT_PATTERN
        if subject[0] == "global temperature"
        else platform_position_pattern(subject)
        if platform_restriction
        else election_position_pattern(title) or price_target_pattern(title),
        platform_restriction=platform_restriction,
    )
