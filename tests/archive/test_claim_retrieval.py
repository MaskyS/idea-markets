import json
import re

import httpx
import pytest

from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.query import build_query
from idea_markets.retrieval.semantic import SemanticSearch, TokenBucket

from .support import DAY, T, claim_checkpoint


def plan(title):
    claim, _ = claim_checkpoint()
    return build_query(claim.model_copy(update={"canonical_question": title}))


@pytest.mark.parametrize(
    ("title", "yes", "no"),
    [
        (
            "Will 2025 be the hottest year on record?",
            "2025 could be the second warmest year.",
            "2025 was my best year on record",
        ),
        (
            "Will GPT-5 be released by July 31?",
            "The GPT5 release might slip to August",
            "The album release is scheduled for July",
        ),
        ("Will Bitcoin hit $100K in 2024?", "BTC below $100,000 again", "I get 100k views"),
        (
            "US bank failure in April?",
            "The FDIC took a failed bank into receivership",
            "I failed to get cash from the bank",
        ),
        (
            "Will Flávio Bolsonaro win the 2026 Brazilian presidential election?",
            "The polls show Bolsonaro behind",
            "polls suggest election turnout will be high",
        ),
        (
            "Will OpenAI or Anthropic IPO first?",
            "Could OpenAI go public?",
            "New models from OpenAI",
        ),
    ],
)
def test_claim_patterns_require_subject_and_event(title, yes, no):
    query = plan(title)
    required = query.patterns[: query.required_count]
    assert all(re.search(pattern, yes) for pattern in required)
    assert not all(re.search(pattern, no) for pattern in required)


def test_global_measurement_alternative_excludes_local_weather_and_generic_calendar_terms():
    query = plan("Will 2025 be the hottest year on record?")
    for text in (
        "Greenhouse forcing changes global average temperatures.",
        "The monthly GISTEMP anomaly was revised downward.",
    ):
        assert all(re.search(p, text) for p in query.alternative_patterns)
        assert query.semantic_anchor(text)
    for text in (
        "The hottest day in the city",
        "my 2025 sales record",
        "I need a temperature reading",
    ):
        assert not all(re.search(p, text) for p in query.alternative_patterns)
        assert not query.semantic_anchor(text)


def test_release_timing_without_release_verb():
    q = plan("Will GPT-5 be released by July 31?")
    assert all(re.search(p, "GPT5 will be September") for p in q.patterns[: q.required_count])
    assert not all(
        re.search(p, "the album is coming in July") for p in q.patterns[: q.required_count]
    )


def test_versioned_release_search_ranks_timing_but_accepts_unfamiliar_wording():
    q = plan("Will GPT-5 be released by July 31?")
    assert q.named_model_mentions and q.required_count == 1
    for named in ("GPT5", "ChatGPT-5", "GPT‑5", "ChatGPT 5"):
        assert q.semantic_anchor(f"{named} is only 137 hours away")
    assert not q.semantic_anchor("I got a GPT-4.5 subscription")
    assert not q.semantic_anchor("release of mygpt5")
    assert re.search(q.patterns[1], "137 hours until GPT-5 drops")
    assert not plan("Will OpenAI release a new model?").named_model_mentions
    q = plan("Will GPT-4.5 launch in July?")
    assert q.semantic_anchor("I tried GPT-4.5") and not q.semantic_anchor("I tried GPT-4")


def test_venue_wording_and_semantic_anchor():
    q = "Will 2025 be the hottest year on record?"
    raw = plan(q)
    assert plan(f'The answer to "{q}" will be YES.') == raw
    assert plan(f'The answer to "{q}" will be NO.') == raw
    assert not raw.semantic_anchor("yes, 2025 will be a record")
    assert not raw.semantic_anchor("the hottest temperature on my CPU is 60C")
    assert raw.semantic_anchor("Global average temperature is on track to break a record.")
    grouped = plan(
        'The YES contract is "Bitcoin" for the question "Which asset will reach $100K?". This contract will pay YES.'
    )
    assert "Bitcoin" in grouped.semantic_text and "contract" not in grouped.semantic_text
    assert "bitcoin" in grouped.concepts[0]


def test_query_reports_uncapped_counts_and_applies_window():
    seen = []

    def reply(request):
        seen.append(request)
        return httpx.Response(200, text='{"tweet_id":"17","total_matches":824}')

    source = ClickHouse(transport=httpx.MockTransport(reply))
    query = plan("Will Bitcoin hit $100K in 2024?")
    assert source.claim_lexical(query, T - DAY, T, 1) == (["17"], 824)
    sql = seen[0].content.decode()
    assert "count() OVER ()" in sql and "is_retweet=0" in sql and "LIMIT {k:UInt32}" in sql
    assert seen[0].url.params["param_start"] == (T - DAY).isoformat()
    assert seen[0].url.params["param_end"] == T.isoformat()


def test_disk_cache_rechecks_current_membership_and_separates_windows(tmp_path):
    calls = []

    def reply(req):
        calls.append(req)
        return httpx.Response(
            200, json={"success": True, "results": [{"key": "remote"}, {"key": "ok"}]}
        )

    search = SemanticSearch(
        transport=httpx.MockTransport(reply),
        cache_dir=tmp_path,
        bucket=TokenBucket(lambda: 0, lambda _: None),
    )
    allowed = {"ok"}

    def export_ids(ids, start, end):
        return set(ids) & allowed

    assert search.search("topic", T - DAY, T, 10, export_ids=export_ids) == ["ok"]
    assert json.loads(next(tmp_path.glob("*.json")).read_text()) == ["ok"]
    allowed.clear()
    assert not search.search("topic", T - DAY, T, 10, export_ids=export_ids)
    assert not search.search("topic", T - 2 * DAY, T, 10, export_ids=export_ids)
    assert len(calls) == 2


def test_later_copy_bridge_preserves_both_earlier_clusters():
    from types import SimpleNamespace

    from idea_markets.retrieval.hybrid import copy_clusters

    def row(key, day, links):
        return SimpleNamespace(
            tweet_id=key, full_text=key, expanded_urls=links, created_at=T + day * DAY
        )

    a = row("20", 0, ["a"])
    b = row("10", 1, ["b"])
    bridge = row("30", 2, ["a", "b"])
    assert copy_clusters([b, a]) == {"20": "20", "10": "10"}
    assert copy_clusters([bridge, b, a]) == {"20": "20", "10": "10", "30": "20"}


def test_both_export_read_paths_exclude_text_only_retweets():
    calls = []

    def reply(req):
        calls.append(req.content.decode())
        return httpx.Response(200)

    s = ClickHouse(transport=httpx.MockTransport(reply))
    s.assert_snapshot = lambda: None
    _, cp = claim_checkpoint()
    assert not s.export_ids(["1"], T - DAY, T)
    assert not s.hydrate(["1"], T, cp)
    assert len(calls) == 2
    assert all(
        "retweeted_tweet_id IS NULL AND NOT startsWith(full_text, 'RT @')" in q for q in calls
    )


def test_semantic_only_hits_need_local_subject_before_fused_cutoff():
    from idea_markets.retrieval.hybrid import retrieve

    from .support import FIXTURES, FileCorpus

    claim, cp = claim_checkpoint()
    claim = claim.model_copy(update={"canonical_question": "Will GPT-5 be released by July 31?"})

    class Store(FileCorpus):
        def claim_lexical(self, query, start, end, limit):
            return [], 0

    store = Store(FIXTURES / "archive" / "causal_corpus.jsonl")
    generic, on_topic = sorted(store.rows)[4:6]
    store.rows[generic]["full_text"] = "the year is 2026"
    store.rows[on_topic]["full_text"] = "GPT5 will be out next week"

    class Search:
        def search(self, term, start, end, limit, *, export_ids):
            assert term == claim.canonical_question
            return [key for key in (generic, on_topic) if key in export_ids([key], start, end)]

    info = {}
    rows = retrieve(claim, cp, store, Search(), limit=2, diagnostics=info)
    assert [row.tweet_id for row in rows] == [on_topic]
    assert info["channels"] == {"semantic": 1} and info["semantic_returned"] == 2


def test_platform_ban_matches_sale_legislation_and_rejects_unrelated_actions():
    q = plan("Will TikTok be banned this year?")
    assert q.platform_restriction
    for text in (
        "Byte Dance is facing a forced sale.",
        "Tik-Tok sued to overturn the legislation.",
        "I'm afraid they are banning TikTok.",
    ):
        assert all(re.search(p, text) for p in q.patterns[: q.required_count])
    for text in (
        "I predict this app will be acquired.",
        "TikTok showed me a new dance today.",
    ):
        assert not all(re.search(p, text) for p in q.patterns[: q.required_count])
        assert not re.search(q.priority_pattern, text)
    assert not re.search(q.priority_pattern, "H.R. 7521 now goes to the Senate.")
    assert re.search(q.priority_pattern, "I guess TikTok is gonna be banned now.")
    assert not plan("Will TikTok release its new streaming app?").platform_restriction


def test_named_platform_rules_transfer_without_tiktok_statute():
    q = plan("Will WeChat be banned in the US?")
    assert q.platform_restriction
    assert re.search(q.priority_pattern, "WeChat probably will not be banned.")
    assert q.semantic_anchor("Weixin may stay online despite the deadline.")
    assert not q.semantic_anchor("I posted a movie on WeChat.")
    assert not re.search(q.priority_pattern, "HR 7521 is in Congress.")
