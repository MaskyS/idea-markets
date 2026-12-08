from datetime import timedelta

import pytest

from idea_markets.signal.aggregator import EXPLORER_EVIDENCE_POLICY, aggregate

from .support import claim_checkpoint
from .test_math import golden_judgments


def test_context_modes_and_used_ids_keep_frozen_pool_separate():
    _, cp = claim_checkpoint()
    known, standalone, dependent = golden_judgments()[:3]
    standalone = standalone.model_copy(update={"context_tier": 2, "standalone_context": True})
    dependent = dependent.model_copy(
        update={"context_tier": 2, "standalone_context": False, "echo_tier": known.echo_tier}
    )
    judgments = [known, standalone, dependent]
    default_ids, strict_ids, raw_ids = set(), set(), set()
    for options, ids in (
        ({}, default_ids),
        ({"allow_standalone_replies": False}, strict_ids),
        ({"variant": "S_tier1_tier2"}, raw_ids),
    ):
        sig = aggregate(
            cp, judgments, evidence_policy=EXPLORER_EVIDENCE_POLICY, used_ids=ids, **options
        )
        assert len(ids) == sig.n_tweets_used
    assert strict_ids == {known.tweet_id}
    assert default_ids == strict_ids | {standalone.tweet_id}
    assert raw_ids == default_ids | {dependent.tweet_id}
    frozen_ids = set()
    aggregate(cp, judgments, used_ids=frozen_ids)
    assert frozen_ids == strict_ids


def test_decay_choice_and_copy_cluster_membership():
    _, cp = claim_checkpoint()
    j = golden_judgments()[0].model_copy(update={"tweet_created_at": cp.t_utc - timedelta(days=60)})
    duplicate = j.model_copy(
        update={"tweet_id": "later", "tweet_created_at": cp.t_utc - timedelta(days=1)}
    )
    j.copy_cluster_id = duplicate.copy_cluster_id = "same"
    ids = set()
    common = {"evidence_policy": EXPLORER_EVIDENCE_POLICY}
    default = aggregate(cp, [duplicate, j], used_ids=ids, **common)
    assert ids == {j.tweet_id}
    assert default.mass_yes == pytest.approx(
        aggregate(cp, [j], half_life_days=60, **common).mass_yes / 2
    )
    assert default.mass_yes == aggregate(cp, [j], half_life_days=30, **common).mass_yes
    assert aggregate(cp, [j]).mass_yes == aggregate(cp, [j], half_life_days=14).mass_yes
