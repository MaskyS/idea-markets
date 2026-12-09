"""Reconstruct the outcome-blind ballot for prior-only headlines from a reference snapshot and saved search selections."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

SEED = "flat-forecast-review/20261209/v1"
NEAR = {
    "author forecast unconfirmed",
    "contract position unclear",
    None,
    "first-day closing measurement unspecified",
    "numerical forecast lacks a referent",
}
CUE = re.compile(
    r"\b(?:i (?:think|doubt|expect|believe|predict|bet)|my (?:prediction|guess|bet|estimate)|"
    r"i.m (?:sure|confident)|\d{1,2}(?:\.\d+)?% (?:chance|probability)|will (?:probably|likely|definitely)|"
    r"(?:won.t|will) (?:be|hit|reach|happen|launch|release|win|pass|approve|land))\b",
    re.IGNORECASE,
)


def rank(value):
    return hashlib.sha256((SEED + "::" + value).encode()).hexdigest()


def audit(claims, selections):
    shortlist, near, domains, census = [], [], defaultdict(list), []
    for claim in sorted(claims, key=lambda x: x["id"]):
        headline = claim["headline"]
        if headline["contributing_ids"]:
            continue
        key = claim["id"]
        selected = json.loads(selections[key].read_text())
        raw = {row["tweet_id"]: row for row in selected["rows"]}
        cutoff = datetime.fromisoformat(headline["t"]) - timedelta(
            seconds=selected["checkpoint"]["embargo_seconds"]
        )
        timely = [t for t in claim["tweets"] if datetime.fromisoformat(t["created_at"]) <= cutoff]
        census.append(
            {
                "id": key,
                "title": claim["title"],
                "domain": claim["domain"],
                "full_window_scored": len(raw),
                "timely_scored": len(timely),
                "headline_before_embargo": headline["t"],
                "broader": len(headline["broader_contributing_ids"]),
            }
        )
        strata = defaultdict(list)
        for post in timely:
            pid = post["tweet_id"]
            row = raw[pid]
            if pid in headline["broader_contributing_ids"]:
                group = "broader"
            elif post["direct_exclusion"] in NEAR:
                group = "near"
            elif CUE.search(row["full_text"]):
                group = "wording"
            else:
                group = "residual"
            digest = rank(key + "|" + pid)
            item = {"ref": digest[:12], "claim": key, "post": pid, "stratum": group}
            strata[group].append((digest, item))
            if group in ("near", "broader"):
                near.append(item)
        for group in ("near", "broader", "wording"):
            if strata[group]:
                shortlist.append(min(strata[group])[1])
        domains[claim["domain"]].extend(strata["residual"])
    for group in domains.values():
        shortlist.extend(item for _, item in sorted(group)[:2])
    seen = {item["post"] for item in shortlist}
    return {
        "seed": SEED,
        "questions": census,
        "stratified": sorted(shortlist, key=lambda x: rank(x["ref"])),
        "followup": [item for item in near if item["post"] not in seen],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path, help="Baseline snapshot JSON with a claims list")
    p.add_argument(
        "selections",
        type=Path,
        help="Directory containing per-claim saved selections (may have cohort subdirectories)",
    )
    p.add_argument("output", type=Path)
    args = p.parse_args()
    files = {f.stem: f for f in args.selections.rglob("*.json")}
    source = json.loads(args.snapshot.read_text())
    result = audit(source["claims"], files)
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
