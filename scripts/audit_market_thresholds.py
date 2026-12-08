"""Search five pilot contracts' pre-headline export windows for independent diagnostic candidates."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from idea_markets.retrieval.clickhouse import EXPORT_ORIGINAL, WINDOW, ClickHouse
from idea_markets.retrieval.price_targets import price_target_pattern

SNAPSHOT = Path(__file__).resolve().parents[1] / "site" / "snapshot.json"
# A price target above a strike can imply a crossing, even without repeating the strike.
# Pattern hits remain candidates: the unit, author's position, instrument and date need review.
PROBES = {
    "polymarket:254432": (
        r"\b(?:eth|ethereum|ether)\b",
        (
            r"\b(?:ath|all[ -]time highs?|new highs?|record highs?|4[,.]?868|4[.,]?[89][0-9]{2}|"
            r"(?:[5-9]|1[0-9]|20)\s?(?:k|,?000))\b"
        ),
    ),
    "polymarket:516863": (
        r"\b(?:bitcoin|btc|xbt)\b",
        r"\b(?:[2-9][0-9]{2}\s?(?:k|,?000|thousand)|(?:one|1) million|1m)\b",
    ),
    "polymarket:1467766": (
        r"\b(?:oil|crude|wti|west texas|nymex|cl1|cl=f)\b|\$cl\b",
        r"\b(?:[89][05]|1[0-9][05]|200|triple[ -]digit|three[ -]digit)\b",
    ),
    "polymarket:2589812": (
        r"\b(?:fed|fomc|federal reserve|warsh|federal funds)\b",
        r"\b(?:october|oct|this month|this meeting|next meeting|hold(?:s|ing)?|no (?:cut|hike|change)|pause[sd]?)\b",
    ),
    "polymarket:631291": (r"\baramco\b", r"."),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument(
        "--price-targets",
        action="store_true",
        help="Measure the narrower per-coin retrieval pattern on every applicable contract.",
    )
    parser.add_argument(
        "--rows", action="store_true", help="Print verified public text for review."
    )
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_bytes())["claims"]}
    probes = PROBES
    if args.price_targets:
        probes = {
            key: (pattern, ".")
            for key, claim in claims.items()
            if (pattern := price_target_pattern(claim["title"]))
        }
    store = ClickHouse()
    try:
        digest = store.assert_snapshot()
        for key, (subject, threshold) in probes.items():
            claim = claims[key]
            cutoff = datetime.fromisoformat(claim["headline"]["t"]) - timedelta(hours=1)
            selected = {
                t["tweet_id"]
                for t in claim["tweets"]
                if datetime.fromisoformat(t["created_at"]) <= cutoff
            }
            rows = store._rows(
                "SELECT tweet_id, account_id, created_at, full_text, reply_to_tweet_id, quoted_tweet_id "
                "FROM community_archive.export_tweets WHERE "
                + WINDOW
                + " AND "
                + EXPORT_ORIGINAL
                + " AND match(full_text, unhex({subject:String})) AND match(full_text, unhex({threshold:String})) "
                "ORDER BY created_at, tweet_id",
                start=claim["open_ts"],
                end=cutoff.isoformat(),
                subject=(subject if args.price_targets else "(?i)" + subject).encode().hex(),
                threshold=("(?i)" + threshold).encode().hex(),
            )
            print(
                json.dumps(
                    {
                        "claim": key,
                        "start": claim["open_ts"],
                        "cutoff": cutoff.isoformat(),
                        "snapshot": digest,
                        "probe_hits": len(rows),
                        "selected_overlap": sum(r["tweet_id"] in selected for r in rows),
                        "scored_by_cutoff": len(selected),
                    }
                )
            )
            if args.rows:
                for r in rows:
                    print(json.dumps({"claim": key, "selected": r["tweet_id"] in selected, **r}))
        store.assert_snapshot()
    finally:
        store.close()


if __name__ == "__main__":
    main()
