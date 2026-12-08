"""Replay the BTC and GPT-5 retrieval budgets using the frozen pilot's checkpoints."""

import argparse
import json
import math
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from audit_retrieval import BTC, GPT, PROBES, bounds

from idea_markets.contracts import CheckpointSpec, ClaimRule
from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse
from idea_markets.retrieval.hybrid import retrieve
from idea_markets.retrieval.semantic import SemanticSearch

# These are the original venue listing open times. The pilot snapshot's open_ts is
# the effective open (first available price for GPT-5), which its ranker used.
LISTING_OPEN = {BTC: "2024-01-02T08:16:39.969000+00:00", GPT: "2025-04-16T21:16:02.977870+00:00"}
FORECASTS = {BTC: {"1757172939600834760", "1763655589211631926"}, GPT: {"1943019146461220896"}}


def replay(claim, store, semantic, budget, pilot):
    terms = claim["query_terms"]
    rule = ClaimRule(
        claim_id=claim["id"],
        cluster_id=claim["id"],
        canonical_question=claim["title"],
        negated_question="",
        subject=terms[0],
        predicate=terms[0],
        aliases=terms[1:],
        open_ts=datetime.fromisoformat(LISTING_OPEN[claim["id"]]),
    )
    times = [datetime.fromisoformat(p["t"]) for p in claim["checkpoints"]]
    cp = CheckpointSpec(
        checkpoint_id="audit",
        claim_id=rule.claim_id,
        cluster_id=rule.cluster_id,
        clock_kind="audit",
        t_utc=max(times),
        embargo_seconds=3600,
        remaining_life_frac=0.1,
        is_clean_post_cutoff=False,
    )
    if pilot:
        # Use the original selector, window and per-bin limits from 6067d9c.
        from idea_markets.report.explorer import (
            BIN_WIDTH,
            MAX_RETRIEVAL_WINDOW,
            _balanced_candidates,
        )

        start = max(datetime.fromisoformat(claim["open_ts"]), cp.t_utc - MAX_RETRIEVAL_WINDOW)
        bins = max(1, math.ceil((cp.t_utc - start) / BIN_WIDTH))
        per_bin = min(1000, max(3, math.ceil(budget / bins)) * 2)
        candidates = retrieve(
            rule.model_copy(update={"open_ts": start}),
            cp,
            store,
            bin_width=BIN_WIDTH,
            limit=per_bin,
        )
        return _balanced_candidates(candidates, budget)
    from idea_markets.report.explorer import _retrieve_evidence

    return _retrieve_evidence(rule, cp, times, store, semantic, budget)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True, help="Pilot snapshot from 6067d9c")
    parser.add_argument(
        "--pilot", action="store_true", help="Use the 6067d9c package on PYTHONPATH"
    )
    parser.add_argument("--semantic-cache", type=Path, help="Include the live hybrid comparison")
    args = parser.parse_args()
    if args.pilot and args.semantic_cache:
        parser.error("The original pilot comparison used lexical retrieval.")
    store = ClickHouse()
    search = SemanticSearch(cache_dir=args.semantic_cache) if args.semantic_cache else None
    try:
        snapshot = store.assert_snapshot()
        for c in json.loads(args.snapshot.read_text())["claims"]:
            if c["id"] not in FORECASTS:
                continue
            topic, qualifier = PROBES[c["id"]]
            probe = {
                r["tweet_id"]
                for r in store._rows(
                    f"""SELECT tweet_id FROM tweets_serving WHERE is_retweet=0 AND {WINDOW}
                AND match(lowerUTF8(full_text), {{topic:String}})
                AND match(lowerUTF8(full_text), {{qualifier:String}})""",
                    topic=topic,
                    qualifier=qualifier,
                    **bounds(c),
                )
            }
            for sem in [None, search] if search else [None]:
                for budget in (28, 192):
                    begin = time.monotonic()
                    rows = replay(c, store, sem, budget, args.pilot)
                    selected = {r.tweet_id for r in rows}
                    print(
                        json.dumps(
                            {
                                "claim": c["id"],
                                "budget": budget,
                                "method": "pilot" if args.pilot else "revised",
                                "mode": "hybrid" if sem else "lexical",
                                "selected": len(selected),
                                "channels": dict(Counter(r.channel for r in rows)),
                                "probe_hits": len(selected & probe),
                                "probe_size": len(probe),
                                "forecasts": sorted(selected & FORECASTS[c["id"]]),
                                "seconds": round(time.monotonic() - begin, 2),
                                "snapshot": snapshot,
                            }
                        ),
                        flush=True,
                    )
        store.assert_snapshot()
    finally:
        store.close()
        if search:
            search.close()


if __name__ == "__main__":
    main()
