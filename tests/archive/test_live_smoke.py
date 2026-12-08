import pytest

from idea_markets.controls.suite import physical_truncation
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.hybrid import retrieve
from idea_markets.signal.aggregator import aggregate
from idea_markets.stance.jev import JevScorer

from .support import DAY, FileCorpus, claim_checkpoint, snowflake


@pytest.mark.live
def test_live_clickhouse_jev_and_truncation(tmp_path):
    rule, cp = claim_checkpoint()
    rule = rule.model_copy(
        update={
            "open_ts": cp.t_utc - DAY,
            "predicate": "AI",
            "canonical_question": "Will AI capabilities improve in 2026?",
            "negated_question": "Will AI capabilities fail to improve in 2026?",
        }
    )
    source = ClickHouse()
    scorer = JevScorer(tmp_path / "cache")
    try:
        hits = retrieve(rule, cp, source, limit=30)
        # One root keeps the billable smoke to exactly one request, even on replay.
        row = next(
            r
            for r in hits
            if r.context_tier == 1
            and not r.quoted_tweet_id
            and not r.is_reply
            and r.channel == "lexical"
        )
        assert source.export_ids([row.tweet_id], rule.open_ts, row.created_at) == {row.tweet_id}
        (judgment,) = scorer.score(rule, cp, [row])
        assert judgment.model_id == "jev-1.14.0" and judgment.input_tokens > 0
        original = aggregate(cp, [judgment])
        raw = row.model_dump(mode="json")
        future = cp.t_utc + DAY
        canary = {
            **raw,
            "tweet_id": snowflake(future),
            "created_at": future.isoformat(),
            "full_text": "AI AI AI",
        }

        def run(path, checkpoint):
            replay = retrieve(rule, checkpoint, FileCorpus(path), limit=30)
            point = aggregate(checkpoint, scorer.score(rule, checkpoint, replay))
            assert point.model_dump_json() == original.model_dump_json()
            return point

        audit = physical_truncation([raw, canary], cp, run)
        assert audit.passed and audit.details["removed"] == 1
        assert len(list(scorer.cache.glob("*.json"))) == 1
        print(
            f"ClickHouse candidates={len(hits)}; Jev={judgment.model_id}; "
            f"tokens={judgment.input_tokens}/{judgment.output_tokens}; truncation byte-identical"
        )
    finally:
        scorer.close()
        source.close()
