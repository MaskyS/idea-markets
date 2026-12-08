"""Audit climate temperature coverage across the frozen archive, without running a scorer.

Set the local ClickHouse credentials, then run
`python scripts/audit_climate_coverage.py [--rows]`. Each JSON summary reports
unique original posts and authors, before listing, through the embargoed headline,
and after the headline through the last retrieval cutoff. The broad probe includes
ambiguous terms on purpose, providing a check independent of production retrieval.
"""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse
from idea_markets.retrieval.climate import CLIMATE_CONTEXT_PATTERN

SNAPSHOT = Path(__file__).resolve().parents[1] / "site" / "snapshot.json"
CLAIMS = ("polymarket:516938", "polymarket:504420", "polymarket:506006")

BROAD_PROBES = {
    "series": (
        r"(?i)\b(?:giss.?temp\w*|had.?crut\w*|had.?sst\d*|jra.?55|erai|era.?5|berkeley.?earth|"
        r"climate.?reanaly[sz]er|climate.?of.?gavin|coperni[ck]us\w*|coopernicus\w*|giss.?nasa|"
        r"nasa.?giss|ncei|nasa.?temp|noaa.?global.?temp|noaa.?climate|noaa.?ncei|carbonbrief|"
        r"global.?land.?ocean|land.?ocean.?temperature|ncep.?ncar)\b"
    ),
    "rank": (
        r"(?i)\b(?:warmest|hottest|coldest|coolest|hotter|warmer|colder|cooler|heat|temperature|"
        r"temp)\b.{0,60}(?:ever recorded|record(?:ed)? (?:warmth|heat|history)|since records|"
        r"instrumental record|on (?:the )?record|record[- ]break|ever measured|year on|"
        r"than (?:any|all|every|20\d\d|last year|this year|previous)|in (?:human|"
        r"recorded) history|globally|worldwide)|\b(?:record[- ]breaking|all[- ]time|global|"
        r"planetary)\b.{0,35}\b(?:warmth|warmest|heat|temperatures?|heating|temp|warmed|"
        r"warming)\b"
    ),
    "period": (
        r"(?i)\b(?:warmest|hottest|coldest|coolest)[ -]+(?:year|month|august|summer|winter)|"
        r"\b(?:20(?:24|25)|this year|last year|next year|august)\b.{0,60}\b(?:warmest|hottest|"
        r"coolest|coldest)\b"
    ),
    "metric": (
        r"(?i)\b(?:temperature|temp|warming|climate|surface air|sea surface|sst|ocean|"
        r"climatology)\b.{0,50}\b(?:anomal(?:y|ies)|baseline|1[.,][0-9]+\s*(?:degrees|°?c\b)|"
        r"pre.?industrial|historical average|long[- ]term average|record high)|\b(?:temperature|"
        r"heat|warming|warmth)[- ]?records?\b|\b(?:year[- ]to[- ]date|global mean|global average|"
        r"globally averaged|global surface|pre[- ]?industrial|"
        r"climatological baseline)\b.{0,65}\b(?:heat|degrees|warmer|warmed|warming|temps?|"
        r"temperature|[0-9]?[.,][0-9]+[°º]?c\b)"
    ),
    "degree": (
        r"(?i)(?:\b1[.,][0-9]{1,2}\s*(?:[°º˚]\s*[cf]|degrees?))|(?:degrees?|"
        r"[º°]c)\s+(?:of (?:global )?(?:warming|cooling)|above (?:the )?(?:pre|historical|1850|"
        r"1951|20th|twentieth))"
    ),
    "planet": (
        r"(?i)\b(?:earth|planet|world|globe|oceans?)\b.{0,36}\b(?:is|has|are|gets?|getting|been|"
        r"keeps?|continues?)\b.{0,20}\b(?:warming|heating up|warmer|colder|hotter|cooler|warmed|"
        r"cooled)\b|\b(?:warming|cooling)\b.{0,18}\b(?:the planet|the globe|the oceans|"
        r"the earth)\b|\b(?:warming trend|warming rate|warming (?:has |is )?accelerat|"
        r"degrees of warming)\b"
    ),
    "ocean": (
        r"(?i)\b(?:sea[- ]surface temperatures?|ocean temperatures?|ocean heat content|"
        r"marine heatwaves?|el ni[nñ]o|la ni[nñ]a|ENSO)\b"
    ),
    "nonenglish": (
        r"(?i)(?:año más (?:cálido|caluroso)|récord de temperatura|année la plus chaude|"
        r"température mondiale|année la plus froide|année record de chaleur|wärmste[snr]? jahr|"
        r"全球(?:平均)?气温|全球(?:平均)?氣溫|有记录以来最热|史上最も暑い年|mais quente (?:já|da história)|ano mais quente)"
    ),
}

# A separate probe for posts that address a researcher or use another series
# identifier without climate vocabulary in the post itself.
EXTRA_PROVIDER = (
    r"(?i)\b(?:gistemp\w*|c3s|ersstv?\d|hadisst\d*|uah.?tlt|ratpac|woodfortrees|"
    r"hausfath(?:er)?|climateofgavin|ncep.?ncar|giss\.?nasa|ecmwf|berkeleyearth)\b"
)

# The same numbering is used in the SQL results and output summaries.
WINDOW_NAMES = ("prelisting_90_days", "open_through_headline", "after_headline")
PERIOD_SQL = """multiIf(
    created_at < parseDateTime64BestEffort({opened:String}, 6, 'UTC'), 0,
    created_at <= parseDateTime64BestEffort({cutoff:String}, 6, 'UTC'), 1, 2)"""
SOURCE = "FROM community_archive.tweets_serving PREWHERE is_retweet=0 AND " + WINDOW


def counts(rows):
    return {"posts": len(rows), "authors": len({r["account_id"] for r in rows})}


def audit(store, claim, include_rows):
    retrieval = claim["retrieval"]
    if retrieval["archive_snapshot"] != store.snapshot_id:
        raise ValueError("Report and local archive refer to different snapshots")
    bins = retrieval["bins"]
    opened = datetime.fromisoformat(bins[0]["start"])
    cutoff = datetime.fromisoformat(claim["headline"]["t"]) - timedelta(hours=1)
    window = {
        "start": (opened - timedelta(days=90)).isoformat(),
        "end": bins[-1]["end"],
        "opened": opened.isoformat(),
        "cutoff": cutoff.isoformat(),
    }
    totals = store._rows(
        f"SELECT {PERIOD_SQL} AS window_index, count() AS posts, uniqExact(account_id) AS authors "
        f"{SOURCE} GROUP BY window_index",
        **window,
    )
    probes = {**BROAD_PROBES, "targeted": CLIMATE_CONTEXT_PATTERN, "extra_provider": EXTRA_PROVIDER}
    # Hex transport preserves regex escapes through ClickHouse HTTP String parameters.
    checks = [f"match(full_text, unhex({{{key}:String}})) AS {key}" for key in probes]
    rows = store._rows(
        f"SELECT tweet_id, account_id, created_at, {PERIOD_SQL} AS window_index, "
        + ("full_text, " if include_rows else "")
        + ", ".join(checks)
        + f" {SOURCE} WHERE "
        + " OR ".join(probes)
        + " ORDER BY created_at, tweet_id",
        **window,
        **{key: value.encode().hex() for key, value in probes.items()},
    )
    scored = {tweet["tweet_id"] for tweet in claim["tweets"]}
    for i, name in enumerate(WINDOW_NAMES):
        period = [r for r in rows if r["window_index"] == i]
        eligible = next((r for r in totals if r["window_index"] == i), {})
        broad = [r for r in period if any(r[key] for key in BROAD_PROBES)]
        target = [r for r in period if r["targeted"]]
        print(
            json.dumps(
                {
                    "claim": claim["id"],
                    "snapshot": store.snapshot_id,
                    "window": name,
                    "boundaries": window,
                    "eligible_originals": {
                        k: int(eligible.get(k, 0)) for k in ("posts", "authors")
                    },
                    "either_probe": counts(
                        [r for r in period if r["targeted"] or any(r[k] for k in BROAD_PROBES)]
                    ),
                    "extra_provider": counts([r for r in period if r["extra_provider"]]),
                    "all_probes": counts(period),
                    "broad": counts(broad),
                    "production_context": counts(target),
                    "broad_by_family": {key: sum(r[key] for r in broad) for key in BROAD_PROBES},
                    "broad_scored_overlap": sum(r["tweet_id"] in scored for r in broad),
                    "production_context_scored_overlap": sum(
                        r["tweet_id"] in scored for r in target
                    ),
                    "unscored_production_context_ids": [
                        r["tweet_id"] for r in target if r["tweet_id"] not in scored
                    ],
                }
            )
        )
        if include_rows:
            for r in period:
                print(
                    json.dumps(
                        {
                            "claim": claim["id"],
                            "window": name,
                            "scored": r["tweet_id"] in scored,
                            **r,
                        }
                    )
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument(
        "--rows", action="store_true", help="Print public post text for manual review."
    )
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_bytes())["claims"]}
    store = ClickHouse()
    try:
        store.assert_snapshot()
        for key in CLAIMS:
            audit(store, claims[key], args.rows)
        store.assert_snapshot()
    finally:
        store.close()


if __name__ == "__main__":
    main()
