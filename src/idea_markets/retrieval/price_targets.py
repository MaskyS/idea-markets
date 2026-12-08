"""A bounded ClickHouse RE2 query for forecasts that omit the market's exact strike."""

import re

_ASSETS = {
    "btc": (r"(?:bitcoin|btc|xbt)", r"[1-9][0-9]{1,2}", r"|[1-9](?:\.[0-9]{1,2})?\s?(?:m|million)"),
    "eth": (r"(?:ethereum|ether|eth)", r"[1-9][0-9]?", ""),
}
_NON_PRICE = re.compile(
    r"\b(?:market cap(?:italization)?|supply|dominance|gas|fees?|staking|etfs?|"
    r"revenue|volume|reserves?|treasury|tvl|hashrate|holdings?|purchases?|buy|own|hold)\b",
    re.IGNORECASE,
)


def price_target_pattern(title: str) -> str | None:
    """Return a price-language candidate query for single-asset USD threshold/ATH markets.

    Bidirectional targets can support either side. The stance scorer still assesses the
    contract's cutoff, venue, conditionality and the author's actual position.
    """
    if _NON_PRICE.search(title):
        return None
    assets = [
        spec for spec in _ASSETS.values() if re.search(rf"\b{spec[0]}\b", title, re.IGNORECASE)
    ]
    if len(assets) != 1:
        return None
    names, thousands, millions = assets[0]
    asset = rf"\b{names}\b"
    is_price_market = re.search(
        rf"{asset}(?:['’]s)?\s+(?:(?:price|hit|reach|break|pass|exceed|trade|close|"
        rf"be|go|rise|fall|at|above|below|over|under|to|by|or)\s+){{0,5}}\$\s*\d"
        rf"|\ball[ -]time[ -]high\b|\bath\b",
        title,
        re.IGNORECASE,
    )
    if not is_price_market:
        return None
    # Both comma-separated and plain dollar prices appear in archive originals. A direction
    # or per-coin phrase is required so an adjacent account balance alone cannot qualify.
    # A shared k suffix covers range notation such as "$5-7k".
    amount = (
        rf"\$?\s?(?:{thousands}(?:\.[0-9]{{1,2}})?"
        rf"(?:\s?[-–]\s?\$?{thousands})?\s?(?:k|thousand)|{thousands},?[0-9]{{3}}"
        rf"{millions})\b"
    )
    modal = r"(?:(?:will|could|may|should|might|can|must|is going to|has to|won't|will not|to)\s+)?"
    motion = (
        r"(?:to|at|above|below|under|over|hit(?:s)?|reach(?:es)?|break(?:s)?|touch(?:es)?|"
        r"(?:climbs?|falls?|drops?|rall(?:y|ies)|rises?|go(?:es)?|trades?|heads?|runs?|crash(?:es)?)\s+(?:to|at|above|below|under|over))"
    )
    # Explicit author forecast following the asset name. Restrict what may intervene so a
    # second ticker or a different metric cannot borrow the first ticker's target.
    forecast = (
        r"(?:i(?:'m|’m| am)?\s+)?(?:expect(?:ing)?|predict(?:ing)?|forecast(?:ing)?|target(?:ing)?)"
        r"\s+(?:(?:nearly|about|around|roughly|at|least|to|hit|see|reach|this|year|by|eoy|"
        r"end|of|the|[0-9]{1,2}x|20[0-9]{2})\s+){0,9}"
    )
    time_path = (
        r"(?:flat|sideways|rangebound)\s+(?:for\s+)?[0-9]{1,2}(?:[-–][0-9]{1,2})?\s+"
        r"(?:days?|weeks?|months?)[,;]?\s+(?:then|before)\s+"
    )
    return (
        rf"(?i)(?:{asset}\s+(?:price\s+)?(?:{time_path})?{modal}{motion}\s+{amount}"
        rf"|{asset}[\s.,:!–—-]{{1,8}}{forecast}{amount}"
        rf"|(?:target|forecast|prediction)\s+(?:for\s+)?\$?{asset}\s+(?:is\s+|will be\s+|of\s+)?{amount}"
        rf"|{amount}\s+(?:per\s+|a\s+){asset})"
    )
