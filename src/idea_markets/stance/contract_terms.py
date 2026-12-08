"""Reviewed YES definitions from the pilot's venue rules, keyed by stable listing ID.

Polymarket source: gamma-api.polymarket.com/markets/{id}, description.
Kalshi source: trade-api/v2/{historical/,}markets/{ticker}, rules_primary/rules_secondary.
Only measurement definitions and prospective conditions are transcribed. Historical context,
editorial updates and settlement commentary from venue descriptions are excluded. Entries
summarize the conditions most relevant to coding posts, not the entire legal contract.
"""

from idea_markets.cohorts.metadata import CONDITIONS

REVIEWED_YES_CONDITIONS = {
    "kalshi:TIKTOKBAN-24DEC31": (
        "The US federal TikTok ban must take effect under the December 2024 deadline. A prohibition on "
        "transactions with ByteDance/TikTok or on maintaining or distributing TikTok qualifies."
    ),
    "polymarket:253727": (
        "Kamala Harris receives the most votes nationwide in the 2024 US presidential election. "
        "A tie is broken alphabetically by last name."
    ),
    "polymarket:680392": (
        "By January 31, 2026 at 11:59 PM ET, the US Office of Personnel Management announces "
        "another federal shutdown due to a lapse in appropriations. A partial shutdown counts."
    ),
    "polymarket:562802": (
        "Democrats win a majority of voting seats in the US House in the 2026 midterms, "
        "including qualifying runoffs. With no majority, the party of the first elected "
        "Speaker controls the chamber."
    ),
    "polymarket:504420": (
        "The first release of NASA GISTEMP's global land-ocean temperature anomaly for August "
        "2024 is strictly higher than every earlier August. A tie is insufficient."
    ),
    "polymarket:562793": (
        "Democrats win a Senate voting-seat majority after the 2026 US midterms, or half the "
        "seats plus the vice presidency. Residual ambiguity uses the first selected president "
        "pro tempore's affiliation. Qualifying runoffs count."
    ),
    "polymarket:537692": (
        "OpenAI publicly releases GPT-5 or a recognized GPT-4 successor by July 31, 2025 at "
        "11:59 PM ET. An open beta or rolling public waitlist qualifies. Private access and "
        "GPT-4.5 do not qualify."
    ),
    "polymarket:2589812": (
        "The October 27–28, 2026 FOMC decision puts the upper bound of the federal funds "
        "target range in the no-change bracket relative to its premeeting level. Nonstandard "
        "changes are rounded to the nearest 25 basis points under the venue rules."
    ),
    "polymarket:500610": (
        "The FDIC lists a US bank with a closing date from April 1 through April 30, 2024."
    ),
    "polymarket:253591": (
        "Donald Trump wins the presidency in the 2024 US election. The contract uses agreement "
        "of AP, Fox News and NBC, or the inauguration if their calls differ."
    ),
    "polymarket:2534929": (
        "By July 1, 2026 at 11:59 PM ET Anthropic publicly restores US customer access to "
        "Claude Fable 5, Claude Mythos or a confirmed equivalent. Open beta or a public "
        "rolling waitlist qualifies; closed private access alone is insufficient."
    ),
    "polymarket:548296": (
        "By June 30, 2025 at 11:59 PM ET the general public can summon and ride a Tesla taxi "
        "without a human actively driving onboard or remotely. Invite-only tests, driver-seat "
        "safety drivers, demos and private FSD software alone are insufficient."
    ),
    "polymarket:556033": (
        "Lighter launches a swappable token by December 31, 2025 at 11:59 PM ET, and 24 hours "
        "after launch its fully diluted valuation is strictly above $2 billion on the most "
        "liquid price source."
    ),
    "polymarket:254432": (
        "An ETH/USDT 30-minute candle high on Binance exceeds $4,868 by December 31, 2024 "
        "at 11:59 PM ET, with a fallback to credible sources if Binance is unavailable."
    ),
    "polymarket:516863": (
        "A Binance BTC/USDT one-minute candle high reaches at least $200,000 between "
        "December 30, 2024 at 8 PM ET and December 31, 2025 at 11:59 PM ET."
    ),
    "polymarket:516938": (
        "The first release of NASA's 2025 annual global land-ocean temperature anomaly "
        "exceeds every previous year in that series. Later revisions do not change the result."
    ),
    "polymarket:501363": (
        "NOAA names fewer than 16 storms in the 2024 Atlantic season, June 1–November 30. "
        "A storm formed earlier counts if active during the season."
    ),
    "polymarket:254007": (
        "Argentina actually begins a US-dollar peg or adopts USD as legal tender during 2024 "
        "ET. The peg may be other than one-to-one. An announcement alone is insufficient."
    ),
    "polymarket:2270330": (
        "By June 15, 2026 at 11:59 PM ET, Iran and the United States both sign, formally adopt "
        "or publicly confirm an agreement to end military hostilities on a lasting basis. "
        "A temporary ceasefire or ongoing talks alone are insufficient."
    ),
    "polymarket:1198423": (
        "By February 28, 2026 ET, a qualifying US air, drone or missile strike impacts Iranian "
        "territory or an official Iranian embassy or consulate after the market opens."
    ),
    "polymarket:601826": (
        "Flávio Bolsonaro wins the 2026 Brazilian presidency, including a possible second round."
    ),
    "polymarket:897817": (
        "OpenAI next releases a new general-purpose frontier model to the public on December "
        "11, 2025 ET. Open beta or a public rolling waitlist qualifies. Specialized or "
        "cost-optimized variants alone are insufficient."
    ),
    "polymarket:2412744": (
        "Anthropic IPOs by December 31, 2027 at 11:59 PM ET and its market capitalization at "
        "the first trading day's closing price is strictly below $1.25 trillion. Private "
        "round valuations and the IPO opening price measure different things."
    ),
    "kalshi:KXOAIANTH-40-OAI": (
        "OpenAI is the first of OpenAI and Anthropic to confirm an IPO, before January 1, 2040."
    ),
    "polymarket:566331": (
        "By December 31, 2025 at 11:59 PM ET a public real-money trade takes place on a "
        "regulated designated contract market operated by Polymarket."
    ),
    "polymarket:565930": (
        "By June 30, 2026 at 11:59 PM ET Tesla publicly releases unsupervised FSD on public "
        "roads through a generally accessible ride service, vehicle sale or update. It cannot "
        "require a human driver or occupant to continuously supervise."
    ),
    "polymarket:631291": (
        "Saudi Aramco ranks second among companies worldwide by market capitalization at "
        "market close on November 30, 2025."
    ),
    "polymarket:5170735": (
        "During October 2026 ET, the final high of at least one Binance BTC/USDT one-minute "
        "candle is $87,500 or higher."
    ),
    "polymarket:506006": (
        "The first release of NASA's 2024 annual global land-ocean temperature anomaly is "
        "between 1.22°C and 1.24°C inclusive."
    ),
    "polymarket:572469": (
        "By December 31, 2026 at 11:59 PM ET Donald Trump's next formal nomination message "
        "to the US Senate for Fed chair names Kevin Warsh. An acting appointment alone is "
        "insufficient."
    ),
    "polymarket:1467766": (
        "On a trading day through the last trading day of March 2026 the official CME "
        "settlement price for active-month CL crude oil futures reaches at least $100. "
        "Intraday highs, Brent prices and spot prices are different measurements."
    ),
    "polymarket:2100981": (
        "Likud wins the most Knesset seats in Israel's 2026 legislative election. Ties use "
        "valid votes for the list, then alphabetical order."
    ),
    "polymarket:4824602": (
        "Student List – Students Win takes the most seats in the 2026 Serbian National "
        "Assembly election. Ties use valid votes received, then alphabetical order."
    ),
}


# Expansion summaries were transcribed and reviewed against native contract records.
# The adjacent provenance includes source URLs, rules hashes and known wording changes.
REVIEWED_YES_CONDITIONS.update({
    key: record["native_yes_condition"] for key, record in CONDITIONS.items()
})
