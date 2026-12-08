"""Cross-worktree 1e-9 mathematical equivalence gate.

Independently compares Opus 5.5's pure-Python ``ref_math.py`` against
GPT-6.2 Astra's ``signal/aggregator.py`` and ``evaluate/scoring.py`` on:
  - Frozen S0 golden fixtures
  - Randomized multi-author, copy-cluster, echo-tier, embargo, and scoring stress tests.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from idea_markets import ref_math
from idea_markets.contracts import (
    CheckpointSpec,
    EchoTier,
    JevJudgment,
    SignalVariant,
    SpeechAct,
)
from idea_markets.evaluate import scoring as astra_scoring
from idea_markets.signal import aggregator as astra_agg

GOLDEN_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "golden" / "math_golden.json"
TOL = 1e-9


def _to_jev_judgment(
    r: ref_math.RefJudgment,
    claim_id: str,
) -> JevJudgment:
    return JevJudgment(
        judgment_key=f"k:{claim_id}:{r.tweet_id}",
        claim_id=claim_id,
        tweet_id=r.tweet_id,
        account_id=r.account_id,
        tweet_created_at=r.created_at,
        variant="original",
        rel=r.rel,
        act=SpeechAct.OWN_FORECAST,
        act_probs={
            "own_forecast": r.act_weight,
            "primary_evidence": 0.0,
            "other": max(0.0, 1.0 - r.act_weight),
        },
        dir_score_probs=[0.0, 0.0, 1.0, 0.0, 0.0],
        dir_neg_score_probs=[0.0, 0.0, 1.0, 0.0, 0.0],
        direction=r.direction,
        acquiescence=0.0,
        attr_market_odds=1.0 if r.is_echo else 0.0,
        already_done=0.0,
        conditional=r.cond,
        echo_tier=EchoTier.X1_EXPLICIT if r.is_echo else EchoTier.NONE,
        context_tier=1,
        copy_cluster_id=r.copy_cluster_id,
    )


def test_cross_verify_all_scoring_rules_to_1e_9() -> None:
    rng = random.Random(20261208)

    # 1. Binary Brier, smoothed log loss, clipped log loss across 50 random cases + boundaries
    probs = [0.0, 0.001, 0.25, 0.5, 0.7, 0.999, 1.0] + [rng.random() for _ in range(43)]
    labels = [rng.randint(0, 1) for _ in probs]
    labels[0], labels[1] = 0, 1  # guarantee both classes for AUC
    for p, y in zip(probs, labels, strict=True):
        assert abs(ref_math.brier(p, y) - astra_scoring.brier(p, y)) <= TOL
        assert abs(ref_math.log_loss(p, y) - astra_scoring.log_loss(p, y)) <= TOL
        assert (
            abs(ref_math.log_loss_clipped(p, y) - astra_scoring.clipped_log_loss(p, y)) <= TOL
        )

    # 2. Murphy decomposition (bins=5) & AUC
    m_opus = ref_math.murphy_decomposition(probs, labels, bins=5)
    m_astra = astra_scoring.murphy(probs, labels, bins=5)
    assert abs(m_opus.brier - m_astra["brier"]) <= TOL
    assert abs(m_opus.reliability - m_astra["reliability"]) <= TOL
    assert abs(m_opus.resolution - m_astra["resolution"]) <= TOL
    assert abs(m_opus.uncertainty - m_astra["uncertainty"]) <= TOL
    assert abs(m_opus.residual - m_astra["within_bin"]) <= TOL
    assert abs(ref_math.auc(probs, labels) - astra_scoring.auc(probs, labels)) <= TOL

    # 3. Multiclass Brier, log loss, ordered RPS across K in {2, 3, 5, 8}
    for k in (2, 3, 5, 8):
        for _ in range(10):
            raw = [rng.random() + 0.01 for _ in range(k)]
            s = sum(raw)
            vec = [x / s for x in raw]
            yi = rng.randrange(k)
            assert abs(ref_math.multiclass_brier(vec, yi) - astra_scoring.multiclass_brier(vec, yi)) <= TOL
            assert (
                abs(ref_math.multiclass_log_loss(vec, yi) - astra_scoring.multiclass_log_loss(vec, yi))
                <= TOL
            )
            assert abs(ref_math.rps_normalized(vec, yi) - astra_scoring.rps(vec, yi)) <= TOL

    # 4. CRPS: point-mass and piecewise-linear (below, inside, above knot range)
    knots = [0.0, 2.0, 5.0, 10.0, 10.0, 15.0]
    cdf = [0.0, 0.15, 0.45, 0.70, 0.85, 1.0]
    for y_val in (-3.5, 0.0, 1.2, 5.0, 9.9, 10.0, 12.3, 15.0, 22.0):
        c_opus = ref_math.crps_piecewise_linear(knots, cdf, y_val)
        c_astra = astra_scoring.crps_piecewise(knots, cdf, y_val)
        assert abs(c_opus - c_astra) <= TOL
        assert abs(ref_math.crps_point_mass(10.0, y_val) - astra_scoring.crps_point_mass(10.0, y_val)) <= TOL


@pytest.mark.parametrize(
    ("variant_str", "variant_enum"),
    [
        ("S_noecho", SignalVariant.NOECHO),
        ("S_all", SignalVariant.ALL),
        ("S_echo", SignalVariant.ECHO_ONLY),
    ],
)
def test_cross_verify_aggregation_golden_and_randomized_to_1e_9(
    variant_str: str, variant_enum: SignalVariant
) -> None:
    golden = json.loads(GOLDEN_PATH.read_text())
    spec = golden["aggregation_spec"]
    t = datetime.fromisoformat(spec["checkpoint_t_utc"])
    cp = CheckpointSpec(
        checkpoint_id="cp_golden",
        claim_id="claim_golden",
        cluster_id="cluster_golden",
        clock_kind="fixed_7d",
        t_utc=t,
        embargo_seconds=spec["embargo_seconds"],
        remaining_life_frac=0.5,
    )

    # Golden case 0 (silent) + golden case 1 (author cap + echo + embargo)
    for case in spec["cases"]:
        refs = [
            ref_math.RefJudgment(
                tweet_id=j["tweet_id"],
                account_id=j["account_id"],
                created_at=datetime.fromisoformat(j["tweet_created_at"]),
                rel=j["rel"],
                act_weight=j["act_weight"],
                direction=j["direction"],
                cond=j["cond"],
                is_echo=j["is_echo"],
            )
            for j in case["judgments"]
        ]
        jevs = [_to_jev_judgment(r, cp.claim_id) for r in refs]

        opus = ref_math.aggregate(
            refs,
            t,
            prior_pi=spec["prior_pi"],
            k0=spec["prior_k0"],
            half_life_days=spec["half_life_days"],
            embargo_seconds=spec["embargo_seconds"],
            rho=spec["rho"],
            variant=variant_str,
        )
        astra = astra_agg.aggregate(
            cp,
            jevs,
            prior_pi=spec["prior_pi"],
            prior_k0=spec["prior_k0"],
            half_life_days=spec["half_life_days"],
            rho=spec["rho"],
            variant=variant_enum,
        )
        assert abs(opus.q - astra.raw_stance_q) <= TOL
        assert abs(opus.mass_yes - astra.mass_yes) <= TOL
        assert abs(opus.mass_no - astra.mass_no) <= TOL
        assert abs(opus.n_eff - astra.n_eff) <= TOL
        assert abs(opus.n_ind - astra.n_ind) <= TOL
        assert opus.n_authors == astra.n_authors
        assert opus.n_tweets_used == astra.n_tweets_used

    # Randomized stress test: 30 tweets, 8 authors, copy clusters, echo flags, embargo edges
    rng = random.Random(9991)
    refs_rand: list[ref_math.RefJudgment] = []
    for i in range(30):
        age_sec = rng.randint(600, 45 * 86400)  # includes tweets inside 3600s embargo
        cluster_id = f"cc_{i % 7}" if i % 4 == 0 else None
        refs_rand.append(
            ref_math.RefJudgment(
                tweet_id=f"200000000000000{i:04d}",
                account_id=f"acct_{i % 8}",
                created_at=t - timedelta(seconds=age_sec),
                rel=round(rng.uniform(0.1, 1.0), 4),
                act_weight=round(rng.uniform(0.0, 1.0), 4),
                direction=round(rng.uniform(-1.0, 1.0), 4),
                cond=round(rng.uniform(0.0, 1.0), 4),
                is_echo=(i % 5 == 0),
                copy_cluster_id=cluster_id,
            )
        )
    jevs_rand = [_to_jev_judgment(r, cp.claim_id) for r in refs_rand]
    opus_r = ref_math.aggregate(
        refs_rand,
        t,
        prior_pi=0.35,
        k0=5.0,
        half_life_days=14.0,
        embargo_seconds=3600,
        rho=0.12,
        variant=variant_str,
    )
    astra_r = astra_agg.aggregate(
        cp,
        jevs_rand,
        prior_pi=0.35,
        prior_k0=5.0,
        half_life_days=14.0,
        rho=0.12,
        variant=variant_enum,
    )
    assert abs(opus_r.q - astra_r.raw_stance_q) <= TOL
    assert abs(opus_r.mass_yes - astra_r.mass_yes) <= TOL
    assert abs(opus_r.mass_no - astra_r.mass_no) <= TOL
    assert abs(opus_r.n_eff - astra_r.n_eff) <= TOL
    assert abs(opus_r.n_ind - astra_r.n_ind) <= TOL
    assert opus_r.n_authors == astra_r.n_authors
    assert opus_r.n_tweets_used == astra_r.n_tweets_used
