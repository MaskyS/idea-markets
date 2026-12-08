"""Rank within each open-time bin and attach only earlier, locally permitted context."""

import re
from collections import Counter, defaultdict
from datetime import timedelta
from urllib.parse import urlsplit

from idea_markets.contracts import (
    EchoTier,
    assert_as_of_causal,
    assert_no_outcome_fields,
    verify_snowflake_timestamp,
)

from .query import build_query

PLATFORM = re.compile(
    r"(?i:\b(?:polymarket|kalshi|manifold(?:\s*markets?|\.markets)|metaculus|predictit|betfair)\b|"
    r"\b(?:betting|market|bookmaker(?:'s)?) odds\b|\bodds (?:have |just )?(?:moved|shortened|lengthened)\b|"
    r"\b(?:trading|priced) at \d+(?:\.\d+)?\s*(?:%|cents?))|\bKX[A-Z]{3,}-\w+"
)


_VENUE_ACCOUNTS = {"manifoldmarkets", "kalshi", "polymarket", "metaculus", "predictit"}


def _venue_link(url):
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host in {"twitter.com", "x.com", "mobile.twitter.com"}:
        handle = parsed.path.strip("/").split("/", 1)[0].casefold()
        return handle in _VENUE_ACCOUNTS
    return bool(PLATFORM.search(host))


def explicit_echo(tweet):
    return bool(
        PLATFORM.search(tweet.full_text)
        or any(_venue_link(url) for url in tweet.expanded_urls)
        or any(_venue_link(url) for url in re.findall(r"https?://[^\s<>]+", tweet.full_text))
    )


def rrf(*rankings):
    scores = defaultdict(float)
    for ranks in rankings:
        for rank, key in enumerate(dict.fromkeys(ranks), start=1):
            scores[key] += 1 / (60 + rank)
    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))


def copy_clusters(tweets):
    """Assign each post to its earliest matching lineage as of its publication.

    A later bridge can join one previous group, but can never rewrite the two
    earlier roots. This keeps every historical checkpoint stable when extended.
    """
    roots, tokens, by_word, by_url, exact = {}, {}, defaultdict(set), {}, {}
    order = {}
    for row in sorted(tweets, key=lambda r: (r.created_at, r.tweet_id)):
        key = row.tweet_id
        order[key] = len(order)
        words = re.findall(r"\w+", row.full_text.casefold())
        normalized = " ".join(words)
        matches = set()
        if normalized:
            matches.add(exact.setdefault(normalized, key))
        for url in filter(None, row.expanded_urls):
            matches.add(by_url.setdefault(url, key))
        bag = tokens[key] = frozenset(words)
        if len(bag) >= 6:
            for other in set().union(*(by_word[w] for w in bag)):
                b = tokens[other]
                if len(bag & b) >= 0.85 * len(bag | b):
                    matches.add(other)
            for w in bag:
                by_word[w].add(key)
        roots[key] = min((roots[m] for m in matches if m != key), key=order.get, default=key)
    return roots


def propagate_lineage(tweets, tiers):
    """Propagate measured exposure over available causal links, including attributed odds."""
    exposed = {key for key, tier in tiers.items() if tier != EchoTier.NONE}
    children = defaultdict(list)
    by_id = {r.tweet_id: r for r in tweets}
    for row in tweets:
        for pid in (row.parent_tweet_id, row.quoted_tweet_id):
            if pid in by_id and by_id[pid].created_at <= row.created_at:
                children[pid].append(row.tweet_id)
    queue = list(exposed)
    while queue:
        for child in children[queue.pop()]:
            if child not in exposed:
                exposed.add(child)
                tiers[child] = EchoTier.X4_EXPOSED_GRAPH
                queue.append(child)
    return tiers


def retrieve(
    claim,
    checkpoint,
    store,
    semantic=None,
    *,
    bin_width=timedelta(days=7),
    limit=30,
    jump_times=(),
    archive_only=False,
    diagnostics=None,
    query=None,
):
    """Pass known market jump instants for the 24h media sensitivity flag (past jumps only)."""
    for record in (claim, checkpoint):
        assert_no_outcome_fields(vars(record), "retrieval")
    if (checkpoint.claim_id, checkpoint.cluster_id) != (claim.claim_id, claim.cluster_id):
        raise ValueError("checkpoint/claim mismatch")
    if checkpoint.embargo_seconds < 0 or bin_width <= timedelta(0) or not 1 <= limit <= 1000:
        raise ValueError("invalid retrieval configuration")
    check_snapshot = getattr(store, "assert_snapshot", None)
    if check_snapshot:
        check_snapshot()
    step = timedelta(microseconds=1)
    cutoff = checkpoint.t_utc - timedelta(seconds=checkpoint.embargo_seconds)
    terms = tuple(
        dict.fromkeys(
            filter(
                None,
                (
                    claim.predicate or claim.canonical_question,
                    *claim.aliases,
                    *claim.opposing_terms,
                ),
            )
        )
    )
    supplied_query = query is not None
    query = query or build_query(claim)
    claim_lexical = getattr(store, "claim_lexical", None)
    bins = []
    jumps = tuple(jump_times)
    selected, context = {}, {}
    start = claim.open_ts
    while start <= cutoff:
        end = min(cutoff, start + bin_width - step)
        if claim_lexical:
            lexical, matches = claim_lexical(query, start, end, limit)
        else:
            lexical = store.lexical_ids(
                query.concepts[0] if supplied_query else terms, start, end, limit
            )
            matches = None
        rankings = [lexical]
        neighbors = []
        if semantic is not None:
            neighbors = semantic.search(
                query.semantic_text, start, end, limit, export_ids=store.export_ids
            )
            rankings.append(neighbors)
        # Hydrate the bounded union before truncating. Semantic-only neighbors in the
        # live store must have a local subject anchor before they can consume a slot.
        scores = rrf(*rankings)
        pool = store.hydrate(list(scores), end, checkpoint)
        hits = {}
        lexical_set = set(lexical)
        for key in scores:
            row = pool.get(key)
            if row is None:
                continue
            needs_anchor = (supplied_query and not claim_lexical) or (
                claim_lexical and key not in lexical_set
            )
            if needs_anchor and not query.semantic_anchor(row.full_text):
                continue
            hits[key] = row
            if len(hits) == limit:
                break
        bins.append(
            {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "lexical_matches": matches,
                "lexical_returned": len(lexical),
                "semantic_returned": len(neighbors),
                "selected": len(hits),
            }
        )
        links = store.edges(hits, start, end)
        for key, row in hits.items():
            assert_no_outcome_fields(vars(row), "candidate")
            assert_as_of_causal(row.created_at, end)
            if row.created_at < start:
                raise ValueError("hit precedes requested bin")
            row.parent_tweet_id = links.get((key, "reply"), row.parent_tweet_id)
            row.quoted_tweet_id = links.get((key, "quote"), row.quoted_tweet_id)
        ids = {pid for r in hits.values() for pid in (r.parent_tweet_id, r.quoted_tweet_id) if pid}
        parents = store.hydrate(ids, end, checkpoint)
        for key, row in hits.items():
            row.time_bin, row.rrf_score = start.isoformat(), scores[key]
            row.channel = (
                "hybrid"
                if key in lexical and any(key in r for r in rankings[1:])
                else "lexical"
                if key in lexical
                else "semantic"
            )
            selected[key] = row
            for kind, pid in (("parent", row.parent_tweet_id), ("quoted", row.quoted_tweet_id)):
                parent = parents.get(pid)
                if parent is None or (archive_only and not parent.has_archive):
                    continue
                assert_as_of_causal(parent.created_at, row.created_at, context="linked context")
                context[pid] = parent
                if kind == "parent":
                    row.parent_text, row.parent_created_at = parent.full_text, parent.created_at
                else:
                    row.quoted_text = parent.full_text
        start += bin_width

    all_rows = {**context, **selected}
    if archive_only:
        all_rows = {k: r for k, r in all_rows.items() if r.has_archive}
    tiers = {}
    for key, row in all_rows.items():
        assert_no_outcome_fields(vars(row), "graph")
        assert_as_of_causal(row.created_at, checkpoint.t_utc, checkpoint.embargo_seconds)
        if not verify_snowflake_timestamp(key, row.created_at, 2):
            raise ValueError(f"Snowflake timestamp mismatch for {key}")
        verified_self_thread = row.is_reply and row.context_tier == 1
        row.is_reply = bool(row.is_reply or row.parent_tweet_id or row.full_text.startswith("@"))
        # A one-hop expansion does not recursively hydrate a grandparent.
        row.context_tier = (
            2
            if (
                (row.is_reply and not row.parent_text and not verified_self_thread)
                or (row.quoted_tweet_id and not row.quoted_text)
            )
            else 1
        )
        if key not in selected:
            row.channel = "graph"
        tiers[key] = EchoTier.NONE
        if explicit_echo(row):
            tiers[key] = EchoTier.X1_EXPLICIT
        elif row.has_media and any(
            timedelta(0) <= row.created_at - j <= timedelta(days=1) for j in jumps
        ):
            tiers[key] = EchoTier.X3_MEDIA_JUMP
    propagate_lineage(all_rows.values(), tiers)
    result = [r for r in all_rows.values() if r.created_at >= claim.open_ts]
    clusters = copy_clusters(result)
    for row in result:
        row.echo_tier, row.copy_cluster_id = tiers[row.tweet_id], clusters[row.tweet_id]
    if check_snapshot:
        check_snapshot()
    if diagnostics is not None:
        diagnostics.update(
            bins=bins,
            lexical_matches=sum(b["lexical_matches"] for b in bins) if claim_lexical else None,
            lexical_returned=sum(b["lexical_returned"] for b in bins),
            semantic_returned=sum(b["semantic_returned"] for b in bins),
            channels=dict(sorted(Counter(row.channel for row in result).items())),
        )
    return sorted(result, key=lambda r: (r.created_at, r.tweet_id))
