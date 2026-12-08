"""Sample the ranks of a frozen candidate directory and optionally count independent entity spellings.

The input is one JSON per claim, including zero-candidate files, with id, title,
domain, before, after, retrieval, rule and rows as saved by the Explorer replay.
Queries and ranks are never regenerated. The optional entity counts use the
frozen raw archive under the corresponding claim's original search window.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from idea_markets.contracts import ClaimRule
from idea_markets.retrieval.clickhouse import WINDOW, ClickHouse, _lexical_predicate
from idea_markets.retrieval.query import build_query


def sample_question(item):
    rows = sorted(item["rows"], key=lambda t: (t["created_at"], t["tweet_id"]))
    fifths = min(5, len(rows))
    posts = []
    for j in range(fifths):
        chunk = rows[j * len(rows) // fifths : (j + 1) * len(rows) // fifths]
        post = min(chunk, key=lambda t: (-t["rrf_score"], t["tweet_id"]))
        posts.append({k: post[k] for k in ("tweet_id", "created_at", "channel", "rrf_score")})
    query = item["retrieval"]["query"]
    return {
        "id": item["id"],
        "title": item["title"],
        "fixed": item["before"],
        "adaptive": item["after"],
        "lexical_matches": sum(b["lexical_matches"] for b in item["retrieval"]["bins"]),
        "required": query["concepts"][: query["required_count"]],
        "posts": posts,
    }


def compare_entity(item, pattern, archive):
    query = build_query(ClaimRule.model_validate(item["rule"]))
    assert query.describe() == item["retrieval"]["query"], "query implementation drifted"
    params, _, gate, _ = _lexical_predicate(query)
    bins = item["retrieval"]["bins"]
    counts = archive._rows(
        f"""SELECT countIf(named) AS named_mentions, uniqExactIf(account_id,named) AS named_authors,
                   countIf(lex) AS lexical, countIf(named AND lex) AS named_lexical,
                   countIf(named AND selected) AS named_selected
            FROM (SELECT account_id, match(full_text, unhex({{probe:String}})) AS named,
                         ({gate}) AS lex, tweet_id IN (SELECT arrayJoin(
                             JSONExtract({{ids:String}}, 'Array(String)'))) AS selected
                  FROM tweets_serving PREWHERE is_retweet=0 AND {WINDOW})""",
        **params,
        probe=pattern.encode().hex(),
        ids=[r["tweet_id"] for r in item["rows"]],
        start=bins[0]["start"],
        end=bins[-1]["end"],
    )[0]
    assert int(counts["lexical"]) == sum(b["lexical_matches"] for b in bins)
    return {"pattern": pattern, "selected": item["after"], **{k: int(v) for k, v in counts.items()}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--probe", nargs=2, action="append", default=[], metavar=("CLAIM_ID", "RE2"))
    args = p.parse_args()
    items = {
        x["id"]: x
        for f in sorted(args.directory.glob("*.json"))
        if (x := json.loads(f.read_text()))
    }
    groups = {"0": [], "1–24": [], "25–96": [], "97+": []}
    for x in items.values():
        n = x["after"]
        groups["0" if n == 0 else "1–24" if n <= 24 else "25–96" if n <= 96 else "97+"].append(x)
    samples = {}
    for label, group in groups.items():
        group.sort(key=lambda x: (x["after"], x["id"]))
        indices = sorted({round(j * (len(group) - 1) / 4) for j in range(5)}) if group else []
        samples[label] = [sample_question(group[i]) for i in indices]
    probes = {}
    if args.probe:
        archive = ClickHouse()
        try:
            digest = archive.assert_snapshot()
            for key, pattern in args.probe:
                assert items[key]["retrieval"]["archive_snapshot"] == digest
                probes[key] = compare_entity(items[key], pattern, archive)
        finally:
            archive.close()
    print(
        json.dumps(
            {
                "questions": len(items),
                "fixed": sum(x["before"] for x in items.values()),
                "adaptive": sum(x["after"] for x in items.values()),
                "channels": dict(Counter(r["channel"] for x in items.values() for r in x["rows"])),
                "bucket_counts": {k: len(v) for k, v in groups.items()},
                "samples": samples,
                "independent_subject_probes": probes,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
