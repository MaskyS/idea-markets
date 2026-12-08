"""Score a separate exploratory title-subject retrieval with the registered stance and pooling."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from idea_markets.cohorts.selection import atomic_write
from idea_markets.contracts import CandidateTweet, CheckpointSpec, ClaimRule, sha256_canonical
from idea_markets.signal.aggregator import (
    DIRECT_FORECAST_POLICY,
    EXPLORER_EVIDENCE_POLICY,
    aggregate,
)
from idea_markets.stance.jev import JevScorer


def compare(selection, reference, rule, scorer):
    rows = [CandidateTweet.model_validate(x) for x in selection["rows"]]
    cp = CheckpointSpec.model_validate(selection["checkpoint"])
    if cp.claim_id != reference["id"] or cp.claim_id != rule.claim_id:
        raise ValueError("Selection, market and claim rule disagree")
    js = scorer.score(rule, cp, rows)
    by_id = {j.tweet_id: j for j in js}
    results = []
    for point in reference["checkpoints"]:
        t = datetime.fromisoformat(point["t"])
        eligible = [j for j in js if j.tweet_created_at <= t]
        used = set()
        sig = aggregate(
            cp.model_copy(update={"t_utc": t}),
            eligible,
            evidence_policy=DIRECT_FORECAST_POLICY,
            used_ids=used,
        )
        broad_ids = set()
        aggregate(
            cp.model_copy(update={"t_utc": t}),
            eligible,
            evidence_policy=EXPLORER_EVIDENCE_POLICY,
            used_ids=broad_ids,
        )
        baseline = set(point["contributing_ids"])
        results.append(
            {
                "t": point["t"],
                "label": point["label"],
                "registered": sorted(baseline),
                "experimental": sorted(used),
                "gained": sorted(used - baseline),
                "lost": sorted(baseline - used),
                "broader_registered": point["broader_contributing_ids"],
                "broader_experimental": sorted(broad_ids),
                "p_registered": point["p_tw_noecho"],
                "p_experimental": round(sig.p_tw, 4),
            }
        )
    used_ids = {pid for p in results for pid in p["experimental"]}
    return {
        "id": cp.claim_id,
        "title": reference["title"],
        "named": selection["extraction"],
        "headline_time": reference["headline"]["t"],
        "reference_scored": len(reference["tweets"]),
        "experimental_scored": len(rows),
        "baseline_named": selection["named_baseline_selected"],
        "experimental_named": selection["named_experimental_selected"],
        "added_ids": selection["added"],
        "removed_ids": selection["removed"],
        "checkpoints": results,
        "experimental_direct_requests": {
            pid: {
                "side": by_id[pid].confirmation.position,
                "stance": by_id[pid].request_sha256,
                "confirmation": by_id[pid].confirmation.request_sha256,
            }
            for pid in sorted(used_ids)
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "registered_selections", "registered_claims", "output", "cache"):
        p.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    p.add_argument("--claim")
    args = p.parse_args()
    registered_by_id = None
    if args.registered_claims.is_file():
        data = json.loads(args.registered_claims.read_text())
        registered_by_id = {c["id"]: c for c in data["claims"]}
    scorer = JevScorer(args.cache, workers=6, confirm_forecasts=True)
    try:
        for path in sorted(args.selection.glob("*.json")):
            if args.claim and path.stem != args.claim:
                continue
            selection = json.loads(path.read_text())
            if not selection.get("extraction"):
                continue
            if registered_by_id is None:
                registered = json.loads((args.registered_claims / path.name).read_text())["claim"]
            else:
                registered = registered_by_id[path.stem]
            rule = ClaimRule.model_validate(
                json.loads((args.registered_selections / path.name).read_text())["rule"]
            )
            digest = sha256_canonical(
                [selection, rule.model_dump(mode="json"), registered["checkpoints"]]
            )
            target = args.output / path.name
            result = compare(selection, registered, rule, scorer)
            atomic_write(target, json.dumps({**result, "input_hash": digest}, indent=2).encode())
            head = next(pt for pt in result["checkpoints"] if pt["t"] == result["headline_time"])
            print(path.stem, len(head["gained"]), len(head["lost"]), flush=True)
    finally:
        scorer.close()


if __name__ == "__main__":
    main()
