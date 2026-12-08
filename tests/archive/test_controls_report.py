import json
from dataclasses import replace
from html.parser import HTMLParser

import pytest

from idea_markets.contracts import Domain, OutcomeRecord, SignalVariant
from idea_markets.controls.suite import (
    cross_claim_shuffle,
    monthly_cutoff_probe,
    physical_truncation,
    sports_sentinel,
)
from idea_markets.report.generator import generate_report
from idea_markets.retrieval.hybrid import retrieve
from idea_markets.signal.aggregator import aggregate

from .support import DAY, FIXTURES, FileCorpus, T, claim_checkpoint
from .test_inference import experiment


def test_controls_detect_false_forecasts_and_future_read():
    rule, cp = claim_checkpoint()
    path = FIXTURES / "archive" / "causal_corpus.jsonl"
    raw = [json.loads(line) for line in path.read_text().splitlines()]

    def leaking_run(path, checkpoint):
        return aggregate(checkpoint, [], prior_pi=len(path.read_text().splitlines()) / 100)

    assert not physical_truncation(raw, cp, leaking_run).passed
    outcome = OutcomeRecord(
        claim_id=rule.claim_id,
        cluster_id=rule.cluster_id,
        y_binary=1,
        resolution_ts=T,
        t_star_ts=T - DAY,
    )
    calls = []

    def predict(question):
        calls.append(question)
        return 1.0

    probe = monthly_cutoff_probe([(rule, outcome, 0.5)], predict)
    assert calls == [rule.canonical_question] and not probe.passed
    assert probe.details["curve"]["2026-11"]["gain"] == 0.25
    assert monthly_cutoff_probe([(rule, outcome, 0.5)], lambda q: 0.5).passed
    sports = [replace(r, domain=Domain.SPORTS_SENTINEL) for r in experiment()[:8]]
    assert not sports_sentinel(sports).passed
    assert sports_sentinel([replace(r, twitter=r.pi) for r in sports]).passed


def test_shuffle_reassigns_and_rescores_temporally_eligible_sets():
    rule, cp = claim_checkpoint()
    rows = retrieve(rule, cp, FileCorpus(FIXTURES / "archive" / "causal_corpus.jsonl"))
    second = rule.model_copy(update={"claim_id": "second", "cluster_id": "other"})
    other = cp.model_copy(
        update={"claim_id": "second", "cluster_id": "other", "checkpoint_id": "c2"}
    )
    called = []

    def score_pair(rule, cp, rows, pi):
        called.append((rule.claim_id, rows[0].tweet_id))
        assert rows[0].claim_id == rule.claim_id and rows[0].checkpoint_id == cp.checkpoint_id
        return pi

    cases = [(rule, cp, [rows[0]], 0.5, 1), (second, other, [rows[1]], 0.5, 0)]
    assert cross_claim_shuffle(cases, score_pair).passed
    assert set(called) == {(rule.claim_id, rows[1].tweet_id), ("second", rows[0].tweet_id)}
    assert not cross_claim_shuffle(cases[:1], score_pair).passed


class ReportDOM(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if key := attrs.get("data-testid"):
            self.ids[key] = tag
        for field in ("src", "href"):
            if attrs.get(field, "").startswith(("https:", "http:", "//")):
                self.external.append(attrs[field])


def test_report_offline_and_filterable(tmp_path):
    rows = experiment()[:4]
    rows += [replace(r, domain=Domain.US_POLITICS, variant=SignalVariant.ALL) for r in rows]
    controls = [sports_sentinel(rows)]
    md, web = generate_report(
        rows, controls, tmp_path, study_label="Synthetic <script>canary</script>", draws=20
    )
    text = web.read_text()
    dom = ReportDOM()
    dom.feed(text)
    assert not dom.external and "<script>canary</script>" not in text
    assert (
        dom.ids.items()
        >= {
            "kpi-grid": "div",
            "table-t1-residual": "table",
            "table-t2-standalone": "table",
            "table-controls": "table",
            "filter-domain": "select",
            "filter-variant": "select",
            "chart-horizon-svg": "svg",
            "chart-echo-svg": "svg",
        }.items()
    )
    for label in ("ai_ml", "us_politics", "S_noecho", "S_all", "sports_sentinel"):
        assert label in md.read_text() and label in text
    assert 'data-domain="ai_ml" data-variant="S_noecho"' in text
    assert 'data-domain="us_politics" data-variant="S_all"' in text


def test_matched_join_rejects_stale_and_disclosed():
    from idea_markets.contracts import PricePoint
    from idea_markets.evaluate.inference import Observation

    rule, cp = claim_checkpoint()
    point = aggregate(cp, [])
    price = PricePoint(platform="kalshi", listing_key="kalshi:x", effective_at=T, prob=0.5)
    outcome = OutcomeRecord(
        claim_id=rule.claim_id,
        cluster_id=rule.cluster_id,
        y_binary=1,
        resolution_ts=T + DAY,
        t_star_ts=T + DAY,
    )
    assert Observation.from_contracts(cp, point, price, outcome, domain=rule.domain).n_eff == 0
    with pytest.raises(ValueError, match="stale"):
        Observation.from_contracts(
            cp,
            point,
            price.model_copy(update={"effective_at": T - 8 * DAY}),
            outcome,
            domain=rule.domain,
        )
    with pytest.raises(ValueError, match="ineligible"):
        Observation.from_contracts(
            cp, point, price, outcome.model_copy(update={"t_star_ts": T}), domain=rule.domain
        )
