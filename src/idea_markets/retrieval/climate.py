"""Lexical context for global temperature records and anomaly thresholds.

Use this expression only on climate measurement contracts. It retrieves candidate
observations and related forecasts. The stance and context checks still determine
whether a post actually predicts the contract.
"""

# Shared Python / ClickHouse RE2 syntax. ClickHouse HTTP String parameters
# interpret a backslash-b as a backspace, so express token boundaries explicitly.
_LEFT = r"(?:^|[^a-z0-9_])"
_RIGHT = r"(?:$|[^a-z0-9_])"


def _bounded(expression):
    return f"{_LEFT}(?:{expression}){_RIGHT}"


def _near(first, second, span=80):
    # Adjacent terms share one delimiter. Keep both token boundaries for longer gaps.
    gap = rf"(?:[^a-z0-9_]|[^a-z0-9_].{{0,{span}}}[^a-z0-9_])"
    return _bounded(rf"(?:{first}){gap}(?:{second})|(?:{second}){gap}(?:{first})")


_DATASET = _bounded(
    r"gistemp(?:v?4)?|hadcrut(?:[345])?|hadsst(?:[34])?|noaaglobaltemp|"
    r"climate[ -]?reanaly[sz]er|copernicusecmwf"
)
_DATA_PROVIDER = r"berkeley[ -]?earth|copernicus(?: climate)?|nasa[ -]?giss|noaa[ -]?ncei|era[ -]?5"
_MEASUREMENT = (
    r"climate|temperature(?:s)?|temps?|warmest|hottest|warming|anomal(?:y|ies)|"
    r"land[ -]ocean|el ni[nñ]o|la ni[nñ]a|climatolog(?:y|ical)|reanalysis"
)
_DEGREES = r"[0-6](?:[.,][0-9]{1,2})?[ ]*(?:[°º˚][ ]*[cf]|degrees?[ ]*[cf]?|c)"
_CLIMATE_FRAME = (
    r"(?:global|anthropogenic) (?:heating|warming|cooling)|climate|pre[- ]?industrial|"
    r"baseline|warming threshold|degrees? of warming|warming to|warming by|"
    r"paris (?:accord|agreement)|"
    r"global temperatures?"
)
_ENSO = r"el ni[nñ]o|la ni[nñ]a|enso"
_OCEAN_FRAME = (
    r"warming|warmth|temperature(?:s)?|temps?|anomal(?:y|ies)|extreme|extremes|"
    r"warmest|hottest|record[- ]breaking|hotter than"
)
_GLOBAL_CHANGE = _bounded(
    r"(?:earth|planet|world) (?:has been|has|is|keeps|continues|is getting) "
    r"(?:getting |to |steadily |generally )?(?:warmer|warming|hotter|heating up|cooling)"
)

CLIMATE_CONTEXT_PATTERNS = {
    "Named temperature series": _DATASET,
    "Data provider and climate measurement": _near(_DATA_PROVIDER, _MEASUREMENT),
    "Warming in degrees": _near(_DEGREES, _CLIMATE_FRAME),
    "Dated warming threshold": _near(
        r"(?:breached|surpassed|crossed|exceeded|heading for)",
        r"[0-4][.,][0-9]{1,2}[ ]*[°º˚][ ]*c[ ]+(?:in|by|since)[ ]+(?:19|20)[0-9]{2}",
        18,
    ),
    "Ocean temperature measurements": _bounded(
        r"sea[- ]surface (?:temps?|temperatures?)|ocean (?:temps?|temperatures?|heat content)"
    ),
    "El Niño or La Niña and temperature": _near(_ENSO, _OCEAN_FRAME, 100),
    "Planetary warming or cooling": _GLOBAL_CHANGE,
    "Temperature anomaly maps": _near(
        r"temperature anomal(?:y|ies)", r"map|maps|mapped|globe|dataset"
    ),
}
CLIMATE_CONTEXT_PATTERN = "(?is)(?:" + "|".join(CLIMATE_CONTEXT_PATTERNS.values()) + ")"
