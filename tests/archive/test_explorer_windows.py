import itertools
import json
from datetime import timedelta

from idea_markets.report.explorer import _retrieve_evidence

from .support import DAY, FileCorpus, claim_checkpoint, snowflake


def test_named_checkpoint_selection_matches_physically_truncated_archive(tmp_path):
    rule, cp = claim_checkpoint()
    rule = rule.model_copy(update={"open_ts": cp.t_utc - 125 * DAY})
    times = [cp.t_utc - 76 * DAY, cp.t_utc - 31 * DAY, cp.t_utc]
    rows = []
    for i in range(125):
        when = rule.open_ts + i * DAY
        rows.append(
            {
                "tweet_id": snowflake(when),
                "created_at": when.isoformat(),
                "account_id": str(i),
                "full_text": f"I expect the Acme launch, day {i}",
            }
        )
    path = tmp_path / "tweets.jsonl"

    def select(filtered, budget=20):
        path.write_text("".join(json.dumps(row) + "\n" for row in filtered))
        return _retrieve_evidence(rule, cp, times, FileCorpus(path), None, budget)

    full, diagnostics = select(rows)
    bins = diagnostics["bins"]
    assert sum(b["score_budget"] for b in bins) == 20
    assert sum(b["scored"] for b in bins) == len(full)
    assert 0 < len(full) <= 20
    assert len({t.tweet_id for t in full}) == len(full)
    assert all(b["end"] < c["start"] for b, c in itertools.pairwise(bins))
    for at in times:
        limit = (at - timedelta(hours=1)).isoformat()
        assert any(b["end"] == limit and b["recent_checkpoint_bin"] for b in bins)
        prefix, _ = select([r for r in rows if r["created_at"] <= limit])
        assert [
            (r.tweet_id, r.copy_cluster_id) for r in full if r.created_at <= at - timedelta(hours=1)
        ] == [(r.tweet_id, r.copy_cluster_id) for r in prefix]
    sparse, diag = select(rows, budget=1)
    assert len(sparse) == 1
    assert diag["bins"][-1]["score_budget"] == 1


def test_venue_social_post_links_mark_market_echo():
    from types import SimpleNamespace

    from idea_markets.retrieval.hybrid import explicit_echo

    venue = "https://twitter.com/ManifoldMarkets/status/123"
    assert explicit_echo(SimpleNamespace(full_text="Here's the thread", expanded_urls=[venue]))
    assert explicit_echo(SimpleNamespace(full_text=venue, expanded_urls=[]))
    assert not explicit_echo(
        SimpleNamespace(
            full_text="See link",
            expanded_urls=["https://x.com/ordinary_author/status/123?ref=ManifoldMarkets"],
        )
    )
