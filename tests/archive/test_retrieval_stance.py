import json
from datetime import timedelta

import httpx
import pytest

from idea_markets.contracts import EchoTier, scan_package_for_outcome_imports
from idea_markets.controls.suite import empty_placebo, negation_flip, physical_truncation
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.hybrid import explicit_echo, retrieve, rrf
from idea_markets.retrieval.semantic import SemanticSearch, TokenBucket
from idea_markets.signal.aggregator import aggregate
from idea_markets.stance.jev import JevScorer, mask_entities, state_for, stub_response, validate

from .support import DAY, FIXTURES, FileCorpus, T, claim_checkpoint

CORPUS = FIXTURES / "archive" / "causal_corpus.jsonl"


def test_bins_graph_copies_and_echo():
    claim, cp = claim_checkpoint()
    store = FileCorpus(CORPUS)
    rows = retrieve(claim, cp, store, bin_width=DAY, jump_times=[T - DAY])
    by_author = {r.account_id: r for r in rows if r.account_id != "a"}
    by_text = {r.full_text: r for r in rows}
    assert len(store.windows) == 2 and store.windows[0][1] < store.windows[1][0]
    assert store.windows[-1][1] == T - timedelta(hours=1)
    assert {r.created_at for r in rows} == {
        T - timedelta(hours=h) for h in (47, 46, 45, 43, 25, 23, 22, 1)
    }
    parent = by_text["Quoted source with a link"]
    assert parent.channel == "graph" and parent.echo_tier == EchoTier.X1_EXPLICIT
    assert by_author["b"].echo_tier == by_author["c"].echo_tier == EchoTier.X4_EXPOSED_GRAPH
    assert by_author["b"].quoted_text == parent.full_text and by_author["c"].context_tier == 1
    assert by_author["z"].echo_tier == EchoTier.X3_MEDIA_JUMP
    assert by_text["@unknown launch report"].context_tier == 2
    assert by_author["d"].copy_cluster_id == by_author["f"].copy_cluster_id
    assert not explicit_echo(
        by_author["d"].model_copy(update={"full_text": "I give the launch 70%"})
    )
    assert rrf(["a", "b", "a"], ["b"]) == pytest.approx({"a": 1 / 61, "b": 1 / 62 + 1 / 61})
    sparse = retrieve(claim, cp, FileCorpus(CORPUS), bin_width=DAY, limit=1)
    assert len({r.time_bin for r in sparse if r.channel == "lexical"}) == 2


def test_physical_replay_negation_and_placebo(tmp_path):
    claim, cp = claim_checkpoint()
    scorer = JevScorer(tmp_path, offline=True)

    def run(path, checkpoint):
        rows = retrieve(claim, checkpoint, FileCorpus(path), bin_width=DAY)
        return aggregate(checkpoint, scorer.score(claim, checkpoint, rows))

    corpus = [json.loads(line) for line in CORPUS.read_text().splitlines()]
    audit = physical_truncation(corpus, cp, run)
    assert audit.passed and audit.details["removed"] == 1
    assert audit.details["full_sha256"] == audit.details["truncated_sha256"]
    rows = retrieve(claim, cp, FileCorpus(CORPUS))
    assert negation_flip(claim, cp, rows, scorer, tolerance=0).passed
    blank = aggregate(cp, scorer.score(claim, cp, rows, variant="placebo"), variant="S_placebo")
    assert empty_placebo(aggregate(cp, []), blank).passed
    assert run(CORPUS, cp).n_authors > 0


def test_snowflake_runtime_firewall_and_millisecond_canary(tmp_path):
    claim, cp = claim_checkpoint()
    for stage in ("retrieval", "stance", "signal"):
        assert not scan_package_for_outcome_imports(
            FIXTURES.parent / "src" / "idea_markets" / stage
        )
    store = FileCorpus(CORPUS)
    bad_claim = claim.model_copy(update={"winner": "leaked"})
    with pytest.raises(AssertionError, match="firewall"):
        retrieve(bad_claim, cp, store)
    rows = retrieve(claim, cp, store)
    scorer = JevScorer(tmp_path, offline=True)
    with pytest.raises(AssertionError, match="Causal clock"):
        scorer.score(
            claim, cp, [rows[0].model_copy(update={"created_at": T + timedelta(milliseconds=1)})]
        )
    j = scorer.score(claim, cp, rows[:1])[0]
    with pytest.raises(AssertionError, match="Causal clock"):
        aggregate(cp, [j.model_copy(update={"tweet_created_at": T + timedelta(milliseconds=1)})])
    with pytest.raises(AssertionError, match="firewall"):
        aggregate(cp, [j.model_copy(update={"favorite_count": 1})])
    one = rows[1]
    store.rows[one.tweet_id]["created_at"] = (one.created_at + timedelta(seconds=3)).isoformat()
    with pytest.raises(ValueError, match="Snowflake"):
        retrieve(claim, cp, store)


def test_clickhouse_parameters_and_firewall():
    _claim, cp = claim_checkpoint()
    sent = []

    def handler(req):
        sent.append(req)
        return httpx.Response(200, text='{"tweet_id":"1","winner":1}')

    client = ClickHouse(transport=httpx.MockTransport(handler))
    with pytest.raises(AssertionError, match="firewall"):
        client.hydrate(["1"], T, cp)
    sql = sent[0].content.decode()
    assert "favorite_count" not in sql and "{ids:String}" in sql
    assert json.loads(sent[0].url.params["param_ids"]) == ["1"]
    assert sent[0].url.params["readonly"] == "1"


def test_semantic_intersection_rate_and_retry():
    now = [0.0]

    def sleep(delay):
        now[0] += delay

    calls = []

    def handler(req):
        calls.append((now[0], json.loads(req.content)))
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(
            200, json={"success": True, "results": [{"key": "opted-out"}, {"key": "local"}]}
        )

    client = SemanticSearch(
        transport=httpx.MockTransport(handler),
        bucket=TokenBucket(lambda: now[0], sleep),
        sleep=sleep,
    )

    def allowed(ids, start, end):
        assert ids == ["opted-out", "local"] and (start, end) == (T - DAY, T)
        return {"local"}

    for _ in range(2):
        assert client.search("topic", T - DAY, T, 10, export_ids=allowed) == ["local"]
    assert [t for t, _ in calls] == [0.0, 2.0, 3.0]
    assert calls[-1][1]["filter"]["must"] == [
        {"key": "created_at", "range": {"gte": (T - DAY).isoformat(), "lte": T.isoformat()}}
    ]
    assert calls[-1][1]["with_payload"] is False


def test_cache_masking_and_build_identity(tmp_path, monkeypatch):
    claim, cp = claim_checkpoint()
    rows = retrieve(claim, cp, FileCorpus(CORPUS))
    row = rows[-1].model_copy(update={"full_text": "@someone I expect Acme launch in 2026"})
    state = state_for(claim, row, "masked")
    assert all("Acme" not in s and "2026" not in s and "@someone" not in s for s in state.values())
    assert mask_entities("ACME", ["Acme"]) == "[ENTITY_1]"
    calls = []

    def handler(req):
        payload = json.loads(req.content)
        assert payload["model"] == "jev-1.14.0" and len(payload["questions"]) == 7
        calls.append(payload["state"])
        return httpx.Response(200, json=stub_response(payload["state"]))

    monkeypatch.setenv("TYPESAFE_API_KEY", "offline-test")
    scorer = JevScorer(tmp_path, transport=httpx.MockTransport(handler))
    first = scorer.score(claim, cp, [row])
    assert first == scorer.score(claim, cp, [row]) and len(calls) == 1
    assert first[0].judgment_key != scorer.score(claim, cp, [row], variant="masked")[0].judgment_key
    assert len(calls) == 2 and len(list(scorer.cache.glob("*.json"))) == 2


@pytest.mark.parametrize(
    "invalid", ["model", "missing", "nan", "mass", "levels", "usage", "direction"]
)
def test_strict_jev_rejection(invalid):
    data = stub_response({"tweet": "yes", "claim": "test"})
    a = data["answers"]
    if invalid == "model":
        data["model"] = "jev-latest"
    elif invalid == "missing":
        a.pop("cond")
    elif invalid == "nan":
        a["rel"]["noul"] = float("nan")
    elif invalid == "mass":
        a["act"]["probabilities"]["other"] = 0.2
    elif invalid == "levels":
        del a["dir"]["probabilities"]["1"]
    elif invalid == "usage":
        data["usage"]["input_tokens"] = -1
    else:
        a["dir"]["score"] = 5
    with pytest.raises(ValueError):
        validate(data)


def test_semantic_and_lexical_fuse_inside_each_bin():
    claim, cp = claim_checkpoint()
    store = FileCorpus(CORPUS)
    queries = []

    def respond(req):
        bounds = json.loads(req.content)["filter"]["must"][0]["range"]
        queries.append(bounds)
        ids = sorted(store.rows)[:2] if len(queries) == 1 else ["remote-only", max(store.rows)]
        return httpx.Response(200, json={"success": True, "results": [{"key": k} for k in ids]})

    client = SemanticSearch(
        transport=httpx.MockTransport(respond), bucket=TokenBucket(lambda: 0, lambda t: None)
    )
    rows = retrieve(claim, cp, store, client, bin_width=DAY, limit=2)
    assert len(queries) == 2 and queries[0]["lte"] < queries[1]["gte"]
    assert {r.channel for r in rows} >= {"semantic", "hybrid"}
    assert all(
        sum(r.time_bin == b for r in rows) <= 2 for b in {r.time_bin for r in rows if r.time_bin}
    )
    assert all(r.tweet_id in store.rows and r.created_at <= T - timedelta(hours=1) for r in rows)
    assert all(r.rrf_score > 1 / 61 for r in rows if r.channel == "hybrid")


def test_x2_parent_propagates_after_scoring(tmp_path):
    claim, cp = claim_checkpoint()
    rows = retrieve(claim, cp, FileCorpus(CORPUS))
    parent = rows[0].model_copy(
        update={"echo_tier": EchoTier.NONE, "full_text": "The bookmaker gives it 70%"}
    )
    child = rows[1].model_copy(
        update={
            "echo_tier": EchoTier.NONE,
            "quoted_tweet_id": parent.tweet_id,
            "quoted_text": parent.full_text,
        }
    )
    scored = JevScorer(tmp_path, offline=True).score(claim, cp, [child, parent])
    assert [j.echo_tier for j in scored] == [EchoTier.X2_ATTRIBUTED_ODDS, EchoTier.X4_EXPOSED_GRAPH]


def test_frozen_export_rejects_change_during_membership_lookup():
    version = iter(["a", "b"])

    def respond(req):
        if b"system.parts" in req.content:
            digest = next(version)
            rows = [
                {"table": name, "name": "p", "digest": digest}
                for name in ("tweets_serving", "export_tweets", "edges_serving")
            ]
        else:
            rows = [{"tweet_id": "1"}]
        return httpx.Response(200, text="\n".join(map(json.dumps, rows)))

    source = ClickHouse(transport=httpx.MockTransport(respond))
    with pytest.raises(RuntimeError, match="snapshot changed"):
        source.export_ids(["1"], T - DAY, T)


def test_semantic_retries_are_bounded():
    calls = []

    def respond(req):
        calls.append(req)
        return httpx.Response(503)

    search = SemanticSearch(
        transport=httpx.MockTransport(respond),
        bucket=TokenBucket(lambda: 0, lambda t: None),
        sleep=lambda t: None,
        attempts=2,
    )
    with pytest.raises(httpx.HTTPStatusError):
        search.search("q", T - DAY, T, 10, export_ids=lambda ids, start, end: set())
    assert len(calls) == 2
