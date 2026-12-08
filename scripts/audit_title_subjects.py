"""Replay an exploratory title-only subject heuristic against a frozen Explorer selection.

Run with the same local ClickHouse credentials and semantic-search cache as the
baseline. The bundle pickle must be one created locally by the study. Only the
subject gate changes. No stance scoring, training or publication is performed.
"""

from __future__ import annotations

import argparse
import json
import pickle
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from idea_markets.cohorts.replay import original_bundles
from idea_markets.cohorts.selection import read_manifest
from idea_markets.pipeline import _listing_to_claim_rule
from idea_markets.report import explorer
from idea_markets.retrieval import hybrid
from idea_markets.retrieval.clickhouse import WINDOW, _lexical_predicate
from idea_markets.retrieval.query import ClaimQuery, build_query

WORD = r"[A-Z][A-Za-z]+(?:-[A-Z][a-z]+)*"
PROPER = rf"{WORD}(?: {WORD}){{0,2}}"
VERSION = re.compile(rf"\b({WORD})[- ](\d{{1,2}}(?:\.\d+)?)(?=\b)(?![-\d])")
CALENDAR = {
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Sept",
    "Oct",
    "Nov",
    "Dec",
}


def experimental_subject(query: ClaimQuery) -> tuple[str, tuple[str, ...]] | None:
    if query.priority_pattern or query.alternative or query.named_model_mentions:
        return None
    title = re.split(r"(?i)\b(?:than|versus|before|after|by)\b|\?", query.semantic_text)[0]
    product = re.search(rf"\b(?:[Mm]odel|[Dd]evice|[Ss]ystem|units of) [“\"]?({PROPER})", title)
    if product:
        return "typed product", (product[1].lower(),)
    version = next((m for m in VERSION.finditer(title) if m[1] not in CALENDAR), None)
    if version:
        name, number = version.groups()
        versions = [number]
        if number.endswith(".0"):
            versions.append(number[:-2])
        aliases = tuple(f"{name.lower()}{sep}{n}" for n in versions for sep in (" ", "-", ""))
        return "versioned name", aliases
    vehicle = re.search(rf"\b\d+(?:st|nd|rd|th) ({PROPER})", title)
    if vehicle:
        words = vehicle[1].lower().split()
        return "ordinal designation", tuple(dict.fromkeys((" ".join(words), words[0])))
    acronym = re.search(r"\bfor ([A-Z][A-Z0-9-]{2,})\b", title)
    if acronym and any(char.isdigit() for char in acronym[1]):
        return "mixed designation", (acronym[1].lower(),)
    return None


def experimental_query(claim):
    baseline = build_query(claim)
    extraction = experimental_subject(baseline)
    if not extraction:
        return baseline
    _, group = extraction
    cues = tuple(c for c in baseline.concepts if c != group)
    return replace(baseline, concepts=(group, *cues), required_count=1)


class NoScores:
    def score(self, *args, **kwargs):
        return []


def compare(bundle, baseline_dir, dest, cache, controls):
    key = bundle.canonical_id
    listing = bundle.anchor.listing
    rule = _listing_to_claim_rule(listing, listing.listing_key)
    base_query = build_query(rule)
    extraction = experimental_subject(base_query)
    if not extraction and key not in controls:
        return None
    baseline = json.loads((baseline_dir / f"{key}.json").read_text())
    path = dest / f"{key}.json"
    if path.exists():
        return key
    ch = explorer.ClickHouse()
    sem = explorer.SemanticSearch(cache_dir=cache)
    try:
        gate = experimental_query(rule).patterns[0]
        params, _, original, _ = _lexical_predicate(base_query)
        bins = baseline["retrieval"]["bins"]
        counts = ch._rows(
            f"""SELECT countIf(named) AS named_total,
                       countIf(lex) AS lexical_total,
                       countIf(named AND lex) AS named_lexical
                FROM (SELECT match(full_text, unhex({{gate:String}})) AS named,
                             ({original}) AS lex FROM tweets_serving
                      PREWHERE is_retweet=0 AND {WINDOW})""",
            **params,
            gate=gate.encode().hex(),
            start=bins[0]["start"],
            end=bins[-1]["end"],
        )[0]
        result = explorer._build_claim(
            bundle, ch=ch, sem=sem, scorer=NoScores(), max_tweets=192, adaptive_budget=True
        )
    finally:
        ch.close()
        sem.close()
    if result is None:
        raise ValueError(f"Missing frozen checkpoint for {key}")
    claim, _, rows, _, cp = result
    ret = claim["retrieval"]
    assert ret["archive_snapshot"] == baseline["retrieval"]["archive_snapshot"]
    assert cp.model_dump(mode="json") == baseline["checkpoint"]
    ids = {r.tweet_id for r in rows}
    previous = {r["tweet_id"] for r in baseline["rows"]}
    if not extraction:
        assert ids == previous, f"Control drifted for {key}"
    report = {
        "id": key,
        "title": claim["title"],
        "extraction": extraction,
        "baseline_count": len(previous),
        "experimental_count": len(ids),
        "retained": len(ids & previous),
        "named_total": int(counts["named_total"]),
        "baseline_lex": int(counts["lexical_total"]),
        "named_baseline_lex": int(counts["named_lexical"]),
        "named_baseline_selected": sum(
            bool(re.search(gate, r["full_text"])) for r in baseline["rows"]
        ),
        "named_experimental_selected": sum(bool(re.search(gate, r.full_text)) for r in rows),
        "removed": sorted(previous - ids),
        "added": sorted(ids - previous),
        "retrieval": ret,
        "checkpoint": baseline["checkpoint"],
        "rows": [r.model_dump(mode="json") for r in rows],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report))
    tmp.replace(path)
    return key


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--bundles", type=Path)
    source.add_argument("--reference-manifest", type=Path)
    p.add_argument("--baseline-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--semantic-cache", type=Path, default=Path("outputs/semantic_cache"))
    p.add_argument("--control", action="append", default=[])
    p.add_argument("--plan", action="store_true")
    args = p.parse_args()
    if args.baseline_dir.resolve() == args.output_dir.resolve():
        p.error("Output must be a separate experimental directory")
    bundles = (
        original_bundles(args.reference_manifest, read_manifest(args.reference_manifest))
        if args.reference_manifest
        else pickle.loads(args.bundles.read_bytes())
    )
    if args.plan:
        for b in bundles:
            listing = b.anchor.listing
            q = build_query(_listing_to_claim_rule(listing, listing.listing_key))
            print(b.canonical_id, experimental_subject(q))
        return
    args.output_dir.mkdir(exist_ok=True, parents=True)
    with (
        patch.object(explorer, "build_query", experimental_query),
        patch.object(hybrid, "build_query", experimental_query),
        ThreadPoolExecutor(3) as pool,
    ):

        def run(b):
            return compare(b, args.baseline_dir, args.output_dir, args.semantic_cache, args.control)

        for result in pool.map(run, bundles):
            if result:
                print(result, flush=True)


if __name__ == "__main__":
    main()
