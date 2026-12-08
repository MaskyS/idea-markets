"""Count independently specified subject and topic mentions on the frozen local archive."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from idea_markets.retrieval.clickhouse import ClickHouse


def measure(store, claim, subject, topic):
    retrieval = claim["retrieval"]
    if store.assert_snapshot() != retrieval["archive_snapshot"]:
        raise ValueError("Archive snapshot changed")
    start = retrieval["bins"][0]["start"]
    end = retrieval["bins"][-1]["end"]
    year = datetime.fromisoformat(end).year
    rows = store._rows(
        """SELECT period, count() AS subject_posts, uniqExact(account_id) AS subject_authors,
                   countIf(on_topic) AS subject_and_topic, uniqExactIf(account_id, on_topic) AS topic_authors
           FROM (
               SELECT account_id, match(full_text, unhex({topic:String})) AS on_topic,
                      arrayJoin(arrayFilter(x -> x != '', [
                          'entire archive',
                          if(toYear(created_at) = {year:UInt16}, 'cutoff calendar year', ''),
                          if(created_at >= parseDateTime64BestEffort({start:String}, 6, 'UTC') AND
                             created_at <= parseDateTime64BestEffort({end:String}, 6, 'UTC'), 'search window', ''),
                          if(created_at > parseDateTime64BestEffort({end:String}, 6, 'UTC') AND
                             created_at <= parseDateTime64BestEffort({close:String}, 6, 'UTC'), 'after cutoff to venue close', '')
                      ])) AS period
               FROM community_archive.tweets_serving
               WHERE is_retweet = 0 AND match(full_text, unhex({subject:String})))
           GROUP BY period ORDER BY period""",
        year=year,
        start=start,
        end=end,
        close=claim["resolution_ts"],
        subject=subject.encode().hex(),
        topic=topic.encode().hex(),
    )
    return {
        "claim_id": claim["id"],
        "title": claim["title"],
        "subject": subject,
        "topic": topic,
        "snapshot": retrieval["archive_snapshot"],
        "start": start,
        "end": end,
        "venue_close": claim["resolution_ts"],
        "periods": {
            row["period"]: {k: int(v) for k, v in row.items() if k != "period"} for row in rows
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=Path("site/snapshot.json"))
    parser.add_argument(
        "--probes",
        type=Path,
        default=Path("fixtures/archive/popular_subject_counts.json"),
        help="JSON array of claim_id, subject, topic (RE2 expressions)",
    )
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_text())["claims"]}
    store = ClickHouse()
    try:
        results = [
            measure(store, claims[p["claim_id"]], p["subject"], p["topic"])
            for p in json.loads(args.probes.read_text())
        ]
        store.assert_snapshot()
        print(json.dumps(results, indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    main()
