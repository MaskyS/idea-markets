"""Read the frozen local export. All ranking, hydration and edge queries are as-of reads."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import httpx

from idea_markets.contracts import (
    CandidateTweet,
    CheckpointSpec,
    assert_as_of_causal,
    assert_no_outcome_fields,
    sha256_canonical,
    verify_snowflake_timestamp,
)


def utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timezone-aware window required")
    return value.astimezone(UTC).isoformat()


WINDOW = """created_at BETWEEN parseDateTime64BestEffort({start:String}, 6, 'UTC')
        AND parseDateTime64BestEffort({end:String}, 6, 'UTC')"""


class ClickHouse:
    """Use with a fixed local snapshot for the duration of a study run."""

    def __init__(self, endpoint=None, *, transport=None, snapshot_id=None):
        self.snapshot_id = snapshot_id
        self.http = httpx.Client(
            base_url=endpoint or os.environ.get("CLICKHOUSE_URL", "http://127.0.0.1:8123/"),
            auth=(os.environ.get("CLICKHOUSE_USER", "default"), os.environ.get("CLICKHOUSE_PASSWORD", "")),
            timeout=60,
            transport=transport,
            trust_env=False,
        )

    def close(self):
        self.http.close()

    def _rows(self, query, **params):
        settings = {"database": "community_archive", "readonly": 1}
        for key, value in params.items():
            settings[f"param_{key}"] = json.dumps(value) if isinstance(value, list) else value
        res = self.http.post("", params=settings, content=query + " FORMAT JSONEachRow")
        res.raise_for_status()
        rows = [json.loads(line) for line in res.iter_lines() if line]
        for row in rows:
            assert_no_outcome_fields(row, "ClickHouse response")
        return rows

    def assert_snapshot(self):
        """Pin the physical local parts on first read; reject mutations during or between runs."""
        parts = self._rows("""
            SELECT table, name, toString(hash_of_all_files) AS digest FROM system.parts
            WHERE active AND database='community_archive'
              AND table IN ('tweets_serving','export_tweets','edges_serving')
            ORDER BY table, name
        """)
        if {p["table"] for p in parts} != {"tweets_serving", "export_tweets", "edges_serving"}:
            raise RuntimeError("incomplete ClickHouse snapshot")
        digest = sha256_canonical(parts)
        if self.snapshot_id is not None and self.snapshot_id != digest:
            raise RuntimeError("frozen ClickHouse snapshot changed")
        self.snapshot_id = digest
        return digest

    def lexical_ids(self, terms, start, end, limit):
        # Relevance is the number of distinct matched open-time expressions.
        rows = self._rows(
            """
            SELECT tweet_id, arrayCount(term -> positionCaseInsensitiveUTF8(full_text, term)>0,
                       JSONExtract({terms:String}, 'Array(String)')) AS matches
            FROM community_archive.tweets_serving
            WHERE is_retweet=0 AND """
            + WINDOW
            + """
              AND matches>0 ORDER BY matches DESC, created_at, tweet_id LIMIT {k:UInt32}
        """,
            terms=list(terms),
            start=utc(start),
            end=utc(end),
            k=limit,
        )
        return [r["tweet_id"] for r in rows]

    def export_ids(self, ids, start, end):
        if not ids:
            return set()
        self.assert_snapshot()
        rows = self._rows(
            """
            SELECT tweet_id FROM community_archive.export_tweets
            WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
            AND retweeted_tweet_id IS NULL AND """
            + WINDOW,
            ids=sorted(set(ids)),
            start=utc(start),
            end=utc(end),
        )
        self.assert_snapshot()
        return {r["tweet_id"] for r in rows}

    def hydrate(self, ids, end, checkpoint: CheckpointSpec):
        if not ids:
            return {}
        rows = self._rows(
            """
            SELECT tweet_id, account_id, created_at, full_text, reply_to_tweet_id AS parent_tweet_id,
                   quoted_tweet_id, conversation_id, notEmpty(media) AS has_media,
                   notEmpty(archive_upload_ids) AS has_archive,
                   ifNull(reply_to_account_id=account_id,0) AS is_self_reply,
                   isNotNull(reply_to_account_id) OR isNotNull(reply_to_tweet_id) AS is_reply,
                   arrayMap(u -> coalesce(u.2, u.1), urls) AS expanded_urls
            FROM community_archive.export_tweets
            WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
              AND retweeted_tweet_id IS NULL
              AND created_at <= parseDateTime64BestEffort({end:String}, 6, 'UTC')
        """,
            ids=sorted(set(ids)),
            end=utc(end),
        )
        result = {}
        for row in rows:
            assert_no_outcome_fields(row, "ClickHouse")
            is_self = bool(row.pop("is_self_reply"))
            row["is_reply"] = bool(row["is_reply"] or row["full_text"].startswith("@"))
            row["context_tier"] = 2 if row["is_reply"] and not is_self else 1
            tweet = CandidateTweet(
                **row, checkpoint_id=checkpoint.checkpoint_id, claim_id=checkpoint.claim_id
            )
            assert_as_of_causal(tweet.created_at, checkpoint.t_utc, checkpoint.embargo_seconds)
            if not verify_snowflake_timestamp(tweet.tweet_id, tweet.created_at, 2.0):
                raise ValueError(f"Snowflake timestamp mismatch for {tweet.tweet_id}")
            result[tweet.tweet_id] = tweet
        return result

    def edges(self, ids, start, end):
        if not ids:
            return {}
        rows = self._rows(
            """
            SELECT tweet_id, relationship_type, related_tweet_id FROM community_archive.edges_serving
            WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
              AND relationship_type IN ('quote','reply') AND """
            + WINDOW
            + """
            ORDER BY tweet_id, relationship_type, related_tweet_id
        """,
            ids=sorted(set(ids)),
            start=utc(start),
            end=utc(end),
        )
        return {(r["tweet_id"], r["relationship_type"]): r["related_tweet_id"] for r in rows}
