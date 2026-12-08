"""Measure independent, directional phrase probes against frozen Explorer candidates.

Run from the project root with uv run python scripts/audit_major_claims.py.
Each printout counts original posts, including questions and reports. --details prints
archive text for local inspection. The probe vocabulary is fixed per question.
"""

import argparse
import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse
from idea_markets.retrieval.election import election_position_pattern
from idea_markets.retrieval.query import build_query

PARTY = r"\b(dems?|democrat(s|ic)?|republicans?|gop|midterms?|2026|both chambers|congress)\b"
CONTROL = r"\b(win(s|ning)?|lose|losing|lost|take|flip(s|ping)?|hold|keep|retake|control|capture|sweep|majorit(y|ies))\b"
FUTURE = r"\b(will|won.t|gonna|going to|unlikely|expect|predict|think|bet|likely|never|probably|can.t|might)\b"


def nearby(left, right, gap=45):
    return f"({left}.{{0,{gap}}}{right}|{right}.{{0,{gap}}}{left})"


PROBES = {
    "polymarket:562802": [nearby(r"\bhouse\b", CONTROL), PARTY],
    "polymarket:562793": [nearby(r"\bsenate\b", CONTROL), PARTY],
    "polymarket:253591": [
        r"\b(trump|harris|kamala) (will|won.t|is (going to|gonna)|cannot|can.t|is likely to|is probably going to) (win|lose|be (the )?(next )?president)\b",
    ],
    "polymarket:253727": [
        r"\b(popular vote|national popular vote|national vote|most votes nationwide)\b",
        r"\b(win(s|ning)?|won.t|lose|losing|trump|harris|kamala|democrats|republicans|gop)\b",
    ],
    "kalshi:TIKTOKBAN-24DEC31": [
        r"tik[ -]?tok|bytedance",
        nearby(FUTURE, r"\b(ban(ned)?|shut down|go dark|get sold|sell|forced sale)\b"),
    ],
    "polymarket:2589812": [
        r"\b(fed|fomc|powell|rates?)\b",
        r"\b(october|next meeting|this meeting|this month)\b",
        r"\b(pause|hold|unchanged|cut|hike|skip|stay put|no change|no move)\b",
    ],
    "polymarket:1467766": [
        r"\b(oil|wti|crude|brent|barrel)\b",
        r"(\$\s*([1-9][0-9]{2}|[1-9][0-9])\b|\b(triple digits|three digits)\b)",
        r"\b(will|won.t|gonna|think|expect|cross|break|hit|headed|heading|going|bet|prediction|target)\b",
    ],
}


# Read in the original archive and absent from the pre-audit hybrid candidate sets.
# An overlapping House/Senate post is two claim-post pairs, one author statement.
EXAMPLES = {
    "polymarket:562802": {
        "1948836898161434852",
        "2112206386410979399",
        "2113201071766360482",
        "2114858159848485059",
    },
    "polymarket:562793": {"2113013508543848464", "2113201071766360482", "2114858159848485059"},
    "polymarket:253591": {
        "1806793906719256919",
        "1812253980925280417",
        "1821651984400998753",
        "1840087190786978271",
    },
    "polymarket:253727": {"1847057295462867234"},
}


def compare_lexical(store, claim, probe_ids):
    """Hold each historical scoring quota fixed; replay lexical ranking without semantic calls."""
    pattern = election_position_pattern(claim["title"])
    if not pattern:
        return
    query = build_query(SimpleNamespace(canonical_question=claim["title"]))
    baseline, production, all_positions = set(), set(), set()
    plain_query = replace(query, priority_pattern=None)
    alternatives = {4: set(), 2: set()}
    for bucket in claim["retrieval"]["bins"]:
        start, end = (datetime.fromisoformat(bucket[k]) for k in ("start", "end"))
        quota = bucket["score_budget"]
        initial, _ = store.claim_lexical(plain_query, start, end, quota)
        ranked, _ = store.claim_lexical(query, start, end, quota)
        production.update(ranked)
        rows = store._rows(
            "SELECT tweet_id FROM tweets_serving PREWHERE is_retweet=0 AND "
            + WINDOW
            + " WHERE match(full_text, {pattern:String}) ORDER BY cityHash64(tweet_id), tweet_id",
            start=start.isoformat(),
            end=end.isoformat(),
            pattern=pattern,
        )
        side = [r["tweet_id"] for r in rows]
        all_positions.update(side)
        baseline.update(initial)
        for divisor, revised in alternatives.items():
            reserve = max(1, quota // divisor) if quota else 0
            combined = dict.fromkeys([*side[:reserve], *initial, *side[reserve:]])
            revised.update(list(combined)[:quota])
    examples = EXAMPLES[claim["id"]]

    def metrics(ids):
        return {
            "total": len(ids),
            "probe": len(ids & probe_ids),
            "examples": sorted(ids & examples),
        }

    print(
        json.dumps(
            {
                "claim": claim["id"],
                "comparison": "lexical; original maximum quota in each bin",
                "position_pool": len(all_positions),
                "read_examples": len(examples),
                "baseline": metrics(baseline),
                "production": metrics(production),
                **{f"reserve_1_in_{k}": metrics(ids) for k, ids in alternatives.items()},
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=Path("site/snapshot.json"))
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--compare", action="store_true", help="Replay same-quota lexical arms")
    args = parser.parse_args()
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_text())["claims"]}
    store = ClickHouse()
    try:
        print("ClickHouse snapshot", store.assert_snapshot(), flush=True)
        for claim_id, patterns in PROBES.items():
            claim = claims[claim_id]
            start = datetime.fromisoformat(claim["retrieval"]["bins"][0]["start"])
            end = datetime.fromisoformat(claim["headline"]["t"]) - timedelta(hours=1)
            # ClickHouse decodes HTTP parameters as an escaped field before RE2.
            params = {
                f"p{i}": "(?is)" + pattern.replace("\\", "\\\\")
                for i, pattern in enumerate(patterns)
            }
            clause = " AND ".join("match(full_text, {" + name + ":String})" for name in params)
            rows = store._rows(
                "SELECT tweet_id, created_at, full_text FROM tweets_serving "
                f"PREWHERE is_retweet=0 AND {WINDOW} WHERE {clause} ORDER BY created_at, tweet_id",
                **params,
                start=start.isoformat(),
                end=end.isoformat(),
            )
            selected = {t["tweet_id"] for t in claim["tweets"]}
            allowed = store.export_ids({r["tweet_id"] for r in rows}, start, end)
            original = [r for r in rows if r["tweet_id"] in allowed]
            overlap = len(allowed & selected)
            print(
                claim_id,
                "probe",
                len(allowed),
                "scored",
                overlap,
                "outside",
                len(allowed) - overlap,
                flush=True,
            )
            if args.compare:
                compare_lexical(store, claim, allowed)
            if args.details:
                for row in original:
                    print(
                        json.dumps(
                            {"claim": claim_id, "selected": row["tweet_id"] in selected, **row}
                        )
                    )
        store.assert_snapshot()
    finally:
        store.close()


if __name__ == "__main__":
    main()
