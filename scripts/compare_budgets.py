"""Compare two scored Explorer snapshots on the reference claims and checkpoint clocks."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median


def members(claims, *, headline, broader=False):
    field = "broader_contributing_ids" if broader else "contributing_ids"
    return {
        (c["id"], tid)
        for c in claims
        for point in ([c["headline"]] if headline else c["checkpoints"])
        for tid in point[field]
    }


def compare(reference, experiment, reviews):
    old = reference["claims"]
    by_id = {c["id"]: c for c in experiment["claims"]}
    new = [by_id[c["id"]] for c in old]
    counts = []
    for a, b in zip(old, new, strict=True):

        def clocks(c):
            return [(p["t"], p["label"], p["p_market"], p["venue_p"]) for p in c["checkpoints"]]

        if clocks(a) != clocks(b) or a["headline"]["t"] != b["headline"]["t"]:
            raise ValueError(f"Market observations changed: {a['id']}")
        if a["retrieval"]["archive_snapshot"] != b["retrieval"]["archive_snapshot"]:
            raise ValueError(f"Archive changed: {a['id']}")
        if a["retrieval"]["query"] != b["retrieval"]["query"]:
            raise ValueError(f"Query changed: {a['id']}")
        original = {t["tweet_id"]: t["request_sha256"] for t in a["tweets"]}
        now = {t["tweet_id"]: t["request_sha256"] for t in b["tweets"]}
        if any(now.get(tid) != h for tid, h in original.items()):
            raise ValueError(f"Reference post lost or rescored on different input: {a['id']}")
        counts.append(
            {
                "claim": a["id"],
                "domain": a["domain"],
                "fixed": len(original),
                "adaptive": len(now),
                "added": len(now) - len(original),
            }
        )
    report = {
        "claims": len(old),
        "fixed_pairs": sum(c["fixed"] for c in counts),
        "adaptive_pairs": sum(c["adaptive"] for c in counts),
        "claims_with_additions": sum(c["added"] > 0 for c in counts),
        "median_added": median(c["added"] for c in counts),
        "per_claim": counts,
    }
    inputs = {(c["id"], t["tweet_id"]): t["request_sha256"] for c in new for t in c["tweets"]}
    labels = {(r["claim_id"], r["tweet_id"], r["request_sha256"]): r["label"] for r in reviews}
    for scope, headline in (("headline", True), ("any_checkpoint", False)):
        for kind, broad in (("direct", False), ("broader", True)):
            before = members(old, headline=headline, broader=broad)
            after = members(new, headline=headline, broader=broad)
            added = after - before
            report[f"{scope}_{kind}"] = {
                "fixed": len(before),
                "adaptive": len(after),
                "added": sorted(added),
                "removed": sorted(before - after),
                "incremental_reviews": dict(
                    Counter(labels.get((*k, inputs[k]), "unreviewed") for k in added)
                ),
            }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixed", type=Path)
    parser.add_argument("adaptive", type=Path)
    parser.add_argument(
        "--reviews", type=Path, default=Path("fixtures/archive/headline_review.json")
    )
    args = parser.parse_args()
    print(
        json.dumps(
            compare(
                *(json.loads(p.read_text()) for p in (args.fixed, args.adaptive, args.reviews))
            ),
            indent=2,
        )
    )
