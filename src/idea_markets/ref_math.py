"""Independent pure-math reference for S6 aggregation and S7 scoring (STUDY_SPEC 3.2, 4.3).

Written without numpy on purpose so it can be cross-checked to 1e-9 against the
``signal``/``evaluate`` implementations.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

SECONDS_PER_DAY = 86400.0
DEFAULT_EPS = 0.0002


# ----------------------------------------------------------------------------- S6


@dataclass(frozen=True)
class RefJudgment:
    tweet_id: str
    account_id: str
    created_at: datetime
    rel: float
    act_weight: float  # P(act in {own_forecast, primary_evidence})
    direction: float  # d_i in [-1, 1]
    cond: float = 0.0
    is_echo: bool = False
    copy_cluster_id: str | None = None


@dataclass
class AggregationResult:
    q: float
    mass_yes: float
    mass_no: float
    n_eff: float
    n_ind: float
    n_authors: int
    n_tweets_used: int
    author_W: dict[str, float] = field(default_factory=dict)
    author_X: dict[str, float] = field(default_factory=dict)
    author_w: dict[str, float] = field(default_factory=dict)


def decay(dt_seconds: float, half_life_days: float) -> float:
    """K(dt) = 2^(-dt / H) with dt and H in days."""
    return 2.0 ** (-(dt_seconds / SECONDS_PER_DAY) / half_life_days)


def evidence_weight(rel: float, act_weight: float, echo: float, cond: float) -> float:
    """e_i = rel * P(act in {own, primary}) * (1 - echo) * (1 - 0.5 cond)."""
    return rel * act_weight * (1.0 - echo) * (1.0 - 0.5 * cond)


def kish_n_eff(weights: Sequence[float]) -> float:
    s1 = sum(weights)
    s2 = sum(w * w for w in weights)
    return 0.0 if s2 == 0 else s1 * s1 / s2


def n_independent(n_eff: float, rho: float) -> float:
    return 0.0 if n_eff <= 0 else n_eff / (1.0 + (n_eff - 1.0) * rho)


def aggregate(
    judgments: Sequence[RefJudgment],
    t: datetime,
    *,
    prior_pi: float,
    k0: float = 5.0,
    half_life_days: float = 14.0,
    embargo_seconds: int = 3600,
    rho: float = 0.10,
    variant: str = "S_noecho",
) -> AggregationResult:
    """One-author-one-vote causal aggregation.

    variant: S_noecho (echo tweets get echo=1 so e_i=0), S_all (echo ignored),
    S_echo (only echo tweets, echo factor not applied).
    """
    cutoff = t - timedelta(seconds=embargo_seconds)
    eligible = [j for j in judgments if j.created_at <= cutoff]
    if variant == "S_echo":
        eligible = [j for j in eligible if j.is_echo]
    elif variant == "S_noecho":
        eligible = [j for j in eligible if not j.is_echo]
    elif variant != "S_all":
        raise ValueError(variant)
    # Copy/cascade dedup: keep the earliest qualifying tweet per copy cluster.
    eligible.sort(key=lambda j: (j.created_at, j.tweet_id))
    seen: set[str] = set()
    kept: list[RefJudgment] = []
    for j in eligible:
        if j.copy_cluster_id is not None:
            if j.copy_cluster_id in seen:
                continue
            seen.add(j.copy_cluster_id)
        kept.append(j)
    W: dict[str, float] = {}
    num: dict[str, float] = {}
    used = 0
    for j in kept:
        e = evidence_weight(j.rel, j.act_weight, 0.0, j.cond)
        k = decay((t - j.created_at).total_seconds(), half_life_days)
        if e * k <= 0:
            continue
        used += 1
        W[j.account_id] = W.get(j.account_id, 0.0) + e * k
        num[j.account_id] = num.get(j.account_id, 0.0) + e * k * j.direction
    X = {a: num[a] / W[a] for a in W}
    w = {a: min(1.0, W[a]) for a in W}
    A = sum(w[a] * max(X[a], 0.0) for a in w)
    B = sum(w[a] * max(-X[a], 0.0) for a in w)
    q = (k0 * prior_pi + A) / (k0 + A + B)
    n_eff = kish_n_eff(list(w.values()))
    return AggregationResult(
        q=q, mass_yes=A, mass_no=B, n_eff=n_eff, n_ind=n_independent(n_eff, rho),
        n_authors=len(w), n_tweets_used=used, author_W=W, author_X=X, author_w=w,
    )


# ----------------------------------------------------------------------------- S7


def brier(p: float, y: int) -> float:
    return (p - y) ** 2


def smooth(p: float, eps: float = DEFAULT_EPS, k: int = 2) -> float:
    """Uniform smoothing: (1 - eps) p + eps / K."""
    return (1.0 - eps) * p + eps / k


def log_loss(p: float, y: int, eps: float = DEFAULT_EPS) -> float:
    ps = smooth(p, eps)
    return -math.log(ps if y == 1 else 1.0 - ps)


def log_loss_clipped(p: float, y: int, lo: float = 0.01, hi: float = 0.99) -> float:
    pc = min(hi, max(lo, p))
    return -math.log(pc if y == 1 else 1.0 - pc)


def multiclass_brier(probs: Sequence[float], y_index: int) -> float:
    return sum((p - (1.0 if k == y_index else 0.0)) ** 2 for k, p in enumerate(probs))


def multiclass_log_loss(probs: Sequence[float], y_index: int, eps: float = DEFAULT_EPS) -> float:
    k = len(probs)
    return -math.log((1.0 - eps) * probs[y_index] + eps / k)


def rps_normalized(probs: Sequence[float], y_index: int) -> float:
    """RPS = sum_{j=1}^{K-1} (F_j - 1{y <= j})^2 / (K - 1)."""
    k = len(probs)
    total, cum = 0.0, 0.0
    for j in range(k - 1):
        cum += probs[j]
        total += (cum - (1.0 if y_index <= j else 0.0)) ** 2
    return total / (k - 1)


def crps_point_mass(x: float, y: float) -> float:
    return abs(x - y)


def crps_piecewise_linear(xs: Sequence[float], cdf: Sequence[float], y: float) -> float:
    """Exact CRPS for a CDF that is 0 below xs[0], linear between knots, 1 above xs[-1]."""
    total = 0.0
    if y < xs[0]:
        total += xs[0] - y
    if y > xs[-1]:
        total += y - xs[-1]  # F = 1 above the last knot, indicator still 0
    for i in range(len(xs) - 1):
        a, b, fa, fb = xs[i], xs[i + 1], cdf[i], cdf[i + 1]
        if b <= a:
            continue
        for lo, hi, step in ((a, min(b, max(a, y)), 0.0), (max(a, min(b, y)), b, 1.0)):
            if hi <= lo:
                continue
            f_lo = fa + (fb - fa) * (lo - a) / (b - a) - step
            f_hi = fa + (fb - fa) * (hi - a) / (b - a) - step
            total += (hi - lo) * (f_lo * f_lo + f_lo * f_hi + f_hi * f_hi) / 3.0
    return total


@dataclass(frozen=True)
class Murphy:
    brier: float
    reliability: float
    resolution: float
    uncertainty: float
    residual: float  # brier - (rel - res + unc); 0 when grouped by distinct forecasts


def murphy_decomposition(p: Sequence[float], y: Sequence[int], bins: int | None = None) -> Murphy:
    n = len(p)
    obar = sum(y) / n
    groups: dict[float | int, list[int]] = {}
    for i, pi in enumerate(p):
        key = pi if bins is None else min(bins - 1, int(pi * bins))
        groups.setdefault(key, []).append(i)
    rel = res = 0.0
    for idx in groups.values():
        nk = len(idx)
        fk = sum(p[i] for i in idx) / nk
        ok = sum(y[i] for i in idx) / nk
        rel += nk * (fk - ok) ** 2
        res += nk * (ok - obar) ** 2
    rel /= n
    res /= n
    unc = obar * (1.0 - obar)
    bs = sum((pi - yi) ** 2 for pi, yi in zip(p, y, strict=True)) / n
    return Murphy(bs, rel, res, unc, bs - (rel - res + unc))


def auc(p: Sequence[float], y: Sequence[int]) -> float:
    pos = [pi for pi, yi in zip(p, y, strict=True) if yi == 1]
    neg = [pi for pi, yi in zip(p, y, strict=True) if yi == 0]
    if not pos or not neg:
        return float("nan")
    wins = sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in pos for b in neg)
    return wins / (len(pos) * len(neg))
