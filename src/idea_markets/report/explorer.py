"""Impeccable x Bret Victor Cross-Venue Explorable Explanation & Claim Explorer.

Discovers stratified canonical resolved claims across all 7 study domains matched across
Polymarket, Kalshi, and Manifold (``matching.cross_venue``), retrieves balanced local
ClickHouse Community Archive tweets per 30-day bin, scores stance with pinned
``jev-1.14.0``, and renders a zero-dependency, self-hosted-typography explorable at
``outputs/index.html``.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import fmean, median
from typing import Any

from idea_markets import ARCHIVE_SNAPSHOT_MAX_UTC, PINNED_JEV_MODEL, PINNED_JEV_RELEASE_UTC
from idea_markets.cohorts.metadata import CONDITIONS, apply_cohort_metadata
from idea_markets.cohorts.replay import replay
from idea_markets.cohorts.selection import atomic_write
from idea_markets.contracts import (
    CheckpointSpec,
    ClaimRule,
    EchoTier,
    PricePoint,
    SignalVariant,
)
from idea_markets.controls.suite import negation_flip, physical_truncation
from idea_markets.evaluate.scoring import brier, log_loss
from idea_markets.frame.outcomes import compute_t_star
from idea_markets.matching.cross_venue import (
    DOMAIN_LABELS,
    SEVEN_DOMAINS,
    CanonicalClaimBundle,
    VenueLeg,
    discover_stratified_cross_venue_claims,
)
from idea_markets.pipeline import _InMemoryFileCorpus, _listing_to_claim_rule
from idea_markets.report.breakdown import BREAKDOWN_CSS, BREAKDOWN_HTML, BREAKDOWN_JS
from idea_markets.report.coverage_audit import audit_search_windows
from idea_markets.report.search_coverage import render_cohort_quality, render_search_coverage
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.election_search import add_election_selection
from idea_markets.retrieval.hybrid import copy_clusters, retrieve
from idea_markets.retrieval.query import build_query
from idea_markets.retrieval.semantic import SemanticSearch
from idea_markets.retrieval.supplement import supplement_selection
from idea_markets.signal.aggregator import (
    DIRECT_FORECAST_POLICY,
    ELECTION_DIRECT_FORECAST_POLICY,
    EXPLORER_EVIDENCE_POLICY,
    EXPLORER_HALF_LIFE_DAYS,
    GROUNDED_DIRECT_FORECAST_POLICY,
    REVIEWED_FORECAST_POLICY,
    aggregate,
    direct_exclusion,
    direct_standalone_context,
    explorer_exclusion,
)
from idea_markets.stance.contract_terms import REVIEWED_YES_CONDITIONS
from idea_markets.stance.jev import VERSION, JevScorer
from idea_markets.venues.base import HttpClient, RawCache, as_of_price

CLEAN_CUTOFF_DT = datetime.fromisoformat(PINNED_JEV_RELEASE_UTC)
ARCHIVE_MAX_DT = datetime.fromisoformat(ARCHIVE_SNAPSHOT_MAX_UTC)

BIN_WIDTH = timedelta(days=30)
MAX_STALENESS = timedelta(days=30)
DEFAULT_SCORE_BUDGET = 192
EXACT_GRADES = frozenset({"anchor", "A_exact", "A_invertible"})
GRADE_LABELS: dict[str, str] = {
    "anchor": "Anchor",
    "A_exact": "Exact",
    "A_invertible": "Inverted",
    "B_shifted": "Shifted",
}
PLATFORM_LABELS: dict[str, str] = {
    "polymarket": "Polymarket",
    "kalshi": "Kalshi",
    "manifold": "Manifold",
}
PLATFORM_ORDER: tuple[str, ...] = ("polymarket", "kalshi", "manifold")


def _clamp_prob(p: float) -> float:
    if not math.isfinite(p):
        raise ValueError(f"Non-finite probability encountered: {p!r}")
    return round(max(0.0, min(1.0, float(p))), 4)


def _downsample_curve(points: list[PricePoint], max_pts: int = 90) -> list[dict[str, Any]]:
    if len(points) <= max_pts:
        sel = points
    else:
        step = (len(points) - 1) / (max_pts - 1)
        idxs = sorted({round(i * step) for i in range(max_pts)})
        sel = [points[i] for i in idxs]
    return [{"t": p.effective_at.isoformat(), "p": _clamp_prob(p.prob)} for p in sel]


def _window_points(points: list[PricePoint], t0: datetime, t1: datetime) -> list[PricePoint]:
    """Points inside [t0, t1], plus the last point before t0 for strict as-of continuity."""
    ordered = sorted(points, key=lambda p: p.effective_at)
    before = [p for p in ordered if p.effective_at < t0]
    inside = [p for p in ordered if t0 <= p.effective_at <= t1]
    return ([before[-1]] if before else []) + inside


def _retrieve_evidence(
    rule, checkpoint, checkpoint_times, store, semantic, budget, *, adaptive_budget=False, supplemental_subjects=False, election_candidates=False, directional_overflow=False
):
    """Partition the listing lifetime before searching, closing a bin at each scored checkpoint."""
    if budget < 1:
        raise ValueError("The scoring budget must be positive")
    embargo = timedelta(seconds=checkpoint.embargo_seconds)
    step = timedelta(microseconds=1)
    start = rule.open_ts
    stops = sorted({t - embargo for t in checkpoint_times if t - embargo >= start})
    windows = []
    for stop in stops:
        # Reserve the last 14 days of each checkpoint for recent-post retrieval.
        recent_start = max(start, stop - timedelta(days=14) + step)
        while start < recent_start:
            end = min(start + BIN_WIDTH - step, recent_start - step)
            windows.append((start, end, False))
            start = end + step
        windows.append((start, stop, True))
        start = stop + step
    query = build_query(rule)
    counts = []
    chosen = []
    # Weight each checkpoint's recent bin twice; give rounding ties to later windows.
    weights = [2 if recent else 1 for _, _, recent in windows]
    total_weight = sum(weights)
    # Keep two-thirds distributed over all scheduled windows. The remaining
    # slots follow bursts observable at the time, regardless of claim or topic.
    burst_balance = budget // 3
    scheduled = budget - burst_balance
    quotas = [scheduled * w // total_weight for w in weights]
    remainder_order = sorted(
        range(len(windows)), key=lambda i: (scheduled * weights[i] % total_weight, i), reverse=True
    )
    for i in remainder_order[: scheduled - sum(quotas)]:
        quotas[i] += 1
    unused = 0
    for i, ((start, end, recent), reserved) in enumerate(zip(windows, quotas, strict=True)):
        # Unused past slots can absorb a later burst of posts for this subject.
        # No quota or observation from a future window can alter an earlier sample.
        quota = reserved + unused
        # Fix each allocation before looking at results. Later bins cannot displace early hits.
        if quota + burst_balance == 0:
            counts.append({"start": start.isoformat(), "end": end.isoformat(), "skipped": True})
            continue
        diag = {}
        window_rule = rule.model_copy(update={"open_ts": start})
        window_cp = checkpoint.model_copy(update={"t_utc": end + embargo})
        pool = retrieve(
            window_rule,
            window_cp,
            store,
            semantic=semantic,
            bin_width=BIN_WIDTH,
            limit=min(1000, max(40, quota * 3, quota + burst_balance)),
            diagnostics=diag,
        )
        # Parents and quoted posts supply context. Only ranked primary hits use scoring slots.
        ranked = sorted(
            (r for r in pool if r.channel != "graph"),
            key=lambda r: (-r.rrf_score, r.created_at, r.tweet_id),
        )
        # A surge produces at least triple the guaranteed allocation in this
        # bin. Spend only as many flexible slots as can be used right now.
        # Release any remainder at the final scheduled bin.
        burst_slots = 0
        if i == len(windows) - 1:
            burst_slots = burst_balance
        elif len(ranked) >= 3 * max(1, reserved):
            burst_slots = min(burst_balance, max(0, len(ranked) - quota))
        burst_balance -= burst_slots
        quota += burst_slots
        fixed_count = min(quota, len(ranked))
        # Overflow cannot debit a future bin, change a search limit or replace a
        # fixed-budget row. All decisions use the already-hydrated primary ranks.
        unused = quota - fixed_count
        picked = ranked[:fixed_count]
        adaptive = {}
        if adaptive_budget:
            remaining = len(ranked) - fixed_count
            limit = 2 * (budget * weights[i] // total_weight)
            count = min((remaining + 1) // 2, limit)
            extra = ranked[fixed_count : fixed_count + count]
            picked.extend(extra)
            adaptive = {
                "fixed_scored": fixed_count,
                "ranked_candidates": len(ranked),
                "overflow_candidates": remaining,
                "adaptive_limit": limit,
                "adaptive_added": count,
                "adaptive_ids": [row.tweet_id for row in extra],
            }
        counts.append(
            {
                **diag["bins"][0],
                "recent_checkpoint_bin": recent,
                "guaranteed_slots": reserved,
                "burst_slots": burst_slots,
                "score_budget": reserved + burst_slots,
                "available_slots": quota,
                "scored": len(picked),
                **adaptive,
            }
        )
        chosen.extend(picked)
    candidates = sorted(chosen, key=lambda r: (r.created_at, r.tweet_id))
    clusters = copy_clusters(candidates)
    for row in candidates:
        row.copy_cluster_id = clusters[row.tweet_id]
    coverage = {}
    if query.named_model_mentions and stops and hasattr(store, "named_model_coverage"):
        coverage["model_name_counts"] = store.named_model_coverage(query, rule.open_ts, stops[-1])
        store.assert_snapshot()
    if stops and hasattr(store, "subject_coverage"):
        coverage["subject_coverage"] = store.subject_coverage(
            query, rule.open_ts, stops[-1], [r.tweet_id for r in candidates]
        )
        store.assert_snapshot()
    retrieval = {
        **coverage,
        "query": query.describe(),
        "mode": "hybrid" if semantic else "lexical",
        "score_budget": budget,
        **(
            {
                "budget_mode": "adaptive",
                "fixed_scored": sum(b.get("fixed_scored", 0) for b in counts),
                "adaptive_added": sum(b.get("adaptive_added", 0) for b in counts),
            }
            if adaptive_budget
            else {}
        ),
        "bins": counts,
        "archive_snapshot": getattr(store, "snapshot_id", None),
        "channels_scored": dict(Counter(row.channel for row in candidates)),
    }
    if supplemental_subjects:
        candidates, retrieval = supplement_selection(rule, checkpoint, store, semantic, candidates, retrieval)
    if election_candidates:
        candidates, retrieval = add_election_selection(rule, checkpoint, store, semantic, candidates, retrieval)
        if directional_overflow:
            return add_election_selection(rule, checkpoint, store, semantic, candidates, retrieval, directional_overflow=True)
    return candidates, retrieval


def _leg_outcome(leg: VenueLeg) -> int:
    """Venue binary outcome aligned to canonical YES polarity (curves are already flipped upstream)."""
    aligned = getattr(leg, "aligned_y_binary", None)
    if aligned is not None:
        return int(aligned)
    y_native = leg.resolution.y_binary
    assert y_native is not None
    return int(y_native) if leg.polarity == 1 else 1 - int(y_native)


def _reported_settlement(leg: VenueLeg, price_endpoint: datetime | None = None) -> dict[str, Any]:
    """Kalshi publishes a settlement timestamp separate from its trading close."""
    if leg.listing.platform.value != "kalshi" or leg.resolution.settlement_ts is None:
        return {}
    metadata: dict[str, Any] = {"settlement_ts": leg.resolution.settlement_ts.isoformat()}
    # A bar that starts after the cutoff and has actual volume establishes trading
    # continued. A later quote alone does not. Missing bars do not establish inactivity.
    if price_endpoint is not None and any(
        p.candle_start_at is not None and p.candle_start_at >= price_endpoint
        and p.volume_native is not None and p.volume_native > 0
        for p in leg.points
    ):
        metadata["traded_after_price_endpoint"] = True
    return metadata


def _leg_payload(
    leg: VenueLeg, canonical_y: int, t0: datetime, t1: datetime
) -> dict[str, Any]:
    listing = leg.listing
    y_leg = _leg_outcome(leg)
    res_ts = leg.resolution.resolution_ts
    return {
        "platform": listing.platform.value,
        "platform_label": PLATFORM_LABELS.get(listing.platform.value, listing.platform.value),
        "listing_key": listing.listing_key,
        "question": listing.title,
        "grade": leg.match_grade,
        "grade_label": GRADE_LABELS.get(leg.match_grade, leg.match_grade),
        "is_exact": leg.match_grade in EXACT_GRADES,
        "polarity": leg.polarity,
        "same_event_prob": round(float(leg.same_event_prob), 3),
        "match_reason": leg.match_reason,
        "resolution_ts": res_ts.isoformat() if res_ts else None,
        **_reported_settlement(leg),
        "y_native": int(leg.resolution.y_binary) if leg.resolution.y_binary is not None else None,
        "y": y_leg,
        "outcome": "YES" if y_leg == 1 else "NO",
        "outcome_consistent": y_leg == canonical_y,
        "volume": float(listing.native_volume) if listing.native_volume is not None else None,
        "volume_unit": listing.native_volume_unit,
        "participants": listing.participants_count,
        "curve": _downsample_curve(_window_points(leg.points, t0, t1)),
    }


def _venue_quotes(
    legs: list[tuple[VenueLeg, dict[str, Any]]], t_cp: datetime
) -> tuple[dict[str, float | None], float | None]:
    """Strict causal as-of venue prices at t_cp (canonical YES) and exact-match consensus."""
    quotes: dict[str, float | None] = {}
    consensus_vals: list[float] = []
    anchor_fallback: float | None = None
    for leg, payload in legs:
        q = as_of_price(leg.points, t_cp, max_staleness=MAX_STALENESS)
        if not q.ok and payload["grade"] == "anchor":
            # Allow wider staleness only for a quiet anchor that is still strictly causal.
            q = as_of_price(leg.points, t_cp, max_staleness=timedelta(days=90))
        p = _clamp_prob(q.prob) if (q.ok and q.prob is not None) else None
        quotes[payload["platform"]] = p
        if p is not None and payload["grade"] == "anchor":
            anchor_fallback = p
        if p is not None and payload["is_exact"] and payload["outcome_consistent"]:
            consensus_vals.append(p)
    if consensus_vals:
        consensus = _clamp_prob(fmean(consensus_vals))
    else:
        consensus = anchor_fallback
    return quotes, consensus


def _scoring_tokens(judgment):
    tokens = judgment.input_tokens + judgment.output_tokens
    if note := judgment.forecast_review:
        tokens += note.input_tokens + note.output_tokens
    if e := judgment.election_contest:
        tokens += e.input_tokens + e.output_tokens
    pending = [judgment.confirmation]
    while pending:
        confirmation = pending.pop()
        if confirmation is not None:
            tokens += confirmation.input_tokens + confirmation.output_tokens
            if clause := confirmation.clause_grounding:
                tokens += clause.input_tokens + clause.output_tokens
            pending.extend([confirmation.corroborating, confirmation.sentence_witness])
    return tokens


def build_live_explorer(
    output_dir: Path,
    *,
    per_domain: int | None = None,
    max_total: int | None = None,
    cohort_manifest: Path | None = None,
    clause_grounding: bool | None = None,
    election_contest: bool | None = None,
    forecast_review: bool | None = None,
    max_tweets_per_claim: int = DEFAULT_SCORE_BUDGET,
    adaptive_budget: bool = False,
    election_candidates: bool = False,
    directional_overflow: bool = False,
    supplemental_subjects: bool = False,
    save_selections: bool = False,
    use_semantic: bool = True,
    verify_with_jev: bool = True,
) -> dict[str, Any]:
    """Discover stratified cross-venue canonical claims, score local tweets, render explorer."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    client = HttpClient(cache=RawCache(output_dir / "http_cache"))
    ch = ClickHouse()
    sem = SemanticSearch(cache_dir=output_dir / "semantic_cache") if use_semantic else None
    clause_grounding = cohort_manifest is not None if clause_grounding is None else clause_grounding
    election_contest = cohort_manifest is not None and clause_grounding if election_contest is None else election_contest
    scorer = JevScorer(
        output_dir / "jev_cache", offline=False, workers=16, confirm_forecasts=True,
        ground_direct_clauses=clause_grounding,
        check_election_contests=election_contest,
        review_forecasts=cohort_manifest is not None and election_contest if forecast_review is None else forecast_review,
    )

    try:
        if cohort_manifest is not None:
            bundles = replay(cohort_manifest, output_dir, per_domain=per_domain, max_total=max_total, verify_with_jev=verify_with_jev)
        else:
            bundles = discover_stratified_cross_venue_claims(
                client, output_dir / "jev_cache", per_domain=per_domain or 5,
                verify_with_jev=verify_with_jev, max_total=max_total or 35,
            )
        claims_data: list[dict[str, Any]] = []
        controls_out: list[dict[str, Any]] = []
        polarity_conflicts: list[dict[str, Any]] = []
        trunc_done = False
        total_tweets_scored = 0
        total_echo_tweets = 0
        total_jev_tokens = 0

        for bundle in bundles:
            built = _build_claim(
                bundle,
                ch=ch,
                sem=sem,
                scorer=scorer,
                max_tweets=max_tweets_per_claim,
                adaptive_budget=adaptive_budget,
                supplemental_subjects=supplemental_subjects,
                election_candidates=election_candidates,
                directional_overflow=directional_overflow,
            )
            if built is None:
                continue
            claim, judgments, cands, ret_rule, final_cp = built
            if save_selections:
                retrieval = claim["retrieval"]
                selection = {
                    "id": claim["id"],
                    "title": claim["title"],
                    "domain": claim["domain"],
                    "before": retrieval.get("fixed_scored", len(cands)),
                    "after": len(cands),
                    "retrieval": retrieval,
                    "rule": ret_rule.model_dump(mode="json"),
                    "checkpoint": final_cp.model_dump(mode="json"),
                    "rows": [row.model_dump(mode="json") for row in cands],
                }
                path = output_dir / "selections" / claim.get("study_cohort", "discovery")
                atomic_write(path / (claim["id"] + ".json"), json.dumps(selection).encode())
            claims_data.append(claim)
            total_tweets_scored += len(judgments)
            total_echo_tweets += sum(1 for j in judgments if j.echo_tier != EchoTier.NONE)
            total_jev_tokens += sum(_scoring_tokens(j) for j in judgments)
            polarity_conflicts.extend(
                {
                    "canonical_id": claim["id"],
                    "listing_key": v["listing_key"],
                    "grade": v["grade"],
                    "polarity": v["polarity"],
                    "canonical_y": claim["y"],
                    "aligned_y": v["y"],
                }
                for v in claim["venues"]
                if v["is_exact"] and not v["outcome_consistent"]
            )

            if not trunc_done and len(cands) >= 3:
                controls_out = _run_controls(
                    cands, ret_rule, final_cp, scorer, max_tweets_per_claim
                )
                trunc_done = True
        # These report-only diagnostics include a separate post-cutoff window. They run
        # after every signal and control has been computed and never enter model state.
        for claim in claims_data:
            claim["search_audit"] = audit_search_windows(ch, claim)
    finally:
        scorer.close()
        ch.close()
        if sem is not None:
            sem.close()
        client.close()

    summary = _summarize(
        claims_data,
        polarity_conflicts=polarity_conflicts,
        total_tweets_scored=total_tweets_scored,
        total_echo_tweets=total_echo_tweets,
        total_jev_tokens=total_jev_tokens,
    )
    payload = {"summary": summary, "claims": claims_data, "controls": controls_out}
    (output_dir / "explorer_data.json").write_text(
        json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8"
    )
    index_path = output_dir / "index.html"
    index_path.write_text(render_explorer_html(payload), encoding="utf-8")
    return {"index_html": str(index_path), "summary": summary}


def _build_claim(
    bundle: CanonicalClaimBundle,
    *,
    ch: ClickHouse,
    sem: SemanticSearch | None,
    scorer: JevScorer,
    max_tweets: int,
    adaptive_budget: bool = False,
    election_candidates: bool = False,
    directional_overflow: bool = False,
    supplemental_subjects: bool = False,
) -> tuple[dict[str, Any], list[Any], list[Any], ClaimRule, CheckpointSpec] | None:
    anchor = bundle.anchor
    listing = anchor.listing
    res = anchor.resolution
    pts = sorted(anchor.points, key=lambda p: p.effective_at)
    if res.resolution_ts is None or res.y_binary is None or not pts:
        return None
    y = int(res.y_binary)
    t_star = compute_t_star(pts, res.resolution_ts)
    first_pt_ts = pts[0].effective_at
    eff_open = max(listing.open_ts, first_pt_ts)
    if t_star <= eff_open + timedelta(days=2):
        eff_open = min(listing.open_ts, first_pt_ts)
    if t_star <= eff_open + timedelta(hours=12):
        return None

    legs = [
        (leg, _leg_payload(leg, y, eff_open, t_star))
        for leg in bundle.all_legs
        if leg.resolution.y_binary is not None and leg.points
    ]
    legs.sort(
        key=lambda lp: (
            0 if lp[0].match_grade == "anchor" else 1,
            PLATFORM_ORDER.index(lp[1]["platform"])
            if lp[1]["platform"] in PLATFORM_ORDER
            else 9,
        )
    )

    rule = _listing_to_claim_rule(listing, listing.listing_key)
    span = t_star - eff_open
    raw_cps: list[tuple[str, datetime, float]] = [
        ("25% life", eff_open + span * 0.25, 0.75),
        ("50% life", eff_open + span * 0.50, 0.50),
        ("75% life", eff_open + span * 0.75, 0.25),
        ("90% life", eff_open + span * 0.90, 0.10),
    ]
    t_7d = t_star - timedelta(days=7)
    if eff_open < t_7d < t_star:
        rem = (t_star - t_7d).total_seconds() / max(span.total_seconds(), 1.0)
        raw_cps.append(("T-7d", t_7d, max(0.0, min(1.0, rem))))
    raw_cps.sort(key=lambda x: x[1])

    final_label, final_t, final_rem = raw_cps[-1]
    final_cp = CheckpointSpec(
        checkpoint_id=f"{listing.listing_key}:final",
        claim_id=rule.claim_id,
        cluster_id=rule.cluster_id,
        clock_kind=final_label,
        t_utc=final_t,
        embargo_seconds=3600,
        remaining_life_frac=final_rem,
        is_clean_post_cutoff=final_t >= CLEAN_CUTOFF_DT,
    )
    cands, retrieval = _retrieve_evidence(
        rule, final_cp, [t for _, t, _ in raw_cps], ch, sem, max_tweets,
        adaptive_budget=adaptive_budget, supplemental_subjects=supplemental_subjects, election_candidates=election_candidates, directional_overflow=directional_overflow,
    )
    judgments = scorer.score(rule, final_cp, cands) if cands else []
    direct_policy = _direct_policy(scorer)
    cand_by_id = {c.tweet_id: c for c in cands}

    cp_series: list[dict[str, Any]] = []
    headline_cp: dict[str, Any] | None = None
    for label, t_cp, rem in raw_cps:
        quotes, consensus = _venue_quotes(legs, t_cp)
        if consensus is None:
            continue
        cp_spec = CheckpointSpec(
            checkpoint_id=f"{listing.listing_key}:{label}",
            claim_id=rule.claim_id,
            cluster_id=rule.cluster_id,
            clock_kind=label,
            t_utc=t_cp,
            embargo_seconds=3600,
            remaining_life_frac=rem,
            is_clean_post_cutoff=t_cp >= CLEAN_CUTOFF_DT,
        )
        causal_j = [j for j in judgments if j.tweet_created_at <= t_cp]
        contributing_ids, broader_contributing_ids = set(), set()
        sig_noecho = aggregate(
            cp_spec, causal_j, evidence_policy=direct_policy, used_ids=contributing_ids,
        )
        sig_all = aggregate(cp_spec, causal_j, prior_pi=0.5, variant=SignalVariant.ALL, evidence_policy=direct_policy)
        broader = aggregate(
            cp_spec, causal_j, evidence_policy=EXPLORER_EVIDENCE_POLICY,
            used_ids=broader_contributing_ids,
        )
        bs_mkt = brier(consensus, y)
        bs_tw = brier(sig_noecho.p_tw, y)
        venue_brier = {
            payload["platform"]: (
                round(brier(quotes[payload["platform"]], payload["y"]), 4)
                if quotes[payload["platform"]] is not None
                else None
            )
            for _, payload in legs
        }
        entry = {
            "label": label,
            "t": t_cp.isoformat(),
            "days_before": round((t_star - t_cp).total_seconds() / 86400.0, 1),
            "p_market": consensus,
            "venue_p": quotes,
            "venue_brier": venue_brier,
            "p_tw_noecho": _clamp_prob(sig_noecho.p_tw),
            "p_tw_all": _clamp_prob(sig_all.p_tw),
            "broader_p_tw_noecho": _clamp_prob(broader.p_tw),
            "contributing_ids": sorted(contributing_ids),
            "broader_contributing_ids": sorted(broader_contributing_ids),
            "broader_n_tweets": broader.n_tweets_used,
            "broader_n_authors": broader.n_authors,
            "n_authors": sig_noecho.n_authors,
            "n_eff": round(sig_noecho.n_eff, 2),
            "n_tweets": sig_noecho.n_tweets_used,
            "echo_share": round(sig_noecho.echo_share, 3),
            "brier_market": round(bs_mkt, 4),
            "brier_tw": round(bs_tw, 4),
            "brier_diff": round(bs_mkt - bs_tw, 4),
            "logloss_diff": round(log_loss(consensus, y) - log_loss(sig_noecho.p_tw, y), 4),
            "clean": t_cp >= CLEAN_CUTOFF_DT,
        }
        cp_series.append(entry)
        if label == "T-7d" or (headline_cp is None and label == "75% life"):
            headline_cp = entry
    if not cp_series:
        return None
    if headline_cp is None:
        headline_cp = cp_series[-1]

    headline_spec = final_cp.model_copy(update={"t_utc": datetime.fromisoformat(headline_cp["t"])})
    headline_cp["recency_sensitivity"] = _recency_sensitivity(headline_spec, judgments, direct_policy)

    # Preserve raw gate inputs so the browser and Python can reproduce the same pool.
    tweets_view: list[dict[str, Any]] = []
    for j in sorted(judgments, key=lambda x: (x.tweet_created_at, x.tweet_id)):
        c = cand_by_id.get(j.tweet_id)
        if c is None:
            continue
        act_w = min(
            1.0,
            float(j.act_probs.get("own_forecast", 0.0))
            + float(j.act_probs.get("primary_evidence", 0.0)),
        )
        tweets_view.append(
            {
                "tweet_id": j.tweet_id,
                "account_id": j.account_id,
                "created_at": j.tweet_created_at.isoformat(),
                "days_before": round((t_star - j.tweet_created_at).total_seconds() / 86400.0, 1),
                "time_bin": c.time_bin,
                "text": c.full_text,
                "parent_text": c.parent_text,
                "quoted_text": c.quoted_text,
                "channel": c.channel,
                "request_sha256": j.request_sha256,
                "is_reply": c.is_reply,
                "has_media": c.has_media,
                "missing_parent": bool(c.is_reply and not c.parent_text),
                "missing_quote": bool(c.quoted_tweet_id and not c.quoted_text),
                "rel": j.rel,
                "already_done": j.already_done,
                "evidence_exclusion": explorer_exclusion(j.rel, j.act.value, j.already_done, j.direction),
                "direct_exclusion": direct_exclusion(j, require_clause_grounding=direct_policy == GROUNDED_DIRECT_FORECAST_POLICY, require_election_contest=direct_policy == ELECTION_DIRECT_FORECAST_POLICY, use_forecast_review=direct_policy == REVIEWED_FORECAST_POLICY),
                **({"forecast_review": j.forecast_review.model_dump(mode="json",exclude_none=True)} if j.forecast_review else {}),
                **({"election_contest": j.election_contest.model_dump(mode="json", exclude_none=True)} if j.election_contest else {}),
                "confirmation": j.confirmation.model_dump(mode="json") if j.confirmation else None,
                "act_weight": act_w,
                "cond": j.conditional,
                "direction": j.direction,
                "acquiescence": j.acquiescence,
                "act": j.act.value,
                "echo_tier": j.echo_tier.value,
                "is_echo": j.echo_tier != EchoTier.NONE,
                "context_tier": j.context_tier,
                "standalone_context": j.standalone_context,
                **({"direct_standalone_context": direct_standalone_context(j,use_forecast_review=direct_policy == REVIEWED_FORECAST_POLICY)} if direct_policy in (ELECTION_DIRECT_FORECAST_POLICY,REVIEWED_FORECAST_POLICY) else {}),
                "copy_cluster_id": j.copy_cluster_id,
            }
        )

    venues = [payload for _, payload in legs]
    platforms = [v["platform"] for v in venues]
    claim = {
        "id": bundle.canonical_id,
        "title": bundle.canonical_title,
        "family_key": bundle.family_key,
        "domain": bundle.domain.value,
        "domain_label": DOMAIN_LABELS.get(bundle.domain, bundle.domain.value),
        "anchor_platform": listing.platform.value,
        "platforms": platforms,
        "n_venues": len(venues),
        "n_exact": sum(1 for v in venues if v["is_exact"]),
        "retrieval": retrieval,
        "claim_scored": rule.canonical_question,
        "native_yes_condition": REVIEWED_YES_CONDITIONS.get(rule.claim_id),
        "scorer_version": VERSION,
        "evidence_policy": direct_policy,
        "outcome": "YES" if y == 1 else "NO",
        "y": y,
        "open_ts": eff_open.isoformat(),
        "t_star": t_star.isoformat(),
        "resolution_ts": res.resolution_ts.isoformat(),
        **_reported_settlement(bundle.anchor, t_star),
        "is_clean_post_cutoff": headline_cp["clean"],
        "headline": headline_cp,
        "checkpoints": cp_series,
        "venues": venues,
        "tweets": tweets_view,
        "tweet_bins": sorted({t["time_bin"] for t in tweets_view if t["time_bin"]}),
    }
    if cohort := bundle.study_cohort or ("expansion" if claim["id"] in CONDITIONS else None):
        apply_cohort_metadata(claim, cohort)
    return claim, judgments, cands, rule, final_cp


def _run_controls(
    cands: list[Any],
    ret_rule: ClaimRule,
    final_cp: CheckpointSpec,
    scorer: JevScorer,
    max_tweets: int,
) -> list[dict[str, Any]]:
    raw_rows = [
        {
            "tweet_id": c.tweet_id,
            "account_id": c.account_id,
            "created_at": c.created_at.isoformat(),
            "full_text": c.full_text,
            "is_reply": c.is_reply,
            "parent_tweet_id": c.parent_tweet_id,
            "quoted_tweet_id": c.quoted_tweet_id,
            "conversation_id": c.conversation_id,
            "expanded_urls": c.expanded_urls,
            "has_media": c.has_media,
            "has_archive": c.has_archive,
        }
        for c in cands[:6]
    ]
    dt_fut = final_cp.t_utc + timedelta(days=1)
    ms_f = int(dt_fut.timestamp() * 1000) - 1288834974657
    raw_rows.append(
        {**raw_rows[0], "tweet_id": str((ms_f << 22) + 19), "created_at": dt_fut.isoformat()}
    )

    def _run_trunc(path: Path, checkpoint: CheckpointSpec) -> Any:
        replay = retrieve(
            ret_rule,
            checkpoint,
            _InMemoryFileCorpus(path),
            bin_width=BIN_WIDTH,
            limit=max_tweets,
        )[:max_tweets]
        return aggregate(
            checkpoint, scorer.score(ret_rule, checkpoint, replay),
            evidence_policy=_direct_policy(scorer),
        )

    t_res = physical_truncation(raw_rows, final_cp, _run_trunc)
    n_res = negation_flip(ret_rule, final_cp, cands[:3], scorer)
    return [t_res.model_dump(mode="json"), n_res.model_dump(mode="json")]


def _direct_policy(scorer):
    if getattr(scorer,"review_forecasts",False):
        return REVIEWED_FORECAST_POLICY
    if getattr(scorer, "check_election_contests", False):
        return ELECTION_DIRECT_FORECAST_POLICY
    return GROUNDED_DIRECT_FORECAST_POLICY if getattr(scorer, "ground_direct_clauses", False) else DIRECT_FORECAST_POLICY


def _recency_sensitivity(checkpoint, judgments, direct_policy=DIRECT_FORECAST_POLICY):
    """Vary only decay. Report author-capped directional weight without reference to outcomes."""
    causal = [j for j in judgments if j.tweet_created_at <= checkpoint.t_utc]
    comparison = {}
    for mode, policy in (("direct", direct_policy), ("broad", EXPLORER_EVIDENCE_POLICY)):
        comparison[mode] = {}
        for days in (14, 30, 60):
            signal = aggregate(checkpoint, causal, evidence_policy=policy, half_life_days=days)
            mass = signal.mass_yes + signal.mass_no
            comparison[mode][str(days)] = {
                "directional_mass": mass,
                "prior_share": 5 / (5 + mass),
                "p_archive": signal.p_tw,
            }
    return comparison


def _recency_summary(claims):
    """Summarize fixed-policy headline effects over questions with contributing posts."""
    summary = {}
    for mode, id_key in (("direct", "contributing_ids"), ("broad", "broader_contributing_ids")):
        ages, gaps, comparisons = [], [], []
        for c in claims:
            h = c["headline"]
            ids = set(h.get(id_key, []))
            if not ids or "recency_sensitivity" not in h:
                continue
            t = datetime.fromisoformat(h["t"])
            timestamps = sorted(
                datetime.fromisoformat(row["created_at"])
                for row in c["tweets"] if row["tweet_id"] in ids
            )
            ages.extend((t - timestamp).total_seconds() / 86400 for timestamp in timestamps)
            gaps.extend((b - a).total_seconds() / 86400 for a, b in pairwise(timestamps))
            comparisons.append(h["recency_sensitivity"][mode])
        summary[mode] = {
            "covered_questions": len(comparisons),
            "contributing_posts": len(ages),
            "median_post_age_days": round(median(ages), 1) if ages else None,
            "adjacent_post_intervals": len(gaps),
            "median_days_between_posts": round(median(gaps), 1) if gaps else None,
            "half_lives": {
                days: {
                    "total_directional_mass": sum(s[days]["directional_mass"] for s in comparisons),
                    "median_prior_share": median(s[days]["prior_share"] for s in comparisons)
                    if comparisons else None,
                }
                for days in ("14", "30", "60")
            },
        }
    return summary


def _mean_or_none(vals: list[float]) -> float | None:
    return round(fmean(vals), 4) if vals else None


def _summarize(
    claims: list[dict[str, Any]],
    *,
    polarity_conflicts: list[dict[str, Any]],
    total_tweets_scored: int,
    total_echo_tweets: int,
    total_jev_tokens: int,
) -> dict[str, Any]:
    heads = [c["headline"] for c in claims]
    accuracy_heads = [c["headline"] for c in claims if c.get("accuracy_eligible", True)]
    grade_counts: dict[str, int] = {g: 0 for g in GRADE_LABELS}
    for c in claims:
        for v in c["venues"]:
            grade_counts[v["grade"]] = grade_counts.get(v["grade"], 0) + 1
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "jev_model": PINNED_JEV_MODEL,
        "jev_release_utc": PINNED_JEV_RELEASE_UTC,
        "archive_cutoff_utc": ARCHIVE_SNAPSHOT_MAX_UTC,
        "bin_width_days": BIN_WIDTH.days,
        "explorer_half_life_days": EXPLORER_HALF_LIFE_DAYS,
        "recency_sensitivity": _recency_summary(claims),
        "corpus_stats": {
            "total_tweets": 25_625_509,
            "non_rt_tweets": 21_475_391,
            "accounts": 2_730,
            "archive_accounts": 432,
            "non_archive_accounts": 2_298,
            "clean_window_tweets": 1_127_684,
            "market_aware_accounts_2026_pct": 38.2,
            "reply_share_pct": 67.0,
            "reply_parent_present_pct": 21.5,
        },
        "domains": [{"key": d.value, "label": DOMAIN_LABELS[d]} for d in SEVEN_DOMAINS],
        "n_claims": len(claims),
        "n_active": sum(1 for h in heads if h["n_authors"] >= 1),
        "n_clean": sum(1 for c in claims if c["is_clean_post_cutoff"]),
        "n_multi_venue": sum(1 for c in claims if c["n_venues"] >= 2),
        "n_multi_exact": sum(1 for c in claims if c["n_exact"] >= 2),
        "n_three_venue": sum(1 for c in claims if c["n_venues"] >= 3),
        "by_domain": {
            d.value: sum(1 for c in claims if c["domain"] == d.value) for d in SEVEN_DOMAINS
        },
        "by_platform": {
            p: sum(1 for c in claims if p in c["platforms"]) for p in PLATFORM_ORDER
        },
        "by_anchor_platform": {
            p: sum(1 for c in claims if c["anchor_platform"] == p) for p in PLATFORM_ORDER
        },
        "by_grade": grade_counts,
        "polarity_conflicts": polarity_conflicts,
        "total_tweets_scored": total_tweets_scored,
        "total_echo_tweets": total_echo_tweets,
        "echo_rate": round(total_echo_tweets / total_tweets_scored, 3) if total_tweets_scored else 0.0,
        "total_jev_tokens": total_jev_tokens,
        "est_jev_cost_usd": round(total_jev_tokens * 0.042 / 1_000_000, 4),
        "n_accuracy_eligible": len(accuracy_heads),
        "mean_brier_market": _mean_or_none([h["brier_market"] for h in accuracy_heads]),
        "mean_brier_tw": _mean_or_none([h["brier_tw"] for h in accuracy_heads]),
        "mean_brier_diff": _mean_or_none([h["brier_diff"] for h in accuracy_heads]),
    }


def render_explorer_html(payload: dict[str, Any]) -> str:
    """Render an Impeccable + Bret Victor Cross-Venue Explorable (zero slop, zero CDN)."""
    safe_json = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    template = (_HTML_TEMPLATE.replace("__BREAKDOWN_CSS__", BREAKDOWN_CSS)
                .replace("__BREAKDOWN_HTML__", BREAKDOWN_HTML)
                .replace("__CLAIM_COUNT__", str(len(payload.get("claims", []))))
                .replace("__COHORT_QUALITY__", render_cohort_quality(payload.get("claims", [])))
                .replace("__SEARCH_COVERAGE__", render_search_coverage(payload.get("claims", [])))
                .replace("__BREAKDOWN_JS__", BREAKDOWN_JS))
    return template.replace("__EXPLORER_DATA__", safe_json)


_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<link rel="icon" href="data:," />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Is Twitter Earlier or More Accurate Than Prediction Markets?</title>
<meta name="description" content="Compare forecasts from Community Archive posts with prices for __CLAIM_COUNT__ resolved contracts on Kalshi, Polymarket and Manifold." />
<link rel="canonical" href="https://maskys.github.io/idea-markets/" />
<meta property="og:type" content="website" />
<meta property="og:locale" content="en_US" />
<meta property="og:url" content="https://maskys.github.io/idea-markets/" />
<meta property="og:title" content="Is Twitter Earlier or More Accurate Than Prediction Markets?" />
<meta property="og:description" content="Compare forecasts from Community Archive posts with prices for __CLAIM_COUNT__ resolved contracts on Kalshi, Polymarket and Manifold." />
<meta property="og:image" content="https://maskys.github.io/idea-markets/social-preview.png" />
<meta property="og:image:type" content="image/png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta property="og:image:alt" content="Harris to win the U.S. popular vote, October 31, 2024. Matched markets put the chance at 69%. The Community Archive estimate from two posts was 45%." />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="Is Twitter Earlier or More Accurate Than Prediction Markets?" />
<meta name="twitter:description" content="Compare forecasts from Community Archive posts with prices for __CLAIM_COUNT__ resolved contracts on Kalshi, Polymarket and Manifold." />
<meta name="twitter:image" content="https://maskys.github.io/idea-markets/social-preview.png" />
<meta name="twitter:image:alt" content="Harris to win the U.S. popular vote, October 31, 2024. Matched markets put the chance at 69%. The Community Archive estimate from two posts was 45%." />
<style>
  @font-face {
    font-family: "Newsreader"; font-style: normal; font-weight: 400 700; font-display: swap;
    src: url("./fonts/newsreader-latin.woff2") format("woff2");
  }
  @font-face {
    font-family: "IBM Plex Sans"; font-style: normal; font-weight: 400 700; font-display: swap;
    src: url("./fonts/ibm-plex-sans-latin.woff2") format("woff2");
  }
  @font-face {
    font-family: "IBM Plex Mono"; font-style: normal; font-weight: 400; font-display: swap;
    src: url("./fonts/ibm-plex-mono-400-latin.woff2") format("woff2");
  }
  @font-face {
    font-family: "IBM Plex Mono"; font-style: normal; font-weight: 700; font-display: swap;
    src: url("./fonts/ibm-plex-mono-700-latin.woff2") format("woff2");
  }

  :root {
    --paper: #F8F6F1;
    --paper-tint: #F1EDE4;
    --paper-hover: #ECE7DC;
    --paper-active: #E5EFEA;
    --ink: #171715;
    --ink-2: #44413B;
    --ink-3: #635E55;
    --rule: #DDD7CB;
    --rule-strong: #B8B0A0;
    --poly: #1D4ED8;
    --kalshi: #C2410C;
    --manifold: #7C3AED;
    --twitter: #0F5C54;
    --yes: #157347;
    --no: #B42318;
    --echo: #B45309;
    --serif: "Newsreader", Georgia, serif;
    --sans: "IBM Plex Sans", -apple-system, BlinkMacSystemFont, sans-serif;
    --mono: "IBM Plex Mono", ui-monospace, Menlo, monospace;
  }

  * { box-sizing: border-box; }
  ::selection { background: #CFE8E1; color: var(--ink); }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--paper);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 15px;
    line-height: 1.52;
    -webkit-font-smoothing: antialiased;
  }
  a { color: var(--twitter); text-underline-offset: 3px; text-decoration-thickness: 1px; }
  a:focus-visible, button:focus-visible, input:focus-visible {
    outline: 2px solid var(--twitter); outline-offset: 2px;
  }

  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #CEC7B9; border-radius: 99px; }
  ::-webkit-scrollbar-thumb:hover { background: #A9A192; }

  .page { max-width: 1440px; margin: 0 auto; padding: 1.1rem 1.75rem 4rem; }

  /* Editorial Masthead — compact, zero gradient banner, zero eyebrow/kicker */
  .masthead {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .35rem 1.5rem;
    padding-bottom: .75rem;
    border-bottom: 2px solid var(--ink);
  }
  .masthead-main { display: flex; flex-direction: column; gap: .22rem; }
  .masthead h1 {
    font-family: var(--serif);
    font-size: clamp(1.5rem, 2.2vw, 2.02rem);
    font-weight: 600;
    letter-spacing: -0.02em;
    line-height: 1.15;
    margin: 0;
    color: var(--ink);
    text-wrap: balance;
  }
  .masthead-sub {
    margin: 0;
    font-size: .84rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .masthead-nav {
    display: flex;
    align-items: center;
    gap: 1rem;
    font-size: .8rem;
    color: var(--ink-2);
  }
  .masthead-nav a { color: var(--ink-2); text-decoration: none; border-bottom: 1px solid transparent; }
  .masthead-nav a:hover { color: var(--ink); border-bottom-color: var(--ink); }

  /* Editorial Takeaway & Single-Row Sensitivity Controls (zero duplicate widgets) */
  .summary-band {
    padding: .85rem 0 .85rem;
    border-bottom: 1px solid var(--rule);
  }
  .summary-lead {
    font-family: var(--serif);
    font-size: 1.07rem;
    line-height: 1.54;
    color: var(--ink);
    max-width: 96ch;
    margin: 0;
  }
  .coverage-overview { display: grid; grid-template-columns: minmax(13rem, 24rem) minmax(12rem, 1fr); gap: .5rem 1.8rem; align-items: center; }
  .coverage-track { display: flex; gap: 2px; margin: .35rem 0; }
  .coverage-track span { flex: 1; min-width: 0; height: .65rem; background: #d1cbbf; }
  .coverage-track span.counted { background: var(--twitter); }
  .coverage-labels { display: flex; justify-content: space-between; color: var(--ink-2); font: .77rem var(--sans); }
  .coverage-description { font: .86rem/1.4 var(--sans); color: var(--ink-2); }
  .coverage-description summary { cursor: pointer; }
  .coverage-description p { margin: .2rem 0; }
  .timeline-date { font-size: .76rem; font-weight: 600; }
  .timeline-date input { font: .76rem var(--mono); border: 1px solid var(--rule); background: var(--paper); color: var(--ink); }
  @media (max-width: 650px) { .coverage-overview { grid-template-columns: 1fr; gap: .35rem; } }
  .summary-out {
    font-family: var(--mono);
    font-size: .88rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }
  .summary-out.mkt { color: var(--poly); }
  .summary-out.tw { color: var(--twitter); }
  .summary-out.pos { color: var(--yes); }
  .summary-out.neg { color: var(--no); }
  .control-strip {
    display: flex;
    align-items: center;
    gap: .5rem 1rem;
    flex-wrap: wrap;
    margin-top: .65rem;
    padding-top: .58rem;
    border-top: 1px solid var(--rule);
    font-family: var(--sans);
    font-size: .78rem;
    color: var(--ink-2);
  }
  .ctrl-group {
    display: inline-flex;
    align-items: center;
    gap: .4rem;
    font-variant-numeric: tabular-nums;
  }
  .ctrl-label { color: var(--ink-3); font-weight: 500; }
  .ctrl-group input[type=range] {
    width: 88px;
    accent-color: var(--twitter);
    cursor: pointer;
  }
  .ctrl-group output {
    font-family: var(--mono);
    font-size: .74rem;
    font-weight: 600;
    color: var(--ink);
    min-width: 2.3rem;
  }
  .preset-group {
    display: inline-flex;
    align-items: center;
    gap: .25rem;
    flex-wrap: wrap;
  }
  .preset-btn {
    background: transparent;
    border: 1px solid var(--rule-strong);
    padding: .2rem .55rem;
    border-radius: 3px;
    font: inherit;
    font-size: .76rem;
    color: var(--ink-2);
    cursor: pointer;
    transition: background .1s, color .1s, border-color .1s;
  }
  .preset-btn:hover { background: var(--paper-tint); color: var(--ink); }
  .preset-btn.active { background: var(--ink); border-color: var(--ink); color: var(--paper); font-weight: 600; }
  .formula-drawer {
    margin-left: auto;
    font-size: .76rem;
    color: var(--ink-2);
  }
  .formula-drawer summary {
    cursor: pointer;
    color: var(--ink-2);
    user-select: none;
    list-style: none;
    border-bottom: 1px dashed var(--rule-strong);
    display: inline-block;
  }
  .formula-drawer summary::-webkit-details-marker { display: none; }
  .formula-drawer summary:hover { color: var(--ink); border-bottom-color: var(--ink); }
  .formula-panel {
    width: 100%;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: .65rem 1.35rem;
    margin-top: .55rem;
    padding-top: .55rem;
    border-top: 1px dashed var(--rule);
    font-size: .76rem;
  }

  /* Asymmetric 2-Column Workspace — flat paper, hairline rule, zero nested cards */
  .workspace {
    display: grid;
    grid-template-columns: minmax(400px, 472px) 1fr;
    gap: 0;
    border-bottom: 1px solid var(--rule);
    align-items: start;
  }
  @media (max-width: 1060px) { .workspace { grid-template-columns: 1fr; } }

  /* Left Rail: Stratified 7-Domain + Multi-Venue Claim Index */
  .index-rail {
    border-right: 1px solid var(--rule);
    padding: .85rem 1.15rem 1.25rem 0;
    position: sticky;
    top: 0;
    max-height: 100vh;
    display: flex;
    flex-direction: column;
  }
  @media (max-width: 1060px) {
    .index-rail {
      border-right: none;
      border-bottom: 1px solid var(--rule);
      position: static;
      max-height: none;
      padding-right: 0;
    }
  }
  .rail-controls {
    display: flex;
    flex-direction: column;
    gap: .48rem;
    padding-bottom: .7rem;
    border-bottom: 1px solid var(--rule);
  }
  .rail-search {
    width: 100%;
    padding: .4rem .6rem;
    font: inherit;
    font-size: .84rem;
    background: #FFFDF9;
    border: 1px solid var(--rule-strong);
    border-radius: 4px;
    color: var(--ink);
  }
  .rail-search::placeholder { color: var(--ink-3); }

  .filter-block { display: flex; flex-direction: column; gap: .24rem; }
  .filter-strip {
    display: flex;
    flex-wrap: wrap;
    gap: .2rem .22rem;
    align-items: center;
  }
  .seg {
    display: inline-flex;
    align-items: center;
    gap: .28rem;
    background: transparent;
    border: 1px solid transparent;
    padding: .18rem .44rem;
    border-radius: 3px;
    font: inherit;
    font-size: .74rem;
    color: var(--ink-2);
    cursor: pointer;
    line-height: 1.25;
    font-variant-numeric: tabular-nums;
    transition: background .1s, color .1s;
  }
  .seg:hover { background: var(--paper-tint); color: var(--ink); }
  .seg.active { background: var(--ink); color: var(--paper); font-weight: 600; }
  .seg .cnt {
    font-family: var(--mono);
    font-size: .68rem;
    opacity: .72;
  }
  .seg.active .cnt { opacity: .88; }
  .seg-divider {
    border-top: 1px solid var(--rule);
    padding-top: .38rem;
  }

  .axis-legend {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: .42rem 0 .34rem;
    font-size: .71rem;
    color: var(--ink-3);
    border-bottom: 1px solid var(--rule);
    font-variant-numeric: tabular-nums;
    gap: .4rem;
    flex-wrap: wrap;
  }
  .legend-items { display: inline-flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
  .legend-item { display: inline-flex; align-items: center; gap: .22rem; color: var(--ink-2); }
  .glyph-svg { display: inline-block; vertical-align: -1.5px; flex-shrink: 0; }

  .claim-list {
    overflow-y: auto;
    flex: 1;
  }
  .claim-row {
    display: block;
    width: 100%;
    text-align: left;
    background: transparent;
    border: none;
    border-bottom: 1px solid var(--rule);
    padding: .58rem .52rem;
    cursor: pointer;
    font: inherit;
    color: inherit;
    transition: background .1s;
  }
  .claim-row:hover { background: var(--paper-hover); }
  .claim-row.selected { background: var(--paper-active); }
  .claim-row-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: .5rem;
  }
  .claim-q {
    font-size: .86rem;
    font-weight: 500;
    line-height: 1.3;
    color: var(--ink);
  }
  .claim-row.selected .claim-q { font-weight: 600; }
  .claim-delta {
    font-family: var(--mono);
    font-size: .75rem;
    font-weight: 700;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .claim-delta.pos { color: var(--yes); }
  .claim-delta.neg { color: var(--no); }
  .claim-delta.flat { color: var(--ink-3); }
  .claim-meta-line {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: .45rem;
    margin-top: .22rem;
    font-size: .72rem;
    color: var(--ink-3);
    font-variant-numeric: tabular-nums;
  }
  .claim-venues-line {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: .4rem;
    margin-top: .18rem;
    font-size: .72rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .venue-chain { display: inline-flex; align-items: center; gap: .28rem; flex-wrap: wrap; }
  .venue-plus { color: var(--ink-3); font-size: .68rem; }
  .clean-flag { color: var(--twitter); font-weight: 600; }
  .out-yes { color: var(--yes); font-weight: 600; }
  .out-no { color: var(--no); font-weight: 600; }
  #browse-questions { display: none; }
  @media (max-width: 1060px) {
    #browse-questions { display: block; font: 600 .95rem var(--sans); color: var(--ink); padding: .65rem 0; text-align: left; border: none; background: transparent; cursor: pointer; }
    .index-rail:not(.expanded) > :not(#browse-questions) { display: none; }
    .index-rail.expanded .claim-list { max-height: 42vh; }
  }
  .claim-odds { font: .73rem var(--mono); color: var(--ink-2); margin: .25rem 0 0; }
  .evidence-flow { margin: .75rem 0 1rem; max-width: 38rem; }
  .evidence-flow summary { font-weight: 600; cursor: pointer; }
  .flow-row { display: grid; grid-template-columns: minmax(9rem,1fr) 2fr 2.5rem; width: 100%; align-items: center; gap: .6rem; background: transparent; border: 0; padding: .26rem 0; font: .8rem var(--sans); text-align: left; cursor: pointer; color: var(--ink); }
  .flow-row:hover, .flow-row[aria-pressed=true] { color: var(--twitter); font-weight: 600; }
  .flow-track { display: block; height: .45rem; background: #e5dfd3; }
  .flow-fill { display: block; height: 100%; background: #647e78; }
  .flow-row:last-child .flow-fill { background: var(--twitter); }
  .flow-number { text-align: right; font: .78rem var(--mono); }
  .timeline-key { font-size: .76rem; color: var(--ink-2); }
  .slope-strip { margin-top: .26rem; height: 20px; width: 100%; display: block; }

  /* Right Canvas: Multi-Venue Scrubbable Temporal Inspector */
  .inspector {
    padding: 1rem 0 1.5rem 1.65rem;
    min-width: 0;
  }
  @media (max-width: 1060px) { .inspector { padding: 1.25rem 0; } }
  .inspector h2 {
    font-family: var(--serif);
    font-size: clamp(1.35rem, 2vw, 1.72rem);
    font-weight: 600;
    line-height: 1.2;
    letter-spacing: -0.015em;
    margin: 0 0 .38rem;
    max-width: 52ch;
    text-wrap: balance;
  }
  .inspector-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: .2rem .5rem;
    margin-bottom: .55rem;
    font-size: .79rem;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }
  .inspector-meta .sep { color: var(--rule-strong); }
  .prose-verdict {
    margin: 0 0 .85rem;
    max-width: 74ch;
    color: var(--ink-2);
    font-size: .92rem;
  }
  .prose-verdict strong { color: var(--ink); font-weight: 600; }
  .prose-verdict code { font-family: var(--mono); font-size: .82rem; }

  /* Scrubbable Multi-Venue Timeline Graphic */
  .timeline-stage {
    padding: .62rem 0 .45rem;
    border-top: 1px solid var(--rule);
    border-bottom: 1px solid var(--rule);
    margin-bottom: .95rem;
  }
  .scrub-readout {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .35rem 1rem;
    margin-bottom: .35rem;
    font-size: .79rem;
    font-variant-numeric: tabular-nums;
  }
  .scrub-readout .clock { font-family: var(--mono); font-weight: 700; color: var(--ink); }
  .scrub-readout .vals { display: flex; gap: .75rem 1rem; flex-wrap: wrap; align-items: baseline; }
  .scrub-item { display: inline-flex; align-items: center; gap: .26rem; font-weight: 600; }
  .scrub-brier { font-family: var(--mono); font-weight: 400; font-size: .72rem; color: var(--ink-3); }
  .scrub-readout .v-hint { color: var(--ink-3); font-size: .73rem; }

  #timeline-svg {
    width: 100%;
    height: auto;
    display: block;
    cursor: crosshair;
    user-select: none;
    touch-action: none;
  }
  .tweet-dot { cursor: pointer; transition: r .1s, opacity .12s; }

  /* Compact Tufte Cross-Venue Comparison Table */
  .cv-section { margin: .95rem 0 1.1rem; }
  .cv-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .4rem 1rem;
    margin-bottom: .38rem;
  }
  .cv-head h3, .evidence-head h3 {
    font-family: var(--serif);
    font-size: 1.06rem;
    font-weight: 600;
    margin: 0;
  }
  .cv-note { font-size: .75rem; color: var(--ink-3); font-variant-numeric: tabular-nums; }
  .cv-table-wrap { overflow-x: auto; }
  table.tufte {
    width: 100%;
    border-collapse: collapse;
    font-size: .8rem;
    font-variant-numeric: tabular-nums;
    border-top: 1.5px solid var(--ink);
    border-bottom: 1.5px solid var(--ink);
  }
  table.tufte th {
    text-align: left;
    font-weight: 600;
    color: var(--ink-2);
    padding: .44rem .42rem;
    border-bottom: 1px solid var(--rule-strong);
    font-size: .73rem;
    white-space: nowrap;
  }
  table.tufte td {
    padding: .44rem .42rem;
    border-bottom: 1px solid var(--rule);
    vertical-align: top;
  }
  table.tufte tr:last-child td { border-bottom: none; }
  table.tufte tr.group-start td { border-top: 1px solid var(--rule-strong); }
  table.tufte tr.tw-ref-row td {
    border-top: 1px solid var(--rule-strong);
    background: var(--paper-tint);
  }
  table.tufte th.num, table.tufte td.num { text-align: right; font-family: var(--mono); white-space: nowrap; }
  .cv-venue-cell { white-space: nowrap; font-weight: 600; display: inline-flex; align-items: center; gap: .32rem; }
  .cv-q-cell { max-width: 34ch; line-height: 1.35; color: var(--ink); }
  .cv-q-note { display: block; font-size: .71rem; color: var(--ink-3); margin-top: .12rem; }
  .grade-tag {
    font-family: var(--mono);
    font-size: .71rem;
    font-weight: 600;
    white-space: nowrap;
    color: var(--ink-2);
  }
  .grade-tag.shifted { color: var(--echo); }
  .grade-tag.inverted { color: var(--kalshi); }
  .grade-tag.exact { color: var(--twitter); }

  /* Linked Evidence Stream */
  .appendix > div { min-width: 0; overflow-x: auto; }
  .tw-checks { margin-top: .45rem; font-size: .78rem; color: var(--ink-2); }
  .tw-checks summary { cursor: pointer; }
  .tw-checks p { margin: .3rem 0; overflow-wrap: anywhere; }
  .tw-review { border-left: 2px solid var(--rule); padding-left: .6rem; color: var(--ink-2); font-size: .83rem; }
  .retrieval-info { color: var(--ink-2); font-size: .86rem; margin: .65rem 0; }
  .retrieval-info summary { cursor: pointer; }
  .retrieval-info p { margin: .5rem 0; line-height: 1.5; }
  .evidence-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .5rem;
    margin: 1rem 0 .45rem;
  }
  .seg-group { display: inline-flex; gap: .15rem; flex-wrap: wrap; }
  .tweet-stream {
    border-top: 1px solid var(--rule);
    max-height: 420px;
    overflow-y: auto;
  }
  .tw-item {
    display: grid;
    grid-template-columns: 76px 1fr 140px;
    gap: .75rem;
    padding: .62rem .4rem;
    border-bottom: 1px solid var(--rule);
    align-items: start;
    transition: background .1s, opacity .15s;
  }
  @media (max-width: 720px) { .tw-item { grid-template-columns: 1fr; gap: .3rem; } }
  .tw-item:hover, .tw-item.hl { background: var(--paper-active); }
  .tw-item.excluded .tw-gauge { color: var(--ink-3); }
  .tw-when {
    font-family: var(--mono);
    font-size: .73rem;
    color: var(--ink-3);
    font-variant-numeric: tabular-nums;
    padding-top: .1rem;
  }
  .tw-when strong { display: block; color: var(--ink-2); font-weight: 700; }
  .tw-body {
    font-size: .87rem;
    line-height: 1.46;
    color: var(--ink);
    max-width: 66ch;
    word-break: break-word;
  }
  .tw-text {
    white-space: pre-wrap;
    margin: 0;
  }
  .tw-parent {
    font-size: .78rem;
    color: var(--ink-3);
    margin-bottom: .28rem;
    padding-left: .55rem;
    border-left: 2px solid var(--rule-strong);
  }
  .tw-tags {
    margin-top: .32rem;
    font-size: .72rem;
    color: var(--ink-3);
    font-family: var(--sans);
  }
  .tw-tags .included-tag { color: var(--twitter); }
  .tw-tags .echo-tag { color: var(--echo); font-weight: 600; }
  .tw-tags .excl-tag { color: var(--ink-3); font-style: italic; }
  .page-footer {
    margin-top: 2.25rem;
    padding-top: .9rem;
    border-top: 1px solid var(--rule);
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .5rem 1.25rem;
    font-size: .76rem;
    color: var(--ink-3);
  }
  .page-footer nav { display: flex; gap: 1rem; flex-wrap: wrap; }
  .page-footer a { color: var(--ink-2); text-decoration: none; border-bottom: 1px solid var(--rule-strong); }
  .page-footer a:hover { color: var(--ink); border-bottom-color: var(--ink); }
  .tw-gauge {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: .2rem;
    font-family: var(--mono);
    font-size: .73rem;
    font-variant-numeric: tabular-nums;
    padding-top: .14rem;
  }
  .gauge-bar {
    width: 110px;
    height: 6px;
    background: var(--rule);
    border-radius: 99px;
    position: relative;
  }
  .gauge-mid { position: absolute; left: 50%; top: -2px; bottom: -2px; width: 1px; background: var(--ink-3); }
  .gauge-fill { position: absolute; top: 0; bottom: 0; border-radius: 99px; }

  /* Below-the-fold Editorial Apparatus */
  .appendix {
    display: grid;
    grid-template-columns: 1.35fr 1fr;
    gap: 2.25rem;
    padding-top: 2rem;
    align-items: start;
  }
  @media (max-width: 1020px) { .appendix { grid-template-columns: 1fr; } }
  .appendix h2 {
    font-family: var(--serif);
    font-size: 1.3rem;
    font-weight: 600;
    margin: 0 0 .35rem;
    letter-spacing: -0.01em;
  }
  .appendix h2.sub-h { margin-top: 1.65rem; }
  .appendix p.lead {
    margin: 0 0 .82rem;
    color: var(--ink-2);
    font-size: .87rem;
    max-width: 66ch;
  }
  .appendix p.lead code { font-family: var(--mono); font-size: .8rem; }
  .caveat-list {
    list-style: none;
    padding: 0;
    margin: 0;
    border-top: 1px solid var(--rule);
  }
  .caveat-list li {
    padding: .58rem 0;
    border-bottom: 1px solid var(--rule);
    font-size: .86rem;
    color: var(--ink-2);
    max-width: 65ch;
  }
  .caveat-list li strong { color: var(--ink); }
  .caveat-list li code { font-family: var(--mono); font-size: .78rem; }
  .status-pass { color: var(--yes); font-weight: 700; font-family: var(--mono); }
  .status-flag { color: var(--echo); font-weight: 700; font-family: var(--mono); }
__BREAKDOWN_CSS__
  .search-coverage { margin: 1.2rem 0; }
  .search-coverage summary { cursor: pointer; font-weight: 600; }
  .search-coverage p { max-width: 68ch; font-size: .9rem; }
  .search-coverage table { width: 100%; table-layout: fixed; }
  .search-coverage th:first-child { width: 47%; text-align: left; }
  .search-coverage th, .search-coverage td { text-align: right; vertical-align: top; overflow-wrap: anywhere; }
  .search-coverage th small { display: block; color: var(--ink-2); font-weight: 400; }
  .subject-track { display: block; height: 3px; background: var(--rule); margin: .25rem 0; }
  .subject-track i { display: block; height: 100%; background: var(--twitter); }
</style>
</head>
<body>
<div class="page">
  <header class="masthead">
    <div class="masthead-main">
      <h1>Is Twitter Earlier or More Accurate Than Prediction Markets?</h1>
      <p class="masthead-sub">Comparing public Community Archive posts (25.6M posts from 2,730 accounts) with Polymarket, Kalshi, and Manifold on resolved questions.</p>
    </div>
    <nav class="masthead-nav" aria-label="Sections">
      <a href="#findings">Breakdown</a>
      <a href="#controls">Validity checks</a>
      <a href="#caveats">Caveats</a>
    </nav>
  </header>

  <section class="summary-band" id="tangle-bar" data-testid="kpi-grid" aria-live="polite">
    <div class="summary-lead" id="tangle-summary"></div>
    <div class="control-strip">
      <span class="preset-group" role="group" aria-label="Evidence included">
        <button class="preset-btn" data-policy="direct">Direct forecasts</button>
        <button class="preset-btn" data-policy="broad">Forecasts + related evidence</button>
      </span>
      <span class="ctrl-label">Sensitivity</span>
      <span class="preset-group" role="group" aria-label="Tweet sensitivity presets">
        <button class="preset-btn" id="pre-frozen">Cautious (default)</button>
        <button class="preset-btn" id="pre-moderate">Balanced</button>
        <button class="preset-btn" id="pre-raw">Take tweets at face value</button>
      </span>
      <details class="formula-drawer" id="formula-drawer">
        <summary>Adjust scoring assumptions ▾</summary>
        <div class="formula-panel">
          <label class="ctrl-group" title="Equivalent number of full-strength independent voices needed to move halfway from 50% toward consensus">
            <span class="ctrl-label">Voices needed to move off 50%</span>
            <input type="range" id="sl-k0" data-testid="slider-k0" min="0.2" max="10" step="0.2" />
            <output id="val-k0" for="sl-k0"></output>
          </label>
          <label class="ctrl-group" title="How many days until an older tweet carries half its original weight">
            <span class="ctrl-label">Post weight half-life</span>
            <input type="range" id="sl-hl" data-testid="slider-hl" min="1" max="90" step="1" />
            <output id="val-hl" for="sl-hl"></output>
          </label>
          <label class="ctrl-group" title="Minimum relevance score assigned by the model for a post to contribute">
            <span class="ctrl-label">Model relevance floor</span>
            <input type="range" id="sl-rel" data-testid="slider-rel" min="0.5" max="1" step="0.05" />
            <output id="val-rel" for="sl-rel"></output>
          </label>
          <span class="ctrl-group">
            <label><span class="ctrl-label">Reply and quote context</span>
              <select class="preset-btn" id="t-tier" data-testid="toggle-tier">
                <option value="standalone">Self-contained replies (default)</option>
                <option value="tier1">Full context only</option>
                <option value="all">All missing context (sensitivity)</option>
              </select>
            </label>
            <button class="preset-btn" id="t-echo" data-testid="toggle-echo"></button>
          </span>
        </div>
      </details>
    </div>
  </section>

  <div class="workspace">
    <aside class="index-rail" aria-label="Questions overview">
      <button id="browse-questions" type="button" aria-controls="claim-list" aria-expanded="false">Browse questions</button>
      <div class="rail-controls">
        <input type="search" id="search-input" class="rail-search" data-testid="search-claims" placeholder="Search questions, venues, or domains…" />
        <label id="cohort-field" hidden>Question set
          <select id="cohort-filter" aria-label="Question set">
            <option value="all">All questions</option>
            <option value="reference">Original questions</option>
            <option value="expansion">New questions</option>
          </select>
        </label>
        <div class="filter-block">
          <div class="filter-strip" id="dom-segs" role="group" aria-label="Domain filter"></div>
          <div class="filter-strip seg-divider" id="plat-segs" role="group" aria-label="Venue coverage filter"></div>
        </div>
      </div>

      <div class="axis-legend">
        <span class="legend-items" id="rail-legend"></span>
        <span>Headline YES · 0–100%</span>
      </div>

      <div class="claim-list" id="claim-list" data-testid="claim-list"></div>
    </aside>

    <main class="inspector" id="claim-detail" data-testid="claim-detail"></main>
  </div>

  <section class="appendix">
    <div id="findings">
      __BREAKDOWN_HTML__
      __COHORT_QUALITY__
      __SEARCH_COVERAGE__

      <h2 id="controls" class="sub-h">Validity &amp; Leakage Checks</h2>
      <p class="lead">Automated diagnostics run before scoring to verify no future data leaks in and to measure model directional bias.</p>
      <table class="tufte" id="table-controls" data-testid="table-controls">
        <thead>
          <tr><th>Check</th><th>Status</th><th class="num">Measured</th><th>What it tests</th></tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>

    <div id="caveats">
      <h2>What This Can — and Cannot — Show</h2>
      <p class="lead">Measured directly on local ClickHouse (<code>2026-11-22</code> snapshot) before interpreting any gap between tweets and markets.</p>
      <ul class="caveat-list" id="caveats-list"></ul>
    </div>
  </section>

  <footer class="page-footer">
    <span>Community Archive × Prediction Markets · Pinned stance scorer: <code>jev-1.14.0</code> (released 2026-10-14)</span>
    <nav aria-label="Technical artifacts">
      <a href="https://github.com/MaskyS/idea-markets/blob/main/site/multivenue_audit.md">Cross-Venue Match Audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/POPULAR_SEARCH.md">Biden nomination and election search audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/SUPPLEMENTAL_SEARCH.md">Named-subject search and scoring audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/ADAPTIVE_BUDGET.md">Question selection and adaptive-budget experiment</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/RETRIEVAL_AUDIT.md">Retrieval audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/STANCE_AUDIT.md">Stance audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/TIKTOK_AUDIT.md">TikTok ban audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/FORECAST_QUALITY.md">Forecast quality audit</a>
      <a href="https://github.com/MaskyS/idea-markets/blob/main/SOCIAL_ORIGINS.md">X and market origins</a>
    </nav>
  </footer>
</div>

<script type="application/json" id="explorer-data">__EXPLORER_DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById("explorer-data").textContent);
const S = DATA.summary;
const CLAIMS = DATA.claims || [];

const PLAT = {
  polymarket: { label: "Polymarket", short: "Poly", color: "#1D4ED8", shape: "circle" },
  kalshi:     { label: "Kalshi",     short: "Kalshi", color: "#C2410C", shape: "triangle" },
  manifold:   { label: "Manifold",   short: "Manifold", color: "#7C3AED", shape: "square" },
  twitter:    { label: "Twitter",    short: "Twitter", color: "#0F5C54", shape: "diamond" },
};

const SEVEN_DOMAINS = (S.domains && S.domains.length) ? S.domains : [
  { key: "ai_ml", label: "AI & Models" },
  { key: "tech_startups", label: "Tech & Companies" },
  { key: "crypto", label: "Crypto" },
  { key: "science_health", label: "Science & Health" },
  { key: "macro_finance", label: "Macro & Fed" },
  { key: "us_politics", label: "US Politics" },
  { key: "geopolitics", label: "Geopolitics" },
];

// Interactive Explorer defaults. The original study used a 14-day half-life.
const PARAMS = {
  k0: 5.0,
  halfLifeDays: S.explorer_half_life_days ?? 30,
  echoMode: "noecho",   // noecho | all | echo
  tierMode: "standalone",  // standalone | tier1 | all
  minRel: 0.5,
  evidenceMode: "direct",
};

let filterPlat = "all"; // all | multi | polymarket | kalshi | manifold
let filterDom = "all";  // all | <7 domain keys>
let searchQ = "";
let filterCohort = "all";
let scrubTs = null;
let hoveredTweetId = null;
let tweetFilter = "available";
let isScrubbing = false;
let activeTimelineGeom = null;

const cleanTitle = (s) => String(s ?? "").replace(/\s*\((?:Bans|Starts|Hottest|Yes|No)\)\s*$/i, "").trim();

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const pct = (x) => (x == null || Number.isNaN(x) ? "—" : (x * 100).toFixed(1) + "%");
// Preserve small departures from the prior that an ordinary one-decimal label erases.
function archivePct(value) {
  const distance = Math.abs((value - .5) * 100);
  if (distance === 0 || distance >= .05) return pct(value);
  if (distance < .00005) return value > .5 ? ">50.0000%" : "<50.0000%";
  return (value * 100).toFixed(Math.min(4, Math.ceil(-Math.log10(distance)))) + "%";
}
function priorPct(share) {
  if (share >= .99999) return "over 99.999%";
  if (share >= .999) return (share * 100).toFixed(3) + "%";
  return pct(share);
}
const pct0 = (x) => (x == null || Number.isNaN(x) ? "—" : Math.round(x * 100) + "%");
const fmt = (x, d=3) => (x == null || Number.isNaN(x) ? "—" : Number(x).toFixed(d));
const signed = (x, d=3) => (x == null || Number.isNaN(x) ? "—" : (x > 0 ? "+" : "") + Number(x).toFixed(d));

// Pick an informative multi-venue claim with actual active tweets as the default landing selection
function pickInitialClaimId() {
  if (!CLAIMS.length) return null;
  const multi = CLAIMS.filter(c => c.n_venues >= 2);
  const pool = multi.length ? multi : CLAIMS;
  const ranked = [...pool].sort((a, b) => {
    const da = Math.abs((a.headline?.p_tw_noecho ?? 0.5) - 0.5);
    const db = Math.abs((b.headline?.p_tw_noecho ?? 0.5) - 0.5);
    if (Math.abs(db - da) > 0.005) return db - da;
    return (b.n_venues - a.n_venues);
  });
  return ranked[0].id;
}
const requestedClaim = new URLSearchParams(location.search).get("claim");
let selectedId = CLAIMS.some(c => c.id === requestedClaim) ? requestedClaim : pickInitialClaimId();

function formatVolume(v) {
  const parts = [];
  if (v.volume != null && v.volume > 0) {
    const n = Number(v.volume);
    const shortNum = n >= 1e9 ? (n / 1e9).toFixed(2) + "B"
      : n >= 1e6 ? (n / 1e6).toFixed(1) + "M"
      : n >= 1e3 ? (n / 1e3).toFixed(1) + "k"
      : Math.round(n).toString();
    if (v.volume_unit === "usdc") parts.push("$" + shortNum);
    else if (v.volume_unit === "contracts") parts.push(shortNum + " ctr");
    else if (v.volume_unit === "mana") parts.push(shortNum + " M$");
    else parts.push(shortNum);
  }
  if (v.participants != null && v.participants > 0) {
    const p = Number(v.participants);
    parts.push((p >= 1e3 ? (p / 1e3).toFixed(1) + "k" : p) + " bettors");
  }
  return parts.length ? parts.join(" · ") : "—";
}

function markerSVGElement(platform, cx, cy, r=4.1, hollow=false, strokeBg="#F8F6F1") {
  const meta = PLAT[platform] || PLAT.polymarket;
  const fill = hollow ? strokeBg : meta.color;
  const stroke = hollow ? meta.color : strokeBg;
  const sw = hollow ? 1.7 : 1.2;
  if (meta.shape === "circle") {
    return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
  }
  if (meta.shape === "triangle") {
    const h = r * 1.18, w = r * 1.15;
    const pts = `${cx.toFixed(1)},${(cy - h).toFixed(1)} ${(cx + w).toFixed(1)},${(cy + h * 0.8).toFixed(1)} ${(cx - w).toFixed(1)},${(cy + h * 0.8).toFixed(1)}`;
    return `<polygon points="${pts}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round" />`;
  }
  if (meta.shape === "square") {
    const s = r * 1.72;
    return `<rect x="${(cx - s/2).toFixed(1)}" y="${(cy - s/2).toFixed(1)}" width="${s.toFixed(1)}" height="${s.toFixed(1)}" rx="0.8" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
  }
  // diamond (Twitter)
  const d = r * 1.15;
  const pts = `${cx.toFixed(1)},${(cy - d).toFixed(1)} ${(cx + d).toFixed(1)},${cy.toFixed(1)} ${cx.toFixed(1)},${(cy + d).toFixed(1)} ${(cx - d).toFixed(1)},${cy.toFixed(1)}`;
  return `<polygon points="${pts}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" />`;
}

function inlineGlyph(platform, size=10, hollow=false) {
  const half = size / 2;
  const r = size * 0.36;
  return `<svg class="glyph-svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true">${markerSVGElement(platform, half, half, r, hollow, "#F8F6F1")}</svg>`;
}

// Exact mirror of Python S6 one-author-one-vote causal aggregation (STUDY_SPEC §4)
function acceptedForecastReview(tw) {
  const check = tw.forecast_review;
  return check?.side && ["jev-election-evidence-v2", "prospective-disposition-v1"].includes(check.version) && !tw.is_echo ? check : null;
}

function activeForecast(tw, params=PARAMS) {
  const check = params.evidenceMode === "direct" && acceptedForecastReview(tw);
  return check ? {rel: check.direct_relevance, direction: check.direct_direction, act: check.direct_act_weight}
    : {rel: tw.rel, direction: tw.direction, act: tw.act_weight ?? (["own_forecast","primary_evidence"].includes(tw.act) ? 1 : 0)};
}

function evidenceReason(tw, params) {
  if (params.evidenceMode === "direct" && tw.forecast_review?.side && !acceptedForecastReview(tw)) return "unverified forecast review";
  return params.evidenceMode === "direct" ? tw.direct_exclusion : tw.evidence_exclusion;
}

function standaloneContext(tw, params) {
  return params.evidenceMode === "direct" ? (tw.direct_standalone_context ?? tw.standalone_context) : tw.standalone_context;
}

function contextReason(tw, params) {
  if (tw.context_tier === 1 || params.tierMode === "all") return null;
  if (tw.missing_quote) return "quote unavailable";
  if (!standaloneContext(tw, params)) return "unresolved context";
  return params.tierMode === "tier1" ? "full context required" : null;
}

function aggregateJS(tweets, tMs, params) {
  const cutoff = tMs - 3600 * 1000;
  const seenCluster = new Set();
  const usedIds = new Set();
  const byAuthor = new Map();
  let used = 0, eligible = 0, echoes = 0;

  for (const tw of tweets) {
    const twMs = Date.parse(tw.created_at);
    if (twMs > cutoff) continue;
    if (contextReason(tw, params)) continue;
    const active = activeForecast(tw, params);
    if (evidenceReason(tw, params) || active.rel < params.minRel) continue;
    eligible++;
    if (tw.is_echo) echoes++;
    if (params.echoMode === "noecho" && tw.is_echo) continue;
    if (params.echoMode === "echo" && !tw.is_echo) continue;
    const actW = active.act;
    const cond = tw.cond != null ? tw.cond : 0.0;
    const ev = active.rel * actW * (1 - 0.5 * cond);
    const cid = tw.copy_cluster_id || tw.tweet_id;
    if (ev <= 0 || seenCluster.has(cid)) continue;
    const ageDays = (tMs - twMs) / 86400000;
    const w = ev * Math.pow(2, -ageDays / params.halfLifeDays);
    if (w <= 0) continue;
    seenCluster.add(cid);
    usedIds.add(tw.tweet_id);
    const acct = tw.account_id || tw.tweet_id;
    if (!byAuthor.has(acct)) byAuthor.set(acct, { W: 0, num: 0 });
    const rec = byAuthor.get(acct);
    rec.W += w;
    rec.num += w * active.direction;
    used++;
  }

  let A = 0, B = 0;
  const caps = [];
  for (const rec of byAuthor.values()) {
    const X = rec.num / rec.W;
    const cap = Math.min(1.0, rec.W);
    caps.push(cap);
    if (X > 0) A += cap * X;
    else B += cap * (-X);
  }
  const pi = 0.5;
  const q = (A + B) > 0 ? (params.k0 * pi + A) / (params.k0 + A + B) : pi;
  let neff = 0;
  if (caps.length) {
    const largest = Math.max(...caps);
    const normalized = caps.map(w => w / largest);
    const s1 = normalized.reduce((a, b) => a + b, 0);
    const s2 = normalized.reduce((a, b) => a + b * b, 0);
    neff = s2 > 0 ? (s1 * s1) / s2 : 0;
  }
  return {
    p: q,
    nAuthors: caps.length,
    nEff: neff,
    nUsed: used,
    usedIds,
    priorShare: params.k0 / (params.k0 + A + B),
    yesMass: A, noMass: B,
    echoShare: eligible > 0 ? echoes / eligible : 0,
  };
}

// Strict causal as-of price for a single venue curve (returns null before venue opens!)
const chartPriceCache = new WeakMap();
function chartPrices(claim, venue) {
  if (!chartPriceCache.has(venue)) {
    const byTime = new Map(venue.curve.map(pt => [Date.parse(pt.t), pt]));
    for (const cp of claim.checkpoints) {
      const price = cp.venue_p[venue.platform];
      if (price != null) byTime.set(Date.parse(cp.t), {t:cp.t, p:price});
    }
    chartPriceCache.set(venue, [...byTime.values()].sort((a,b) => Date.parse(a.t) - Date.parse(b.t)));
  }
  return chartPriceCache.get(venue);
}

function asOfVenueJS(curve, tMs) {
  if (!curve || !curve.length) return null;
  let best = null;
  for (const pt of curve) {
    const ptMs = Date.parse(pt.t);
    if (ptMs <= tMs) best = pt;
    else break;
  }
  return best ? best.p : null;
}

function consensusMarketAt(claim, tMs) {
  const vals = [];
  let anchorFallback = null;
  for (const v of claim.venues) {
    const p = asOfVenueJS(chartPrices(claim, v), tMs);
    if (p != null && v.grade === "anchor") anchorFallback = p;
    if (p != null && v.is_exact && v.outcome_consistent) vals.push(p);
  }
  if (vals.length) return vals.reduce((a, b) => a + b, 0) / vals.length;
  if (anchorFallback != null) return anchorFallback;
  return null;
}

function evalClaimHeadline(claim) {
  const hMs = Date.parse(claim.headline.t);
  const pMkt = claim.headline.p_market;
  const sig = aggregateJS(claim.tweets, hMs, PARAMS);
  const bMkt = claim.accuracy_eligible === false ? null : Math.pow(pMkt - claim.y, 2);
  const bTw = claim.accuracy_eligible === false ? null : Math.pow(sig.p - claim.y, 2);
  return {
    pMkt,
    venueP: claim.headline.venue_p || {},
    pTw: sig.p,
    nAuthors: sig.nAuthors,
    nEff: sig.nEff,
    nUsed: sig.nUsed,
    echoShare: sig.echoShare,
    bMkt,
    bTw,
    bDiff: bMkt === null ? null : bMkt - bTw,
  };
}

function matchesSearch(c, q) {
  if (!q) return true;
  if (c.title.toLowerCase().includes(q)) return true;
  if ((c.domain_label || c.domain).toLowerCase().includes(q)) return true;
  if (c.platforms.some(p => p.includes(q))) return true;
  if (c.venues.some(v => v.question.toLowerCase().includes(q))) return true;
  return false;
}

function matchesPlat(c, plat) {
  if (plat === "all") return true;
  if (plat === "multi") return c.n_venues >= 2;
  return c.platforms.includes(plat);
}

function matchesCohort(c) {
  return filterCohort === "all" || c.study_cohort === filterCohort;
}

function matchesDom(c, dom) {
  if (dom === "all") return true;
  return c.domain === dom;
}

function visibleClaims() {
  return CLAIMS.filter(c => matchesCohort(c) && matchesPlat(c, filterPlat) && matchesDom(c, filterDom) && matchesSearch(c, searchQ));
}

function renderRailLegend() {
  const el = document.getElementById("rail-legend");
  el.innerHTML = ["polymarket", "kalshi", "manifold", "twitter"].map(k =>
    `<span class="legend-item">${inlineGlyph(k, 10)}<span>${PLAT[k].short}</span></span>`
  ).join("");
}

function renderFilterBars() {
  const baseForDom = CLAIMS.filter(c => matchesCohort(c) && matchesPlat(c, filterPlat) && matchesSearch(c, searchQ));
  const domEl = document.getElementById("dom-segs");
  const domButtons = [
    { key: "all", label: "All", count: baseForDom.length },
    ...SEVEN_DOMAINS.map(d => ({
      key: d.key,
      label: d.label,
      count: baseForDom.filter(c => c.domain === d.key).length,
    })),
  ];
  domEl.innerHTML = domButtons.map(b => `
    <button class="seg ${filterDom === b.key ? 'active' : ''}" data-dom="${esc(b.key)}" data-testid="filter-dom-${esc(b.key)}">
      <span>${esc(b.label)}</span><span class="cnt">${b.count}</span>
    </button>
  `).join("");
  domEl.querySelectorAll(".seg").forEach(btn => {
    btn.addEventListener("click", () => {
      filterDom = btn.dataset.dom;
      renderFilterBars();
      renderClaimList();
      renderInspector();
      renderAccuracyBreakdown(visibleClaims());
    });
  });

  const baseForPlat = CLAIMS.filter(c => matchesCohort(c) && matchesDom(c, filterDom) && matchesSearch(c, searchQ));
  const platEl = document.getElementById("plat-segs");
  const platButtons = [
    { key: "all", label: "All", count: baseForPlat.length, glyph: "" },
    { key: "multi", label: "2+ Markets", count: baseForPlat.filter(c => c.n_venues >= 2).length, glyph: "" },
    { key: "polymarket", label: "Polymarket", count: baseForPlat.filter(c => c.platforms.includes("polymarket")).length, glyph: inlineGlyph("polymarket", 9) },
    { key: "kalshi", label: "Kalshi", count: baseForPlat.filter(c => c.platforms.includes("kalshi")).length, glyph: inlineGlyph("kalshi", 9) },
    { key: "manifold", label: "Manifold", count: baseForPlat.filter(c => c.platforms.includes("manifold")).length, glyph: inlineGlyph("manifold", 9) },
  ];
  platEl.innerHTML = platButtons.map(b => `
    <button class="seg ${filterPlat === b.key ? 'active' : ''}" data-plat="${esc(b.key)}" data-testid="filter-plat-${esc(b.key)}">
      ${b.glyph}<span>${esc(b.label)}</span><span class="cnt">${b.count}</span>
    </button>
  `).join("");
  platEl.querySelectorAll(".seg").forEach(btn => {
    btn.addEventListener("click", () => {
      filterPlat = btn.dataset.plat;
      renderFilterBars();
      renderClaimList();
      renderInspector();
      renderAccuracyBreakdown(visibleClaims());
    });
  });
}

function renderTangleBar() {
  const evals = CLAIMS.map(c => ({ c, e: evalClaimHeadline(c) }));
  const eligible = evals.filter(x => x.c.accuracy_eligible !== false);
  const avgMkt = eligible.reduce((a, x) => a + x.e.bMkt, 0) / Math.max(1, eligible.length);
  const avgTw = eligible.reduce((a, x) => a + x.e.bTw, 0) / Math.max(1, eligible.length);
  const covered = evals.filter(x => x.e.nUsed > 0);
  const moved = covered.filter(x => Math.abs(x.e.pTw - 0.5) >= 0.05).length;
  const eligibleCovered = eligible.filter(x => x.e.nUsed > 0);
  const limited = eligibleCovered.length ? ` On the ${eligibleCovered.length} eligible questions with contributing posts, the market and archive errors were ${(eligibleCovered.reduce((n,x) => n+x.e.bMkt,0)/eligibleCovered.length).toFixed(3)} and ${(eligibleCovered.reduce((n,x) => n+x.e.bTw,0)/eligibleCovered.length).toFixed(3)}.` : "";
  const overview = document.getElementById("tangle-summary");
  const wasOpen = overview.querySelector("details")?.open;
  const cells = evals.map((x,i) => `<span class="${i < covered.length ? "counted" : ""}"></span>`).join("");
  overview.innerHTML = `<div class="coverage-overview">
    <div><strong>Forecast coverage at the headline</strong><div class="coverage-track" aria-hidden="true">${cells}</div>
    <div class="coverage-labels"><span>${covered.length} with posts</span><span>${CLAIMS.length - covered.length} prior only</span></div></div>
    <div class="coverage-description">${moved} of ${CLAIMS.length} estimates moved at least five points from 50%.
      <details ${wasOpen ? "open" : ""}><summary>Compare forecast errors</summary><p>Across ${eligible.length} eligible questions including the fallback, average Brier error was ${avgMkt.toFixed(3)} for markets and ${avgTw.toFixed(3)} for the archive.${limited}</p></details>
    </div></div>`;

  for (const [id, value, label] of [
    ["k0", PARAMS.k0, PARAMS.k0.toFixed(1)],
    ["hl", PARAMS.halfLifeDays, PARAMS.halfLifeDays + "d"],
    ["rel", PARAMS.minRel, Math.round(PARAMS.minRel * 100) + "%"],
  ]) {
    document.getElementById("sl-" + id).value = value;
    document.getElementById("val-" + id).value = label;
  }

  document.querySelectorAll("[data-policy]").forEach(btn => {
    const active = btn.dataset.policy === PARAMS.evidenceMode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("t-tier").value = PARAMS.tierMode;

  const echoBtn = document.getElementById("t-echo");
  echoBtn.textContent = PARAMS.echoMode === "noecho" ? "Exclude possible market echoes"
    : PARAMS.echoMode === "all" ? "Include possible market echoes" : "Possible market echoes only";
  echoBtn.classList.toggle("active", PARAMS.echoMode !== "noecho");

  const isFrozen = PARAMS.k0 === 5.0 && PARAMS.halfLifeDays === (S.explorer_half_life_days ?? 30) && PARAMS.tierMode === "standalone" && PARAMS.echoMode === "noecho" && PARAMS.minRel === 0.5;
  const isMod = PARAMS.k0 === 1.0 && PARAMS.halfLifeDays === 30 && PARAMS.tierMode === "standalone";
  const isRaw = PARAMS.k0 === 0.2 && PARAMS.halfLifeDays === 45 && PARAMS.tierMode === "all";
  document.getElementById("pre-frozen").classList.toggle("active", isFrozen);
  document.getElementById("pre-moderate").classList.toggle("active", isMod);
  document.getElementById("pre-raw").classList.toggle("active", isRaw);
}

// Keep controls mounted throughout pointer and keyboard interaction.
document.getElementById("sl-k0").addEventListener("input", (e) => { PARAMS.k0 = parseFloat(e.target.value); updateAll(); });
document.getElementById("sl-hl").addEventListener("input", (e) => { PARAMS.halfLifeDays = parseInt(e.target.value, 10); updateAll(); });
document.querySelectorAll("[data-policy]").forEach(btn => {
  btn.addEventListener("click", () => { PARAMS.evidenceMode = btn.dataset.policy; updateAll(); });
});
document.getElementById("sl-rel").addEventListener("input", (e) => { PARAMS.minRel = parseFloat(e.target.value); updateAll(); });
document.getElementById("t-tier").addEventListener("change", e => {
  PARAMS.tierMode = e.target.value;
  updateAll();
});
document.getElementById("t-echo").addEventListener("click", () => {
  const seq = ["noecho", "all", "echo"];
  PARAMS.echoMode = seq[(seq.indexOf(PARAMS.echoMode) + 1) % seq.length];
  updateAll();
});
document.getElementById("pre-frozen").addEventListener("click", () => {
  PARAMS.k0 = 5.0; PARAMS.halfLifeDays = S.explorer_half_life_days ?? 30; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "standalone"; PARAMS.minRel = 0.5;
  updateAll();
});
document.getElementById("pre-moderate").addEventListener("click", () => {
  PARAMS.k0 = 1.0; PARAMS.halfLifeDays = 30; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "standalone"; PARAMS.minRel = 0.5;
  updateAll();
});
document.getElementById("pre-raw").addEventListener("click", () => {
  PARAMS.k0 = 0.2; PARAMS.halfLifeDays = 45; PARAMS.echoMode = "noecho"; PARAMS.tierMode = "all"; PARAMS.minRel = 0.5;
  updateAll();
});

function slopeStripSVG(claim, ev) {
  const W = 408, H = 20, pad = 7, midY = 10;
  const x = (p) => pad + p * (W - 2 * pad);
  const xm = x(ev.pMkt), xt = x(ev.pTw), xy = x(claim.y);
  const gapColor = "#9faaa5";

  // Plot every matched venue's distinct geometric marker simultaneously on 0%..100%
  const venueMarkers = claim.venues.map(v => {
    const vp = ev.venueP[v.platform];
    if (vp == null) return "";
    return markerSVGElement(v.platform, x(vp), midY, 4.1, !v.is_exact, "#F8F6F1");
  }).join("");

  const twFill = ev.nAuthors > 0 ? "#0F5C54" : "#9E978B";
  const d = 4.5;
  const twPts = `${xt.toFixed(1)},${(midY - d).toFixed(1)} ${(xt + d).toFixed(1)},${midY} ${xt.toFixed(1)},${(midY + d).toFixed(1)} ${(xt - d).toFixed(1)},${midY}`;

  return `
    <svg class="slope-strip" viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <line x1="${pad}" x2="${W - pad}" y1="${midY}" y2="${midY}" stroke="#DDD7CB" stroke-width="1.5" />
      <line x1="${x(0.5)}" x2="${x(0.5)}" y1="5.5" y2="14.5" stroke="#C5BEB0" stroke-width="1" />
      <line x1="${xy}" x2="${xy}" y1="2.5" y2="17.5" stroke="${claim.y === 1 ? '#157347' : '#B42318'}" stroke-width="2.5" />
      <line x1="${xm}" x2="${xt}" y1="${midY}" y2="${midY}" stroke="${gapColor}" stroke-width="2" opacity="${ev.nUsed ? 0.7 : 0}" />
      ${venueMarkers}
      <polygon points="${twPts}" fill="${twFill}" stroke="#F8F6F1" stroke-width="1.1" />
    </svg>
  `;
}

function venueChainHTML(venues, compact=false) {
  return venues.map((v, i) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const name = compact ? meta.label : meta.label;
    const suffix = v.grade === "B_shifted" ? "*" : (v.grade === "A_invertible" ? " (inv)" : "");
    const sep = i > 0 ? `<span class="venue-plus">+</span>` : "";
    return `${sep}<span style="color:${meta.color};font-weight:500">${inlineGlyph(v.platform, 9, !v.is_exact)} ${esc(name)}${suffix}</span>`;
  }).join("");
}

function renderClaimList() {
  const list = document.getElementById("claim-list");
  const arr = visibleClaims();
  if (!arr.length) {
    list.innerHTML = `<p style="color:var(--ink-3);padding:1rem .5rem;font-size:.85rem">No canonical claims match this filter.</p>`;
    return;
  }
  if (!arr.some(c => c.id === selectedId)) {
    selectedId = arr[0].id;
    tweetFilter = "available";
    hoveredTweetId = null;
    scrubTs = null;
  }
  list.innerHTML = arr.map(c => {
    const e = evalClaimHeadline(c);
    const dCls = e.nAuthors ? "" : "flat";
    const dStr = e.nAuthors ? e.nUsed + (e.nUsed === 1 ? " post" : " posts") : "Prior only";
    return `
      <button class="claim-row ${c.id === selectedId ? 'selected' : ''}" data-claim-id="${esc(c.id)}">
        <div class="claim-row-top">
          <span class="claim-q">${esc(cleanTitle(c.title))}</span>
          <span class="claim-delta ${dCls}" title="Market error ${fmt(e.bMkt, 3)} vs Twitter error ${fmt(e.bTw, 3)}">${dStr}</span>
        </div>
        <div class="claim-meta-line">
          <span class="venue-chain">${venueChainHTML(c.venues, true)}</span>
          <span><span class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</span>${c.is_clean_post_cutoff ? ' · <span class="clean-flag">clean ≥Oct 14</span>' : ''}</span>
        </div>
        <div class="claim-odds">Market ${pct(e.pMkt)} · ${e.nUsed ? "Archive " + esc(archivePct(e.pTw)) : "Prior 50%"}</div>
        ${slopeStripSVG(c, e)}
      </button>
    `;
  }).join("");

  list.querySelectorAll(".claim-row").forEach(btn => {
    btn.addEventListener("click", () => {
      selectedId = btn.dataset.claimId;
      document.querySelector(".index-rail").classList.remove("expanded");
      document.getElementById("browse-questions").setAttribute("aria-expanded", "false");
      const url = new URL(location.href);
      url.searchParams.set("claim", selectedId);
      history.replaceState(null, "", url);
      scrubTs = null;
      hoveredTweetId = null;
      tweetFilter = "available";
      renderClaimList();
      renderInspector();
    });
  });
}

function buildDynamicCurve(claim) {
  const tMin = Date.parse(claim.retrieval?.bins[0]?.start || claim.open_ts);
  const tMax = Date.parse(claim.t_star);
  const grid = [];
  const N = 32;
  const times = new Set(claim.checkpoints.map(cp => Date.parse(cp.t)));
  for (let i = 0; i <= N; i++) times.add(tMin + (i / N) * (tMax - tMin));
  for (const tw of claim.tweets) {
    if (evidenceReason(tw, PARAMS)) continue;
    const eligible = Date.parse(tw.created_at) + 3600000;
    if (eligible > tMin && eligible <= tMax) { times.add(eligible - 1); times.add(eligible); }
  }
  for (const tMs of [...times].sort((a,b) => a-b)) {
    const sig = aggregateJS(claim.tweets, tMs, PARAMS);
    grid.push({ tMs, pTw: sig.p, nAuthors: sig.nAuthors, nEff: sig.nEff });
  }
  return { tMin, tMax, grid };
}

function tweetExclusionReason(tw, cursorMs) {
  const twMs = Date.parse(tw.created_at);
  if (twMs > cursorMs - 3600 * 1000) return "after t − 1h";
  const context = contextReason(tw, PARAMS);
  if (context) return context;
  if (evidenceReason(tw, PARAMS)) return evidenceReason(tw, PARAMS);
  if (activeForecast(tw).rel < PARAMS.minRel) return "below rel floor";
  if (PARAMS.echoMode === "noecho" && tw.is_echo) return "market echo";
  if (PARAMS.echoMode === "echo" && !tw.is_echo) return "non-echo";
  const actW = activeForecast(tw).act;
  if (actW <= 0) return tw.act.replace(/_/g, " ");
  const ageDays = (cursorMs - twMs) / 86400000;
  const weight = activeForecast(tw).rel * actW * (1 - 0.5 * (tw.cond || 0)) * Math.pow(2, -ageDays / PARAMS.halfLifeDays);
  if (weight === 0) return "negligible weight";
  return null;
}

function layoutEndLabels(items, yTop, yBot, minGap=14) {
  const sorted = items.map(it => ({ ...it, yAdj: Math.max(yTop, Math.min(yBot, it.yRaw)) }))
    .sort((a, b) => a.yRaw - b.yRaw);
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i].yAdj < sorted[i - 1].yAdj + minGap) {
      sorted[i].yAdj = sorted[i - 1].yAdj + minGap;
    }
  }
  if (sorted.length && sorted[sorted.length - 1].yAdj > yBot) {
    sorted[sorted.length - 1].yAdj = yBot;
    for (let i = sorted.length - 2; i >= 0; i--) {
      if (sorted[i].yAdj > sorted[i + 1].yAdj - minGap) {
        sorted[i].yAdj = sorted[i + 1].yAdj - minGap;
      }
    }
  }
  if (sorted.length && sorted[0].yAdj < yTop) {
    sorted[0].yAdj = yTop;
    for (let i = 1; i < sorted.length; i++) {
      if (sorted[i].yAdj < sorted[i - 1].yAdj + minGap) {
        sorted[i].yAdj = sorted[i - 1].yAdj + minGap;
      }
    }
  }
  return sorted;
}

function venuePathSVG(curve, tMin, tMax, xOf, yProb) {
  const pts = [];
  let prevBefore = null;
  for (const pt of curve) {
    const ms = Date.parse(pt.t);
    if (ms < tMin) {
      prevBefore = pt;
    } else if (ms <= tMax) {
      if (pts.length === 0 && prevBefore) {
        pts.push({ ms: tMin, p: prevBefore.p });
      }
      pts.push({ ms, p: pt.p });
    }
  }
  if (!pts.length && prevBefore) {
    pts.push({ ms: tMin, p: prevBefore.p }, { ms: tMax, p: prevBefore.p });
  }
  if (!pts.length) return { d: "", endP: null, endMs: null };
  const d = pts.map((pt, i) => i ? `H${xOf(pt.ms).toFixed(1)}V${yProb(pt.p).toFixed(1)}` : `M${xOf(pt.ms).toFixed(1)},${yProb(pt.p).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  return { d, endP: last.p, endMs: last.ms };
}

function renderInspector() {
  const el = document.getElementById("claim-detail");
  const prevStream = el.querySelector("#tweet-stream");
  const previousScroll = prevStream?.scrollTop || 0;
  const c = visibleClaims().find(x => x.id === selectedId);
  if (!c) { el.innerHTML = "<p>No claim matches these filters.</p>"; return; }

  const { tMin, tMax, grid } = buildDynamicCurve(c);
  const firstEvidence = grid.find(point => point.nAuthors > 0)?.tMs;
  if (scrubTs == null || scrubTs < tMin || scrubTs > tMax) {
    scrubTs = Date.parse(c.headline.t);
  }
  const named = c.checkpoints.find(cp => Date.parse(cp.t) === scrubTs);
  const pConsAt = named ? named.p_market : consensusMarketAt(c, scrubTs);
  const sigAt = aggregateJS(c.tweets, scrubTs, PARAMS);
  const reasonAt = tw => tweetExclusionReason(tw, scrubTs) || (sigAt.usedIds.has(tw.tweet_id) ? null : "duplicate evidence");
  const cutoffMs = scrubTs - 3600000;
  const cutoffUTC = new Date(cutoffMs).toISOString().replace("T", " ").slice(0, 16) + " UTC";
  const availableAt = tw => Date.parse(tw.created_at) <= cutoffMs;
  const aboveModelFloor = tw => activeForecast(tw).rel >= PARAMS.minRel && availableAt(tw);
  const passesModel = tw => aboveModelFloor(tw) && !evidenceReason(tw, PARAMS);
  const bTwAt = c.accuracy_eligible === false ? null : Math.pow(sigAt.p - c.y, 2);
  const daysLeft = ((tMax - scrubTs) / 86400000).toFixed(1);
  const curDate = new Date(scrubTs).toISOString().slice(0, 10);

  // Per-venue live probabilities and Brier scores at scrubbed t
  const liveVenues = c.venues.map(v => {
    const pAt = named ? named.venue_p[v.platform] : asOfVenueJS(chartPrices(c, v), scrubTs);
    const bAt = c.accuracy_eligible !== false && pAt != null ? Math.pow(pAt - v.y, 2) : null;
    const bDeltaVsTw = bAt != null ? (bAt - bTwAt) : null;
    return { v, pAt, bAt, bDeltaVsTw };
  });

  // Shared SVG geometry: probability panel + stance rug
  const narrow = el.clientWidth < 560;
  const W = Math.max(300, Math.min(824, el.clientWidth)), H = 340;
  const PL = narrow ? 33 : 46, PR = narrow ? 96 : 136, PT = 18, P_SPLIT = 212, RUG_TOP = 232, RUG_BOT = 301;
  const spanMs = Math.max(tMax - tMin, 86400000);
  const xOf = (ms) => PL + ((ms - tMin) / spanMs) * (W - PL - PR);
  const yProb = (p) => PT + (1 - p) * (P_SPLIT - PT);
  const yStance = (d) => RUG_TOP + ((1 - d) / 2) * (RUG_BOT - RUG_TOP);
  activeTimelineGeom = { W, PL, PR, tMin, tMax, spanMs };

  function archivePath(include, probability) {
    let drawing = false;
    return grid.map(g => {
      if (!include(g)) { drawing = false; return ""; }
      const command = drawing ? "L" : "M";
      drawing = true;
      return command + xOf(g.tMs).toFixed(1) + "," + yProb(probability(g)).toFixed(1);
    }).join(" ");
  }
  const twPath = archivePath(g => g.nAuthors > 0, g => g.pTw);
  const priorPath = archivePath(g => g.nAuthors === 0, () => 0.5);

  const endLabelInputs = [];
  const venueCurvesSVG = c.venues.map(v => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const res = venuePathSVG(chartPrices(c, v), tMin, tMax, xOf, yProb);
    if (!res.d) return "";
    const isShifted = !v.is_exact;
    if (res.endP != null) {
      endLabelInputs.push({
        key: v.platform,
        label: `${meta.label}${isShifted ? "*" : ""} ${pct0(res.endP)}`,
        color: meta.color,
        yRaw: yProb(res.endP),
        xEnd: xOf(res.endMs),
        italic: isShifted,
      });
    }
    return `<path d="${res.d}" fill="none" stroke="${meta.color}" stroke-width="${isShifted ? 1.85 : 2.2}" ${isShifted ? 'stroke-dasharray="2.5 3.5" opacity="0.86"' : ""} />`;
  }).join("");

  const twEndP = grid[grid.length - 1].pTw;
  endLabelInputs.push({
    key: "twitter",
    label: grid.at(-1).nAuthors ? `Archive ${archivePct(twEndP)}` : "Prior only · 50%",
    color: grid.at(-1).nAuthors ? PLAT.twitter.color : "#635E55",
    yRaw: yProb(twEndP),
    xEnd: W - PR,
    italic: false,
  });

  const placedLabels = layoutEndLabels(endLabelInputs, PT + 6, P_SPLIT - 4, 17);
  const endLabelsSVG = placedLabels.map(lb => {
    const leader = Math.abs(lb.yAdj - lb.yRaw) > 3
      ? `<path d="M${(W - PR + 2).toFixed(1)},${lb.yRaw.toFixed(1)} L${(W - PR + 8).toFixed(1)},${lb.yAdj.toFixed(1)}" fill="none" stroke="#C5BEB0" stroke-width="0.9" />`
      : "";
    return `${leader}<text x="${W - PR + 11}" y="${(lb.yAdj + 3.5).toFixed(1)}" font-size="10.8" font-weight="600" ${lb.italic ? 'font-style="italic"' : ""} fill="${lb.color}">${esc(lb.label)}</text>`;
  }).join("");

  const cx = xOf(scrubTs);
  const yt = yProb(sigAt.p);
  const cursorMarkersSVG = liveVenues.map(({ v, pAt }) => {
    if (pAt == null) return "";
    return markerSVGElement(v.platform, cx, yProb(pAt), 4.4, !v.is_exact, "#F8F6F1");
  }).join("") + (sigAt.nUsed ? markerSVGElement("twitter", cx, yt, 4.8, false, "#F8F6F1") : "");

  const probGrid = [0, 0.25, 0.5, 0.75, 1.0].map(v => `
    <line x1="${PL}" x2="${W - PR}" y1="${yProb(v)}" y2="${yProb(v)}" stroke="${v === 0.5 ? '#C5BEB0' : '#EAE4D8'}" stroke-dasharray="${v === 0.5 ? '3 3' : ''}" />
    <text x="${PL - 8}" y="${yProb(v) + 3.5}" text-anchor="end" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${Math.round(v * 100)}%</text>
  `).join("");

  const tweetDots = c.tweets.map(tw => {
    const ms = Date.parse(tw.created_at);
    if (ms < tMin || ms > tMax) return "";
    const tx = xOf(ms), ty = yStance(activeForecast(tw).direction), midY = yStance(0);
    const excl = reasonAt(tw);
    const isHl = tw.tweet_id === hoveredTweetId;
    if (excl) return `<circle class="tweet-dot" data-tid="${esc(tw.tweet_id)}" cx="${tx.toFixed(1)}" cy="${RUG_BOT + 8}" r="${isHl ? 4 : 2.3}" fill="#847d72"><title>${esc(tw.created_at.slice(0,10) + " · " + excl)}</title></circle>`;
    const strokeCol = tw.is_echo ? "#B45309" : (activeForecast(tw).direction >= 0 ? "#157347" : "#B42318");
    const fillCol = tw.is_echo ? "#F8F6F1" : strokeCol;
    const opacity = isHl ? 1 : 0.86;
    return `
      <line x1="${tx.toFixed(1)}" x2="${tx.toFixed(1)}" y1="${midY.toFixed(1)}" y2="${ty.toFixed(1)}" stroke="${strokeCol}" stroke-width="${isHl ? 2.2 : 1.1}" opacity="${opacity * 0.7}" />
      <circle class="tweet-dot" data-tid="${esc(tw.tweet_id)}" cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="${isHl ? 5.8 : 3.6}" fill="${fillCol}" stroke="${strokeCol}" stroke-width="${tw.is_echo ? 1.8 : 1}" opacity="${opacity}">
        <title>${tw.created_at.slice(0,10)} · dir ${signed(activeForecast(tw).direction,2)} · rel ${pct(activeForecast(tw).rel)} · ${tw.act}${excl ? ' ['+excl+']' : ''}&#10;${esc(tw.text.slice(0,140))}</title>
      </circle>
    `;
  }).join("");

  const d0 = new Date(tMin).toISOString().slice(0, 10);
  const dMid = new Date((tMin + tMax) / 2).toISOString().slice(0, 10);
  const d1 = new Date(tMax).toISOString().slice(0, 10);

  // Scrub readout: live probabilities & Brier for EVERY matched venue + Twitter
  const scrubVenueItems = liveVenues.map(({ v, pAt, bAt }) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    return `<span class="scrub-item" style="color:${meta.color}">${inlineGlyph(v.platform, 9, !v.is_exact)}${esc(meta.short)} ${pct(pAt)} <span class="scrub-brier">(B ${fmt(bAt, 3)})</span></span>`;
  }).join("");

  // Cross-venue comparison table rows
  const hasShifted = c.venues.some(v => !v.is_exact);
  const gradeLabelClean = (v) => v.grade === "anchor" ? "Primary"
    : v.grade === "A_exact" ? "Exact"
    : v.grade === "A_invertible" ? "Inverted"
    : "Related*";
  const cvRowsHTML = liveVenues.map(({ v, pAt, bAt, bDeltaVsTw }) => {
    const meta = PLAT[v.platform] || PLAT.polymarket;
    const gradeCls = v.grade === "B_shifted" ? "shifted" : v.grade === "A_invertible" ? "inverted" : v.grade === "A_exact" ? "exact" : "";
    const dColor = bDeltaVsTw == null ? "" : bDeltaVsTw > 0.005 ? "color:var(--yes);font-weight:700" : bDeltaVsTw < -0.005 ? "color:var(--no);font-weight:700" : "";
    const qNotes = [];
    if (v.polarity === -1) qNotes.push("probabilities inverted to match canonical YES");
    if (!v.outcome_consistent) qNotes.push(`settled ${v.outcome} (different cutoff/rules from primary)`);
    const dText = bDeltaVsTw == null ? "—"
      : bDeltaVsTw > 0.005 ? `Twitter by ${bDeltaVsTw.toFixed(2)}`
      : bDeltaVsTw < -0.005 ? `${meta.short} by ${Math.abs(bDeltaVsTw).toFixed(2)}`
      : "Tied";
    return `
      <tr>
        <td><span class="cv-venue-cell" style="color:${meta.color}">${inlineGlyph(v.platform, 10, !v.is_exact)}${esc(meta.label)}</span></td>
        <td class="cv-q-cell">${esc(v.question)}${qNotes.length ? `<span class="cv-q-note">${esc(qNotes.join(" · "))}</span>` : ""}</td>
        <td><span class="grade-tag ${gradeCls}">${esc(gradeLabelClean(v))}</span></td>
        <td class="num">${(v.settlement_ts || v.resolution_ts || "—").slice(0, 10)} <span class="${v.outcome === 'YES' ? 'out-yes' : 'out-no'}">${v.outcome}</span></td>
        <td class="num">${esc(formatVolume(v))}</td>
        <td class="num" style="color:${meta.color};font-weight:600">${pct(pAt)}</td>
        <td class="num">${fmt(bAt, 3)}</td>
        <td class="num" style="${dColor}">${dText}</td>
      </tr>
    `;
  }).join("");

  const twRefRowHTML = `
    <tr class="tw-ref-row">
      <td><span class="cv-venue-cell" style="color:var(--twitter)">${inlineGlyph("twitter", 10)}Twitter (CA)</span></td>
      <td class="cv-q-cell">Community Archive pooled stance (${sigAt.nAuthors} ${sigAt.nAuthors === 1 ? "person" : "people"})</td>
      <td><span class="grade-tag">${sigAt.nUsed ? "Tweets" : "Prior only"}</span></td>
      <td class="num">${(c.settlement_ts || c.resolution_ts).slice(0, 10)} <span class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</span></td>
      <td class="num">${sigAt.nUsed} tweets</td>
      <td class="num" style="color:var(--twitter);font-weight:600">${esc(archivePct(sigAt.p))}</td>
      <td class="num">${fmt(bTwAt, 3)}</td>
      <td class="num">—</td>
    </tr>
  `;

  const available = c.tweets.filter(availableAt);
  const activePosts = available.filter(tw => sigAt.usedIds.has(tw.tweet_id));
  const activeCount = activePosts.length;
  const reviewed = activePosts.filter(tw => tw.headline_review);
  const overflowIds = new Set(c.retrieval?.directional_overflow_ids || []);
  const electionIds = new Set([...(c.retrieval?.election_ids || []), ...overflowIds]);
  const subjectIds = new Set(c.retrieval?.supplemental_ids || []);
  const adaptiveIds = new Set((c.retrieval?.bins || []).flatMap(bin => bin.adaptive_ids || []));
  const rowsByFilter = {
    available,
    exclusion_review: available.filter(tw => tw.exclusion_review),
    reviewed_outside: available.filter(tw => !sigAt.usedIds.has(tw.tweet_id) &&
      (tw.candidate_review || tw.headline_review)?.label === "author forecast"),
    directional: available.filter(tw => overflowIds.has(tw.tweet_id)),
    election: available.filter(tw => electionIds.has(tw.tweet_id)),
    subject: available.filter(tw => subjectIds.has(tw.tweet_id)),
    adaptive: available.filter(tw => adaptiveIds.has(tw.tweet_id)),
    active: activePosts,
    topic: available.filter(aboveModelFloor),
    model: available.filter(passesModel),
    missing: available.filter(tw => contextReason(tw, PARAMS) && passesModel(tw)
      && (PARAMS.echoMode === "all" || (PARAMS.echoMode === "echo") === Boolean(tw.is_echo))),
    yes: activePosts.filter(tw => activeForecast(tw).direction > 0),
    no: activePosts.filter(tw => activeForecast(tw).direction < 0),
    echo: available.filter(tw => tw.is_echo),
    snapshot: c.tweets,
  };
  const effFilter = tweetFilter;
  // Use the post's own visible words for browsing. No browsing preference changes the estimate.
  const query = c.retrieval?.query;
  const normalize = value => " " + value.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim() + " ";
  const mainGroups = query?.concepts?.slice(0, (query.named_model_mentions || query.subject_mentions) ? 2 : query.required_count);
  const branches = [mainGroups, query?.alternative_required]
    .filter(branch => branch?.length).map(branch => branch.map(group => group.map(normalize)));
  function browsingRank(tw) {
    const ownText = normalize(tw.text);
    const duration = /\b(?:\d+|one|two|three|four|five|six|several|few) (?:days?|weeks?|months?)\b/.test(ownText);
    const matches = group => group.some(term => ownText.includes(term))
      || (duration && group.includes(" next week "));
    const groupMatches = branches.map(branch => branch.filter(matches).length / branch.length);
    const ageDays = Math.max(0, (scrubTs - Date.parse(tw.created_at)) / 86400000);
    return {
      tw, available: availableAt(tw), contributing: sigAt.usedIds.has(tw.tweet_id),
      weight: activeForecast(tw).rel * activeForecast(tw).act * (1 - 0.5 * (tw.cond || 0)) * Math.pow(2, -ageDays / PARAMS.halfLifeDays),
      termMatch: Math.max(0, ...groupMatches), hasContext: tw.context_tier === 1,
    };
  }
  const stream = rowsByFilter[effFilter].map(browsingRank).sort((a, b) =>
    b.available - a.available || b.contributing - a.contributing
    || (a.contributing && b.weight - a.weight) || b.termMatch - a.termMatch
    || b.hasContext - a.hasContext || activeForecast(b.tw).rel - activeForecast(a.tw).rel
    || b.tw.created_at.localeCompare(a.tw.created_at)).map(entry => entry.tw);

  const mktNoun = c.n_exact >= 2 ? `The ${c.n_exact} exact-match markets` : (PLAT[c.anchor_platform]?.label || c.anchor_platform);
  const marketReading = pConsAt == null ? `No venue quote was available on ${curDate}.` : `${esc(mktNoun)} priced this at <strong>${pct(pConsAt)}</strong> on ${curDate}.`;
  const ages = activePosts.map(tw => (scrubTs - Date.parse(tw.created_at)) / 86400000);
  const ageText = ages.length ? (ages.length === 1 ? (ages[0] < 1 ? "less than a day old" : Math.round(ages[0]) + " days old")
    : Math.round(Math.min(...ages)) + "–" + Math.round(Math.max(...ages)) + " days old") : "";
  const mass = x => x === 0 ? "0" : x < 0.01 ? x.toPrecision(2) : x.toFixed(2);
  const priorPercent = priorPct(sigAt.priorShare);
  const verdictHtml = sigAt.nUsed
    ? `${marketReading} The archive estimate is <strong>${esc(archivePct(sigAt.p))}</strong> from ${sigAt.nUsed} ${sigAt.nUsed === 1 ? "post" : "posts"} (${ageText}). After ${PARAMS.halfLifeDays}-day decay and author caps, YES carries ${mass(sigAt.yesMass)} units of weight and NO ${mass(sigAt.noMass)}, against a prior weight of ${PARAMS.k0}. The prior supplies ${priorPercent} of the estimate.`
    : `${marketReading} <strong>Prior only · 50%.</strong> Zero posts contributed at this time under these settings. The dotted gray line marks periods without an archive forecast.`;

  const actLabel = (a) => ({
    own_forecast: "Forecast",
    primary_evidence: "Primary evidence",
    market_echo: "Market quote",
    commentary: "Commentary",
    joke_sarcasm: "Joke / sarcasm",
    other: "Unrelated / other",
  }[a] || a.replace(/_/g, " "));
  const exclLabel = (r) => ({
    "after t − 1h": "posted after the selected evidence cutoff",
    "unresolved context": "missing context needed to interpret this post",
    "quote unavailable": "quoted post unavailable",
    "full context required": "excluded by the full-context-only setting",
    "below rel floor": "below model relevance floor",
    "market echo": "flagged as a possible market echo",
    "non-echo": "outside the possible-echo subset",
    "contract basis different_outcome": "predicts a different measure, event, or deadline",
    "contract basis scenario": "describes a conditional or hypothetical scenario",
    "contract basis attribution": "attributes the forecast to another source",
    "contract basis unidentified": "the text does not identify the contract or side",
    "contract basis nonforecast": "the confirmation did not find a forecast",
    "duplicate evidence": "an earlier post in the same copy cluster already contributed",
    "negligible weight": "recency reduced this post’s weight to zero",
  }[r] || r);

  const availableCount = available.length;
  const stages = [["available", "Scored posts by the cutoff", availableCount],
    ["topic", "Meet model relevance floor", rowsByFilter.topic.length],
    ["model", "Pass model checks", rowsByFilter.model.length], ["active", "Contribute to score", activeCount]];
  const filterTabs = [
    ["available", "All scored by cutoff"], ["active", "Contributing"],
    ["topic", "Meet model relevance floor"], ["yes", "Contributing YES"], ["no", "Contributing NO"],
  ];
  if (rowsByFilter.adaptive.length || effFilter === "adaptive") filterTabs.push(["adaptive", "Added by adaptive search"]);
  if (rowsByFilter.election.length || effFilter === "election") filterTabs.push(["election", "Added by election search"]);
  if (rowsByFilter.directional.length || effFilter === "directional") filterTabs.push(["directional", "Additional directional matches"]);
  if (rowsByFilter.subject.length || effFilter === "subject") filterTabs.push(["subject", "Added by subject-name search"]);
  if (rowsByFilter.exclusion_review.length || effFilter === "exclusion_review") filterTabs.push(["exclusion_review", "Audited calls"]);
  if (rowsByFilter.reviewed_outside.length || effFilter === "reviewed_outside") filterTabs.push(["reviewed_outside", "Reviewed forecasts outside estimate"]);
  if (rowsByFilter.missing.length || effFilter === "missing") filterTabs.push(["missing", "Excluded for context"]);
  if (rowsByFilter.echo.length || effFilter === "echo") filterTabs.push(["echo", "Possible market echoes"]);
  if (c.tweets.length > availableCount || effFilter === "snapshot") filterTabs.push(["snapshot", "Full search window"]);
  const filterButtons = filterTabs.map(([key,label]) =>
    `<button type="button" class="seg ${effFilter === key ? 'active' : ''}" aria-pressed="${effFilter === key}" data-tf="${key}">${label} (${rowsByFilter[key].length})</button>`).join("");
  const flowRows = stages.map(([key,label,count]) => `<button type="button" class="flow-row" data-stage="${key}" aria-pressed="${effFilter === key}"><span>${label}</span><span class="flow-track"><span class="flow-fill" style="width:${100*count/Math.max(1,availableCount)}%"></span></span><span class="flow-number">${count}</span></button>`).join("");
  const streamHtml = stream.length ? stream.map(tw => {
    const postedUTC = new Date(tw.created_at).toISOString();
    const excl = reasonAt(tw);
    const applied = activeForecast(tw);
    const wPct = Math.abs(applied.direction) * 50;
    const left = applied.direction >= 0 ? 50 : 50 - wPct;
    const col = applied.direction >= 0 ? "var(--yes)" : "var(--no)";
    const tagParts = [
      "First pass · " + esc(actLabel(tw.act)),
      esc(tw.channel) + " retrieval",
      tw.context_tier === 1 ? "Context available" : standaloneContext(tw, PARAMS) ? "Self-contained reply" : "Missing context",
      `Model relevance: ${Math.round(tw.rel * 100)}%`,
    ];
    if (tw.context_withheld) tagParts.push("Scored context unavailable in the current public release");
    if (tw.has_media) tagParts.push("Text-only scoring of a media post");
    if (tw.missing_quote) tagParts.push("Quote unavailable");
    if (tw.missing_parent) tagParts.push("Parent unavailable");
    const contextCheck = tw.confirmation?.context;
    if (tw.context_tier === 2 && contextCheck) {
      const probability = tw.confirmation.context_probs?.[contextCheck];
      const decision = contextCheck === "self_contained" ? "Self-contained" : "Needs context";
      tagParts.push(esc(decision + " in whole-post check" + (probability == null ? "" : " · " + pct0(probability))));
    }
    const postReview = tw.candidate_review || tw.headline_review;
    const policyReview = tw.exclusion_review;
    const auditHtml = policyReview ? `<p class="tw-review"><strong>Default estimate audit · ${policyReview.expected_default ? "include" : "exclude"}</strong><br>${esc(policyReview.rationale)}</p>` : "";
    const conf = tw.confirmation;
    const basisLabels = {direct:"direct contract forecast", different_outcome:"different measure, event or date",
      scenario:"conditional scenario", attribution:"attributed to another source",
      unidentified:"unclear subject or side", nonforecast:"no forecast"};
    const oddsLabels = {external:"external odds or estimate", non_odds:"non-odds quantity", unclear:"no clear odds source"};
    let checks = '<p>No independent confirmation was recorded for this post.</p>';
    if (conf) {
      const choice = (key, labels, source = conf) => {
        const value = source[key];
        if (!value) return "";
        const probability = source[key + "_probs"]?.[value];
        return esc((labels[value] || value) + (probability == null ? "" : " (" + pct0(probability) + ")"));
      };
      const bits = [["Contract side", choice("position", {yes:"YES",no:"NO",insufficient:"insufficient"})],
        ["Author’s voice", choice("voice", {forecast:"own forecast",other:"other speech"})],
        ["Forecast basis", choice("basis", basisLabels)],
        ["Standalone text", choice("context", {self_contained:"self-contained",dependent:"needs context"})],
        ["Odds check", choice("odds_source", oddsLabels)]].filter(([,v]) => v);
      checks = "<p>" + bits.map(([k,v]) => k + " · " + v).join("<br>") + "</p>";
      if (conf.sentence_witness) {
        const witness = conf.sentence_witness;
        const side = choice("position", {yes:"YES", no:"NO", insufficient:"insufficient"}, witness);
        const context = choice("context", {self_contained:"self-contained", dependent:"needs context"}, witness);
        checks += "<p>Isolated sentence check · contract side " + side + ", text " + context + ".</p>";
        if (standaloneContext(tw, PARAMS)) tagParts.push("Self-contained reply confirmed from one sentence");
      }
      if (conf.context_limitation) checks += "<p>Missing context · " + esc(conf.context_limitation) + "</p>";
      if (conf.textual_limitation) checks += "<p>Text restriction · " + esc(conf.textual_limitation) + "</p>";
      if (conf.corroborating) checks += "<p>Additional ownership and side check · " +
        esc(conf.corroborating.position + " / " + conf.corroborating.voice) + "</p>";
      tagParts.push("Confirmation · " + esc(basisLabels[conf.basis] || conf.position));
      if (conf.clause_grounding) {
        const check = conf.clause_grounding;
        checks += "<p>Contract wording check · " + esc(check.veto || "passed") + "</p>";
      }
    }
    const requestKeys = [["First-pass request", tw.request_sha256], ["Confirmation request", conf?.request_sha256],
      ["Additional check request",conf?.corroborating?.request_sha256],
      ["Isolated sentence request",conf?.sentence_witness?.request_sha256],
      ["Attribution check",conf?.clause_grounding?.request_sha256],
      ["Remaining author text check",conf?.clause_grounding?.residual_request_sha256]].filter(([, key]) => key);
    if (tw.election_contest && tw.election_contest.mode !== "not_applicable") {
      const verdict = tw.election_contest.basis || tw.election_contest.checks?.assessment?.choice;
      if (verdict) checks += "<p>Electoral contest check · " + esc(verdict.replace(/_/g, " ")) + "</p>";
      for (const [name, result] of Object.entries(tw.election_contest.checks || {})) {
        if (result.request_sha256) requestKeys.push(["Contest " + name + " request", result.request_sha256]);
      }
      if (tw.election_contest.sentence_sha256) requestKeys.push(["Named forecast sentence", tw.election_contest.sentence_sha256]);
    }
    if (tw.forecast_review) {
      const review = tw.forecast_review;
      checks += review.side
        ? "<p>Direct forecast review · " + esc(review.basis) + " · " + esc(review.side.toUpperCase()) +
          ", directional weight " + signed(review.direct_direction, 2) + ", relevance weight " + pct0(review.direct_relevance) +
          ", authorship weight " + pct0(review.direct_act_weight) + ".</p>"
        : "<p>The additional forecast check abstained.</p>";
      if (review.side && review.basis === "continued candidacy before nomination")
        checks += "<p>The implied nomination call receives half directional weight. Model confidence describes the reading of the text.</p>";
      if (review.phase) checks += "<p>" + esc(review.phase.description) + ' <a target="_blank" rel="noopener" href="' +
        esc(review.phase.source) + '">Contemporaneous source</a> · available ' + esc(review.phase.available_utc.slice(0,10)) + " UTC.</p>";
      for (const [name, reading] of Object.entries(review.checks || {})) {
        checks += "<p>" + esc(name) + " · " + esc(reading.choice) + " (" + pct0(reading.probabilities[reading.choice]) + " model confidence)</p>";
        requestKeys.push(["Forecast review " + esc(name), reading.request_sha256]);
      }
      requestKeys.push(["Forecast review inputs", review.input_sha256]);
    }
    const decisionDetails = '<details class="tw-checks"><summary>Model checks and request IDs</summary>' +
      "<p>First pass · " + esc(actLabel(tw.act)) + ", relevance " + pct0(tw.rel) +
      ", stance " + signed(tw.direction, 2) + "</p>" + checks +
      requestKeys.map(([name,key]) => "<p>" + name + " · <code>" + esc(key) + "</code></p>").join("") + "</details>";
    if (tw.is_echo) tagParts.push(`<span class="echo-tag">Possible market echo · ${esc(tw.echo_tier)}</span>`);
    if (excl) tagParts.push(`<span class="excl-tag">Excluded: ${esc(exclLabel(excl))}</span>`);
    else tagParts.unshift('<strong class="included-tag">Contributes to estimate</strong>');
    return `<div class="tw-item ${excl ? 'excluded' : ''} ${tw.tweet_id === hoveredTweetId ? 'hl' : ''}" data-tid="${esc(tw.tweet_id)}"><div class="tw-when"><time datetime="${postedUTC}"><strong>${postedUTC.slice(0, 10)}</strong>${postedUTC.slice(11, 16)} UTC</time></div><div class="tw-body">${tw.quoted_text ? `<div class="tw-parent">Quoted post: ${esc(tw.quoted_text)}</div>` : ''}${tw.parent_text ? `<div class="tw-parent">In reply to: ${esc(tw.parent_text)}</div>` : ''}<p class="tw-text">${esc(tw.text.trim())}</p>${auditHtml}${postReview && !policyReview ? `<p class="tw-review"><strong>Independent AI review · ${esc(postReview.label)}</strong><br>${esc(postReview.rationale)}</p>` : ""}<div class="tw-tags"><a href="https://x.com/i/status/${encodeURIComponent(tw.tweet_id)}">${tw.username ? "@"+esc(tw.username) : "Original post"}</a> · ${tagParts.join(" · ")}</div>${decisionDetails}</div><div class="tw-gauge" title="Directional score in the selected evidence view"><div class="gauge-bar"><div class="gauge-mid"></div><div class="gauge-fill" style="left:${left}%;width:${wPct}%;background:${col}"></div></div><span style="color:${col}">${signed(applied.direction, 2)} ${applied.direction === 0 ? 'neutral' : applied.direction > 0 ? 'YES' : 'NO'}</span></div></div>`;
  }).join("") : `<p style="color:var(--ink-3);padding:1rem .4rem;font-size:.86rem">${availableCount ? "No posts match this filter. All scored by cutoff shows the available posts and their scoring decisions." : "No scored posts were published by the selected evidence cutoff."}</p>`;

  el.innerHTML = `
    <h2>${esc(cleanTitle(c.title))}</h2>
    <div class="inspector-meta">
      <strong>${esc(c.domain_label || c.domain)}</strong>
      <span class="sep">·</span>
      <span>Resolved <strong class="${c.outcome === 'YES' ? 'out-yes' : 'out-no'}">${c.outcome}</strong> (${(c.settlement_ts || c.resolution_ts).slice(0, 10)})</span>
      <span class="sep">·</span>
      <span style="color:${c.is_clean_post_cutoff ? 'var(--twitter)' : 'var(--echo)'}">${c.is_clean_post_cutoff ? 'Clean post-cutoff (≥ Oct 14, 2026)' : 'Pre-cutoff (before Oct 14, 2026)'}</span>
    </div>
    ${c.settlement_ts ? `<p class="prose-verdict">Study price endpoint <strong>${esc(c.t_star.slice(0, 10))}</strong>.${c.traded_after_price_endpoint ? " Kalshi recorded further trades." : ""} Trading closed ${esc(c.resolution_ts.slice(0, 16).replace("T", " "))} UTC. The exchange settled ${esc(c.settlement_ts.slice(0, 16).replace("T", " "))} UTC.</p>` : ""}
    ${c.contract_history_note ? `<p class="prose-verdict">${esc(c.contract_history_note)} ${c.accuracy_eligible === false ? "This question is excluded from forecast-error comparisons." : ""}</p>` : ""}
    <p class="prose-verdict">${verdictHtml}</p>

    ${reviewed.length ? `<p class="prose-verdict">Independent AI review identified ${reviewed.filter(t => t.headline_review.label === "author forecast").length} direct author forecasts among ${reviewed.length} reviewed contributors at this setting. Each reviewed post includes the reasoning below.</p>` : ""}

    <div class="timeline-stage">
      <div class="scrub-readout">
        <span class="clock" id="scrub-clock">As of ${curDate} (−${daysLeft}d before the price endpoint)</span>
        <label class="timeline-date">Jump to date <input id="timeline-date" type="date" min="${d0}" max="${d1}" value="${curDate}" aria-label="Jump to UTC date"></label>
      </div>
      <div class="seg-group" aria-label="Timeline dates">${firstEvidence == null ? "" : `<button class="seg ${scrubTs === firstEvidence ? 'active' : ''}" data-checkpoint="${new Date(firstEvidence).toISOString()}">First contributing post</button>`}${c.checkpoints.map(cp => `<button class="seg ${named === cp ? "active" : ""}" data-checkpoint="${esc(cp.t)}">${esc(cp.label)}</button>`).join("")}</div>
      <svg id="timeline-svg" tabindex="0" role="slider" aria-label="Date on the forecast timeline" aria-valuemin="${Math.round(tMin)}" aria-valuemax="${Math.round(tMax)}" aria-valuenow="${Math.round(scrubTs)}" aria-valuetext="${curDate}" data-testid="timeline-svg" viewBox="0 0 ${W} ${H}">
        <defs>
          <pattern id="fut-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="#D8D1C3" stroke-width="1.2" />
          </pattern>
        </defs>
        ${probGrid}
        <rect x="${cx.toFixed(1)}" y="${PT}" width="${Math.max(0, (W - PR) - cx).toFixed(1)}" height="${(RUG_BOT - PT).toFixed(1)}" fill="url(#fut-hatch)" opacity="0.55" />
        ${(W - PR) - cx > 54 ? `<text x="${(cx + 6).toFixed(1)}" y="${PT + 11}" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#635E55">after selected date</text>` : ''}

        ${venueCurvesSVG}
        <path data-curve="prior-only" d="${priorPath}" fill="none" stroke="#756E62" stroke-width="1.8" stroke-dasharray="2 4"><title>50% prior · no contributing posts</title></path>
        <path data-curve="archive" d="${twPath}" fill="none" stroke="#0F5C54" stroke-width="2.5" />

        <line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${PT}" y2="${RUG_BOT}" stroke="#171715" stroke-width="1.2" stroke-dasharray="2 2" />
        ${cursorMarkersSVG}
        <text x="${W - PR + 11}" y="10" font-size="9.5" fill="#635E55">Last shown</text>
        ${endLabelsSVG}

        <line x1="${PL}" x2="${W - PR}" y1="${yStance(0)}" y2="${yStance(0)}" stroke="#C5BEB0" stroke-width="1" />
        <text x="${PL - 8}" y="${RUG_TOP + 6}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#157347">+1</text>
        <text x="${PL - 8}" y="${yStance(0) + 3}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#635E55">0</text>
        <text x="${PL - 8}" y="${RUG_BOT}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="#B42318">−1</text>
        <text x="${W - PR + 11}" y="${yStance(0) + 3}" font-size="10" fill="#635E55">Direction</text>
        <text x="${W - PR + 11}" y="${RUG_BOT + 11}" font-size="10" fill="#635E55">Excluded</text>
        ${tweetDots}

        <text x="${PL}" y="${H - 8}" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${narrow ? d0.slice(0,7) : d0}</text>
        <text x="${(PL + W - PR) / 2}" y="${H - 8}" text-anchor="middle" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${narrow ? "" : dMid}</text>
        <text x="${W - PR}" y="${H - 8}" text-anchor="end" font-size="10.5" font-family="IBM Plex Mono, monospace" fill="#635E55">${narrow ? d1.slice(0,7) : d1} (price endpoint)</text>
      </svg>
      <p class="timeline-key">Steps show sampled market quotes. Colored stems show contributing posts. Gray dots show the excluded sample. Select a dot to read its source.</p>
    </div>

    <div class="cv-section">
      <div class="cv-head">
        <h3>Platform-by-Platform Comparison (${curDate})</h3>
        <span class="cv-note">Solid lines = exact match${hasShifted ? " · Dotted (*) = slightly different deadline/threshold" : ""}</span>
      </div>
      <div class="cv-table-wrap">
        <table class="tufte" id="cross-venue-table" data-testid="cross-venue-table">
          <thead>
            <tr>
              <th>Venue</th>
              <th>Exact Question on Platform</th>
              <th>Match</th>
              <th class="num">Outcome</th>
              <th class="num">Volume</th>
              <th class="num">Price</th>
              <th class="num">Error</th>
              <th class="num">Closer</th>
            </tr>
          </thead>
          <tbody>${cvRowsHTML}${twRefRowHTML}</tbody>
        </table>
      </div>
    </div>

    ${rowsByFilter.exclusion_review.length ? `<p class="retrieval-info">At this checkpoint, <strong>${rowsByFilter.exclusion_review.filter(tw => sigAt.usedIds.has(tw.tweet_id)).length} of ${rowsByFilter.exclusion_review.length} independently reviewed calls</strong> contribute under your settings. Select <strong>Audited calls</strong> to see the reason for each decision. <a href="https://github.com/MaskyS/idea-markets/blob/main/BIDEN_EXCLUSIONS.md">Read the exclusion audit</a>.</p>` : ""}
    <section class="evidence-flow" aria-label="Post selection at the current checkpoint">
      <h3>From search to score</h3>${c.retrieval?.election_added || c.retrieval?.supplemental_added ? `<p class="retrieval-info">In the full search window, ${c.retrieval.registered_scored ?? c.retrieval.v2_scored} posts came from the original search${c.retrieval.supplemental_added ? ", " + c.retrieval.supplemental_added + " more from the subject-name search" : ""}${electionIds.size ? ", " + electionIds.size + " more from the electoral contest search" : ""}. The counts below use the selected date.</p>` : ""}${flowRows}
    </section>
    <div class="evidence-head">
      <h3>Scored posts · ${activeCount} contributing of ${availableCount} by cutoff</h3>
      <div class="seg-group" id="tw-segs" aria-label="Filter scored posts">${filterButtons}</div>
    </div>
    ${c.retrieval?.model_name_counts ? `<p class="retrieval-info">From listing open on ${esc(c.retrieval.bins[0].start.slice(0,10))} through the last search cutoff, ${c.retrieval.model_name_counts.window_authors} archived accounts named the model in ${c.retrieval.model_name_counts.in_window} original posts. Another ${c.retrieval.model_name_counts.before_open.toLocaleString()} mentions predate the listing.</p>` : ""}
    ${c.archive_denominators ? `<details class="retrieval-info" data-archive-denominators><summary>How often did the archive mention this subject?</summary><p>Independent text search for <strong>${esc(c.archive_denominators.subject_label)}</strong>. The last column also requires words about ${esc(c.archive_denominators.topic_label)}. Counts cover original archived posts and include news, jokes and predictions.</p><table class="tufte"><thead><tr><th>Period</th><th>Subject mentions</th><th>With topic terms</th></tr></thead><tbody>${[["search window","Listing open to last evidence cutoff"],["after cutoff to venue close","After the cutoff to market close"],["cutoff calendar year",c.archive_denominators.end.slice(0,4)],["entire archive","Entire archive"]].map(([key,label]) => { const x = c.archive_denominators.periods[key]; return `<tr><th>${esc(label)}</th><td>${(x?.subject_posts || 0).toLocaleString()}</td><td>${(x?.subject_and_topic || 0).toLocaleString()}</td></tr>`; }).join("")}</tbody></table><p>The periods overlap. The market forecast uses only posts from listing open through the selected evidence cutoff.</p></details>` : ""}
    ${c.audited_subject ? `<p class="retrieval-info" data-subject-audit><strong>Search coverage check.</strong> In the full search window, ${c.audited_subject.named_authors} archived accounts wrote ${c.audited_subject.named_total} original posts matching “${esc(c.audited_subject.entity)}”. The scoring sample included ${c.audited_subject.named_selected} of those posts. A name match alone does not establish a forecast.</p>` : ""}
    ${c.subject_experiment ? `<details class="retrieval-info" data-subject-experiment><summary>What changed when search required the subject name?</summary><p>A separate search scored ${c.subject_experiment.scored} posts and classified ${c.subject_experiment.headline} as direct headline contributors. The chart uses the registered search.</p>${c.subject_experiment.added.map(post => `<p><a href="https://x.com/i/status/${encodeURIComponent(post.tweet_id)}">Additional post</a> · Independent review: ${esc(post.label)}. ${esc(post.rationale)}</p>`).join("")}<a href="https://github.com/MaskyS/idea-markets/blob/main/SEARCH_EXPANSION.md">Compare the experimental searches</a></details>` : ""}
    ${c.search_audit?.page ? `<p class="retrieval-info"><a href="${esc(c.search_audit.page)}">${c.search_audit.election || c.search_audit.supplemental ? "Inspect original lexical matches" : "Inspect matching archive posts"}</a> · ${c.search_audit.matches.toLocaleString()} original-query lexical matches by the evidence cutoff, ${c.search_audit.scored.toLocaleString()} of them scored. ${c.search_audit.later.toLocaleString()} more matched between the cutoff and market close.</p>` : ""}
    ${c.search_audit?.election ? `<p class="retrieval-info"><a href="${esc(c.search_audit.election.page)}">Inspect election search matches</a> · ${c.search_audit.election.matches.toLocaleString()} original posts matched the contest query by the last cutoff. ${c.search_audit.election.scored} of them reached scoring across all search routes. The election search added ${electionIds.size} candidates${overflowIds.size ? ", including " + overflowIds.size + " additional posts with directional language" : ""}.</p>` : ""}
    ${c.search_audit?.supplemental ? `<p class="retrieval-info"><a href="${esc(c.search_audit.supplemental.page)}">Inspect subject-name matches</a> · ${c.search_audit.supplemental.matches.toLocaleString()} posts matched “${esc(c.retrieval.supplemental_query.concepts[0].join(" / "))}” by the last cutoff. ${c.search_audit.supplemental.scored} of those posts reached scoring across all search routes. The additional search supplied ${subjectIds.size} new candidates.</p>` : ""}
    ${c.retrieval?.subject_coverage && !c.retrieval.model_name_counts ? `<p class="retrieval-info">Across the full search window, ${c.retrieval.subject_coverage.mentions.toLocaleString()} original posts from ${c.retrieval.subject_coverage.authors.toLocaleString()} accounts matched the subject terms. ${c.retrieval.subject_coverage.scored_mentions} of those posts reached the scorer. A subject match can be incidental. <a href="#search-coverage" data-coverage-link>Compare questions</a></p>` : ""}
    <p class="retrieval-info">The evidence cutoff is ${cutoffUTC}, one hour before the selected time. ${effFilter === "snapshot" ? "The full search window includes posts after that cutoff. " : ""}Contributing posts come first. Other posts are ordered by search terms in their own text (including time expressions for launch questions), then by available context and model relevance.</p>
    ${c.retrieval ? `<details class="retrieval-info"><summary>How these posts were found</summary><p>In the full window the original query returned ${c.retrieval.bins.reduce((n,b) => n + (b.lexical_matches || 0), 0)} lexical matches and ${c.retrieval.bins.reduce((n,b) => n + (b.semantic_returned || 0), 0)} in-window semantic neighbors before merging. Across all search routes, ${Object.entries(c.retrieval.channels_scored).map(([channel,count]) => esc(channel) + " " + count).join(" · ")} scored. The two sources can overlap. ${c.retrieval.query.priority_pattern ? "A second lexical search prioritizes question-specific wording. When both sets have matches, its results take one of every four positions in the lexical ranking." : ""}</p><p>“Direct forecasts” is a model classification. The first pass screens for a forecast. An independent request checks the side, ownership and exact basis. A borderline side or voice score can qualify when a further request agrees at 70% confidence or higher. The broader view includes first-pass forecasts and primary evidence. The minimum model relevance score is 50%. </p><p>${c.retrieval.query.named_model_mentions ? "The lexical search included the model name alone and ranked launch terms first. The lexical match count includes all matching names. Model name aliases" : c.retrieval.query.subject_mentions ? "The search includes subject mentions with event terms ranked first. Subject aliases" : "Required lexical groups"}: ${c.retrieval.query.concepts.slice(0, c.retrieval.query.required_count).map(g => g.map(esc).join(" / ")).join(" AND ")}.${c.retrieval.query.alternative_required ? " Alternative: " + c.retrieval.query.alternative_required.map(g => g.map(esc).join(" / ")).join(" AND ") + "." : ""}</p><p>Semantic query: ${esc(c.retrieval.query.semantic_text)}. Fixed scoring budget: ${c.retrieval.score_budget}. ${c.retrieval.budget_mode === "adaptive" ? `Adaptive sampling retained all ${c.retrieval.fixed_scored} fixed-sample posts and added ${c.retrieval.adaptive_added} from the same ranked windows. ` : ""}Search covers ${esc(c.retrieval.bins[0]?.start.slice(0,10) || "—")} through ${esc(c.retrieval.bins.at(-1)?.end.slice(0,10) || "—")} UTC. Windows close one hour before each named checkpoint. Between checkpoints the chart replays the selected sample.</p><p>Contract scored: ${esc(c.claim_scored)} ${esc(c.native_yes_condition || "")}</p></details>` : ""}
    ${effFilter === "missing" ? `<p>These posts pass the selected model checks. The default excludes missing quotes and replies that need an unavailable parent. Compare complete context and all missing context in the scoring assumptions.</p>` : ""}
    ${effFilter === "reviewed_outside" ? '<p class="retrieval-info">An independent reader judged these posts to be author forecasts. The selected policy excluded them. Each post shows the reader’s reasoning and the exclusion decision.</p>' : ""}
    ${effFilter === "subject" ? `<p class="retrieval-info">${activePosts.filter(tw => subjectIds.has(tw.tweet_id)).length} of these ${rowsByFilter.subject.length} additional posts contribute at the selected cutoff.</p>` : ""}
    ${effFilter === "adaptive" ? `<p class="retrieval-info">${activePosts.filter(tw => adaptiveIds.has(tw.tweet_id)).length} of these ${rowsByFilter.adaptive.length} additional posts contribute to this estimate at the selected cutoff.</p>` : ""}
    <div class="tweet-stream" id="tweet-stream" data-claim="${esc(c.id)}" data-filter="${effFilter}">${streamHtml}</div>
  `;

  el.querySelector("[data-coverage-link]")?.addEventListener("click", () => {
    const section = document.getElementById("search-coverage");
    if (section) section.open = true;
  });
  const streamEl = el.querySelector("#tweet-stream");
  if (prevStream?.dataset.claim === c.id && prevStream.dataset.filter === effFilter) streamEl.scrollTop = previousScroll;

  el.querySelectorAll("[data-checkpoint]").forEach(btn => {
    btn.addEventListener("click", () => { scrubTs = Date.parse(btn.dataset.checkpoint); renderInspector(); });
  });
  el.querySelector("#timeline-date").addEventListener("change", e => {
    const day = e.currentTarget.valueAsNumber;
    if (!Number.isFinite(day)) return;
    scrubTs = Math.max(tMin, Math.min(tMax, day + scrubTs % 86400000));
    renderInspector();
    document.getElementById("timeline-date").focus({preventScroll:true});
  });
  const svg = document.getElementById("timeline-svg");
  svg.addEventListener("keydown", (e) => {
    const days = { ArrowLeft: -1, ArrowRight: 1, PageDown: -7, PageUp: 7 };
    if (!(e.key in days) && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    scrubTs = e.key === "Home" ? tMin : e.key === "End" ? tMax :
      Math.max(tMin, Math.min(tMax, scrubTs + days[e.key] * 86400000));
    renderInspector();
    document.getElementById("timeline-svg").focus({preventScroll:true});
  });
  svg.addEventListener("pointerdown", (ev) => {
    if (ev.target.classList.contains("tweet-dot")) return;
    isScrubbing = true;
    scrubFromClientX(ev.clientX);
  });

  svg.querySelectorAll(".tweet-dot").forEach(dot => {
    dot.addEventListener("click", () => {
      hoveredTweetId = dot.dataset.tid;
      const post = c.tweets.find(tw => tw.tweet_id === hoveredTweetId);
      tweetFilter = availableAt(post) ? "available" : "snapshot";
      renderInspector();
      const row = document.querySelector(`.tw-item[data-tid="${CSS.escape(dot.dataset.tid)}"]`);
      if (row) row.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
  });
  el.querySelectorAll(".tw-item").forEach(row => {
    row.addEventListener("mouseenter", () => {
      const tid = row.dataset.tid;
      if (hoveredTweetId !== tid) {
        hoveredTweetId = tid;
        svg.querySelectorAll(".tweet-dot").forEach(d => {
          const m = d.dataset.tid === tid;
          d.setAttribute("r", m ? "6" : "3.6");
          if (m) d.setAttribute("opacity", "1");
        });
      }
    });
  });
  el.querySelectorAll("[data-stage]").forEach(btn => {
    btn.addEventListener("click", () => { tweetFilter = btn.dataset.stage; renderInspector(); });
  });
  el.querySelectorAll("#tw-segs .seg").forEach(btn => {
    btn.addEventListener("click", () => { tweetFilter = btn.dataset.tf; renderInspector(); });
  });
}

function scrubFromClientX(clientX) {
  const svg = document.getElementById("timeline-svg");
  if (!svg || !activeTimelineGeom) return;
  const { W, PL, PR, tMin, spanMs } = activeTimelineGeom;
  const rect = svg.getBoundingClientRect();
  if (rect.width <= 0) return;
  const relX = ((clientX - rect.left) / rect.width) * W;
  const frac = Math.max(0, Math.min(1, (relX - PL) / (W - PL - PR)));
  scrubTs = tMin + frac * spanMs;
  renderInspector();
}

window.addEventListener("pointermove", (ev) => {
  if (isScrubbing) scrubFromClientX(ev.clientX);
});
window.addEventListener("pointerup", () => { isScrubbing = false; });

__BREAKDOWN_JS__

function renderAppendix() {
  renderAccuracyBreakdown(visibleClaims());
  const controlCopy = {
    physical_truncation: {
      name: "Future-data cutoff test",
      desc: "Checks whether removing an injected future post from a small local fixture changes its score.",
    },
    negation_flip: {
      name: "Negation-symmetry test",
      desc: "Checks whether three posts receive opposite scores when the claim is reversed. The tolerance for the largest signed sum is 0.05.",
    },
  };
  const ct = document.querySelector("#table-controls tbody");
  ct.innerHTML = (DATA.controls || []).map(c => {
    const info = controlCopy[c.control_name] || { name: c.control_name, desc: c.threshold_desc };
    return `
      <tr>
        <td><strong>${esc(info.name)}</strong></td>
        <td class="${c.passed ? 'status-pass' : 'status-flag'}">${c.passed ? 'PASS' : 'FLAGGED'}</td>
        <td class="num">${fmt(c.observed_value, 4)}</td>
        <td>${esc(info.desc)}</td>
      </tr>
    `;
  }).join("");

  const cs = S.corpus_stats;
  const sensitivity = S.recency_sensitivity?.direct;
  const recencyFinding = sensitivity?.contributing_posts
    ? ` Under the default direct-forecast policy, the median contributing post at the headline was ${sensitivity.median_post_age_days} days old.${sensitivity.adjacent_post_intervals ? " The median interval between consecutive forecasts on the same question was " + sensitivity.median_days_between_posts + " days." : ""} Across the ${sensitivity.covered_questions} questions with posts, the median share supplied by the prior was ${pct(sensitivity.half_lives["14"].median_prior_share)} at 14 days, ${pct(sensitivity.half_lives["30"].median_prior_share)} at 30 days, and ${pct(sensitivity.half_lives["60"].median_prior_share)} at 60 days.`
    : "";
  document.getElementById("caveats-list").innerHTML = `
    <li><strong>Not “all of Twitter”:</strong> Community Archive holds <strong>${cs.accounts.toLocaleString()}</strong> opted-in accounts (${cs.total_tweets.toLocaleString()} tweets through 2026-11-22), concentrated in TPOT, AI, tech, and rationalist networks.</li>
    <li><strong>Pre-event cross-venue matching:</strong> Counterpart markets across Polymarket, Kalshi, and Manifold are verified using the selected venue records and a pinned <code>${esc(S.jev_model)}</code> matching check. Inverted legs are flipped to canonical YES (<code>1 − p</code>); shifted-window benchmarks render dotted and are excluded from exact-match consensus.</li>
    <li><strong>Search and sampling.</strong> Each named checkpoint closes a search window. The final 14 days before a checkpoint receive double the guaranteed allocation of an older window. Unused slots carry forward, and busy windows can draw from a shared reserve. Ranked lexical and semantic hits share the fixed budget shown in each claim’s retrieval details.${CLAIMS.some(c => c.retrieval?.budget_mode === "adaptive") ? " In adaptive mode, a busy window also contributes half its remaining ranked posts, rounded up and capped at twice its proportional fixed allocation." : ""} On eligible questions a second search for a named product, disease or institution can add posts within the same window. Open the retrieval details under a claim to see its counts.</li>
    <li><strong>Reply context.</strong> The default admits a reply with an unavailable parent only when a second model check finds that the post itself identifies the subject and stance. This default excludes missing quotes. The scoring assumptions also offer full context only and an experimental view that admits all missing context. In the archive, ${cs.reply_share_pct}% of non-RT tweets start with <code>@</code>, and only ${cs.reply_parent_present_pct}% keep an in-corpus parent pointer.</li>
    <li><strong>Recency.</strong> The original study used a 14-day half-life. This Explorer uses 30 days, the longest interval in the original sensitivity grid. A two-month-old forecast retains 25% of its weight, compared with about 5% at 14 days and 50% at 60 days. Adjust the half-life above to test how quickly forecasts fade.${recencyFinding}</li>
    <li><strong>Model release and historical weights.</strong> Pinned <code>${esc(S.jev_model)}</code> shipped <code>2026-10-14</code> (${cs.clean_window_tweets.toLocaleString()} local tweets after that date). Snapshot likes, retweets, and 2026 follower counts are banned; every author gets at most one vote, and ${cs.market_aware_accounts_2026_pct}% of active 2026 accounts named a prediction market.</li>
  `;
}

function updateAll() {
  renderRailLegend();
  renderTangleBar();
  renderFilterBars();
  renderClaimList();
  renderInspector();
  renderAppendix();
}

document.getElementById("browse-questions").addEventListener("click", e => {
  const open = document.querySelector(".index-rail").classList.toggle("expanded");
  e.currentTarget.setAttribute("aria-expanded", String(open));
});
window.matchMedia("(max-width: 600px)").addEventListener("change", renderInspector);
document.getElementById("cohort-field").hidden = !CLAIMS.some(c => c.study_cohort === "expansion");
document.getElementById("cohort-filter").addEventListener("change", e => {
  filterCohort = e.target.value;
  renderFilterBars();
  renderClaimList();
  renderInspector();
  renderAccuracyBreakdown(visibleClaims());
});

document.getElementById("search-input").addEventListener("input", (e) => {
  searchQ = e.target.value.trim().toLowerCase();
  renderFilterBars();
  renderClaimList();
  renderInspector();
  renderAccuracyBreakdown(visibleClaims());
});

window.addEventListener("keydown", (e) => {
  if (document.activeElement?.tagName === "INPUT") return;
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const arr = visibleClaims();
  const idx = arr.findIndex(c => c.id === selectedId);
  if (idx < 0) return;
  const next = e.key === "ArrowDown" ? Math.min(arr.length - 1, idx + 1) : Math.max(0, idx - 1);
  if (next !== idx) {
    e.preventDefault();
    selectedId = arr[next].id;
    tweetFilter = "available";
    scrubTs = null;
    hoveredTweetId = null;
    renderClaimList();
    renderInspector();
  }
});

updateAll();
</script>
</body>
</html>
"""
