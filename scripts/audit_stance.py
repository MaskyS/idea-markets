"""Re-score a fixed diagnostic set of public posts with the pinned stance model."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from idea_markets.contracts import (
    CheckpointSpec,
    MarketListing,
    assert_as_of_causal,
    sha256_canonical,
)
from idea_markets.pipeline import _listing_to_claim_rule
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.signal.aggregator import explorer_exclusion
from idea_markets.stance import confirmation
from idea_markets.stance.jev import VERSION, JevScorer, direction_scores, validate

ROOT = Path(__file__).resolve().parents[1]
# Selected by reading public text. The expected sign concerns the author's claim-specific
# forecast, independent of settlement, prices, retrieval rank and Jev's numeric output.
CASES = {
    "manifold:hKB9iD8knG4R2RuSyyCu": {
        "1757172939600834760": "YES",
        "1763655589211631926": "YES",
        "1798506620458020975": "YES",
    },
    "polymarket:537692": {
        "1943019146461220896": "NO",
        "1927315671857180831": "exclude",
    },
    "polymarket:516938": {
        "1923394333312483429": "exclude",
    },
    "polymarket:516863": {
        "1957833661069377597": "exclude",
    },
    "kalshi:KXOAIANTH-40-OAI": {
        "2104891647628636588": "exclude",
        "1996390041158025302": "exclude",
    },
}


def replay(claim, store, scorer):
    key = claim["id"]
    platform, native_id = key.split(":", 1)
    final = max(datetime.fromisoformat(cp["t"]) for cp in claim["checkpoints"])
    checkpoint = CheckpointSpec(
        checkpoint_id="stance-audit",
        claim_id=key,
        cluster_id=key,
        t_utc=final,
        clock_kind="audit",
    )
    # Only the question, explicitly traded side and opening time enter the claim builder.
    listing = MarketListing(
        listing_key=key,
        native_id=native_id,
        platform=platform,
        title=claim["title"],
        description="OpenAI" if key == "kalshi:KXOAIANTH-40-OAI" else "",
        open_ts=claim["open_ts"],
        fetched_at=final,
        outcome_type="binary",
    )
    rule = _listing_to_claim_rule(listing, key)
    cutoff = final - timedelta(seconds=checkpoint.embargo_seconds)
    rows = store.hydrate(CASES[key], cutoff, checkpoint)
    missing = CASES[key].keys() - rows.keys()
    if missing:
        raise ValueError(f"Audit IDs unavailable in this export/window: {sorted(missing)}")
    edges = store.edges(rows, listing.open_ts, cutoff)
    for row in rows.values():
        row.parent_tweet_id = edges.get((row.tweet_id, "reply"), row.parent_tweet_id)
        row.quoted_tweet_id = edges.get((row.tweet_id, "quote"), row.quoted_tweet_id)
    linked_ids = {i for r in rows.values() for i in (r.parent_tweet_id, r.quoted_tweet_id) if i}
    linked = store.hydrate(linked_ids, cutoff, checkpoint)
    for row in rows.values():
        for field, target in (("parent", row.parent_tweet_id), ("quoted", row.quoted_tweet_id)):
            if context := linked.get(target):
                assert_as_of_causal(context.created_at, row.created_at)
                if field == "parent":
                    row.parent_text, row.parent_created_at = context.full_text, context.created_at
                else:
                    row.quoted_text = context.full_text
    for j in scorer.score(rule, checkpoint, rows.values()):
        reason = explorer_exclusion(j.rel, j.act, j.already_done, j.direction)
        observed = "exclude" if reason else ("YES" if j.direction > 0 else "NO")
        row = rows[j.tweet_id]
        print(
            json.dumps(
                {
                    "claim": key,
                    "tweet_id": j.tweet_id,
                    "expected": CASES[key][j.tweet_id],
                    "observed": observed,
                    "rel": j.rel,
                    "act": j.act,
                    "direction": round(j.direction, 4),
                    "already_done": j.already_done,
                    "exclusion": reason,
                    "reply_context": bool(row.parent_text),
                    "quote_context": bool(row.quoted_text),
                    "model": j.model_id,
                    "scorer": VERSION,
                    "judgment_key": j.judgment_key,
                }
            )
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=ROOT / "site" / "snapshot.json")
    parser.add_argument("--cache", type=Path, default=ROOT / "outputs" / "stance_audit_cache")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--confirmations",
        action="store_true",
        help="Replay recorded independent confirmation decisions.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Hydrate current public text and call Jev on cache misses.",
    )
    args = parser.parse_args()
    if not args.live:
        recorded = json.loads((ROOT / "fixtures/archive/stance_audit.json").read_bytes())
        if args.confirmations:
            for case in recorded["confirmation_cases"]:
                answers = validate(case["response"], confirmation.LEGACY_QUESTIONS)
                position = answers["position"]["choice"]
                p_side = answers["position"]["probabilities"][position]
                p_forecast = answers["voice"]["probabilities"]["forecast"]
                included = position in ("yes", "no") and p_side >= 0.70 and p_forecast >= 0.70
                print(
                    json.dumps(
                        {
                            "claim": case["claim"],
                            "tweet_id": case["tweet_id"],
                            "expected": case["expected"],
                            "position": position,
                            "p_side": p_side,
                            "p_forecast": p_forecast,
                            "independent_result": position.upper() if included else "exclude",
                        }
                    )
                )
            return
        for case in recorded["cases"]:
            request = case["request_sha256"]
            key, post = case["claim"], case["tweet_id"]
            if sha256_canonical([request, key, post, "original", False]) != case["judgment_key"]:
                raise ValueError("Mismatched case identity")
            answers = validate(case["response"])
            pos, neg = (
                [answers[k]["probabilities"][str(i)] for i in range(5)] for k in ("dir", "dir_neg")
            )
            direction, _ = direction_scores(pos, neg)
            rel, act, done = (
                answers["rel"]["noul"],
                answers["act"]["choice"],
                answers["done"]["noul"],
            )
            reason = explorer_exclusion(rel, act, done, direction)
            print(
                json.dumps(
                    {
                        "claim": key,
                        "tweet_id": post,
                        "expected": CASES[key][post],
                        "observed": "exclude" if reason else ("YES" if direction > 0 else "NO"),
                        "direction": round(direction, 4),
                        "rel": rel,
                        "act": act,
                        "already_done": done,
                        "exclusion": reason,
                        "judgment_key": case["judgment_key"],
                    }
                )
            )
        return
    claims = {c["id"]: c for c in json.loads(args.snapshot.read_bytes())["claims"]}
    store, scorer = ClickHouse(), JevScorer(args.cache)
    try:
        store.assert_snapshot()
        for key in CASES:
            replay(claims[key], store, scorer)
        store.assert_snapshot()
    finally:
        store.close()
        scorer.close()


if __name__ == "__main__":
    main()
