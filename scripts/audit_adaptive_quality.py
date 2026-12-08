"""Build blinded ballots from the saved adaptive run and its previous frozen selection.

Run from the repository root with 'sample' or 'contributors'. Local ballots contain
archive text and go only in ignored outputs. Public review fixtures contain hashes,
IDs and the reviewer's own notes.
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

DEST = Path("outputs/adaptive-review")
SEED = json.loads(Path("fixtures/archive/adaptive_review_protocol.json").read_text())["seed"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def rank(arm, pair):
    return digest("|".join((SEED, arm, *pair)))


def allocate(strata, budget):
    total = sum(map(len, strata.values()))
    budget = min(total, budget)
    counts = dict.fromkeys(strata, 1)
    remaining = budget - len(strata)
    free = total - len(strata)
    if free:
        remainders = {}
        for name, pool in strata.items():
            slots, remainders[name] = divmod(remaining * (len(pool) - 1), free)
            counts[name] += slots
        for name in sorted(counts, key=lambda s: (-remainders[s], s))[
            : budget - sum(counts.values())
        ]:
            counts[name] += 1
    return counts


def write_ballot(name, selections, claims):
    ballot = []
    key = []
    for _, (arm, pair, row) in sorted((rank("blind", s[1]), s) for s in selections):
        cid, tid = pair
        cid_ref = rank("blind", pair)[:12]
        c = claims[cid]
        case = {
            "ref": cid_ref,
            "claim": c["claim_scored"],
            "condition": c["native_yes_condition"],
            "created_at": row["created_at"],
            "post": row["full_text"],
            "parent": row["parent_text"],
            "quote": row["quoted_text"],
        }
        ballot.append(case)
        key.append(
            {
                "ref": cid_ref,
                "claim_id": cid,
                "tweet_id": tid,
                "group": arm,
                "text_sha256": digest(row["full_text"]),
                "ballot_sha256": digest(json.dumps(case, ensure_ascii=False, sort_keys=True)),
            }
        )
    assert len({r["ref"] for r in key}) == len(key)
    DEST.mkdir(exist_ok=True)
    for tag, rows in (("blind", ballot), ("keys", key)):
        (DEST / f"{name}-{tag}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
        )
    print(
        name, len(key), "ordered ballot SHA-256", digest("|".join(r["ballot_sha256"] for r in key))
    )


def raw_rows(directory, cid):
    return {
        row["tweet_id"]: row for row in json.loads((directory / f"{cid}.json").read_text())["rows"]
    }


def sample(claims, adaptive_dir, previous_dir):
    strata = defaultdict(list)
    old_pool = {}
    new_pool = {}
    for cid, claim in claims.items():
        prev = raw_rows(previous_dir, cid)
        assert set(prev) == {r["tweet_id"] for r in claim["tweets"]}
        new = raw_rows(adaptive_dir, cid)
        old_pool[cid] = prev
        new_pool[cid] = new
        n = claim["search_audit"]["before"]["matches"]
        band = "under 192" if n < 192 else "192–767" if n < 768 else "768 or more"
        strata[(claim["domain"], band)].extend((cid, tid) for tid in new.keys() - prev.keys())
    strata = {k: v for k, v in strata.items() if v}
    allocations = allocate(strata, 60)
    selected = []
    for stratum, pool in sorted(strata.items()):
        chosen = sorted(pool, key=lambda pair: rank("added", pair))[: allocations[stratum]]
        selected.extend(("added", pair, new_pool[pair[0]][pair[1]]) for pair in chosen)
    counts = Counter(pair[0] for _, pair, _ in selected)
    for cid, n in counts.items():
        controls = sorted(
            ((cid, tid) for tid in old_pool[cid]), key=lambda pair: rank("baseline", pair)
        )[:n]
        selected.extend(("baseline", pair, old_pool[pair[0]][pair[1]]) for pair in controls)
    audit = [
        {"domain": k[0], "volume": k[1], "population": len(v), "sample": allocations[k]}
        for k, v in sorted(strata.items())
    ]
    (DEST / "strata.json").write_text(json.dumps(audit, indent=2))
    write_ballot("sample", selected, claims)


def contributors(claims, adaptive_dir, scores_dir):
    selected = []
    for cid, c in claims.items():
        new = json.loads((scores_dir / f"{cid}.json").read_text())["claim"]
        raw = raw_rows(adaptive_dir, cid)

        def members(x):
            return set(x["headline"]["contributing_ids"]), {
                t for cp in x["checkpoints"] for t in cp["contributing_ids"]
            }

        h0, a0 = members(c)
        h1, a1 = members(new)
        for tid in (h1 - h0) | (a1 - a0):
            selected.append(
                (
                    "new headline" if tid in h1 - h0 else "earlier checkpoint only",
                    (cid, tid),
                    raw[tid],
                )
            )
    write_ballot("contributors", selected, claims)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["sample", "contributors"])
    parser.add_argument("--previous", type=Path, default=Path("outputs/tiktok-audit/demand-all"))
    parser.add_argument("--adaptive", type=Path, default=Path("outputs/adaptive-all"))
    parser.add_argument("--scores", type=Path, default=Path("outputs/adaptive-scores"))
    parser.add_argument("--baseline", type=Path, default=DEST / "baseline.json")
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.baseline.read_text())["claims"]}
    if args.mode == "sample":
        sample(claims, args.adaptive, args.previous)
    else:
        contributors(claims, args.adaptive, args.scores)


if __name__ == "__main__":
    main()
