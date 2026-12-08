"""Falsification diagnostics. Only this downstream stage joins probe predictions to labels."""

import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

import httpx
import numpy as np
from scipy.optimize import linear_sum_assignment

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import ControlResult, Domain, assert_no_outcome_fields
from idea_markets.evaluate.scoring import brier
from idea_markets.stance.jev import API, api_key


def _result(name, passed, metric, value, threshold, **details):
    return ControlResult(
        control_name=name,
        passed=passed,
        metric_name=metric,
        observed_value=value,
        threshold_desc=threshold,
        details=details,
    )


def physical_truncation(corpus, checkpoint, run):
    """Run the same pipeline twice with independent on-disk, unhydrated corpus inputs.

    run(path, checkpoint) must open that physical JSONL as its entire retrieval source.
    The physical cut is at t, leaving the pipeline responsible for its own embargo.
    """
    with TemporaryDirectory() as tmp:
        full, cut = (Path(tmp) / name for name in ("full.jsonl", "truncated.jsonl"))
        removed = 0
        with full.open("wb") as f, cut.open("wb") as c:
            for row in corpus:
                raw = row.model_dump(mode="json") if hasattr(row, "model_dump") else row
                assert_no_outcome_fields(raw, "truncation corpus")
                if any(raw.get(key) for key in ("parent_text", "quoted_text")):
                    raise ValueError("physical truncation needs unhydrated source rows")
                dt = datetime.fromisoformat(str(raw["created_at"]))
                if dt.tzinfo is None:
                    raise ValueError("timezone-aware source required")
                line = json.dumps(raw, default=str, sort_keys=True).encode() + b"\n"
                f.write(line)
                if dt <= checkpoint.t_utc:
                    c.write(line)
                else:
                    removed += 1

        def signal_bytes(path):
            point = run(path, checkpoint)
            if (
                point.checkpoint_id != checkpoint.checkpoint_id
                or point.t_utc != checkpoint.t_utc
                or point.claim_id != checkpoint.claim_id
            ):
                raise ValueError("truncation returned another checkpoint")
            return point.model_dump_json().encode()

        before, after = signal_bytes(full), signal_bytes(cut)
        same = before == after
        return _result(
            "physical_truncation",
            same and removed > 0,
            "byte_identity",
            int(same),
            "identical serialized SignalPoint after removing at least one future row",
            removed=removed,
            full_sha256=hashlib.sha256(before).hexdigest(),
            truncated_sha256=hashlib.sha256(after).hexdigest(),
        )


def negation_flip(claim, checkpoint, rows, scorer, *, tolerance=0.05):
    inverted = claim.model_copy(
        update={
            "canonical_question": claim.negated_question,
            "negated_question": claim.canonical_question,
        }
    )
    rows = list(rows)
    original = scorer.score(claim, checkpoint, rows)
    flipped = scorer.score(inverted, checkpoint, rows)
    errors = [abs(a.direction + b.direction) for a, b in zip(original, flipped, strict=True)]
    return _result(
        "negation_flip",
        bool(errors) and max(errors) <= tolerance,
        "max_direction_sum",
        max(errors, default=0.0),
        f"absolute direction sum <= {tolerance}",
        n=len(errors),
        mean_acquiescence=fmean(a.acquiescence for a in original) if original else None,
    )


def empty_placebo(empty, placebo, *, tolerance=0.01):
    if (
        empty.n_tweets_used
        or empty.checkpoint_id != placebo.checkpoint_id
        or empty.prior_pi != placebo.prior_pi
        or placebo.variant.value != "S_placebo"
    ):
        raise ValueError("expected empty and matched placebo signals")
    drift = max(abs(s.p_tw - s.prior_pi) for s in (empty, placebo))
    return _result(
        "empty_placebo",
        drift <= tolerance,
        "maximum_prior_drift",
        drift,
        f"absolute prior drift <= {tolerance}",
    )


def cross_claim_shuffle(cases, score_pair, *, seed=20261208, max_gain=0.01):
    """cases are (ClaimRule, CheckpointSpec, raw candidates, prior, binary label).

    Permute whole tweet sets within domain and checkpoint month. Keep the entire donor
    set inside the receiver's embargo and apart from its event family. Rescore the pair.
    """
    strata = defaultdict(list)
    for case in cases:
        claim, cp, rows, pi, label = case
        strata[claim.domain, cp.t_utc.strftime("%Y-%m")].append((claim, cp, list(rows), pi, label))
    rng = random.Random(seed)
    gains = defaultdict(list)
    skipped = 0
    for _, group in sorted(strata.items()):
        group.sort(key=lambda c: (c[1].t_utc, c[0].claim_id))
        n = len(group)
        costs = np.full((n, n), 1e6)
        for i, (claim, cp, *_) in enumerate(group):
            cut = cp.t_utc - timedelta(seconds=cp.embargo_seconds)
            for j, (donor, _, rows, *_) in enumerate(group):
                if donor.cluster_id != claim.cluster_id and all(
                    claim.open_ts <= r.created_at <= cut for r in rows
                ):
                    costs[i, j] = rng.random()
        ii, jj = linear_sum_assignment(costs)
        if any(costs[i, j] >= 1e6 for i, j in zip(ii, jj, strict=True)):
            skipped += n
            continue
        for i, j in zip(ii, jj, strict=True):
            claim, cp, _, pi, label = group[i]
            rows = [
                r.model_copy(update={"claim_id": claim.claim_id, "checkpoint_id": cp.checkpoint_id})
                for r in group[j][2]
            ]
            p = score_pair(claim, cp, rows, pi)
            gains[claim.cluster_id].append(brier(pi, label) - brier(p, label))
    gain = fmean(map(fmean, gains.values())) if gains else 0.0
    return _result(
        "cross_claim_shuffle",
        bool(gains) and gain <= max_gain,
        "shuffled_brier_gain",
        gain,
        f"gain over prior <= {max_gain}",
        n=sum(map(len, gains.values())),
        skipped=skipped,
    )


def sports_sentinel(rows, *, max_gain=0.01):
    groups = defaultdict(list)
    for r in rows:
        if r.domain == Domain.SPORTS_SENTINEL:
            groups[r.cluster_id].append(
                brier(r.pi, r.label) - brier(r.twitter if r.n_eff else r.pi, r.label)
            )
    gain = fmean(map(fmean, groups.values())) if groups else 0.0
    return _result(
        "sports_sentinel",
        bool(groups) and gain <= max_gain,
        "sports_brier_gain",
        gain,
        f"gain over historical prior <= {max_gain}",
        clusters=len(groups),
    )


def no_tweet_probability(question):
    """Independent parametric-memory probe: no dates, outcomes, source text or authors in state."""
    response = httpx.post(
        API,
        headers={"Authorization": "Bearer " + api_key()},
        timeout=60,
        json={
            "model": PINNED_JEV_MODEL,
            "state": {"claim": question},
            "questions": {
                "forecast": {
                    "type": "noul",
                    "instructions": "How likely is the claim to come true?",
                }
            },
        },
    )
    response.raise_for_status()
    data = response.json()
    if data.get("model") != PINNED_JEV_MODEL or set(data.get("answers", {})) != {"forecast"}:
        raise ValueError("invalid cutoff probe response")
    ans = data["answers"]["forecast"]
    p = ans.get("noul")
    if ans.get("type") != "noul" or type(p) not in (int, float) or not 0 <= p <= 1:
        raise ValueError("invalid no-tweet probability")
    return p


def monthly_cutoff_probe(
    cases, predict=no_tweet_probability, *, max_gain=0.01, clean_from="2026-11"
):
    """cases are (ClaimRule, sealed binary record, historical prior). Group by resolution month.

    Use the first full post-release month for the pass/fail gate. Report the complete curve.
    """
    months = defaultdict(lambda: defaultdict(list))
    for rule, outcome, prior in cases:
        if (
            rule.claim_id != outcome.claim_id
            or rule.cluster_id != outcome.cluster_id
            or outcome.y_binary is None
            or outcome.is_disputed
        ):
            raise ValueError("invalid cutoff probe join")
        p = predict(rule.canonical_question)
        month = outcome.resolution_ts.strftime("%Y-%m")
        months[month][rule.cluster_id].append(
            (brier(prior, outcome.y_binary), brier(p, outcome.y_binary))
        )
    curve = {}
    for month, groups in sorted(months.items()):
        baseline, probe = [
            fmean(fmean(pair[i] for pair in pairs) for pairs in groups.values()) for i in (0, 1)
        ]
        curve[month] = {
            "clusters": len(groups),
            "prior_brier": baseline,
            "probe_brier": probe,
            "gain": baseline - probe,
        }
    post = [row["gain"] for m, row in curve.items() if m >= clean_from]
    return _result(
        "monthly_cutoff_probe",
        bool(post) and max(post) <= max_gain,
        "max_post_cutoff_gain",
        max(post, default=0.0),
        f"monthly gain <= {max_gain} from {clean_from}",
        curve=curve,
        first_month_at_baseline=next((m for m, r in curve.items() if r["gain"] <= max_gain), None),
    )
