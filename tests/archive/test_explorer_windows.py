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


def test_reported_kalshi_settlement_and_observed_trading_are_independent():
    from types import SimpleNamespace

    from idea_markets.contracts import Platform
    from idea_markets.report.explorer import _reported_settlement

    _, cp = claim_checkpoint()
    end = cp.t_utc
    settlement = end + 7 * DAY
    leg = SimpleNamespace(
        listing=SimpleNamespace(platform=Platform.KALSHI),
        resolution=SimpleNamespace(settlement_ts=settlement),
        points=[
            SimpleNamespace(candle_start_at=end - DAY, volume_native=10),
            SimpleNamespace(candle_start_at=end, volume_native=0),
        ],
    )
    assert _reported_settlement(leg, end) == {"settlement_ts": settlement.isoformat()}
    leg.points.append(SimpleNamespace(candle_start_at=end + DAY, volume_native=3))
    assert _reported_settlement(leg, end)["traded_after_price_endpoint"] is True
    assert _reported_settlement(leg) == {"settlement_ts": settlement.isoformat()}
    leg.resolution.settlement_ts = None
    assert _reported_settlement(leg, end) == {}
    leg.listing.platform = Platform.POLYMARKET
    leg.resolution.settlement_ts = settlement
    assert _reported_settlement(leg, end) == {}


def test_generic_reserve_follows_observed_burst_and_protects_later_posts(tmp_path):
    rule, cp = claim_checkpoint()
    opened = cp.t_utc - 120 * DAY
    rule = rule.model_copy(update={"open_ts": opened})
    times = [opened + 30 * DAY, opened + 60 * DAY, opened + 90 * DAY, cp.t_utc]
    dates = [opened + DAY]
    dates.extend(opened + 40 * DAY + timedelta(minutes=i) for i in range(40))
    dates.extend([opened + 75 * DAY, opened + 105 * DAY])
    path = tmp_path / "burst.jsonl"
    path.write_text(
        "".join(
            json.dumps(
                {
                    "tweet_id": snowflake(t),
                    "created_at": t.isoformat(),
                    "account_id": str(i),
                    "full_text": f"I expect the Acme launch, observation {i}",
                }
            )
            + "\n"
            for i, t in enumerate(dates)
        )
    )
    posts, diagnostic = _retrieve_evidence(rule, cp, times, FileCorpus(path), None, 24)
    largest = max(diagnostic["bins"], key=lambda b: b["scored"])
    assert largest["burst_slots"] == 8
    assert largest["scored"] > largest["guaranteed_slots"]
    assert sum(b["score_budget"] for b in diagnostic["bins"]) == 24
    assert {snowflake(t) for t in dates[-2:]} <= {p.tweet_id for p in posts}
    assert len(posts) <= 24

    expanded, meta = _retrieve_evidence(
        rule, cp, times, FileCorpus(path), None, 24, adaptive_budget=True
    )
    fixed_ids = {r.tweet_id for r in posts}
    expanded_ids = {r.tweet_id for r in expanded}
    extras = {tweet_id for b in meta["bins"] for tweet_id in b.get("adaptive_ids", [])}
    assert expanded_ids == fixed_ids | extras and fixed_ids.isdisjoint(extras)
    assert meta["fixed_scored"] == len(posts)
    assert meta["adaptive_added"] == len(extras) > 0
    for regular, adaptive in zip(diagnostic["bins"], meta["bins"], strict=True):
        assert adaptive["fixed_scored"] == regular["scored"]
        assert adaptive["ranked_candidates"] == regular["selected"]
        assert adaptive["overflow_candidates"] == regular["selected"] - regular["scored"]
        assert adaptive["adaptive_added"] == min(
            (adaptive["overflow_candidates"] + 1) // 2, adaptive["adaptive_limit"]
        )
    assert any(b["adaptive_added"] == 0 for b in meta["bins"])

    # Future posts cannot change overflow, fixed carry or copy clusters in the prefix.
    cutoff = opened + 60 * DAY - timedelta(hours=1)
    original = path.read_text().splitlines()
    path.write_text(
        "\n".join(line for line in original if json.loads(line)["created_at"] <= cutoff.isoformat())
    )
    truncated, _ = _retrieve_evidence(
        rule, cp, times, FileCorpus(path), None, 24, adaptive_budget=True
    )
    assert [(r.tweet_id, r.copy_cluster_id) for r in truncated] == [
        (r.tweet_id, r.copy_cluster_id) for r in expanded if r.created_at <= cutoff
    ]
