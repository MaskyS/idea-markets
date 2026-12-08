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


# export_tweets lacks the serving projection's is_retweet column. Its ETL also
# recognizes native archive "RT @" text when the retweeted ID is missing.
EXPORT_ORIGINAL = "retweeted_tweet_id IS NULL AND NOT startsWith(full_text, 'RT @')"


def _lexical_predicate(query):
    patterns = query.patterns
    params = {f"group{i}": pattern for i, pattern in enumerate(patterns)}
    checks = [f"match(full_text, {{group{i}:String}})" for i in range(len(patterns))]
    required = " AND ".join(checks[: query.required_count])
    if query.alternative_patterns:
        alternative = []
        for i, pattern in enumerate(query.alternative_patterns):
            params[f"alt{i}"] = pattern
            alternative.append(f"match(full_text, {{alt{i}:String}})")
        required = "(" + required + ") OR (" + " AND ".join(alternative) + ")"
    priority = None
    if query.priority_pattern:
        priority = "match(full_text, unhex({priority:String}))"
        params["priority"] = query.priority_pattern.encode("utf-8").hex()
        required = f"({required}) OR {priority}"
    return params, checks, required, priority


class ClickHouse:
    """Use with a fixed local snapshot for the duration of a study run."""

    def __init__(self, endpoint=None, *, transport=None, snapshot_id=None):
        self.snapshot_id = snapshot_id
        self.http = httpx.Client(
            base_url=endpoint or os.environ.get("CLICKHOUSE_URL", "http://127.0.0.1:8123/"),
            auth=(
                os.environ.get("CLICKHOUSE_USER", "default"),
                os.environ.get("CLICKHOUSE_PASSWORD", ""),
            ),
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

    def claim_lexical(self, query, start, end, limit):
        """Require the subject and event, then rank by additional qualifiers within this bin."""
        params, checks, required, priority = _lexical_predicate(query)
        score = " + ".join("toUInt16(" + check + ")" for check in checks)
        order = f"({score}) DESC, cityHash64(tweet_id), tweet_id"
        if query.priority_pattern:
            # Interleave exact-contract directional language with the ordinary search.
            # Ranking each lane first also works if either one has fewer than half the slots.
            rank = f"row_number() OVER (PARTITION BY {priority} ORDER BY {order})"
            order = f"intDiv({rank}-1, if({priority}, 1, 3)), {priority} DESC, {rank}"
        rows = self._rows(
            f"""
            SELECT tweet_id, count() OVER () AS total_matches
            FROM community_archive.tweets_serving
            PREWHERE is_retweet=0 AND {WINDOW}
            WHERE {required}
            ORDER BY {order} LIMIT {{k:UInt32}}
            """,
            **params,
            start=utc(start),
            end=utc(end),
            k=limit,
        )
        return [r["tweet_id"] for r in rows], int(rows[0]["total_matches"]) if rows else 0

    def audit_lexical_window(self, query, start, end, scored_ids, limit=384):
        """Count the production lexical predicate and select a stable sample for inspection."""
        params, _, required, _ = _lexical_predicate(query)
        rows = self._rows(
            f"""
            SELECT tweet_id, account_id, created_at, lower(hex(SHA256(full_text))) AS sha256,
                   count() OVER () AS total, sum(was_scored) OVER () AS scored
            FROM (
                SELECT tweet_id, account_id, created_at, full_text,
                       tweet_id IN (SELECT arrayJoin(JSONExtract({{ids:String}}, 'Array(String)')))
                           AS was_scored
                FROM tweets_serving PREWHERE is_retweet=0 AND {WINDOW}
                WHERE {required}
            )
            ORDER BY SHA256(toString(tweet_id)), tweet_id LIMIT {{limit:UInt32}}""",
            **params, start=utc(start), end=utc(end), ids=list(scored_ids), limit=limit,
        )
        return {
            "matches": int(rows[0]["total"]) if rows else 0,
            "scored": int(rows[0]["scored"]) if rows else 0,
            "sample": [
                {key: str(row[key]) for key in ("tweet_id", "account_id", "created_at", "sha256")}
                for row in rows
            ],
        }

    def subject_coverage(self, query, start, end, scored_ids):
        """Count scoped subject-word matches independently of sampling and model judgments."""
        rows = self._rows(
            f"""
            SELECT count() AS mentions, uniqExact(account_id) AS authors,
                   countIf(tweet_id IN (SELECT arrayJoin(JSONExtract({{ids:String}}, 'Array(String)'))))
                     AS scored_mentions
            FROM tweets_serving PREWHERE is_retweet=0 AND {WINDOW}
            WHERE match(full_text, {{subject:String}})
            """,
            start=utc(start),
            end=utc(end),
            subject=query.patterns[0],
            ids=list(scored_ids),
        )
        return {key: int(value) for key, value in rows[0].items()}

    def named_model_coverage(self, query, start, end):
        """Count distinct archived authors and original mentions on either side of listing open."""
        cutoff = "parseDateTime64BestEffort({start:String}, 6, 'UTC')"
        rows = self._rows(
            f"""
            SELECT countIf(created_at < {cutoff}) AS before_open,
                   countIf(created_at >= {cutoff}) AS in_window,
                   uniqExactIf(account_id, created_at >= {cutoff}) AS window_authors
            FROM tweets_serving
            PREWHERE is_retweet=0 AND created_at <= parseDateTime64BestEffort({{end:String}}, 6, 'UTC')
            WHERE match(full_text, {{subject:String}})
            """,
            start=utc(start),
            end=utc(end),
            subject=query.patterns[0],
        )
        return {k: int(v) for k, v in rows[0].items()}

    def export_ids(self, ids, start, end):
        if not ids:
            return set()
        self.assert_snapshot()
        rows = self._rows(
            """
            SELECT tweet_id FROM community_archive.export_tweets
            WHERE tweet_id IN (SELECT arrayJoin(JSONExtract({ids:String}, 'Array(String)')))
            AND """
            + EXPORT_ORIGINAL
            + """ AND """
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
              AND """
            + EXPORT_ORIGINAL
            + """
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
