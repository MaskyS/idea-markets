"""Paired, cluster-weighted evaluation on eligible checkpoints and regular daily panels."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from idea_markets.contracts import IN_DOMAIN_SET, Domain, SignalVariant, assert_as_of_causal
from idea_markets.signal.aggregator import CalibrationFit, log_odds

from .scoring import brier, log_loss

DAY = timedelta(days=1)
LIFE = ("life_25", "life_50", "life_75", "life_90")


@dataclass(frozen=True, kw_only=True)
class Observation:
    claim_id: str
    cluster_id: str
    clock: str
    at: datetime
    maturity: datetime
    label: int
    market: float
    twitter: float
    q: float
    pi: float
    n_eff: float
    z_vol: float
    remaining: float | None
    domain: Domain
    platform: str
    variant: SignalVariant
    clean: bool
    echo_share: float = 0.0

    def __post_init__(self):
        if self.at.tzinfo is None or self.maturity.tzinfo is None or self.at >= self.maturity:
            raise ValueError("checkpoint must precede maturity")
        for p in (self.market, self.twitter, self.q, self.pi):
            brier(p, self.label)
        if not math.isfinite(self.z_vol) or not math.isfinite(self.n_eff) or self.n_eff < 0:
            raise ValueError("invalid attention or author count")
        if self.remaining is not None and not 0 <= self.remaining <= 1:
            raise ValueError("invalid scheduled life fraction")

    @classmethod
    def from_contracts(cls, checkpoint, signal, price, outcome, *, domain):
        if (
            checkpoint.claim_id != signal.claim_id
            or signal.claim_id != outcome.claim_id
            or checkpoint.cluster_id != signal.cluster_id
            or signal.cluster_id != outcome.cluster_id
            or checkpoint.checkpoint_id != signal.checkpoint_id
            or checkpoint.t_utc != signal.t_utc
            or outcome.is_disputed
            or outcome.y_binary is None
            or checkpoint.t_utc >= outcome.t_star_ts
        ):
            raise ValueError("ineligible or misaligned evaluation join")
        assert_as_of_causal(price.effective_at, checkpoint.t_utc)
        if checkpoint.t_utc - price.effective_at > 7 * DAY:
            raise ValueError("stale market observation")
        return cls(
            claim_id=signal.claim_id,
            cluster_id=signal.cluster_id,
            clock=checkpoint.clock_kind,
            at=signal.t_utc,
            maturity=outcome.resolution_ts,
            label=outcome.y_binary,
            market=price.prob,
            twitter=signal.p_tw,
            q=signal.raw_stance_q,
            pi=signal.prior_pi,
            n_eff=signal.n_eff,
            z_vol=signal.z_vol,
            remaining=checkpoint.remaining_life_frac,
            platform=price.platform,
            domain=domain,
            variant=signal.variant,
            clean=checkpoint.is_clean_post_cutoff,
            echo_share=signal.echo_share,
        )


def _stratum(rows, *, clocks=False):
    if len({(r.platform, r.variant, r.clock if clocks else None) for r in rows}) > 1:
        raise ValueError("select a single platform, variant and applicable horizon")
    keys = [(r.claim_id, r.clock, r.at) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate paired checkpoint")


def cluster_mean(rows, value):
    """First average observations per claim, then claims per cluster, then clusters."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        groups[r.cluster_id][r.claim_id].append(value(r))
    return (
        fmean(fmean(fmean(obs) for obs in claims.values()) for claims in groups.values())
        if groups
        else None
    )


def _training(rows, at, excluded):
    groups = defaultdict(list)
    for r in rows:
        groups[r.cluster_id].append(r)
    return [
        r
        for key, group in groups.items()
        if key not in excluded and max(v.maturity for v in group) <= at - 30 * DAY
        for r in group
    ]


def _fit(rows, features, ridge):
    if not math.isfinite(ridge) or ridge <= 0:
        raise ValueError("ridge must be positive")
    counts = Counter((r.cluster_id, r.claim_id) for r in rows)
    claims = Counter(k for k, _ in counts)
    weights = [1 / (counts[r.cluster_id, r.claim_id] * claims[r.cluster_id]) for r in rows]
    model = LogisticRegression(C=1 / ridge, max_iter=1000, tol=1e-9)
    return model.fit([features(r) for r in rows], [r.label for r in rows], sample_weight=weights)


def fit_calibrator(history, checkpoint, *, ridge=1.0, min_clusters=5):
    """Train on mature clusters only. None explicitly selects the zero-fit baseline."""
    history = list(history)
    _stratum(history)
    train = _training(history, checkpoint.t_utc, {checkpoint.cluster_id})
    if len({r.cluster_id for r in train}) < min_clusters or len({r.label for r in train}) < 2:
        return None
    if any(r.remaining is None for r in train):
        raise ValueError("missing scheduled remaining life fraction")
    model = _fit(train, lambda r: [r.remaining, log_odds(r.q), r.z_vol], ridge)
    return CalibrationFit(
        max(r.maturity for r in train),
        frozenset(r.cluster_id for r in train),
        float(model.intercept_[0]),
        *map(float, model.coef_[0]),
    )


def t1_residual(rows, *, ridge=1.0, min_clusters=5, clean_only=True):
    """Fixed-horizon expanding-origin forecasts; every family enters one test cohort."""
    rows = [r for r in rows if not clean_only or r.clean]
    _stratum(rows, clocks=True)
    first = {}
    for r in rows:
        first[r.cluster_id] = min(first.get(r.cluster_id, r.at), r.at)
    folds = defaultdict(list)
    for r in rows:
        folds[first[r.cluster_id]].append(r)
    predictions = []

    def features(r):
        return [log_odds(r.market), r.z_vol, log_odds(r.q) - log_odds(r.pi)]

    for at, test in sorted(folds.items()):
        train = _training(rows, at, {r.cluster_id for r in test})
        if len({r.cluster_id for r in train}) < min_clusters or len({r.label for r in train}) < 2:
            continue
        fits = [_fit(train, lambda r, n=n: features(r)[:n], ridge) for n in (1, 2, 3)]
        forecasts = [
            m.predict_proba([features(r)[:n] for r in test])[:, 1] for n, m in enumerate(fits, 1)
        ]
        for i, r in enumerate(test):
            p0, pv, p1 = [float(p[i]) for p in forecasts]
            predictions.append(
                (
                    r,
                    {
                        "cluster_id": r.cluster_id,
                        "claim_id": r.claim_id,
                        "at": r.at.isoformat(),
                        "train_through": max(v.maturity for v in train).isoformat(),
                        "train_clusters": len({v.cluster_id for v in train}),
                        "p_m0_no_vol": p0,
                        "p_m0": pv,
                        "p_m1": p1,
                        "c": float(fits[-1].coef_[0, -1]),
                        "market_slope": float(fits[-1].coef_[0, 0]),
                        "logloss_gain": log_loss(pv, r.label) - log_loss(p1, r.label),
                        "brier_gain": brier(pv, r.label) - brier(p1, r.label),
                        "attention_logloss_gain": log_loss(p0, r.label) - log_loss(pv, r.label),
                        "attention_brier_gain": brier(p0, r.label) - brier(pv, r.label),
                    },
                )
            )
    by_row = dict(predictions)
    return {
        "n": len(predictions),
        "eligible": len(rows),
        "clusters": len({r.cluster_id for r in by_row}),
        **{
            k: cluster_mean(by_row, lambda r, k=k: by_row[r][k])
            for k in (
                "logloss_gain",
                "brier_gain",
                "attention_logloss_gain",
                "attention_brier_gain",
                "c",
            )
        },
        "predictions": [p for _, p in predictions],
    }


def _accuracy(rows):
    def diff(r, loss):
        return loss(r.market, r.label) - loss(r.twitter if r.n_eff > 0 else r.pi, r.label)

    return {
        "n": len(rows),
        "clusters": len({r.cluster_id for r in rows}),
        "brier_diff": cluster_mean(rows, lambda r: diff(r, brier)),
        "logloss_diff": cluster_mean(rows, lambda r: diff(r, log_loss)),
    }


def t2_standalone(rows):
    rows = list(rows)
    _stratum(rows, clocks=True)
    covered = [r for r in rows if r.n_eff >= 5]
    return {
        "itt": _accuracy(rows),
        "per_protocol": _accuracy(covered),
        "coverage": len(covered) / len(rows) if rows else None,
    }


def t3_time_average(rows):
    rows = [r for r in rows if r.clock in LIFE]
    _stratum(rows)
    by_claim = defaultdict(list)
    for r in rows:
        by_claim[r.claim_id].append(r)
    panels = [p for p in by_claim.values() if sorted(r.clock for r in p) == sorted(LIFE)]
    covered = [p for p in panels if all(r.n_eff >= 5 for r in p)]
    return {
        "claims": len(panels),
        "eligible_claims": len(by_claim),
        "coverage": len(covered) / len(panels) if panels else None,
        "itt": _accuracy([r for p in panels for r in p]),
        "per_protocol": _accuracy([r for p in covered for r in p]),
    }


def e1_lead_time(market_curve, twitter_curve):
    """Map horizon in days to paired mean Brier; inverse a monotone market curve without extrapolation.

    At a flat segment use its midpoint, exposing non-identifiability in inverse_interval.
    """
    days = sorted(market_curve)
    if len(days) < 2 or any(not math.isfinite(d) or d < 0 for d in days):
        raise ValueError("at least two valid market horizons required")
    errors = [market_curve[d] for d in days]
    if any(not 0 <= s <= 1 for s in [*errors, *twitter_curve.values()]):
        raise ValueError("invalid mean Brier")
    curve = IsotonicRegression(increasing=True).fit_transform(days, errors)
    result = {}
    for h, s in sorted(twitter_curve.items()):
        if not math.isfinite(h) or h < 0:
            raise ValueError("invalid archive horizon")
        if s < curve[0] - 1e-12 or s > curve[-1] + 1e-12:
            result[h] = {"lead_days": None, "inverse_interval": None}
            continue
        equal = np.flatnonzero(np.isclose(curve, s, rtol=0, atol=1e-12))
        if len(equal):
            lo, hi = days[equal[0]], days[equal[-1]]
        else:
            lo = hi = float(np.interp(s, curve, days))
        result[h] = {"lead_days": h - (lo + hi) / 2, "inverse_interval": [lo, hi]}
    return result


@dataclass(frozen=True)
class DailyPoint:
    claim_id: str
    cluster_id: str
    at: datetime
    market: float
    twitter: float
    market_age: timedelta = timedelta(0)

    def __post_init__(self):
        if self.at.tzinfo is None or self.market_age < timedelta(0):
            raise ValueError("invalid daily panel time")
        for p in (self.market, self.twitter):
            brier(p, 0)


def _panels(points):
    panels = defaultdict(dict)
    clusters = {}
    for p in points:
        if (
            clusters.setdefault(p.claim_id, p.cluster_id) != p.cluster_id
            or p.at in panels[p.claim_id]
        ):
            raise ValueError("inconsistent daily panel")
        panels[p.claim_id][p.at] = p
    return [{t: p for t, p in panel.items() if p.market_age <= DAY} for panel in panels.values()]


def e2_local_projections(points, *, horizon=1, lags=3):
    """Within-claim local projections of future log-odds revisions in both directions.

    Control for contemporaneous destination move and lagged moves on both series.
    Demean within claim and give each event cluster total weight one.
    """
    if horizon < 1 or lags < 1:
        raise ValueError("positive grid horizons required")
    panels = _panels(points)
    result = {}
    for origin, dest, name in (("twitter", "market", "gamma"), ("market", "twitter", "psi")):
        blocks = []
        for panel in panels:
            records = []
            for t, p in sorted(panel.items()):
                times = [t - j * DAY for j in range(lags + 2)]
                if t + horizon * DAY not in panel or any(k not in panel for k in times):
                    continue

                def moves(field, panel, times):
                    vals = [log_odds(getattr(panel[k], field)) for k in times]
                    return np.subtract(vals[:-1], vals[1:])

                source, target = moves(origin, panel, times), moves(dest, panel, times)
                future = log_odds(getattr(panel[t + horizon * DAY], dest)) - log_odds(
                    getattr(p, dest)
                )
                records.append([source[0], target[0], *source[1:], *target[1:], future])
            if len(records) >= 2:
                block = np.array(records)
                blocks.append((p.cluster_id, block - block.mean(axis=0)))
        counts = Counter(k for k, _ in blocks)
        n = sum(len(b) for _, b in blocks)
        result["n"] = n
        result["clusters"] = len(counts)
        result[name] = None
        if n:
            data = np.vstack([b / math.sqrt(len(b) * counts[k]) for k, b in blocks])
            x, y = data[:, :-1], data[:, -1]
            coef, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
            if rank == x.shape[1] and n > x.shape[1]:
                result[name] = float(coef[0])
    return result


def e3_jump_precision(points, *, delta=0.15, logit_delta=1.0):
    """Signed 24h archive jumps predict the next 24h market jump on contiguous daily triples."""
    if min(delta, logit_delta) <= 0:
        raise ValueError("positive jump thresholds required")

    def jump(a, b):
        if abs(b - a) >= delta - 1e-12 or abs(log_odds(b) - log_odds(a)) >= logit_delta - 1e-12:
            return 1 if b > a else -1
        return 0

    panels = _panels(points)

    def study(origin, dest):
        totals = np.zeros(5, dtype=int)
        by_cluster = defaultdict(list)
        n = 0
        for panel in panels:
            counts = np.zeros(5, dtype=int)
            windows = 0
            for t, p in panel.items():
                if t - DAY not in panel or t + DAY not in panel:
                    continue
                signal = jump(getattr(panel[t - DAY], origin), getattr(p, origin))
                event = jump(getattr(p, dest), getattr(panel[t + DAY], dest))
                counts += [
                    bool(signal),
                    bool(event),
                    bool(event and signal == event),
                    not event,
                    bool(signal and not event),
                ]
                windows += 1
            if windows:
                by_cluster[p.cluster_id].append(counts / windows)
                totals += counts
                n += windows
        joint = (
            np.sum([np.mean(claims, axis=0) for claims in by_cluster.values()], axis=0)
            if n
            else totals
        )
        alarms, events, hits, quiet, false_on_quiet = joint
        return {
            "n": n,
            "clusters": len(by_cluster),
            "alarms": int(totals[0]),
            "events": int(totals[1]),
            "hits": int(totals[2]),
            "precision": float(hits / alarms) if alarms else None,
            "pre_jump_recall": float(hits / events) if events else None,
            "false_discovery_rate": float((alarms - hits) / alarms) if alarms else None,
            "false_alarm_rate": float(false_on_quiet / quiet) if quiet else None,
        }

    return {
        "twitter_to_market": study("twitter", "market"),
        "market_to_twitter": study("market", "twitter"),
    }


def cluster_bootstrap(rows, value: Callable, *, draws=2000, seed=20261208):
    """Percentile interval for a paired mean. Resample entire clusters with replacement."""
    groups = defaultdict(list)
    for r in rows:
        groups[r.cluster_id].append(r)
    if not groups or draws < 1:
        raise ValueError("nonempty clusters and positive draw count required")
    means = np.array([cluster_mean(groups[k], value) for k in sorted(groups)])
    rng = np.random.default_rng(seed)
    samples = [rng.choice(means, size=len(means)).mean() for _ in range(draws)]
    lo, hi = np.quantile(samples, [0.025, 0.975])
    return {
        "estimate": float(means.mean()),
        "lower": float(lo),
        "upper": float(hi),
        "draws": draws,
        "clusters": len(means),
    }


def author_jackknife(judgments, rerun: Callable):
    """rerun(excluded_account_ids) must recompute dedup, caps, calibration and paired scores."""
    counts = Counter(a for a, _ in {(j.account_id, j.tweet_id) for j in judgments})
    top = sorted(counts, key=lambda a: (-counts[a], a))[:5]
    return {
        "full": rerun(frozenset()),
        "leave_one_out": {a: rerun(frozenset({a})) for a in top},
        "leave_top_five_out": rerun(frozenset(top)),
    }


def domain_contrast(rows: Sequence, value: Callable, *, draws=2000, seed=20261208):
    """In-minus-out contrast, resampling clusters jointly to retain cross-domain dependence."""
    outside = {Domain.US_POLITICS, Domain.GEOPOLITICS, Domain.MACRO_FINANCE, Domain.ENTERTAINMENT}
    groups = defaultdict(list)
    for r in rows:
        if r.domain in IN_DOMAIN_SET | outside:
            groups[r.cluster_id].append(r)
    means = [
        [
            cluster_mean([r for r in grp if r.domain in domains], value)
            for domains in (IN_DOMAIN_SET, outside)
        ]
        for _, grp in sorted(groups.items())
    ]
    arr = np.array(means, dtype=float).reshape(-1, 2)
    if draws < 1 or not np.any(np.isfinite(arr), axis=0).all():
        raise ValueError("both domain strata required")

    def contrast(a):
        return float(np.nanmean(a[:, 0]) - np.nanmean(a[:, 1]))

    rng = np.random.default_rng(seed)
    samples = []
    for _ in range(draws):
        sample = arr[rng.integers(len(arr), size=len(arr))]
        if np.isfinite(sample).any(axis=0).all():
            samples.append(contrast(sample))
    return {
        "estimate": contrast(arr),
        "interval": np.quantile(samples, [0.025, 0.975]).tolist() if samples else None,
        "draws": draws,
        "valid_draws": len(samples),
    }
