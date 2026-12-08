import json
from datetime import datetime

import pytest

from idea_markets.contracts import EchoTier, JevJudgment
from idea_markets.evaluate.scoring import (
    auc,
    brier,
    clipped_log_loss,
    crps_piecewise,
    crps_point_mass,
    log_loss,
    multiclass_brier,
    multiclass_log_loss,
    murphy,
    rps,
)
from idea_markets.signal.aggregator import aggregate

from .support import FIXTURES, claim_checkpoint

GOLD = json.loads((FIXTURES / "golden" / "math_golden.json").read_text())
TOL = {"rel": 0, "abs": 1e-9}


def test_frozen_math_scores():
    cases = GOLD["scoring_cases"]
    a = cases["binary_basic"]
    m, s, y = a["p_market"], a["p_tw"], a["y"]
    for val, key in [
        (brier(m, y), "expected_brier_market"),
        (brier(s, y), "expected_brier_tw"),
        (brier(m, y) - brier(s, y), "expected_brier_diff"),
        (log_loss(m, y, 0) - log_loss(s, y, 0), "expected_raw_log_gain_nats"),
    ]:
        assert val == pytest.approx(a[key], **TOL)
    a = cases["multiclass_basic"]
    for fn, key in [(multiclass_brier, "expected_multiclass_brier"), (rps, "expected_rps_ordered")]:
        assert fn(a["probs"], a["y_index"]) == pytest.approx(a[key], **TOL)
    a = cases["crps_point_mass"]
    assert crps_point_mass(a["point_prediction"], a["y_numeric"]) == pytest.approx(
        a["expected_crps"], **TOL
    )


def golden_judgments():
    spec = GOLD["aggregation_spec"]
    rows = []
    for r in spec["cases"][1]["judgments"]:
        rows.append(
            JevJudgment(
                judgment_key=r["tweet_id"],
                claim_id="acme",
                tweet_id=r["tweet_id"],
                account_id=r["account_id"],
                tweet_created_at=datetime.fromisoformat(r["tweet_created_at"]),
                rel=r["rel"],
                act="own_forecast",
                act_probs={"own_forecast": r["act_weight"], "other": 1 - r["act_weight"]},
                dir_score_probs=[0, 0, 1, 0, 0],
                dir_neg_score_probs=[0, 0, 1, 0, 0],
                direction=r["direction"],
                acquiescence=0,
                attr_market_odds=float(r["is_echo"]),
                already_done=0,
                conditional=r["cond"],
                echo_tier=EchoTier.X1_EXPLICIT if r["is_echo"] else EchoTier.NONE,
            )
        )
    return rows


def test_golden_pool_and_variant_masses():
    _, cp = claim_checkpoint()
    spec = GOLD["aggregation_spec"]
    kwargs = {
        "prior_pi": spec["prior_pi"],
        "prior_k0": spec["prior_k0"],
        "half_life_days": spec["half_life_days"],
        "rho": spec["rho"],
    }
    empty = aggregate(cp, [], **kwargs)
    assert empty.raw_stance_q == pytest.approx(spec["cases"][0]["expected_q"], **TOL)
    assert empty.n_eff == 0 and empty.p_tw == 0.4
    rows = golden_judgments()
    a = 0.9 * 0.9 * 2 ** (-4 / (24 * 14))
    b = 0.95 * 0.95 * 2 ** (-3 / (24 * 14))
    yes = (a * 0.8 + b * 0.9) / (a + b)
    echo = 0.9 * 0.9 * 2 ** (-2 / (24 * 14))
    primary = aggregate(cp, rows, **kwargs)
    assert primary.mass_yes == pytest.approx(yes, **TOL)
    assert (primary.n_eff, primary.n_authors, primary.n_tweets_used) == (1, 1, 2)
    assert primary.p_tw == pytest.approx((2 + yes) / (5 + yes), **TOL)
    all_evidence = aggregate(cp, rows, variant="S_all", **kwargs)
    assert all_evidence.p_tw == pytest.approx((2 + yes) / (5 + yes + echo * 0.8), **TOL)
    neff = (1 + echo) ** 2 / (1 + echo**2)
    assert all_evidence.n_eff == pytest.approx(neff, **TOL)
    assert all_evidence.n_ind == pytest.approx(neff / (1 + (neff - 1) * 0.1), **TOL)
    assert aggregate(cp, rows, variant="S_echo", **kwargs).mass_no == pytest.approx(
        echo * 0.8, **TOL
    )
    rows[1].context_tier = 2
    assert aggregate(cp, rows, **kwargs).n_tweets_used == 1
    assert aggregate(cp, rows, variant="S_tier1_tier2", **kwargs).n_tweets_used == 2
    rows[0].copy_cluster_id = rows[1].copy_cluster_id = "same"
    assert aggregate(cp, rows, variant="S_tier1_tier2", **kwargs).n_tweets_used == 1


def test_scoring_boundaries_and_decomposition():
    import math

    assert log_loss(0, 1) == pytest.approx(-math.log(0.0001))
    assert clipped_log_loss(0, 1) == pytest.approx(-math.log(0.01))
    assert multiclass_log_loss([0, 0.5, 0.5], 0) == pytest.approx(-math.log(0.0002 / 3))
    assert crps_piecewise([0, 1], [0, 1], 0.5) == pytest.approx(1 / 12)
    assert crps_piecewise([0, 1], [0, 1], 2) == pytest.approx(4 / 3)
    assert crps_piecewise([10, 10], [0, 1], 13) == 3
    m = murphy([0.1, 0.15, 0.8, 0.8], [0, 1, 1, 1], bins=2)
    assert m["reliability"] - m["resolution"] + m["uncertainty"] + m["within_bin"] == pytest.approx(
        m["brier"]
    )
    assert auc([0.2, 0.2, 0.9], [0, 1, 1]) == 0.75 and auc([0.1], [0]) is None
    for p in ([0.6, 0.6], [-0.1, 1.1], [float("nan"), 0.3]):
        with pytest.raises(ValueError):
            rps(p, 0)
