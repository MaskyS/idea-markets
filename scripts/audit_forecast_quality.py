"""Lock, review, and compare a held-out set from the 2,222-candidate Explorer.

The public fixture contains IDs, input hashes, and reviewer labels but no archive
text. Ballots live under ignored outputs/. Decisions use only the native question
and condition, post time, public text, earlier context and missing-context flags.
"""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from compare_retrieval import contributors

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/archive/forecast_holdout.json"
SEED = "2026-12-08/forecast-voice-and-resolution/holdout-v1"
# Two per claim, one from confident/opinion language and one from a rotating
# source, context or uniform stratum. No Jev predictions or outcomes choose cases.
CLAIMS = [
    "537692",
    "254432",
    "253591",
    "562802",
    "562793",
    "253727",
    "516863",
    "1467766",
    "2589812",
    "516938",
    "501363",
    "1sfbjcTu6zgqjCVjqWA2",
    "548296",
    "565930",
    "2412744",
    "KXOAIANTH-40-OAI",
    "TIKTOKBAN-24DEC31",
    "680392",
    "1198423",
    "2270330",
    "2534929",
    "556033",
]
FORECAST = re.compile(
    r"\b(?:i (?:think|expect|bet|predict|believe|suspect|doubt)|my (?:guess|prediction|bet|forecast)|won.t|will|going to|gonna|likely|probably|bullish|bearish)\b",
    re.IGNORECASE,
)
SOURCE = re.compile(
    r"\b(?:says|said|saying|according to|reported|reports|claims|market|odds|poll|headline)\b",
    re.IGNORECASE,
)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hydrated(path):
    match = re.search(r'id="explorer-data">(.+?)</script>', path.read_text(), re.DOTALL)
    return json.loads(match[1])["claims"]


def identity(case):
    return case["claim_id"], case["tweet_id"]


def lock(args):
    if FIXTURE.exists():
        raise SystemExit("A locked panel already exists. Use its IDs for comparison.")
    exclusions = set()
    for path in args.exclude:
        exclusions.update(re.findall(r"(?<!\d)\d{18,20}(?!\d)", path.read_text()))
    selected, ballot = [], []
    for i, number in enumerate(CLAIMS):
        c = next(c for c in args.claims if c["id"].split(":", 1)[1] == number)
        pool = [t for t in c["tweets"] if t["tweet_id"] not in exclusions]
        for stratum in (
            "forecast words",
            ["source words", "missing context", "available quote or parent", "uniform"][i % 4],
        ):

            def eligible(t, stratum=stratum):
                return {
                    "forecast words": bool(FORECAST.search(t["text"])),
                    "source words": bool(SOURCE.search(t["text"])),
                    "missing context": bool(t["missing_parent"] or t["missing_quote"]),
                    "available quote or parent": bool(t["parent_text"] or t["quoted_text"]),
                    "uniform": True,
                }[stratum]

            subset = [t for t in pool if eligible(t)]
            if not pool:
                continue
            t = min(
                subset or pool,
                key=lambda t: digest(SEED + "|" + c["id"] + "|" + stratum + "|" + t["tweet_id"]),
            )
            pool.remove(t)
            exclusions.add(t["tweet_id"])
            key = digest(SEED + "|" + c["id"] + "|" + t["tweet_id"])[:12]
            row = {
                "ref": key,
                "claim_id": c["id"],
                "tweet_id": t["tweet_id"],
                "stratum": stratum if subset else "uniform fallback",
                "request_sha256": t["request_sha256"],
            }
            selected.append(row)
            ballot.append(
                {
                    "ref": key,
                    "question": c["title"],
                    "terms": c["native_yes_condition"],
                    "date": t["created_at"],
                    "text": t["text"],
                    "parent": t["parent_text"],
                    "quote": t["quoted_text"],
                    "missing_parent": t["missing_parent"],
                    "missing_quote": t["missing_quote"],
                    "media": t["has_media"],
                }
            )
    selected.sort(key=lambda r: r["ref"])
    ballot.sort(key=lambda r: r["ref"])
    frozen = [
        {k: r[k] for k in ("ref", "claim_id", "tweet_id", "request_sha256")} for r in selected
    ]
    key_hash = digest(json.dumps(frozen, sort_keys=True, separators=(",", ":")))
    data = {"seed": SEED, "locked_sha256": key_hash, "cases": selected}
    FIXTURE.write_text(json.dumps(data, indent=2) + "\n")
    (ROOT / "outputs/forecast-quality-ballot.json").write_text(
        json.dumps(ballot, ensure_ascii=False, indent=2)
    )
    print(key_hash, len(selected), Counter(r["stratum"] for r in selected))


def compare(snapshot, fixtures, *, allow_selection_change=False):
    snapshot_rows = {(c["id"], t["tweet_id"]): t for c in snapshot for t in c["tweets"]}
    checkpoint_ids = {
        (c["id"], t["tweet_id"])
        for c in snapshot
        for cp in c["checkpoints"]
        for t in contributors({**c, "headline": cp})
    }
    headline_ids = {(c["id"], t["tweet_id"]) for c in snapshot for t in contributors(c)}
    for path in fixtures:
        panel = json.loads(path.read_text())
        frozen = [
            {k: r[k] for k in ("ref", "claim_id", "tweet_id", "request_sha256")}
            for r in panel["cases"]
        ]
        assert (
            digest(json.dumps(frozen, sort_keys=True, separators=(",", ":")))
            == panel["locked_sha256"]
        )
        matrix = {g: Counter() for g in ("yes", "no", "abstain")}
        any_checkpoint = {g: Counter() for g in matrix}
        headline = {g: Counter() for g in matrix}
        misses, false_calls, filtered = [], [], []
        not_retrieved, changed_inputs = [], []
        for case in panel["cases"]:
            gold = case["review"] if case["review"] in ("yes", "no") else "abstain"
            tweet = snapshot_rows.get(identity(case))
            if tweet is None:
                if not allow_selection_change:
                    raise ValueError(f"Locked candidate was not retrieved: {identity(case)}")
                not_retrieved.append(case["ref"])
                any_checkpoint[gold]["abstain"] += 1
                headline[gold]["abstain"] += 1
                continue
            if tweet["request_sha256"] != case["request_sha256"]:
                if not allow_selection_change:
                    raise ValueError(f"First-pass input changed for {identity(case)}")
                changed_inputs.append(case["ref"])
                continue
            if not tweet["direct_exclusion"] and not (
                -1 <= tweet["direction"] < 0 or 0 < tweet["direction"] <= 1
            ):
                raise ValueError(f"Accepted post has no valid direction for {identity(case)}")
            called = (
                "abstain"
                if tweet["direct_exclusion"]
                else ("yes" if tweet["direction"] > 0 else "no")
            )
            matrix[gold][called] += 1
            key = identity(case)
            any_checkpoint[gold][called if key in checkpoint_ids else "abstain"] += 1
            headline[gold][called if key in headline_ids else "abstain"] += 1
            if called != "abstain" and key not in checkpoint_ids:
                filtered.append(
                    {
                        "ref": case["ref"],
                        "reason": "quotes odds"
                        if tweet["is_echo"]
                        else "missing context"
                        if tweet["context_tier"] != 1
                        else "other aggregate filter",
                    }
                )
            if gold != called:
                (misses if gold != "abstain" else false_calls).append(case["ref"])
        print(
            json.dumps(
                {
                    "panel": path.stem,
                    "not_retrieved": not_retrieved,
                    "changed_inputs_unevaluated": changed_inputs,
                    "classifier_matrix": matrix,
                    "any_checkpoint_matrix": any_checkpoint,
                    "headline_matrix": headline,
                    "misses": misses,
                    "false_calls": false_calls,
                    "filtered": filtered,
                }
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, default=ROOT / "_site/index.html")
    parser.add_argument("--exclude", type=Path, nargs="*", default=[])
    parser.add_argument(
        "--compare", type=Path, help="Compare a score-only snapshot with each locked panel"
    )
    parser.add_argument(
        "--allow-selection-change",
        action="store_true",
        help="Report missing candidates and unevaluable changed inputs separately",
    )
    args = parser.parse_args()
    if args.compare:
        compare(
            json.loads(args.compare.read_text())["claims"],
            [
                FIXTURE,
                FIXTURE.with_name("forecast_stress.json"),
                FIXTURE.with_name("forecast_negative.json"),
            ],
            allow_selection_change=args.allow_selection_change,
        )
    else:
        args.claims = hydrated(args.html)
        lock(args)
