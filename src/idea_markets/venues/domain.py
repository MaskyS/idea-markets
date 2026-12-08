"""Deterministic open-time platform category -> Domain mapper.

Inputs are fields known when a market opens (platform category, tags, group slugs, title).
Never pass resolution text. The mapping is a fixed lookup, then an ordered keyword table;
the first rule that fires wins, and sports always wins so the sentinel stratum stays clean.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from idea_markets.contracts import IN_DOMAIN_SET, Domain, Platform

DOMAIN_MAPPER_VERSION = "domain-v2"

# Broad venue catch-all categories that should defer to specific title keywords when available.
BROAD_CATEGORIES: frozenset[str] = frozenset(
    {
        "politics",
        "politics-default",
        "elections",
        "geopolitics",
        "world",
        "world-default",
        "science",
        "science and technology",
        "technology",
        "technology-default",
        "tech",
        "startups",
        "big tech",
        "financials",
        "finance",
        "economics",
        "economy",
        "companies",
        "business",
    }
)

# Exact (normalized) category labels seen on the four venues.
CATEGORY_TABLE: dict[str, Domain] = {
    # sports (sentinel)
    "sports": Domain.SPORTS_SENTINEL,
    "sport": Domain.SPORTS_SENTINEL,
    "esports": Domain.SPORTS_SENTINEL,
    "nba": Domain.SPORTS_SENTINEL,
    "nfl": Domain.SPORTS_SENTINEL,
    "soccer": Domain.SPORTS_SENTINEL,
    "sports-default": Domain.SPORTS_SENTINEL,
    # AI / ML
    "ai": Domain.AI_ML,
    "artificial intelligence": Domain.AI_ML,
    "ai-default": Domain.AI_ML,
    "technology-and-ai": Domain.AI_ML,
    "openai": Domain.AI_ML,
    "llm": Domain.AI_ML,
    # tech / startups
    "tech": Domain.TECH_STARTUPS,
    "technology": Domain.TECH_STARTUPS,
    "technology-default": Domain.TECH_STARTUPS,
    "science and technology": Domain.TECH_STARTUPS,
    "companies": Domain.TECH_STARTUPS,
    "startups": Domain.TECH_STARTUPS,
    "big tech": Domain.TECH_STARTUPS,
    # crypto
    "crypto": Domain.CRYPTO,
    "cryptocurrency": Domain.CRYPTO,
    "crypto-speculation": Domain.CRYPTO,
    "bitcoin": Domain.CRYPTO,
    # science / health
    "science": Domain.SCIENCE_HEALTH,
    "health": Domain.SCIENCE_HEALTH,
    "health-pandemics": Domain.SCIENCE_HEALTH,
    "biology": Domain.SCIENCE_HEALTH,
    "space": Domain.SCIENCE_HEALTH,
    "climate and weather": Domain.SCIENCE_HEALTH,
    "climate": Domain.SCIENCE_HEALTH,
    "natural-sciences": Domain.SCIENCE_HEALTH,
    # internet culture
    "internet culture": Domain.INTERNET_CULTURE,
    "social": Domain.INTERNET_CULTURE,
    "social media": Domain.INTERNET_CULTURE,
    "mentions": Domain.INTERNET_CULTURE,
    "twitter": Domain.INTERNET_CULTURE,
    "memes": Domain.INTERNET_CULTURE,
    "manifold-6748e065087e": Domain.INTERNET_CULTURE,
    # US politics
    "politics": Domain.US_POLITICS,
    "us politics": Domain.US_POLITICS,
    "us-politics": Domain.US_POLITICS,
    "politics-default": Domain.US_POLITICS,
    "elections": Domain.US_POLITICS,
    "us-elections": Domain.US_POLITICS,
    # geopolitics
    "geopolitics": Domain.GEOPOLITICS,
    "world": Domain.GEOPOLITICS,
    "world-default": Domain.GEOPOLITICS,
    "global politics": Domain.GEOPOLITICS,
    "ukraine-russia": Domain.GEOPOLITICS,
    "middle east": Domain.GEOPOLITICS,
    # macro / finance
    "economics": Domain.MACRO_FINANCE,
    "economy": Domain.MACRO_FINANCE,
    "financials": Domain.MACRO_FINANCE,
    "finance": Domain.MACRO_FINANCE,
    "business": Domain.MACRO_FINANCE,
    "fed": Domain.MACRO_FINANCE,
    "economics-default": Domain.MACRO_FINANCE,
    # entertainment
    "entertainment": Domain.ENTERTAINMENT,
    "pop culture": Domain.ENTERTAINMENT,
    "pop-culture": Domain.ENTERTAINMENT,
    "culture": Domain.ENTERTAINMENT,
    "movies": Domain.ENTERTAINMENT,
    "music": Domain.ENTERTAINMENT,
    "awards": Domain.ENTERTAINMENT,
}

# Ordered keyword rules over title (+ category/tags). Sports always first (sentinel wins).
KEYWORD_RULES: tuple[tuple[Domain, tuple[str, ...]], ...] = (
    (
        Domain.SPORTS_SENTINEL,
        (
            "nba", "nfl", "nhl", "mlb", "ufc", "premier league", "champions league",
            "world cup", "super bowl", "grand slam", "atp", "wta", "f1", "formula 1",
            "olympic", "playoffs", "match winner", "touchdown", "goals", "world series",
            "stanley cup", "la liga", "serie a", "bundesliga", "ncaa",
        ),
    ),
    (
        Domain.AI_ML,
        (
            "openai", "gpt", "gpt-5", "gpt-4", "gpt-4.5", "chatgpt", "anthropic", "claude",
            "gemini", "deepseek", "grok", "llama", "llm", "artificial intelligence", "deepmind",
            "agi", "arc-agi", "ai model", "best ai", "top ai", "frontier model", "turing test",
            "imo gold", "ai win gold", "superintelligence", "o3", "o4", "mistral", "xai",
            "chatbot arena", "lmarena",
        ),
    ),
    (
        Domain.CRYPTO,
        (
            "bitcoin", "btc", "ethereum", "eth", "solana", "crypto", "stablecoin",
            "microstrategy", "coinbase", "memecoin", "dogecoin", "xrp", "ripple",
            "satoshi", "launch a coin", "hyperliquid", "monad", "megaeth", "fdv",
            "bitcoin reserve", "eth etf", "solana etf",
        ),
    ),
    (
        Domain.ENTERTAINMENT,
        (
            "oscar", "grammy", "box office", "highest grossing", "album", "movie",
            "emmy", "game of the year", "james bond", "gta 6", "gta vi", "taylor swift",
        ),
    ),
    (
        Domain.INTERNET_CULTURE,
        (
            "wear a suit", "elon musk post", "mrbeast", "searched person on google",
            "how many tweets",
        ),
    ),
    (
        Domain.SCIENCE_HEALTH,
        (
            "vaccine", "pandemic", "fda", "superconduct", "lk-99", "nasa", "measles",
            "covid", "climate", "hottest", "global heat", "temperature increase",
            "degrees celsius", "riemann", "millennium prize", "bird flu", "h5n1",
            "nuclear fusion", "hurricane", "named storms", "tropical storms",
            "aliens", "mars", "asteroid", "nobel prize", "math olympiad", "pheic",
        ),
    ),
    (
        Domain.MACRO_FINANCE,
        (
            "fed", "federal reserve", "fomc", "fed chair", "jerome powell", "interest rate",
            "rate cut", "rate hike", "basis points", "bps", "cpi", "inflation", "gdp",
            "recession", "s&p", "nasdaq", "unemployment", "jobless claims", "tariff",
            "tariffs", "bank failure", "dollarize", "trillionaire", "debt ceiling",
            "treasury", "crude oil", "wti",
        ),
    ),
    (
        Domain.TECH_STARTUPS,
        (
            "apple", "google", "tesla", "fsd", "full self driving", "full self-driving",
            "spacex", "starship", "ipo", "startup", "nvidia", "jensen huang", "microsoft",
            "meta", "tiktok", "largest company", "biggest company", "stripe", "klarna",
            "robotaxi", "autonomous", "polymarket", "kalshi", "bytedance", "amazon",
            "semiconductor", "tsmc",
        ),
    ),
    (
        Domain.GEOPOLITICS,
        (
            "ukraine", "russia", "putin", "zelenskyy", "china", "xi jinping", "taiwan",
            "israel", "israeli", "iran", "iranian", "khamenei", "hezbollah", "gaza",
            "hamas", "nato", "ceasefire", "war", "strikes iran", "peace deal", "g7",
            "pope", "vatican", "romania", "brazil", "brazilian", "south korea", "korean",
            "dutch", "netherlands", "france", "french", "germany", "german", "sweden",
            "ethiopia", "serbia", "greenland", "prime minister", "eu ", "european union",
            "venezuela", "maduro", "north korea", "strait of hormuz", "brics",
        ),
    ),
    (
        Domain.US_POLITICS,
        (
            "president", "presidential", "popular vote", "electoral", "senate", "congress",
            "trump", "biden", "harris", "vance", "democrat", "democratic", "republican",
            "governor", "mayor", "mamdani", "cuomo", "inaugurated", "supreme court",
            "cabinet", "primary", "midterm", "midterms", "house of representatives",
            "win the house", "us house", "house seats", "white house", "impeach",
            "government shutdown", "federal government",
        ),
    ),
    (Domain.INTERNET_CULTURE, ("tweet", "twitter", "youtube")),
)


@dataclass(frozen=True)
class DomainAssignment:
    domain: Domain
    in_domain: bool
    is_sports_sentinel: bool
    source: str  # category | tag | keyword | default
    matched: str = ""
    mapper_version: str = DOMAIN_MAPPER_VERSION


def _norm(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip().lower().replace("_", " "))


def domain_group(domain: Domain) -> str:
    """Three-way split used by H2: in_domain | out_of_domain | sports_sentinel."""
    if domain == Domain.SPORTS_SENTINEL:
        return "sports_sentinel"
    return "in_domain" if domain in IN_DOMAIN_SET else "out_of_domain"


def _assign(domain: Domain, source: str, matched: str) -> DomainAssignment:
    return DomainAssignment(
        domain=domain,
        in_domain=domain in IN_DOMAIN_SET,
        is_sports_sentinel=domain == Domain.SPORTS_SENTINEL,
        source=source,
        matched=matched,
    )


def map_domain(
    platform: Platform | str,
    category: str | None = "",
    tags: Iterable[str] = (),
    title: str = "",
) -> DomainAssignment:
    """Map open-time metadata to a Domain. Deterministic and order-stable."""
    del platform  # the tables already cover every venue's vocabulary; kept for the signature
    cat = _norm(category or "")
    tag_list = [_norm(t) for t in tags if t]
    labels = ([cat] if cat else []) + tag_list
    # Sports anywhere in the labels wins, so a "Politics, Sports" tag pair stays sentinel.
    for label in labels:
        if CATEGORY_TABLE.get(label) == Domain.SPORTS_SENTINEL:
            return _assign(Domain.SPORTS_SENTINEL, "category" if label == cat else "tag", label)
    # Venues also tag autonomous vehicle deployments as AI. The product-launch
    # question belongs with tech companies, alongside Tesla FSD and robotaxi services.
    vehicle = re.search(r"\b(?:robotaxis?|fsd|full self[- ]driving)\b", title, re.IGNORECASE)
    if vehicle and "tesla" in title.lower():
        return _assign(Domain.TECH_STARTUPS, "keyword", vehicle.group().lower())
    # Check narrow, specific venue category / tag first; broad catch-alls defer to title keywords.
    if cat and cat in CATEGORY_TABLE and cat not in BROAD_CATEGORIES:
        return _assign(CATEGORY_TABLE[cat], "category", cat)
    for label in tag_list:
        if label in CATEGORY_TABLE and label not in BROAD_CATEGORIES:
            return _assign(CATEGORY_TABLE[label], "tag", label)
    haystack = " " + " ".join([_norm(title)] + labels) + " "
    for domain, keywords in KEYWORD_RULES:
        for kw in keywords:
            if re.search(r"(?<![a-z0-9])" + re.escape(kw.strip()) + r"(?![a-z0-9])", haystack):
                return _assign(domain, "keyword", kw.strip())
    if cat and cat in CATEGORY_TABLE:
        return _assign(CATEGORY_TABLE[cat], "category", cat)
    for label in tag_list:
        if label in CATEGORY_TABLE:
            return _assign(CATEGORY_TABLE[label], "tag", label)
    return _assign(Domain.MIXED_OTHER, "default", "")
