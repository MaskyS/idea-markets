"""Reproduce the December 2026 pilot audit without running a venue or stance model."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx

from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse
from idea_markets.retrieval.query import build_query

SNAPSHOT = Path(__file__).resolve().parents[1] / "site" / "snapshot.json"
CLIMATE = "polymarket:516938"
GPT = "polymarket:537692"
BTC = "manifold:hKB9iD8knG4R2RuSyyCu"
PROBES = {
    CLIMATE: (
        "warmest|hottest|temperatur|heat|warming|climate|copernicus|giss|nasa|berkeley earth",
        "2025|this year|next year|last year|on record|on track|year.to.date|global average",
    ),
    BTC: ("btc|bitcoin", "100[ .,]?000|100 ?k|six.figures?"),
    GPT: ("gpt[ -]?5", "july|august|this month|next month|next week"),
}
SEMANTIC_PROBES = [
    (CLIMATE, "Will 2025 set a new record for the warmest year globally, ahead of 2024?", 30),
    (
        CLIMATE,
        (
            "global mean surface temperature annual record, extreme planetary warmth compared "
            "with previous years"
        ),
        20,
    ),
    (
        GPT,
        (
            "I expect GPT5 to come out in August or September, rather than July. OpenAI is delaying "
            "its GPT-5 launch."
        ),
        20,
    ),
]
# Examples identified by reading, including positive and negative cases.
EXAMPLES = {
    "1757172939600834760",
    "1763655589211631926",
    "1798506620458020975",
    "1943019146461220896",
    "1935353074157068330",
    "1998739093321297934",
    "2104891647628636588",
    "1923394333312483429",
}


def bounds(claim):
    end = datetime.fromisoformat(claim["headline"]["t"]) - timedelta(hours=1)
    return {"start": claim["open_ts"], "end": end.isoformat()}


def hydrate(store, ids):
    if not ids:
        return {}
    rows = store._rows(
        """
        SELECT tweet_id, account_id, created_at, full_text, reply_to_tweet_id, quoted_tweet_id
        FROM export_tweets
        WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
    """,
        ids=sorted(ids),
    )
    return {row["tweet_id"]: row for row in rows}


def display(rows):
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))


def show_sample(store, claims, details):
    sample = []
    for claim in claims:

        def order(tweet, claim_id=claim["id"]):
            return hashlib.sha256(f"{claim_id}|{tweet['tweet_id']}".encode()).digest()

        selected = sorted(claim["tweets"], key=order)[:2]
        sample.extend((claim["id"], t["tweet_id"]) for t in selected)
    print("Stratified sample:", len(sample))
    if details:
        posts = hydrate(store, {key for _, key in sample} | EXAMPLES)
        context = hydrate(
            store,
            {
                row[field]
                for row in posts.values()
                for field in ("reply_to_tweet_id", "quoted_tweet_id")
                if row[field]
            },
        )
        for claim_id, key in sample + [("case review", key) for key in sorted(EXAMPLES)]:
            post = posts.get(key)
            if post:
                links = [
                    context.get(post[field]) for field in ("reply_to_tweet_id", "quoted_tweet_id")
                ]
                display(
                    [
                        {
                            "claim": claim_id,
                            "post": post,
                            "earlier_context": [
                                r for r in links if r and r["created_at"] <= post["created_at"]
                            ],
                        }
                    ]
                )


def semantic_probes(store, claims, details):
    site = "https://embed.tweetstack.app"
    with httpx.Client(base_url=site, timeout=45) as client:
        print("Embedding index:", client.get("/embeddings/stats").raise_for_status().json())
        for claim_id, query, limit in SEMANTIC_PROBES:
            b = bounds(claims[claim_id])
            utc_range = {key: b[field] for key, field in (("gte", "start"), ("lte", "end"))}
            payload = {
                "searchTerm": query,
                "k": limit,
                "threshold": 0.4,
                "with_payload": False,
                "filter": {"must": [{"key": "created_at", "range": utc_range}]},
            }
            response = client.post("/embeddings/search", json=payload).raise_for_status().json()
            if response.get("success") is not True:
                raise ValueError("Search was unsuccessful")
            ids = [row["key"] for row in response["results"]]
            local = store._rows(
                f"""
                SELECT tweet_id, full_text, created_at FROM tweets_serving
                WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({{ids:String}}, 'Array(String)')))
                AND is_retweet=0 AND {WINDOW}
            """,
                ids=ids,
                **b,
            )
            print("Semantic:", query, "returned", len(ids), "in local non-RT window", len(local))
            if details:
                by_id = {r["tweet_id"]: r for r in local}
                display(by_id[i] for i in ids if i in by_id)


def check_thread_expansion(store, claims):
    """Test one hop of replies/quotes around high-relevance seeds, at each headline."""
    for claim_id in (GPT, BTC, "polymarket:562793", CLIMATE):
        claim = claims[claim_id]
        window = bounds(claim)
        window["start"] = claim["retrieval"]["bins"][0]["start"]
        cutoff = datetime.fromisoformat(window["end"])
        eligible = [
            t
            for t in claim["tweets"]
            if t["rel"] >= 0.7 and datetime.fromisoformat(t["created_at"]) <= cutoff
        ]
        seeds = sorted(eligible, key=lambda t: (-t["rel"], t["tweet_id"]))[:15]
        neighbors = (
            store._rows(
                """SELECT tweet_id FROM edges_serving
            WHERE related_tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
            AND relationship_type IN ('reply', 'quote') AND """
                + WINDOW,
                ids=[t["tweet_id"] for t in seeds],
                **window,
            )
            if seeds
            else []
        )
        found = {r["tweet_id"] for r in neighbors} - {t["tweet_id"] for t in claim["tweets"]}
        allowed = sorted(store.export_ids(found, datetime.fromisoformat(window["start"]), cutoff))
        print(
            claim_id, "seeds", len(seeds), "additional in-window originals", len(allowed), allowed
        )


def audit_model_mentions(store, claim):
    query = build_query(SimpleNamespace(canonical_question=claim["title"]))
    bins = claim["retrieval"]["bins"]
    start, end = (datetime.fromisoformat(v) for v in (bins[0]["start"], bins[-1]["end"]))
    counts = store.named_model_coverage(query, start, end)
    rows = store._rows(
        "SELECT tweet_id FROM tweets_serving PREWHERE is_retweet=0 AND "
        + WINDOW
        + " WHERE match(full_text, {subject:String})",
        start=start.isoformat(),
        end=end.isoformat(),
        subject=query.patterns[0],
    )
    named = {r["tweet_id"] for r in rows}
    scored = {t["tweet_id"] for t in claim["tweets"]}
    store.assert_snapshot()
    print(
        json.dumps(
            {
                **counts,
                "scored": len(scored),
                "name_matches_not_scored": len(named - scored),
                "scored_without_name": len(scored - named),
            },
            sort_keys=True,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--rows", action="store_true", help="Print local text for manual review")
    parser.add_argument("--semantic", action="store_true", help="Repeat three live vector searches")
    parser.add_argument(
        "--thread-expansion",
        action="store_true",
        help="Probe replies and quotes around the refreshed sample at its headlines",
    )
    parser.add_argument(
        "--model-mentions",
        action="store_true",
        help="Compare all GPT-5 name matches with scored IDs",
    )
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_text())["claims"]}
    store = ClickHouse()
    try:
        print("Local parts digest:", store.assert_snapshot())
        if args.model_mentions:
            if store.snapshot_id != claims[GPT]["retrieval"]["archive_snapshot"]:
                raise ValueError("The local archive differs from this claim's frozen snapshot")
            audit_model_mentions(store, claims[GPT])
            return
        if args.thread_expansion:
            check_thread_expansion(store, claims)
            return
        print("Channels:", Counter(t["channel"] for c in claims.values() for t in c["tweets"]))
        show_sample(store, claims.values(), args.rows)
        density = store._rows(
            f"""
            SELECT count() AS total, countIf(is_retweet=0) AS non_rt,
                   countIf(is_retweet=0 AND (hot OR rec)) AS either,
                   countIf(is_retweet=0 AND hot AND rec) AS both
            FROM (
                SELECT is_retweet, positionCaseInsensitiveUTF8(full_text,'hottest')>0 AS hot,
                       positionCaseInsensitiveUTF8(full_text,'record')>0 AS rec
                FROM tweets_serving WHERE {WINDOW}
            )
        """,
            **bounds(claims[CLIMATE]),
        )
        print("Annual temperature baseline:", density[0])
        for claim_id, (topic, time_or_threshold) in PROBES.items():
            claim = claims[claim_id]
            rows = store._rows(
                f"""
                SELECT tweet_id, account_id, created_at, full_text FROM tweets_serving
                WHERE is_retweet=0 AND {WINDOW} AND match(lowerUTF8(full_text), {{topic:String}})
                  AND match(lowerUTF8(full_text), {{qualifier:String}})
                ORDER BY created_at, tweet_id
            """,
                **bounds(claim),
                topic=topic,
                qualifier=time_or_threshold,
            )
            existing = {t["tweet_id"] for t in claim["tweets"]}
            print(
                claim_id,
                bounds(claim),
                "probe hits",
                len(rows),
                "also in pilot",
                sum(r["tweet_id"] in existing for r in rows),
            )
            if args.rows:
                display(rows)
        if args.semantic:
            semantic_probes(store, claims, args.rows)
        store.assert_snapshot()
    finally:
        store.close()


if __name__ == "__main__":
    main()
