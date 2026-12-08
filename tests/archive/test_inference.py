from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest
from scipy.special import expit

from idea_markets.contracts import Domain, SignalVariant
from idea_markets.evaluate.inference import (
    LIFE,
    DailyPoint,
    Observation,
    author_jackknife,
    cluster_bootstrap,
    domain_contrast,
    e1_lead_time,
    e2_local_projections,
    e3_jump_precision,
    fit_calibrator,
    t1_residual,
    t2_standalone,
    t3_time_average,
)
from idea_markets.signal.aggregator import aggregate

from .support import DAY, T, claim_checkpoint
from .test_math import golden_judgments


def experiment(mode="signal"):
    """Independent contrasts and balanced labels within each expanding test cohort."""
    rng = np.random.default_rng(252)
    rows = []
    for cohort in range(5):
        at = T - (5 - cohort) * 45 * DAY
        for i in range(32):
            label = i % 2
            direction = label if mode == "signal" else (i // 2) % 2
            q = 0.8 if direction else 0.2
            key = f"{cohort}-{i}"
            rows.append(
                Observation(
                    claim_id=key,
                    cluster_id=key,
                    clock="fixed_7d",
                    at=at,
                    maturity=at + 7 * DAY,
                    label=label,
                    market=0.5,
                    twitter=q,
                    q=q,
                    pi=0.5,
                    n_eff=6.0,
                    z_vol=float(rng.normal()),
                    remaining=0.2,
                    domain=Domain.AI_ML,
                    platform="kalshi",
                    variant=SignalVariant.NOECHO,
                    clean=True,
                    echo_share=0.1,
                )
            )
    return rows


def test_t1_synthetic_signal_and_null_are_grouped_oos():
    rows = experiment()
    data = t1_residual(rows)
    assert data["n"] == 128 and data["c"] > 0
    assert data["brier_gain"] > 0.2 and data["logloss_gain"] > 0.4
    assert abs(t1_residual(experiment("null"))["brier_gain"]) < 0.02
    first = rows[0]
    # A late-maturing sibling prevents early admission of its entire cluster.
    sibling = replace(first, claim_id="sibling", maturity=rows[-1].maturity)
    audit = t1_residual([*rows, sibling])
    assert audit["predictions"][0]["train_clusters"] == 31
    assert t1_residual([replace(first, clean=False)])["eligible"] == 0


def test_calibrator_blocks_future_and_cluster_overlap():
    rows = experiment()
    _, cp = claim_checkpoint()
    fit = fit_calibrator(rows, cp)
    assert fit.stance_slope > 0 and fit.latest_maturity <= T - 30 * DAY
    q = aggregate(cp, golden_judgments(), calibration=fit)
    assert q.p_tw != q.p_tw_uncalibrated
    assert aggregate(cp, [], calibration=fit).p_tw == 0.5
    with pytest.raises(AssertionError, match="Causal clock"):
        replace(fit, latest_maturity=T - 30 * DAY + timedelta(milliseconds=1)).predict(cp, 0.5, 0)
    with pytest.raises(ValueError, match="held-out"):
        replace(fit, clusters=frozenset({cp.cluster_id})).predict(cp, 0.5, 0)
    assert fit_calibrator([replace(rows[0], maturity=T)], cp) is None


def test_t2_t3_coverage_silence_and_cluster_uncertainty():
    rows = experiment()[:4]
    rows[0] = replace(rows[0], n_eff=0, twitter=1, pi=0.5)
    result = t2_standalone(rows)
    assert result["itt"]["brier_diff"] == pytest.approx(0.21 * 3 / 4)
    assert result["per_protocol"]["brier_diff"] == pytest.approx(0.21)
    assert result["coverage"] == 0.75
    life = [replace(r, clock=k) for r in rows for k in LIFE]
    result = t3_time_average(life[:-1])
    assert result["claims"] == 3 and result["eligible_claims"] == 4
    assert result["itt"]["brier_diff"] == pytest.approx(0.21 * 2 / 3)
    assert result["per_protocol"]["n"] == 8
    null = t2_standalone(experiment("null"))["itt"]["brier_diff"]
    assert null < 0
    ci = cluster_bootstrap(rows, lambda r: r.n_eff)
    assert ci["draws"] == 2000 and ci["estimate"] == 4.5
    assert ci["lower"] <= ci["estimate"] <= ci["upper"]
    # Each cluster has total weight one despite dependent repeated listings.
    tied = [rows[0], rows[1], replace(rows[1], claim_id="sibling")]
    assert cluster_bootstrap(tied, lambda r: r.n_eff, draws=10)["estimate"] == 3


def test_e1_identified_plateau_and_outside_support():
    curve = {1: 0.05, 7: 0.11, 30: 0.34}
    assert e1_lead_time(curve, {7: 0.08})[7]["lead_days"] == pytest.approx(3)
    assert e1_lead_time(curve, {7: 0.14})[7]["lead_days"] == pytest.approx(-3)
    assert e1_lead_time(curve, curve)[7]["lead_days"] == 0
    assert e1_lead_time(curve, {7: 0.001})[7]["lead_days"] is None
    assert e1_lead_time({1: 0.2, 7: 0.1}, {7: 0.15})[7]["inverse_interval"] == [1, 7]


def daily(mode):
    rng = np.random.default_rng(920)
    points = []
    for claim in range(16):
        a, b = rng.normal(0, 0.18, (2, 65))
        if mode == "archive":
            b[1:] += 0.9 * a[:-1]
        elif mode == "market":
            a[1:] += 0.9 * b[:-1]
        for t, (s, m) in enumerate(zip(np.cumsum(a), np.cumsum(b), strict=True)):
            points.append(
                DailyPoint(str(claim), str(claim), T + t * DAY, float(expit(m)), float(expit(s)))
            )
    return points


@pytest.mark.parametrize("mode", ["archive", "market", "null"])
def test_e2_bidirectional_recovery(mode):
    coef = e2_local_projections(daily(mode))
    assert coef["n"] == 16 * 60
    assert coef["gamma"] == pytest.approx(0.9 if mode == "archive" else 0.0, abs=0.13)
    assert coef["psi"] == pytest.approx(0.9 if mode == "market" else 0.0, abs=0.13)


@pytest.mark.parametrize("mode", ["archive", "market", "null"])
def test_symmetric_e3_known_alarm_windows(mode):
    rng = np.random.default_rng(7522)
    tw = rng.choice([0.2, 0.8], size=250)
    market = np.roll(tw, 1) if mode != "null" else rng.choice([0.2, 0.8], size=250)
    if mode == "market":
        tw, market = market, tw
    points = [
        DailyPoint("c", "g", T + i * DAY, float(m), float(s))
        for i, (s, m) in enumerate(zip(tw, market, strict=True))
    ]
    result = e3_jump_precision(points)
    archive = result["twitter_to_market"]
    mirror = result["market_to_twitter"]
    if mode == "archive":
        assert (
            archive["precision"] == archive["pre_jump_recall"] == 1
            and archive["false_alarm_rate"] == 0
        )
    elif mode == "market":
        assert mirror["precision"] == 1 and archive["false_alarm_rate"] > 0.3
    else:
        assert 0.25 < archive["false_alarm_rate"] < 0.75 and archive["precision"] < 0.5
    stale = [replace(p, market_age=2 * DAY) for p in points]
    assert e3_jump_precision(stale)["twitter_to_market"]["n"] == 0


def test_domain_contrast_and_jackknife():
    rows = experiment()[:4]
    rows = [
        replace(r, domain=Domain.AI_ML if i % 2 else Domain.US_POLITICS) for i, r in enumerate(rows)
    ]
    diff = domain_contrast(rows, lambda r: r.label, draws=200)
    assert diff["estimate"] == 1 and diff["interval"] == [1, 1]
    j = author_jackknife(golden_judgments(), lambda excluded: len(excluded))
    assert j["leave_top_five_out"] == 3 and j["full"] == 0
