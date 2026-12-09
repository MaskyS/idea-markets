"""Score reviewed open contracts against a checksum-verified public archive release."""

import argparse
import hashlib
import json
import re
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import duckdb
from build_pages import LATEST, download, read_json

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import CandidateTweet, CheckpointSpec, ClaimRule, Domain
from idea_markets.contracts.firewall import assert_as_of_causal
from idea_markets.report.explorer import _retrieve_evidence
from idea_markets.signal.aggregator import REVIEWED_FORECAST_POLICY, aggregate
from idea_markets.stance.contract_terms import REVIEWED_YES_CONDITIONS
from idea_markets.stance.jev import JevScorer

WINDOW = timedelta(days=90)
EMBARGO = timedelta(hours=1)
BUDGET = 96
PRIOR_PROBABILITY = 0.5
PRIOR_WEIGHT = 5.0


def instant(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("Market timestamps require an explicit timezone")
    return t.astimezone(UTC)


def iso(t):
    return t.isoformat().replace("+00:00", "Z") if t else None


def subject_predicate(aliases):
    """Match every distinctive word of one reviewer-supplied alias, in any order."""
    alternatives, params = [], []
    for alias in aliases:
        words = [
            w
            for w in re.findall(r"\w+", alias.casefold())
            if w not in {"a", "an", "the", "and", "of", "in", "for", "to", "by", "on", "at"}
        ]
        if not words:
            continue
        for word in words:
            stem = (
                word[:-1]
                if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is"))
                else word
            )
            params.append(r"(?i)\b" + re.escape(stem) + (r"s?" if len(stem) > 3 else "") + r"\b")
        alternatives.append("(" + " AND ".join(["regexp_matches(full_text, ?)"] * len(words)) + ")")
    if not alternatives:
        raise ValueError("Reviewed subject aliases are required for every open question")
    return " OR ".join(alternatives), params


@contextmanager
def reviewed_condition(key, condition):
    """Register the open contract in the scorer's native terms field for this serial CLI call."""
    previous = REVIEWED_YES_CONDITIONS.get(key)
    REVIEWED_YES_CONDITIONS[key] = condition
    try:
        yield
    finally:
        if previous is None:
            del REVIEWED_YES_CONDITIONS[key]
        else:
            REVIEWED_YES_CONDITIONS[key] = previous


class PublicPosts:
    """Local retrieval store restricted to the release’s public authors and causal time range."""

    def __init__(self, path, eligible, start, end):
        self.db = duckdb.connect()
        self.db.execute("SET TimeZone='UTC'")
        self.db.execute(
            "CREATE TEMP TABLE members AS SELECT unnest(?::VARCHAR[]) AS id", [eligible]
        )
        self.db.execute(
            """
            CREATE TEMP TABLE posts AS
            SELECT tweet_id, account_id, created_at, full_text,
                   reply_to_tweet_id AS parent_tweet_id, quoted_tweet_id, conversation_id,
                   coalesce(reply_to_account_id=account_id, false) AS self_reply,
                   reply_to_account_id IS NOT NULL OR reply_to_tweet_id IS NOT NULL AS is_reply,
                   len(media)>0 AS has_media, len(archive_upload_ids)>0 AS has_archive,
                   list_transform(urls, lambda u: coalesce(u."2", u."1")) AS expanded_urls
            FROM read_parquet(?) SEMI JOIN members ON members.id=account_id
            WHERE created_at BETWEEN ? AND ? AND retweeted_tweet_id IS NULL
              AND NOT starts_with(full_text, 'RT @')
            """,
            [str(path), start, end],
        )
        self.aliases = ()

    def close(self):
        self.db.close()

    def claim_lexical(self, query, start, end, limit):
        expressions = ["regexp_matches(full_text, ?)"] * len(query.patterns)
        params = list(query.patterns)
        required, where_params = subject_predicate(self.aliases)
        rank = " + ".join(f"CAST({e} AS INTEGER)" for e in expressions)
        rows = self.db.execute(
            "SELECT tweet_id, count(*) OVER () AS matches FROM posts "
            f"WHERE created_at BETWEEN ? AND ? AND ({required}) "
            f"ORDER BY ({rank}) DESC, md5(tweet_id), tweet_id LIMIT ?",
            [start, end, *where_params, *params, limit],
        ).fetchall()
        return [r[0] for r in rows], rows[0][1] if rows else 0

    def edges(self, ids, start, end):
        # Tweet rows already carry both native relationship pointers.
        return {}

    def hydrate(self, ids, end, checkpoint):
        if not ids:
            return {}
        rows = self.db.execute(
            "SELECT * FROM posts WHERE tweet_id IN (SELECT unnest(?::VARCHAR[])) AND created_at<=?",
            [list(ids), end],
        )
        names = [col[0] for col in rows.description]
        result = {}
        for values in rows.fetchall():
            row = dict(zip(names, values, strict=True))
            row["is_reply"] = row["is_reply"] or row["full_text"].startswith("@")
            self_reply = row.pop("self_reply")
            row["context_tier"] = 2 if row["is_reply"] and not self_reply else 1
            result[row["tweet_id"]] = CandidateTweet(
                **row, checkpoint_id=checkpoint.checkpoint_id, claim_id=checkpoint.claim_id
            )
        return result


def study_questions(markets):
    """Keep near-match event definitions independent of the venues’ diverging settlement rules."""
    cases = []
    seen = set()
    for section, field in (("claims", "yes_condition"), ("near_matches", "shared_yes_condition")):
        for claim in markets.get(section, []):
            key = claim["id"]
            if key in seen:
                raise ValueError(f"Duplicate claim ID {key}")
            seen.add(key)
            if not claim.get(field, "").strip():
                raise ValueError(f"{key} requires {field}")
            cases.append((claim, field))
    return cases


def score_claim(claim, store, scorer, as_of, *, condition_field="yes_condition"):

    # Explicitly project only public question wording, side, search terms and listing open times.
    # Price histories, quote changes, turnover and settlement signals never reach the model.
    title, condition = claim["title"].strip(), claim[condition_field].strip()
    if not title or not condition:
        raise ValueError("A reviewed open question and its prospective YES condition are required")
    opened = max(instant(v["opened_at"]) for v in claim["venues"])
    cutoff = as_of - EMBARGO
    base = {
        "p_yes": None,
        "n_authors": None,
        "n_posts": None,
        "n_sampled": None,
        "as_of": iso(as_of),
        "latest_post_at": None,
        "n_matches": None,
    }
    if opened > as_of:
        return {**base, "status": "opened_after_archive"}
    if opened > cutoff:
        return {**base, "status": "embargoed"}
    start = max(opened, cutoff - WINDOW)
    key = str(claim["id"])
    rule = ClaimRule(
        claim_id=key,
        cluster_id=key,
        native_question=title,
        canonical_question=f'The answer to "{title}" will be YES.',
        negated_question=f'The answer to "{title}" will be NO.',
        open_ts=start,
        domain=Domain(claim.get("domain", "mixed_other")),
    )
    cp = CheckpointSpec(
        checkpoint_id=f"{key}:{iso(as_of)}",
        claim_id=key,
        cluster_id=key,
        clock_kind="observed",
        t_utc=as_of,
        embargo_seconds=3600,
    )
    # Compile lexical terms from the event title. Keep administrative boilerplate out of search.
    search_rule = rule.model_copy(update={"canonical_question": title})
    store.aliases = tuple(claim.get("search_terms", []))
    candidates, diagnostics = _retrieve_evidence(search_rule, cp, [as_of], store, None, BUDGET)
    for post in candidates:
        assert_as_of_causal(post.created_at, as_of, 3600)
    with reviewed_condition(key, condition):
        judgments = scorer.score(rule, cp, candidates) if candidates else []
    sig = aggregate(
        cp, judgments, evidence_policy=REVIEWED_FORECAST_POLICY,
        prior_pi=PRIOR_PROBABILITY, prior_k0=PRIOR_WEIGHT,
    )
    count = sum(b["lexical_matches"] for b in diagnostics["bins"] if not b.get("skipped"))
    return {
        **base,
        "status": "historical_estimate" if sig.n_authors else "no_qualifying_evidence",
        "p_yes": round(sig.p_tw, 5) if sig.n_authors else None,
        "n_authors": sig.n_authors,
        "n_posts": sig.n_tweets_used,
        "n_sampled": len(candidates),
        "n_matches": count,
        "latest_post_at": iso(sig.max_tweet_ts),
    }


def verified_release(release, manifest, tweets, cache):
    if (
        release["export_id"] != manifest["export_id"]
        or manifest["publication"]["status"] != "published"
    ):
        raise ValueError("Public release metadata disagree")
    entry = manifest["files"]["tweets"]
    if tweets is None:
        cache.mkdir(parents=True, exist_ok=True)
        cached = cache / entry["path"]
        tweets = cached if cached.exists() else download(manifest, "tweets", cache)
    if tweets.stat().st_size != entry["bytes"]:
        raise ValueError("Parquet file size differs from release")
    with tweets.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("Parquet hash differs from release")
    return tweets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markets", type=Path, default=Path("outputs/open-markets.json"))
    parser.add_argument("--out", type=Path, default=Path("outputs/open-archive.json"))
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--tweets", type=Path, help="Previously downloaded current public Parquet file"
    )
    inputs.add_argument(
        "--release-dir",
        type=Path,
        help="Directory containing the current public release tweets.parquet",
    )
    parser.add_argument("--cache", type=Path, default=Path("outputs/open-archive"))
    args = parser.parse_args()
    raw = args.markets.read_bytes()
    markets = json.loads(raw)
    market_as_of = instant(markets["as_of"])
    release = read_json(LATEST)
    manifest = read_json(release["manifest_url"])
    local = args.release_dir / "tweets.parquet" if args.release_dir else args.tweets
    tweets = verified_release(release, manifest, local, args.cache / release["export_id"])
    entry = manifest["files"]["tweets"]
    archive_as_of = datetime.fromisoformat(entry["max_created_at"]).replace(tzinfo=UTC)
    as_of = min(archive_as_of, market_as_of)
    scorer = JevScorer(
        args.cache / "jev",
        workers=12,
        confirm_forecasts=True,
        ground_direct_clauses=True,
        check_election_contests=True,
        review_forecasts=True,
    )
    store = PublicPosts(
        tweets, release["eligible_account_ids"], as_of - WINDOW - EMBARGO, as_of - EMBARGO
    )
    by_id = {}
    try:
        for claim, field in study_questions(markets):
            key = str(claim["id"])
            by_id[key] = score_claim(claim, store, scorer, as_of, condition_field=field)
            print(key, by_id[key]["status"], by_id[key]["n_sampled"], flush=True)
    finally:
        store.close()
        scorer.close()
    current = read_json(LATEST)
    if (
        args.markets.read_bytes() != raw
        or current["export_id"] != release["export_id"]
        or set(current["eligible_account_ids"]) != set(release["eligible_account_ids"])
    ):
        raise RuntimeError("Market inputs or public archive release changed during scoring")
    payload = {
        "schema_version": 1,
        "market_snapshot_sha256": hashlib.sha256(raw).hexdigest(),
        "as_of": iso(market_as_of),
        "archive_as_of": iso(archive_as_of),
        "generated_at": iso(datetime.now(UTC)),
        "release_id": release["export_id"],
        "archive_manifest_url": release["manifest_url"],
        "archive_sha256": entry["sha256"],
        "model": PINNED_JEV_MODEL,
        "window_days": WINDOW.days,
        "embargo_seconds": 3600,
        "sample_limit": BUDGET,
        "policy": REVIEWED_FORECAST_POLICY,
        "prior_probability": PRIOR_PROBABILITY,
        "prior_weight": PRIOR_WEIGHT,
        "by_id": by_id,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=args.out.parent, delete=False) as temp:
        json.dump(payload, temp, indent=2, ensure_ascii=False, allow_nan=False)
        temp.write("\n")
    Path(temp.name).replace(args.out)


if __name__ == "__main__":
    main()
