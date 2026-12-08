"""Proper scores on their native tracks. Smaller loss is better."""

import math

import numpy as np
from sklearn.metrics import roc_auc_score


def _binary(p, y):
    if not 0 <= p <= 1 or y not in (0, 1):
        raise ValueError("binary probability and binary observation required")


def brier(p, y):
    _binary(p, y)
    return (p - y) ** 2


def log_loss(p, y, eps=0.0002):
    _binary(p, y)
    if not 0 <= eps <= 1:
        raise ValueError("invalid uniform mixture")
    mass = (1 - eps) * (p if y else 1 - p) + eps / 2
    return -math.log(mass) if mass else math.inf


def clipped_log_loss(p, y, clip=0.01):
    _binary(p, y)
    if not 0 < clip < 0.5:
        raise ValueError("invalid clip")
    return log_loss(max(clip, min(1 - clip, p)), y, 0)


def _distribution(probs, index):
    p = np.asarray(probs, dtype=float)
    if p.ndim != 1 or len(p) < 2 or np.any(p < 0) or not math.isclose(p.sum(), 1, abs_tol=1e-9):
        raise ValueError("invalid categorical probability vector")
    if not isinstance(index, (int, np.integer)) or not 0 <= index < len(p):
        raise ValueError("invalid observed category")
    return p


def multiclass_brier(probs, index):
    p = _distribution(probs, index)
    return float(np.square(p - (np.arange(len(p)) == index)).sum())


def multiclass_log_loss(probs, index, eps=0.0002):
    p = _distribution(probs, index)
    if not 0 <= eps <= 1:
        raise ValueError("invalid uniform mixture")
    mass = (1 - eps) * p[index] + eps / len(p)
    return -math.log(mass) if mass else math.inf


def rps(probs, index):
    p = _distribution(probs, index)
    return float(np.square(np.cumsum(p)[:-1] - (np.arange(len(p) - 1) >= index)).mean())


def crps_point_mass(point, y):
    if not (math.isfinite(point) and math.isfinite(y)):
        raise ValueError("finite observations required")
    return abs(point - y)


def crps_piecewise(knots, cdf, y):
    """Integrate a piecewise-linear CDF exactly. Repeated knots specify point masses.

    Tail CDF is zero below the first knot and one above the last; finite support is required.
    """
    x, f = np.asarray(knots, float), np.asarray(cdf, float)
    if (
        x.ndim != 1
        or x.shape != f.shape
        or not len(x)
        or not math.isfinite(y)
        or not np.isfinite(x).all()
        or not np.isfinite(f).all()
        or np.any(np.diff(x) < 0)
        or np.any(np.diff(f) < 0)
        or np.any((f < 0) | (f > 1))
    ):
        raise ValueError("invalid CDF knots")
    loss = max(x[0] - y, 0) + max(y - x[-1], 0)
    for lo, hi, left, right in zip(x[:-1], x[1:], f[:-1], f[1:], strict=True):
        if lo == hi:
            continue
        split = np.clip(y, lo, hi)
        mid = left + (right - left) * (split - lo) / (hi - lo)
        loss += (split - lo) * (left**2 + left * mid + mid**2) / 3
        a, b = 1 - mid, 1 - right
        loss += (hi - split) * (a * a + a * b + b * b) / 3
    return float(loss)


def _pairs(probs, labels):
    p, y = np.asarray(probs, float), np.asarray(labels, float)
    if (
        p.ndim != 1
        or p.shape != y.shape
        or not len(p)
        or not np.isfinite(p).all()
        or np.any((p < 0) | (p > 1))
        or not np.isin(y, [0, 1]).all()
    ):
        raise ValueError("aligned nonempty binary observations required")
    return p, y


def murphy(probs, labels, bins=5):
    """Fixed-bin decomposition, including within-bin correction for the original scores."""
    p, y = _pairs(probs, labels)
    if not isinstance(bins, int) or bins < 1:
        raise ValueError("positive bin count required")
    idx = np.minimum((bins * p).astype(int), bins - 1)
    rel = res = 0.0
    prevalence = float(y.mean())
    table = []
    for i in sorted(set(idx)):
        sel = idx == i
        pred, obs = float(p[sel].mean()), float(y[sel].mean())
        rel += sel.mean() * (pred - obs) ** 2
        res += sel.mean() * (obs - prevalence) ** 2
        table.append({"bin": int(i), "count": int(sel.sum()), "mean_p": pred, "observed": obs})
    unc = prevalence * (1 - prevalence)
    score = float(np.square(p - y).mean())
    return {
        "reliability": float(rel),
        "resolution": float(res),
        "uncertainty": unc,
        "within_bin": float(score - (rel - res + unc)),
        "brier": score,
        "bins": table,
    }


def auc(probs, labels):
    p, y = _pairs(probs, labels)
    return float(roc_auc_score(y, p)) if len(set(y)) == 2 else None
