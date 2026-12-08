"""Independent in-memory corpus adapter for tests; reads a physical JSONL fixture from disk."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from idea_markets.contracts import CandidateTweet, CheckpointSpec, ClaimRule, Domain
from idea_markets.contracts.firewall import TWITTER_EPOCH_MS

T = datetime(2026, 11, 10, tzinfo=UTC)
DAY = timedelta(days=1)
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def snowflake(at):
    return str((int(at.timestamp() * 1000) - TWITTER_EPOCH_MS) << 22)


def claim_checkpoint():
    rule = ClaimRule(
        claim_id="acme",
        cluster_id="release",
        canonical_question="Will Acme launch in 2026?",
        negated_question="Will Acme not launch in 2026?",
        domain=Domain.TECH_STARTUPS,
        subject="Acme",
        predicate="launch",
        open_ts=T - 2 * DAY,
    )
    cp = CheckpointSpec(
        checkpoint_id="check",
        claim_id=rule.claim_id,
        cluster_id=rule.cluster_id,
        clock_kind="fixed_7d",
        t_utc=T,
        remaining_life_frac=0.5,
        is_clean_post_cutoff=True,
    )
    return rule, cp


class FileCorpus:
    def __init__(self, path):
        self.rows = {
            r["tweet_id"]: r for r in (json.loads(line) for line in path.read_text().splitlines())
        }
        self.windows = []

    def lexical_ids(self, terms, start, end, limit):
        self.windows.append((start, end))

        def rank(row):
            return sum(t.lower() in row["full_text"].lower() for t in terms)

        rows = [
            r
            for r in self.rows.values()
            if start <= datetime.fromisoformat(r["created_at"]) <= end and rank(r)
        ]
        return [
            r["tweet_id"]
            for r in sorted(rows, key=lambda r: (-rank(r), r["created_at"], r["tweet_id"]))[:limit]
        ]

    def hydrate(self, ids, end, checkpoint):
        return {
            k: CandidateTweet.model_validate(
                {**r, "claim_id": checkpoint.claim_id, "checkpoint_id": checkpoint.checkpoint_id}
            )
            for k in ids
            if (r := self.rows.get(k)) and datetime.fromisoformat(r["created_at"]) <= end
        }

    def edges(self, ids, start, end):
        return {
            (k, kind): self.rows[k][field]
            for k in ids
            for kind, field in (("reply", "parent_tweet_id"), ("quote", "quoted_tweet_id"))
            if self.rows[k].get(field)
        }

    def export_ids(self, ids, start, end):
        return {
            k
            for k in ids
            if k in self.rows and start <= datetime.fromisoformat(self.rows[k]["created_at"]) <= end
        }
