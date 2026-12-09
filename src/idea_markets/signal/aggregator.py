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
from idea_markets.stance.confirmation import VERSION as CONFIRMATION_VERSION

EXPLORER_EVIDENCE_POLICY = "explorer-evidence-v3"
EXPLORER_HALF_LIFE_DAYS = 30.0
FROZEN_HALF_LIFE_DAYS = 14.0
DIRECT_FORECAST_POLICY = "explorer-direct-forecasts-v2"
GROUNDED_DIRECT_FORECAST_POLICY = "explorer-direct-forecasts-v3"
ELECTION_DIRECT_FORECAST_POLICY = "explorer-direct-forecasts-v4"
REVIEWED_FORECAST_POLICY = "explorer-direct-forecasts-v5"
ELECTION_CONTEST_VERSION = "election-contest-check-v2"
CLAUSE_GROUNDING_VERSION = "jev-direct-clause-check-v2"
FROZEN_EVIDENCE_POLICY = "study-spec-section-4"
EVIDENCE_ACTS = ("own_forecast", "primary_evidence")


def explorer_exclusion(rel, act, already_done, direction):
    """Classify a scored candidate before the Explorer's time, context and echo filters."""
    if rel < 0.5:
        return "low relevance"
    if already_done >= 0.5:
        return "already decided"
    if act not in EVIDENCE_ACTS:
        return "other speech act"
    if direction == 0:
        return "no direction"
    return None


def direct_candidate_exclusion(j):
    reason = explorer_exclusion(j.rel, j.act, j.already_done, j.direction)
    if reason:
        return reason
    if j.act != "own_forecast":
        return "not an own forecast"
    return None


FORECAST_REVIEW_VERSIONS = frozenset({"jev-election-evidence-v2", "prospective-disposition-v1"})


def accepted_review(j):
    receipt = j.forecast_review
    if (
        receipt is not None
        and receipt.version in FORECAST_REVIEW_VERSIONS
        and receipt.side
        and j.echo_tier == EchoTier.NONE
    ):
        return receipt
    return None


def direct_exclusion(
    j, *, require_clause_grounding=False, require_election_contest=False, use_forecast_review=False
):
    if use_forecast_review:
        if accepted_review(j):
            return None
        require_election_contest = True
    reason = _baseline_direct_exclusion(j, require_clause_grounding or require_election_contest)
    if not require_election_contest:
        return reason
    check = j.election_contest
    if check is None or check.version != ELECTION_CONTEST_VERSION:
        return reason or "election contest check missing"
    if check.veto:
        return {
            "different_contest": "different electoral contest",
            "reported_only": "election forecast attributed to another speaker",
            "unobserved": "election contest check missing",
        }[check.veto]
    if (
        check.mode == "witness"
        and check.side
        and check.side == ("yes" if j.direction > 0 else "no")
        and j.direction != 0
        and j.act == "own_forecast"
        and j.already_done < 0.5
    ):
        return None
    return reason


def direct_standalone_context(j, *, use_forecast_review=False):
    if use_forecast_review and accepted_review(j) and j.forecast_review.standalone:
        return True
    receipt = j.election_contest
    return j.standalone_context or bool(
        receipt
        and receipt.version == ELECTION_CONTEST_VERSION
        and receipt.mode == "witness"
        and receipt.side
    )


def _baseline_direct_exclusion(j, require_clause_grounding):
    reason = direct_candidate_exclusion(j)
    if reason:
        return reason
    c = j.confirmation
    if c is None or c.version != CONFIRMATION_VERSION:
        return "confirmation missing"
    if c.textual_limitation:
        return c.textual_limitation
    corroborated = (
        c.corroborating is not None
        and c.corroborating.version == "jev-direct-forecast-v1"
        and c.corroborating.position == c.position
        and c.corroborating.voice == c.voice
        and c.corroborating.position_probs.get(c.position, 0) >= 0.70
        and c.corroborating.voice_probs.get("forecast", 0) >= 0.70
    )
    if c.voice != "forecast" or (c.voice_probs.get("forecast", 0) < 0.70 and not corroborated):
        return "author forecast unconfirmed"
    if c.position == "insufficient" or (
        c.position_probs.get(c.position, 0) < 0.70 and not corroborated
    ):
        return "contract position unclear"
    if c.basis != "direct":
        return "contract basis " + (c.basis or "unconfirmed")
    if c.position != ("yes" if j.direction > 0 else "no"):
        return "direction disagrees"
    if require_clause_grounding:
        if c.clause_grounding is None or c.clause_grounding.version != CLAUSE_GROUNDING_VERSION:
            return "contract clause check missing"
        return c.clause_grounding.veto
    return None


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
    half_life_days=None,
    rho=0.0,
    variant=SignalVariant.NOECHO,
    z_vol=0.0,
    calibration=None,
    evidence_policy=FROZEN_EVIDENCE_POLICY,
    allow_standalone_replies=True,
    used_ids: set[str] | None = None,
):
    """z_vol is a caller-supplied, historically standardized attention covariate; zero is neutral."""
    variant = SignalVariant(variant)
    if evidence_policy not in (
        FROZEN_EVIDENCE_POLICY,
        EXPLORER_EVIDENCE_POLICY,
        DIRECT_FORECAST_POLICY,
        GROUNDED_DIRECT_FORECAST_POLICY,
        ELECTION_DIRECT_FORECAST_POLICY,
        REVIEWED_FORECAST_POLICY,
    ):
        raise ValueError("unknown evidence policy")
    explorer = evidence_policy != FROZEN_EVIDENCE_POLICY
    if half_life_days is None:
        half_life_days = EXPLORER_HALF_LIFE_DAYS if explorer else FROZEN_HALF_LIFE_DAYS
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
    admitted_ids = [] if used_ids is not None else None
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
        if (
            j.context_tier != 1
            and variant != SignalVariant.TIER1_AND_TIER2
            and not (
                explorer
                and allow_standalone_replies
                and (
                    direct_standalone_context(
                        j, use_forecast_review=evidence_policy == REVIEWED_FORECAST_POLICY
                    )
                    if evidence_policy
                    in (ELECTION_DIRECT_FORECAST_POLICY, REVIEWED_FORECAST_POLICY)
                    else j.standalone_context
                )
            )
        ):
            continue
        if evidence_policy == EXPLORER_EVIDENCE_POLICY and explorer_exclusion(
            j.rel, j.act, j.already_done, j.direction
        ):
            continue
        if evidence_policy in (
            DIRECT_FORECAST_POLICY,
            GROUNDED_DIRECT_FORECAST_POLICY,
            ELECTION_DIRECT_FORECAST_POLICY,
            REVIEWED_FORECAST_POLICY,
        ) and direct_exclusion(
            j,
            require_clause_grounding=evidence_policy == GROUNDED_DIRECT_FORECAST_POLICY,
            require_election_contest=evidence_policy == ELECTION_DIRECT_FORECAST_POLICY,
            use_forecast_review=evidence_policy == REVIEWED_FORECAST_POLICY,
        ):
            continue
        echo = j.echo_tier != EchoTier.NONE
        eligible += 1
        echoes += int(echo)
        if (variant == SignalVariant.ECHO_ONLY and not echo) or (
            variant not in (SignalVariant.ALL, SignalVariant.ECHO_ONLY) and echo
        ):
            continue
        act = sum(j.act_probs.get(k, 0.0) for k in EVIDENCE_ACTS)
        if not 0 <= act <= 1 + 1e-5:
            raise ValueError("invalid forecast/evidence probability")
        relevance, direction = j.rel, j.direction
        if evidence_policy == REVIEWED_FORECAST_POLICY and accepted_review(j):
            review = j.forecast_review
            relevance, act, direction = (
                review.direct_relevance,
                review.direct_act_weight,
                review.direct_direction,
            )
        evidence = relevance * min(1.0, act) * (1 - 0.5 * j.conditional)
        cluster = j.copy_cluster_id or j.tweet_id
        if evidence <= 0 or cluster in seen:
            continue
        age_days = (checkpoint.t_utc - j.tweet_created_at).total_seconds() / 86400
        weight = evidence * 2 ** (-age_days / half_life_days)
        if weight == 0:
            continue
        seen.add(cluster)
        by_author[j.account_id].append((weight, direction))
        used += 1
        if admitted_ids is not None:
            admitted_ids.append(j.tweet_id)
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
    if evidence_policy != FROZEN_EVIDENCE_POLICY:
        config.extend([evidence_policy, allow_standalone_replies])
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
    signal = SignalPoint(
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
    if used_ids is not None:
        used_ids.update(admitted_ids)
    return signal
