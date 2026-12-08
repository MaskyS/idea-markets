"""Search coverage diagnostics, run only after all forecast decisions are frozen."""

import hashlib
from datetime import datetime, timedelta
from types import SimpleNamespace

from idea_markets.retrieval.election_search import election_search
from idea_markets.retrieval.named_subject import supplemental_query
from idea_markets.retrieval.query import build_query


def _window(store, query, start, end, scored, limit=384):
    # Top-k over disjoint time slices equals top-k over their union. Bound the
    # ClickHouse reads even for multi-year markets and wide regular expressions.
    result = {"matches": 0, "scored": 0, "sample": []}
    step = timedelta(microseconds=1)
    while start <= end:
        stop = min(start + timedelta(days=30) - step, end)
        part = store.audit_lexical_window(query, start, stop, scored, limit)
        result["matches"] += part["matches"]
        result["scored"] += part["scored"]
        result["sample"] = sorted(
            result["sample"] + part["sample"],
            key=lambda row: (hashlib.sha256(row["tweet_id"].encode()).digest(), row["tweet_id"]),
        )[:limit]
        start = stop + step
    return result


def audit_search_windows(store, claim):
    retrieval = claim["retrieval"]
    query = build_query(SimpleNamespace(canonical_question=claim["claim_scored"]))
    if query.describe() != retrieval["query"]:
        raise ValueError(f"Search query changed since scoring {claim['id']}")
    if store.assert_snapshot() != retrieval["archive_snapshot"]:
        raise ValueError("Archive snapshot differs from the one used for scoring")
    bins = retrieval["bins"]
    if not bins:
        return {}
    start = datetime.fromisoformat(bins[0]["start"])
    end = datetime.fromisoformat(bins[-1]["end"])
    close = datetime.fromisoformat(claim["resolution_ts"])
    scored = [t["tweet_id"] for t in claim["tweets"]]
    def measure(lexical_query):
        return {
            "start": start.isoformat(),
            "cutoff": end.isoformat(),
            "close": close.isoformat(),
            "before": _window(store, lexical_query, start, end, scored),
            "after": _window(store, lexical_query, end + timedelta(microseconds=1), close, []),
        }

    audit = measure(query)
    if description := retrieval.get("supplemental_query"):
        supplement = supplemental_query(query)
        if supplement is None or supplement[1].describe() != description:
            raise ValueError(f"Supplemental query changed since scoring {claim['id']}")
        audit["supplemental"] = measure(supplement[1])
    if description := retrieval.get("election_query"):
        plan = election_search(query)
        if plan is None or plan.query.describe() != description:
            raise ValueError(f"Election query changed since scoring {claim['id']}")
        audit["election"] = measure(plan.query)
    store.assert_snapshot()
    return audit
