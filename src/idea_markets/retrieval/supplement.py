"""Add a bounded independent named-subject search to completed registered windows."""

from collections import Counter
from datetime import datetime, timedelta

from .hybrid import copy_clusters, retrieve
from .named_subject import institution_mention, supplemental_query
from .query import build_query


def allocations(bins, budget):
    """Allocate from the known schedule alone. Unused slots expire at the bin boundary."""
    if not bins:
        return []
    allowance = budget // 3
    weights = [2 if b.get("recent_checkpoint_bin") else 1 for b in bins]
    total = sum(weights)
    limits = [allowance * weight // total for weight in weights]
    order = sorted(
        range(len(bins)), key=lambda i: (allowance * weights[i] % total, i), reverse=True
    )
    for i in order[: allowance - sum(limits)]:
        limits[i] += 1
    return [min(8, cap) for cap in limits]


def supplement_selection(rule, checkpoint, store, semantic, rows, primary, *, version=2):
    """Preserve the registered sample and rank additional candidates in each closed window."""
    if version not in (1, 2):
        raise ValueError("Unknown supplemental search version")
    primary_ids = {r.tweet_id for r in rows}
    merged = list(rows)
    selected = supplemental_query(build_query(rule))
    all_added = []
    bins = [dict(b) for b in primary["bins"]]
    caps = allocations(bins, primary["score_budget"])
    burst = primary["score_budget"] // 3
    if selected:
        reason, query = selected
        for b, cap in zip(bins, caps, strict=True):
            if b.get("skipped"):
                continue
            quota = b["available_slots"] - b["burst_slots"]
            pool_limit = min(1000, max(40, quota * 3, quota + burst))
            burst -= b["burst_slots"]
            b["supplemental_limit"] = cap
            if not cap:
                continue
            start, end = (datetime.fromisoformat(b[key]) for key in ("start", "end"))
            embargo = timedelta(seconds=checkpoint.embargo_seconds)
            diag = {}
            pool = retrieve(
                rule.model_copy(update={"open_ts": start}),
                checkpoint.model_copy(update={"t_utc": end + embargo}),
                store,
                semantic,
                bin_width=end - start + timedelta(microseconds=1),
                limit=pool_limit,
                diagnostics=diag,
                query=query,
            )
            ranked = sorted(
                (r for r in pool if r.channel != "graph" and r.tweet_id not in primary_ids),
                key=lambda r: (-r.rrf_score, r.created_at, r.tweet_id),
            )
            if version == 2 and reason == "named institution":
                ranked = [r for r in ranked if institution_mention(r.full_text, query.concepts[0])]
            adds = ranked[:cap]
            ids = [r.tweet_id for r in adds]
            observed = diag["bins"][0]
            b.update(
                supplemental_ids=ids,
                supplemental_added=len(ids),
                supplemental_lexical_matches=observed["lexical_matches"],
                supplemental_semantic_returned=observed["semantic_returned"],
                supplemental_ranked_new=len(ranked),
                registered_scored=b["scored"],
                scored=b["scored"] + len(ids),
            )
            merged.extend(adds)
            all_added.extend(ids)
    result = {
        **primary,
        "bins": bins,
        "supplemental_version": version,
        "registered_scored": len(rows),
        "supplemental_subject": selected[0] if selected else None,
        "supplemental_query": selected[1].describe() if selected else None,
        "supplemental_ids": all_added,
        "supplemental_added": len(all_added),
    }
    if all_added:
        merged.sort(key=lambda r: (r.created_at, r.tweet_id))
        clusters = copy_clusters(merged)
        merged = [r.model_copy(update={"copy_cluster_id": clusters[r.tweet_id]}) for r in merged]
        result["channels_scored"] = dict(Counter(r.channel for r in merged))
        if "subject_coverage" in primary and hasattr(store, "subject_coverage"):
            result["subject_coverage"] = store.subject_coverage(
                build_query(rule),
                rule.open_ts,
                datetime.fromisoformat(bins[-1]["end"]),
                [r.tweet_id for r in merged],
            )
        if hasattr(store, "assert_snapshot"):
            store.assert_snapshot()
    return merged, result
