"""Section 4 causal pooling and application of historical fold-specific calibration fits."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from scipy.special import expit

from idea_markets.contracts import (
    EchoTier,
    SignalPoint,
    SignalVariant,
    assert_as_of_causal,
    assert_no_outcome_fields,
    sha256_canonical,
)


def log_odds(p):
    if not 0 <= p <= 1:
        raise ValueError("invalid probability")
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p) - math.log1p(-p)


@dataclass(frozen=True)
class CalibrationFit:
    """Only historical coefficients, maturity watermark and training IDs cross into S6."""

    latest_maturity: datetime
    clusters: frozenset[str]
    intercept: float
    deadline_slope: float
    stance_slope: float
    volume_slope: float

    def predict(self, checkpoint, q, z_vol):
        assert_as_of_causal(self.latest_maturity, checkpoint.t_utc, 30 * 86400, "calibration fit")
        if checkpoint.cluster_id in self.clusters:
            raise ValueError("held-out cluster appeared in calibration fit")
        frac = checkpoint.remaining_life_frac
        if frac is None:
            raise ValueError("scheduled remaining life fraction required for calibration")
        return float(
            expit(
                self.intercept
                + self.deadline_slope * frac
                + self.stance_slope * log_odds(q)
                + self.volume_slope * z_vol
            )
        )


def aggregate(
    checkpoint,
    judgments,
    *,
    prior_pi=0.5,
    prior_k0=5.0,
    half_life_days=14.0,
    rho=0.0,
    variant=SignalVariant.NOECHO,
    z_vol=0.0,
    calibration=None,
):
    """z_vol is a caller-supplied, historically standardized attention covariate; zero is neutral."""
    variant = SignalVariant(variant)
    if not (
        0 <= prior_pi <= 1
        and 0 <= rho <= 1
        and min(prior_k0, half_life_days) > 0
        and all(map(math.isfinite, (prior_k0, half_life_days, z_vol)))
        and checkpoint.embargo_seconds >= 0
    ):
        raise ValueError("invalid aggregation parameters")
    assert_no_outcome_fields(vars(checkpoint), "signal")
    cutoff = checkpoint.t_utc - timedelta(seconds=checkpoint.embargo_seconds)
    by_author = defaultdict(list)
    seen, ids = set(), set()
    eligible = echoes = used = 0
    max_ts = None
    required = {SignalVariant.MASKED: "masked", SignalVariant.PLACEBO: "placebo"}.get(
        variant, "original"
    )
    for j in sorted(judgments, key=lambda j: (j.tweet_created_at, j.tweet_id)):
        assert_no_outcome_fields(vars(j), "signal")
        if j.claim_id != checkpoint.claim_id or j.variant != required:
            raise ValueError("judgment claim or input variant mismatch")
        assert_as_of_causal(j.tweet_created_at, checkpoint.t_utc)
        if j.tweet_created_at > cutoff:
            continue
        if j.tweet_id in ids:
            raise ValueError("duplicate judgment")
        ids.add(j.tweet_id)
        if j.context_tier != 1 and variant != SignalVariant.TIER1_AND_TIER2:
            continue
        echo = j.echo_tier != EchoTier.NONE
        eligible += 1
        echoes += int(echo)
        if (variant == SignalVariant.ECHO_ONLY and not echo) or (
            variant not in (SignalVariant.ALL, SignalVariant.ECHO_ONLY) and echo
        ):
            continue
        act = sum(j.act_probs.get(k, 0.0) for k in ("own_forecast", "primary_evidence"))
        if not 0 <= act <= 1 + 1e-5:
            raise ValueError("invalid forecast/evidence probability")
        evidence = j.rel * min(1.0, act) * (1 - 0.5 * j.conditional)
        cluster = j.copy_cluster_id or j.tweet_id
        if evidence <= 0 or cluster in seen:
            continue
        age_days = (checkpoint.t_utc - j.tweet_created_at).total_seconds() / 86400
        weight = evidence * 2 ** (-age_days / half_life_days)
        if weight == 0:
            continue
        seen.add(cluster)
        by_author[j.account_id].append((weight, j.direction))
        used += 1
        max_ts = j.tweet_created_at
    weights, yes, no = [], [], []
    for values in by_author.values():
        total = math.fsum(w for w, _ in values)
        stance = math.fsum(w * d for w, d in values) / total
        cap = min(1.0, total)
        weights.append(cap)
        yes.append(cap * max(0.0, stance))
        no.append(cap * max(0.0, -stance))
    a, b = math.fsum(yes), math.fsum(no)
    q = (prior_k0 * prior_pi + a) / (prior_k0 + a + b) if a + b else prior_pi
    if weights:
        # Rescale before squaring so very old evidence does not underflow.
        largest = max(weights)
        norm = [w / largest for w in weights]
        neff = math.fsum(norm) ** 2 / math.fsum(w * w for w in norm)
    else:
        neff = 0.0
    if calibration is not None and weights:
        probability = calibration.predict(checkpoint, q, z_vol)
    else:
        probability = q
    config = [prior_k0, half_life_days, rho, checkpoint.embargo_seconds, variant.value]
    if calibration is not None:
        config.extend(
            [
                calibration.latest_maturity,
                sorted(calibration.clusters),
                calibration.intercept,
                calibration.deadline_slope,
                calibration.stance_slope,
                calibration.volume_slope,
            ]
        )
    return SignalPoint(
        checkpoint_id=checkpoint.checkpoint_id,
        claim_id=checkpoint.claim_id,
        cluster_id=checkpoint.cluster_id,
        t_utc=checkpoint.t_utc,
        variant=variant,
        prior_pi=prior_pi,
        raw_stance_q=q,
        p_tw_uncalibrated=q,
        p_tw=probability,
        mass_yes=a,
        mass_no=b,
        n_tweets_used=used,
        n_authors=len(weights),
        n_eff=neff,
        n_ind=neff / (1 + (neff - 1) * rho) if weights else 0,
        z_vol=z_vol,
        echo_share=echoes / eligible if eligible else 0.0,
        covered=neff >= 5,
        max_tweet_ts=max_ts,
        config_hash=sha256_canonical(config),
    )
