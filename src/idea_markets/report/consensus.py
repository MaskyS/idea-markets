"""The Explorer's tweet consensus, ported from `aggregateJS` in `shared_explorer.py`.

The published `p_tw_noecho` comes from the scoring pipeline. This port lets the build
recompute it under other Explorer settings. Keep it in step with the JavaScript: same
filters, same order of operations and plain left-to-right sums (Python's `sum` compensates
float error, JavaScript's `reduce` does not). Only the `bayesian_decoupled` mode is ported;
no Explorer control selects `legacy_beta`.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

# PARAMS in shared_explorer.py.
DEFAULT_PARAMS: dict[str, Any] = {
    "k0": 2.0,
    "halfLifeDays": 30.0,
    "staleHalfLifeDays": 180.0,
    "rhoThread": 0.5,
    "evidenceWeight": 0.5,
    "aExt": 1.0,
    "directionLogitScale": 2.0,
    "echoMode": "noecho",
    "tierMode": "tier1",
    "minRel": 0.5,
}

# The Explorer's preset buttons (#pre-frozen, #pre-moderate, #pre-raw). Each sets these
# keys and leaves the others at their defaults.
PRESETS: tuple[dict[str, Any], ...] = (
    {
        "setting": "frozen",
        "label": "Cautious (default)",
        "params": {
            "k0": 2.0,
            "halfLifeDays": 30,
            "echoMode": "noecho",
            "tierMode": "tier1",
            "minRel": 0.5,
        },
    },
    {
        "setting": "moderate",
        "label": "Balanced",
        "params": {
            "k0": 1.0,
            "halfLifeDays": 30,
            "echoMode": "noecho",
            "tierMode": "all",
            "minRel": 0.0,
        },
    },
    {
        "setting": "raw",
        "label": "Take posts at face value",
        "params": {
            "k0": 0.2,
            "halfLifeDays": 45,
            "echoMode": "noecho",
            "tierMode": "all",
            "minRel": 0.0,
        },
    },
)

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_DAY_MS = 86400000
_EMBARGO_MS = 3600 * 1000
# The scoring pipeline publishes probabilities to 4 decimals (`_clamp_prob`).
PUBLISHED_DECIMALS = 4


def epoch_ms(value: str) -> int:
    """`Date.parse` for the pipeline's ISO timestamps: whole milliseconds, truncated."""
    return (datetime.fromisoformat(value) - _EPOCH) // timedelta(milliseconds=1)


def _jsum(values) -> float:
    total = 0.0
    for value in values:
        total += value
    return total


def _log_odds(p: float) -> float:
    pc = min(1 - 1e-6, max(1e-6, p))
    return math.log(pc / (1 - pc))


def _expit(x: float) -> float:
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))


def _kish_neff(weights: list[float]) -> float:
    if not weights:
        return 0.0
    largest = max(weights)
    if largest <= 0:
        return 0.0
    norm = [w / largest for w in weights]
    s1 = _jsum(norm)
    s2 = _jsum(w * w for w in norm)
    return s1 * s1 / s2 if s2 > 0 else 0.0


def _num(value, default: float = 0.0) -> float:
    # JavaScript coerces null to 0 in arithmetic and comparisons.
    return default if value is None else value


def _allows_echo(tw: dict, echo_mode: str, evidence_weight: float) -> bool:
    echo = bool(tw.get("is_echo"))
    if echo_mode == "echo":
        return echo
    if echo_mode == "all":
        return True
    if echo_mode == "aware":
        if not echo:
            return True
        if tw.get("echo_tier") not in ("X1_explicit", "X2_attributed_odds"):
            return False
        if tw.get("act") == "market_relay":
            return False
        act_weight = _num(tw.get("act_weight"), 1.0)
        own = tw.get("own_forecast_prob")
        if own is None:
            own = act_weight if tw.get("act") == "own_forecast" else 0.0
        evidence = tw.get("primary_evidence_prob")
        if evidence is None:
            evidence = act_weight if tw.get("act") == "primary_evidence" else 0.0
        relay = _num(tw.get("market_relay_prob"))
        return own + evidence_weight * evidence > relay
    return not echo


def pool(posts: list[dict], t_ms: int, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Pool scored posts into a chance of YES as of `t_ms`, as `aggregateJS` does.

    `counted` lists the IDs of the posts that passed every filter and carry weight.
    """
    params = {**DEFAULT_PARAMS, **(params or {})}
    cutoff = t_ms - _EMBARGO_MS
    evidence_weight = params["evidenceWeight"]
    rho = params["rhoThread"]
    a_ext = params["aExt"]
    dir_scale = params["directionLogitScale"]
    stale_hl = params["staleHalfLifeDays"]

    seen_cluster: set[str] = set()
    by_author: dict[str, list[dict]] = {}
    used = eligible = echoes = 0
    counted: list[str] = []
    min_age_days = None

    ordered = sorted(posts, key=lambda tw: (epoch_ms(tw["created_at"]), str(tw["tweet_id"])))
    for tw in ordered:
        tw_ms = epoch_ms(tw["created_at"])
        if tw_ms > cutoff:
            continue
        if params["tierMode"] == "tier1" and tw.get("context_tier") != 1:
            continue
        eligible += 1
        if tw.get("is_echo"):
            echoes += 1
        if not _allows_echo(tw, params["echoMode"], evidence_weight):
            continue
        rel = _num(tw.get("rel"))
        if rel < params["minRel"]:
            continue

        own, primary = tw.get("own_forecast_prob"), tw.get("primary_evidence_prob")
        if own is not None or primary is not None:
            act_soft = min(1.0, _num(own) + evidence_weight * _num(primary))
        else:
            base = tw.get("act_weight")
            if base is None:
                base = 1.0 if tw.get("act") in ("own_forecast", "primary_evidence") else 0.0
            act_soft = base * evidence_weight if tw.get("act") == "primary_evidence" else base
        cond = _num(tw.get("cond"))
        ev = rel * act_soft * (1 - 0.5 * cond)
        cid = tw.get("copy_cluster_id") or tw["tweet_id"]
        if ev <= 0 or cid in seen_cluster:
            continue
        age_days = (t_ms - tw_ms) / _DAY_MS
        dec = 2 ** (-age_days / params["halfLifeDays"])
        w = ev * dec
        if w <= 0:
            continue
        seen_cluster.add(cid)

        acct = tw.get("account_id") or tw["tweet_id"]
        direction = _num(tw.get("direction"))
        d_val, z_val = direction, dir_scale * direction
        if tw.get("explicit_prob") is not None:
            z_val = max(-4.0, min(4.0, _log_odds(tw["explicit_prob"])))
            d_val = 2.0 * tw["explicit_prob"] - 1.0
        conv = tw.get("conversation_id")
        is_reply = bool(tw.get("is_thread_child") or (conv and conv != tw["tweet_id"]))
        by_author.setdefault(acct, []).append(
            {"ev": ev, "w": w, "d": d_val, "z": z_val, "conv": conv or None, "reply": is_reply}
        )
        min_age_days = age_days if min_age_days is None else min(min_age_days, age_days)
        used += 1
        counted.append(str(tw["tweet_id"]))

    echo_share = echoes / eligible if eligible > 0 else 0
    pi = 0.5
    records = []
    for acct, vals in by_author.items():
        w_raw = _jsum(v["ev"] for v in vals)
        w_dec = _jsum(v["w"] for v in vals)
        group_weight: dict[str, float] = {}
        group_child: dict[str, float] = {}
        for v in vals:
            key = v["conv"] or "solo:" + acct
            group_weight[key] = group_weight.get(key, 0) + v["w"]
            if v["reply"]:
                group_child[key] = group_child.get(key, 0) + v["w"]
        records.append(
            {
                "acct": acct,
                "u": min(1.0, w_raw),
                "r": w_dec / w_raw,
                "z": _jsum(v["w"] * v["z"] for v in vals) / w_dec,
                "groups": [
                    (key, wk / w_dec, group_child.get(key, 0) > 0.5 * wk)
                    for key, wk in group_weight.items()
                ],
            }
        )
    if not records:
        return {
            "p": pi,
            "n_authors": 0,
            "n_eff": 0,
            "n_ind": 0,
            "n_used": 0,
            "echo_share": echo_share,
            "counted": counted,
        }

    max_r = max(rec["r"] for rec in records)
    stale = 1.0 if stale_hl is None or min_age_days is None else 2 ** (-min_age_days / stale_hl)
    base_v: dict[str, float] = {}
    members: dict[str, list[float]] = {}
    for rec in records:
        bv = rec["u"] * (rec["r"] / max_r) * stale
        base_v[rec["acct"]] = bv
        for key, share, _ in rec["groups"]:
            members.setdefault(key, []).append(bv * share)
    discounts = {}
    for key, ws in members.items():
        if len(ws) > 1:
            neff = _kish_neff(ws)
            discounts[key] = 1.0 / (1.0 + (neff - 1.0) * rho) if neff > 1.0 else 1.0
        else:
            discounts[key] = 1.0

    weights = []
    sum_wz = 0.0
    for rec in records:
        v_a = 0.0
        for key, share, reply_group in rec["groups"]:
            part = base_v[rec["acct"]] * share * discounts[key]
            if len(members[key]) == 1 and reply_group:
                part *= 1.0 - 0.5 * rho
            v_a += part
        weights.append(v_a)
        sum_wz += v_a * rec["z"]
    total_v = _jsum(weights)
    neff = _kish_neff(weights)
    n_ind = min(neff, total_v)
    q = pi
    if total_v > 0 and n_ind > 0:
        shrink = n_ind / (n_ind + params["k0"])
        q = _expit(_log_odds(pi) + a_ext * shrink * (sum_wz / total_v))
    return {
        "p": q,
        "n_authors": len(weights),
        "n_eff": neff,
        "n_ind": n_ind,
        "n_used": used,
        "echo_share": echo_share,
        "counted": counted,
    }


def published(p: float) -> float:
    """Round as the scoring pipeline does before it publishes `p_tw_noecho`."""
    return round(max(0.0, min(1.0, p)), PUBLISHED_DECIMALS)


def checkpoint_posts(claim: dict, checkpoint: dict) -> list[dict] | None:
    """The posts the Explorer pools at a checkpoint, or None if no records are attached.

    Mirrors `checkpoint.tweets || sampleTweetsAt(claim, t)`. Packed claims (posts stored as
    indexes into `scored_post_views`) carry no records here and return None.
    """
    posts = checkpoint.get("tweets")
    if posts is None:
        checkpoints = claim.get("checkpoints", [])
        if not any(isinstance(cp.get("tweets"), list) for cp in checkpoints):
            posts = claim.get("tweets")
        else:
            t_ms = epoch_ms(checkpoint["t"])
            sample = None
            for cp in checkpoints:
                at = epoch_ms(cp["t"])
                if at <= t_ms and (sample is None or at > epoch_ms(sample["t"])):
                    sample = cp
            posts = (sample or {}).get("tweets") or []
    if not isinstance(posts, list) or not all(isinstance(tw, dict) for tw in posts):
        return None
    return posts
