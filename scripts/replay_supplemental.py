"""Replay the additive named-subject lane from saved Explorer selections without rerunning primary search."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from idea_markets.cohorts.selection import atomic_write
from idea_markets.contracts import CandidateTweet, CheckpointSpec, ClaimRule
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.election_search import add_election_selection
from idea_markets.retrieval.semantic import SemanticSearch
from idea_markets.retrieval.supplement import supplement_selection


def replay(path, cohort, output, cache, version, depth_multiplier=1):
    saved = json.loads(path.read_text())
    diag = saved["retrieval"]
    if version < 3 and diag.get("supplemental_version"):
        raise ValueError(f"{path} is already supplemented")
    if version == 3 and (
        diag.get("supplemental_version") != 2 or diag.get("selection_version") == 3
    ):
        raise ValueError(f"{path} must contain the version 2 selection")
    store = ClickHouse(snapshot_id=diag["archive_snapshot"])
    semantic = SemanticSearch(cache_dir=cache) if diag["mode"] == "hybrid" else None
    try:
        store.assert_snapshot()
        rule = ClaimRule.model_validate(saved["rule"])
        cp = CheckpointSpec.model_validate(saved["checkpoint"])
        old = [CandidateTweet.model_validate(x) for x in saved["rows"]]
        if version == 4:
            rows, retrieval = add_election_selection(
                rule, cp, store, semantic, old, diag, directional_overflow=True
            )
            added = retrieval["directional_overflow_ids"]
        elif version == 3:
            rows, retrieval = add_election_selection(
                rule, cp, store, semantic, old, diag, depth_multiplier=depth_multiplier
            )
            added = retrieval["election_ids"]
        else:
            rows, retrieval = supplement_selection(
                rule, cp, store, semantic, old, diag, version=version
            )
            added = retrieval["supplemental_ids"]
        old_ids = {t.tweet_id for t in old}
        new_ids = {t.tweet_id for t in rows}
        assert old_ids <= new_ids and new_ids - old_ids == set(added)
        assert len(rows) == len(old) + len(added) == len(new_ids)
        output_data = {
            **saved,
            "title": saved.get("title", rule.canonical_question),
            "cohort": saved.get("cohort", cohort),
            "before": len(old),
            "after": len(rows),
            "added": added,
            "removed": [],
            "rows": [r.model_dump(mode="json") for r in rows],
            "retrieval": retrieval,
            "domain": saved.get("domain", rule.domain.value),
        }
        atomic_write(output / path.name, json.dumps(output_data).encode())
        return path.stem, len(old), len(added)
    finally:
        store.close()
        if semantic:
            semantic.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, default=Path("outputs/selections/reference"))
    parser.add_argument("--expansion-dir", type=Path, default=Path("outputs/selections/expansion"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/supplemental-all"))
    parser.add_argument("--semantic-cache", type=Path, default=Path("outputs/semantic_cache"))
    parser.add_argument("--version", type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument(
        "--v2-dir",
        type=Path,
        default=Path("outputs/supplemental-v2"),
        help="Merged V2 candidate files for --version 3",
    )
    parser.add_argument(
        "--v3-dir",
        type=Path,
        default=Path("outputs/popular-all"),
        help="Merged V3 candidate files for --version 4",
    )
    parser.add_argument(
        "--double-depth",
        action="store_true",
        help="Research sensitivity: double version 3 window quotas with unchanged upstream pools",
    )
    parser.add_argument(
        "--claim",
        action="append",
        default=[],
        help="Restrict a diagnostic replay to a supplied claim ID",
    )
    args = parser.parse_args()
    if args.double_depth and args.version != 3:
        parser.error("--double-depth applies only to version 3")
    sources = [
        (p, cohort)
        for d, cohort in ((args.reference_dir, "reference"), (args.expansion_dir, "expansion"))
        for p in sorted(d.glob("*.json"))
    ]
    if args.version == 3:
        sources = [(p, None) for p in sorted(args.v2_dir.glob("*.json"))]
    if args.version == 4:
        sources = [(p, None) for p in sorted(args.v3_dir.glob("*.json"))]
    if args.claim:
        wanted = set(args.claim)
        sources = [(p, c) for p, c in sources if p.stem in wanted]
        if {p.stem for p, _ in sources} != wanted:
            parser.error("Unknown requested claim")
    if not sources or len({p.stem for p, _ in sources}) != len(sources):
        parser.error("Expected distinct saved claim files")
    if args.output_dir.resolve() in {
        args.reference_dir.resolve(),
        args.expansion_dir.resolve(),
        args.v2_dir.resolve() if args.version == 3 else None,
        args.v3_dir.resolve() if args.version == 4 else None,
    }:
        parser.error("Output must be distinct from registered selections")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        jobs = [
            pool.submit(
                replay,
                p,
                cohort,
                args.output_dir,
                args.semantic_cache,
                args.version,
                2 if args.double_depth else 1,
            )
            for p, cohort in sources
        ]
        from concurrent.futures import as_completed

        for job in as_completed(jobs):
            print(*job.result(), flush=True)


if __name__ == "__main__":
    main()
