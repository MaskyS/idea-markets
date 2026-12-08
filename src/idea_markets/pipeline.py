"""Unified end-to-end orchestrator connecting S1-S3 (venues/matching/frame) with S4-S9 (archive/eval/report)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from idea_markets import ARCHIVE_SNAPSHOT_MAX_UTC, PINNED_JEV_MODEL, SCHEMA_VERSION
from idea_markets.contracts import (
    CheckpointSpec,
    ClaimRule,
    ControlResult,
    Domain,
    MarketListing,
    OutcomeRecord,
    OutcomeType,
    Platform,
    PricePoint,
    RunManifest,
    SignalVariant,
    sha256_canonical,
    write_models_jsonl,
)
from idea_markets.controls.suite import empty_placebo, negation_flip, physical_truncation
from idea_markets.evaluate.inference import Observation
from idea_markets.frame.outcomes import (
    build_outcome_record,
    read_sealed_outcomes,
    write_sealed_outcomes,
)
from idea_markets.frame.sampler import generate_checkpoints
from idea_markets.matching.matcher import MatchInput, cluster_events, generate_candidates
from idea_markets.report.generator import generate_report
from idea_markets.retrieval.clickhouse import ClickHouse
from idea_markets.retrieval.hybrid import retrieve
from idea_markets.retrieval.semantic import SemanticSearch
from idea_markets.signal.aggregator import aggregate
from idea_markets.stance.contract_terms import REVIEWED_YES_CONDITIONS
from idea_markets.stance.jev import JevScorer
from idea_markets.venues.base import HttpClient, RawCache, VenueError, VenueResolution, as_of_price
from idea_markets.venues.kalshi import (
    KalshiAdapter,
)
from idea_markets.venues.kalshi import (
    parse_resolution as parse_kalshi_resolution,
)
from idea_markets.venues.manifold import (
    ManifoldAdapter,
    is_objective_binary,
)
from idea_markets.venues.manifold import (
    parse_resolution as parse_manifold_resolution,
)
from idea_markets.venues.metaculus import MetaculusAdapter
from idea_markets.venues.polymarket import (
    PolymarketAdapter,
)
from idea_markets.venues.polymarket import (
    parse_resolution as parse_poly_resolution,
)

STOPWORDS = frozenset(
    {
        "will",
        "the",
        "before",
        "after",
        "what",
        "when",
        "does",
        "have",
        "with",
        "from",
        "that",
        "this",
        "into",
        "over",
        "under",
        "more",
        "than",
        "less",
        "2024",
        "2025",
        "2026",
        "year",
        "month",
        "end",
        "any",
        "its",
    }
)


def _extract_predicate_and_aliases(title: str) -> tuple[str, list[str]]:
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']{2,}", title)
    informative = [t for t in tokens if t.lower() not in STOPWORDS]
    deduped: list[str] = []
    seen: set[str] = set()
    for t in informative:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            deduped.append(t)
    predicate = deduped[0] if deduped else title[:24]
    return predicate, deduped[1:4]


def _listing_to_claim_rule(listing: MarketListing, cluster_id: str) -> ClaimRule:
    predicate, aliases = _extract_predicate_and_aliases(listing.title)
    question = listing.title.strip()
    side = listing.description.strip() if listing.platform == Platform.KALSHI else ""
    if side:
        # Discovery can already have appended Kalshi's yes_sub_title to the event question.
        question = question.removesuffix(f" ({side})")
        target = f'The YES contract is "{side}" for the question "{question}".'
        positive = f"{target} This contract will pay YES."
        negative = f"{target} This contract will pay NO."
    else:
        positive = f'The answer to "{question}" will be YES.'
        negative = f'The answer to "{question}" will be NO.'
    return ClaimRule(
        claim_id=listing.listing_key,
        cluster_id=cluster_id,
        canonical_question=positive,
        negated_question=negative,
        native_question=f"{question} ({side})" if side else question,
        subject=predicate,
        predicate=predicate,
        aliases=aliases,
        outcome_type=listing.outcome_type,
        options=listing.options,
        domain=listing.domain,
        open_ts=listing.open_ts,
        scheduled_deadline_ts=listing.scheduled_close_ts,
        rule_version="binary-claim-v2",
        rule_sha256=sha256_canonical([
            positive, negative, listing.scheduled_close_ts,
            REVIEWED_YES_CONDITIONS.get(listing.listing_key), listing.rules_sha256,
        ]),
    )


class _InMemoryFileCorpus:
    """Offline corpus adapter reading a physical JSONL file for truncation verification."""

    def __init__(self, path: Path) -> None:
        self.rows = {
            str(r["tweet_id"]): r
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
            for r in (json.loads(line),)
        }

    def lexical_ids(
        self, terms: list[str], start: datetime, end: datetime, limit: int
    ) -> list[str]:
        lows = [t.lower() for t in terms if t]

        def rank(row: dict[str, Any]) -> int:
            txt = str(row.get("full_text", "")).lower()
            return sum(t in txt for t in lows)

        hits = [
            r
            for r in self.rows.values()
            if start <= datetime.fromisoformat(str(r["created_at"])) <= end and rank(r) > 0
        ]
        hits.sort(key=lambda r: (-rank(r), str(r["created_at"]), str(r["tweet_id"])))
        return [str(r["tweet_id"]) for r in hits[:limit]]

    def hydrate(
        self, ids: list[str], end: datetime, checkpoint: CheckpointSpec
    ) -> dict[str, Any]:
        from idea_markets.contracts import CandidateTweet

        out: dict[str, Any] = {}
        for k in ids:
            r = self.rows.get(str(k))
            if r and datetime.fromisoformat(str(r["created_at"])) <= end:
                row = {
                    **r,
                    "claim_id": checkpoint.claim_id,
                    "checkpoint_id": checkpoint.checkpoint_id,
                }
                row.pop("reply_to_tweet_id", None)
                out[str(k)] = CandidateTweet.model_validate(row)
        return out

    def edges(
        self, ids: list[str], start: datetime, end: datetime
    ) -> dict[tuple[str, str], str]:
        return {
            (str(k), kind): str(self.rows[str(k)][field])
            for k in ids
            if str(k) in self.rows
            for kind, field in (("reply", "parent_tweet_id"), ("quote", "quoted_tweet_id"))
            if self.rows[str(k)].get(field)
        }

    def export_ids(self, ids: list[str], start: datetime, end: datetime) -> set[str]:
        return {
            str(k)
            for k in ids
            if str(k) in self.rows
            and start <= datetime.fromisoformat(str(self.rows[str(k)]["created_at"])) <= end
        }


def run_offline_e2e(output_dir: Path) -> dict[str, Any]:
    """Run a full deterministic offline E2E pipeline (S1-S9) and write report + manifest."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)

    # 1. Synthetic multi-venue listings (clean post-cutoff Oct-Nov 2026 + pre-cutoff)
    specs = [
        (
            "polymarket:e2e_ai_1",
            Platform.POLYMARKET,
            "Will AcmeAI release Model-Z before Nov 15, 2026?",
            Domain.AI_ML,
            datetime(2026, 10, 15, tzinfo=UTC),
            datetime(2026, 11, 15, tzinfo=UTC),
            1,
            0.58,
            "AcmeAI Model-Z benchmark passed internal eval, release imminent",
        ),
        (
            "kalshi:KXACME-26NOV",
            Platform.KALSHI,
            "AcmeAI releases Model-Z before November 15, 2026?",
            Domain.AI_ML,
            datetime(2026, 10, 15, tzinfo=UTC),
            datetime(2026, 11, 15, tzinfo=UTC),
            1,
            0.55,
            "AcmeAI Model-Z looks clearly ready to ship this week",
        ),
        (
            "manifold:e2e_fed_1",
            Platform.MANIFOLD,
            "Will the Federal Reserve cut rates by 25+ bps in Oct 2026?",
            Domain.MACRO_FINANCE,
            datetime(2026, 10, 1, tzinfo=UTC),
            datetime(2026, 10, 29, tzinfo=UTC),
            0,
            0.62,
            "Federal Reserve inflation hot, unlikely to cut rates in Oct",
        ),
        (
            "polymarket:e2e_tech_1",
            Platform.POLYMARKET,
            "Will OpenCompute ship Gen4 cluster before Nov 18, 2026?",
            Domain.TECH_STARTUPS,
            datetime(2026, 10, 16, tzinfo=UTC),
            datetime(2026, 11, 18, tzinfo=UTC),
            1,
            0.44,
            "OpenCompute Gen4 cluster racks confirmed shipping ahead of schedule",
        ),
        (
            "kalshi:KXMACRO-26NOV",
            Platform.KALSHI,
            "Will US CPI exceed 3.5% in October 2026 release?",
            Domain.MACRO_FINANCE,
            datetime(2026, 10, 14, tzinfo=UTC),
            datetime(2026, 11, 13, tzinfo=UTC),
            0,
            0.48,
            "US CPI shelter cooling fast, no way it exceeds 3.5%",
        ),
        (
            "polymarket:e2e_sports_sentinel",
            Platform.POLYMARKET,
            "Will Harbor FC win the Nov 14 2026 cup match?",
            Domain.SPORTS_SENTINEL,
            datetime(2026, 10, 20, tzinfo=UTC),
            datetime(2026, 11, 14, tzinfo=UTC),
            1,
            0.51,
            "",
        ),
    ]

    listings: list[MarketListing] = []
    prices_by_key: dict[str, list[PricePoint]] = {}
    resolutions_by_key: dict[str, VenueResolution] = {}
    corpus_rows: list[dict[str, Any]] = []
    tid_seq = 2045000000000000000

    for key, plat, title, dom, t_open, t_close, y_val, p_mkt, sample_txt in specs:
        native_id = key.split(":", 1)[1]
        listings.append(
            MarketListing(
                listing_key=key,
                platform=plat,
                native_id=native_id,
                title=title,
                outcome_type=OutcomeType.BINARY,
                open_ts=t_open,
                scheduled_close_ts=t_close,
                actual_close_ts=t_close,
                native_volume=Decimal(120000),
                native_volume_unit="USD",
                participants_count=150,
                domain=dom,
                fetched_at=now,
                rules_sha256=sha256_canonical(title),
            )
        )
        prices_by_key[key] = [
            PricePoint(
                listing_key=key,
                platform=plat,
                effective_at=t_open + timedelta(days=2),
                prob=p_mkt,
                source_kind="midpoint",
            ),
            PricePoint(
                listing_key=key,
                platform=plat,
                effective_at=t_close - timedelta(days=7, hours=2),
                prob=p_mkt,
                source_kind="midpoint",
            ),
            PricePoint(
                listing_key=key,
                platform=plat,
                effective_at=t_close - timedelta(hours=2),
                prob=0.99 if y_val == 1 else 0.01,
                source_kind="midpoint",
            ),
        ]
        resolutions_by_key[key] = VenueResolution(
            listing_key=key,
            is_decisive=True,
            y_binary=y_val,
            resolution_ts=t_close,
            source="offline_e2e",
        )
        if sample_txt:
            for author_idx in range(6):
                tid_seq += 1 << 22
                dt = t_close - timedelta(days=8, hours=author_idx + 1)
                ms = int(dt.timestamp() * 1000) - 1288834974657
                tid = str((ms << 22) + author_idx)
                corpus_rows.append(
                    {
                        "tweet_id": tid,
                        "account_id": f"acct_{author_idx}",
                        "created_at": dt.isoformat(),
                        "full_text": f"{sample_txt} (note {author_idx})",
                        "is_reply": False,
                        "reply_to_tweet_id": None,
                        "quoted_tweet_id": None,
                        "conversation_id": tid,
                        "expanded_urls": [],
                        "has_media": False,
                        "has_archive": True,
                    }
                )
            # Add 1 explicit Polymarket echo tweet + 1 post-checkpoint future canary
            dt_echo = t_close - timedelta(days=8, hours=10)
            ms_e = int(dt_echo.timestamp() * 1000) - 1288834974657
            corpus_rows.append(
                {
                    "tweet_id": str((ms_e << 22) + 99),
                    "account_id": "acct_echo",
                    "created_at": dt_echo.isoformat(),
                    "full_text": f"Polymarket odds on {title[:30]} just hit 65%!",
                    "is_reply": False,
                    "reply_to_tweet_id": None,
                    "quoted_tweet_id": None,
                    "conversation_id": None,
                    "expanded_urls": ["https://polymarket.com/event/test"],
                    "has_media": False,
                    "has_archive": False,
                }
            )
            dt_fut = t_close - timedelta(days=5)  # AFTER fixed_7d checkpoint!
            ms_f = int(dt_fut.timestamp() * 1000) - 1288834974657
            corpus_rows.append(
                {
                    "tweet_id": str((ms_f << 22) + 100),
                    "account_id": "acct_future",
                    "created_at": dt_fut.isoformat(),
                    "full_text": f"FUTURE CANARY: {sample_txt}",
                    "is_reply": False,
                    "reply_to_tweet_id": None,
                    "quoted_tweet_id": None,
                    "conversation_id": None,
                    "expanded_urls": [],
                    "has_media": False,
                    "has_archive": False,
                }
            )

    # 2. Match & cluster
    m_inputs = [MatchInput.from_listing(item) for item in listings]
    matches = generate_candidates(m_inputs[:2], m_inputs[1:])
    clusters = cluster_events([item.listing_key for item in listings], matches)

    # 3. Sealed outcomes S3x
    outcome_records: list[OutcomeRecord] = []
    for item in listings:
        rec = build_outcome_record(
            item.listing_key,
            clusters[item.listing_key],
            resolutions_by_key[item.listing_key],
            prices_by_key[item.listing_key],
        )
        if rec is not None:
            outcome_records.append(rec)
    write_sealed_outcomes(outcome_records, output_dir)
    sealed_map = {r.claim_id: r for r in read_sealed_outcomes(output_dir, reader_stage="S7")}

    # 4. Write corpus JSONL and run S4 -> S5 (offline stub Jev) -> S6 -> S7 -> S8 -> S9
    corpus_path = output_dir / "offline_corpus.jsonl"
    with corpus_path.open("w", encoding="utf-8") as f:
        for row in corpus_rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    source = _InMemoryFileCorpus(corpus_path)
    scorer = JevScorer(output_dir / "jev_cache", offline=True)

    observations: list[Observation] = []
    controls: list[ControlResult] = []
    first_claim_cp: tuple[ClaimRule, CheckpointSpec, list[Any]] | None = None

    try:
        for item in listings:
            cid = clusters[item.listing_key]
            rule = _listing_to_claim_rule(item, cid)
            outcome = sealed_map[item.listing_key]
            cps = generate_checkpoints(
                rule.claim_id,
                rule.cluster_id,
                item.open_ts,
                item.scheduled_close_ts or outcome.t_star_ts,
            )
            fixed_7d = [cp for cp in cps if cp.clock_kind == "fixed_7d"]
            cp = fixed_7d[0] if fixed_7d else cps[0]
            cands = retrieve(rule, cp, source, limit=50)
            judgments = scorer.score(rule, cp, cands)
            if first_claim_cp is None and cands:
                first_claim_cp = (rule, cp, cands)

            quote = as_of_price(prices_by_key[item.listing_key], cp.t_utc)
            if not quote.ok or quote.point is None:
                continue

            for variant in (SignalVariant.NOECHO, SignalVariant.ALL, SignalVariant.ECHO_ONLY):
                sig = aggregate(cp, judgments, prior_pi=0.5, variant=variant)
                observations.append(
                    Observation.from_contracts(
                        cp, sig, quote.point, outcome, domain=item.domain
                    )
                )

        if first_claim_cp is not None:
            rule0, cp0, cands0 = first_claim_cp

            def _trunc_run(path: Path, checkpoint: CheckpointSpec):
                replay = retrieve(rule0, checkpoint, _InMemoryFileCorpus(path), limit=50)
                return aggregate(checkpoint, scorer.score(rule0, checkpoint, replay))

            controls.append(physical_truncation(corpus_rows, cp0, _trunc_run))
            controls.append(negation_flip(rule0, cp0, cands0[:5], scorer))
            empty_sig = aggregate(cp0, [], prior_pi=0.5, variant=SignalVariant.NOECHO)
            placebo_sig = aggregate(cp0, [], prior_pi=0.5, variant=SignalVariant.PLACEBO)
            controls.append(empty_placebo(empty_sig, placebo_sig))
    finally:
        scorer.close()

    report_out = generate_report(
        observations,
        controls,
        output_dir,
        study_label="Offline E2E Verification Study",
        draws=200,
    )
    write_models_jsonl(listings, output_dir / "listings.jsonl")
    manifest = RunManifest(
        run_id=f"offline-e2e-{now.strftime('%Y%m%dT%H%M%SZ')}",
        stage="S1-S9",
        schema_version=SCHEMA_VERSION,
        created_at=now,
        config_hash=sha256_canonical({"mode": "offline_e2e", "n_listings": len(listings)}),
        archive_cutoff_utc=ARCHIVE_SNAPSHOT_MAX_UTC,
        jev_model_id=PINNED_JEV_MODEL,
        row_counts={
            "listings": len(listings),
            "observations": len(observations),
            "controls": len(controls),
        },
    )
    (output_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return {
        "output_dir": str(output_dir),
        "n_listings": len(listings),
        "n_observations": len(observations),
        "controls_passed": all(c.passed for c in controls),
        "report": report_out,
    }


def run_live_mini_pilot(
    output_dir: Path,
    *,
    max_per_venue: int = 3,
    max_tweets_per_checkpoint: int = 12,
    use_semantic: bool = False,
) -> dict[str, Any]:
    """Run a real live end-to-end mini-pilot across Polymarket, Kalshi, Manifold, ClickHouse & Jev."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    archive_max = datetime.fromisoformat(ARCHIVE_SNAPSHOT_MAX_UTC)

    client = HttpClient(cache=RawCache(output_dir / "http_cache"))
    poly = PolymarketAdapter(client)
    kalshi = KalshiAdapter(client)
    manifold = ManifoldAdapter(client)
    metaculus = MetaculusAdapter(client)
    meta_cap = metaculus.capability_check()

    selected: list[tuple[MarketListing, list[PricePoint], VenueResolution]] = []

    # 1. Polymarket: top volume resolved binary in 2025-2026 before archive_max
    try:
        for listing, raw in poly.discover(closed=True, limit=40):
            if len([x for x in selected if x[0].platform == Platform.POLYMARKET]) >= max_per_venue:
                break
            if listing.outcome_type != OutcomeType.BINARY:
                continue
            res = parse_poly_resolution(raw)
            if not res.is_decisive or res.resolution_ts is None:
                continue
            if not (datetime(2025, 1, 1, tzinfo=UTC) <= res.resolution_ts <= archive_max):
                continue
            if (res.resolution_ts - listing.open_ts) < timedelta(days=10):
                continue
            pts = poly.fetch_price_history(raw, fidelity_minutes=1440)
            if not pts:
                continue
            selected.append((listing, pts, res))
    except (VenueError, OSError, ValueError) as exc:  # pragma: no cover - defensive live run
        (output_dir / "polymarket_warning.txt").write_text(str(exc), encoding="utf-8")

    # 2. Manifold: top resolved objective binary before archive_max
    try:
        for listing, raw in manifold.discover(limit=30):
            if len([x for x in selected if x[0].platform == Platform.MANIFOLD]) >= max_per_venue:
                break
            if not is_objective_binary(raw):
                continue
            res = parse_manifold_resolution(raw)
            if not res.is_decisive or res.resolution_ts is None:
                continue
            if not (datetime(2024, 6, 1, tzinfo=UTC) <= res.resolution_ts <= archive_max):
                continue
            if (res.resolution_ts - listing.open_ts) < timedelta(days=10):
                continue
            # Use bounded bet sample for live mini-pilot speed
            bets = list(manifold.iter_bets(listing.native_id, page_size=500, max_pages=4))
            from idea_markets.venues.manifold import reconstruct_curve

            curve = reconstruct_curve(bets, listing.listing_key)
            if curve.points:
                selected.append((listing, curve.points, res))
    except (VenueError, OSError, ValueError) as exc:  # pragma: no cover
        (output_dir / "manifold_warning.txt").write_text(str(exc), encoding="utf-8")

    # 3. Kalshi: live + historical cutoff verified; fetch settled non-MVE with candles
    try:
        for listing, raw in kalshi.discover(
            status="settled",
            page_size=50,
            max_pages=2,
            include_historical=False,
        ):
            if len([x for x in selected if x[0].platform == Platform.KALSHI]) >= max_per_venue:
                break
            res = parse_kalshi_resolution(raw)
            if not res.is_decisive or res.resolution_ts is None:
                continue
            if not (datetime(2025, 1, 1, tzinfo=UTC) <= res.resolution_ts <= archive_max):
                continue
            if (res.resolution_ts - listing.open_ts) < timedelta(days=10):
                continue
            pts = kalshi.fetch_candles(raw, period_minutes=1440)
            if pts:
                selected.append((listing, pts, res))
    except (VenueError, OSError, ValueError) as exc:  # pragma: no cover
        (output_dir / "kalshi_warning.txt").write_text(str(exc), encoding="utf-8")

    listings = [x[0] for x in selected]
    m_inputs = [MatchInput.from_listing(item) for item in listings]
    matches = generate_candidates(m_inputs, m_inputs) if len(m_inputs) > 1 else []
    clusters = cluster_events([item.listing_key for item in listings], matches)

    outcome_records: list[OutcomeRecord] = []
    for listing, pts, res in selected:
        rec = build_outcome_record(listing.listing_key, clusters[listing.listing_key], res, pts)
        if rec is not None:
            outcome_records.append(rec)
    write_sealed_outcomes(outcome_records, output_dir)
    sealed_map = {r.claim_id: r for r in read_sealed_outcomes(output_dir, reader_stage="S7")}

    ch = ClickHouse()
    sem = SemanticSearch() if use_semantic else None
    scorer = JevScorer(output_dir / "jev_cache", offline=False)

    observations: list[Observation] = []
    controls: list[ControlResult] = []
    total_candidates = 0
    total_jev_tokens = 0

    try:
        trunc_done = False
        for listing, pts, _res in selected:
            if listing.listing_key not in sealed_map:
                continue
            outcome = sealed_map[listing.listing_key]
            rule = _listing_to_claim_rule(listing, clusters[listing.listing_key])
            cps = generate_checkpoints(
                rule.claim_id,
                rule.cluster_id,
                listing.open_ts,
                min(listing.scheduled_close_ts or outcome.t_star_ts, outcome.t_star_ts),
            )
            # Pick the checkpoint with a valid fresh market quote
            chosen_cp: CheckpointSpec | None = None
            chosen_pt: PricePoint | None = None
            for cp in cps:
                if cp.t_utc >= outcome.t_star_ts:
                    continue
                q = as_of_price(pts, cp.t_utc)
                if q.ok and q.point is not None:
                    chosen_cp, chosen_pt = cp, q.point
                    break
            if chosen_cp is None or chosen_pt is None:
                continue

            cands = retrieve(rule, chosen_cp, ch, semantic=sem, limit=max_tweets_per_checkpoint)
            total_candidates += len(cands)
            judgments = scorer.score(rule, chosen_cp, cands) if cands else []
            total_jev_tokens += sum(j.input_tokens + j.output_tokens for j in judgments)

            for variant in (SignalVariant.NOECHO, SignalVariant.ALL):
                sig = aggregate(chosen_cp, judgments, prior_pi=0.5, variant=variant)
                observations.append(
                    Observation.from_contracts(
                        chosen_cp, sig, chosen_pt, outcome, domain=listing.domain
                    )
                )

            if not trunc_done and cands:
                # Run live physical truncation control on real retrieved tweets + 1 synthetic future canary
                raw_rows = [
                    {
                        "tweet_id": c.tweet_id,
                        "account_id": c.account_id,
                        "created_at": c.created_at.isoformat(),
                        "full_text": c.full_text,
                        "is_reply": c.is_reply,
                        "reply_to_tweet_id": c.parent_tweet_id,
                        "quoted_tweet_id": c.quoted_tweet_id,
                        "conversation_id": c.conversation_id,
                        "expanded_urls": c.expanded_urls,
                        "has_media": c.has_media,
                        "has_archive": c.has_archive,
                    }
                    for c in cands[:5]
                ]
                dt_fut = chosen_cp.t_utc + timedelta(days=1)
                ms_f = int(dt_fut.timestamp() * 1000) - 1288834974657
                raw_rows.append(
                    {
                        **raw_rows[0],
                        "tweet_id": str((ms_f << 22) + 7),
                        "created_at": dt_fut.isoformat(),
                    }
                )

                def _live_trunc(path: Path, checkpoint: CheckpointSpec, r_local=rule):
                    replay = retrieve(
                        r_local, checkpoint, _InMemoryFileCorpus(path), limit=max_tweets_per_checkpoint
                    )
                    return aggregate(checkpoint, scorer.score(r_local, checkpoint, replay))

                controls.append(physical_truncation(raw_rows, chosen_cp, _live_trunc))
                controls.append(negation_flip(rule, chosen_cp, cands[:3], scorer))
                trunc_done = True
    finally:
        scorer.close()
        ch.close()
        if sem is not None:
            sem.close()
        client.close()

    report_out = generate_report(
        observations,
        controls,
        output_dir,
        study_label="Live Mini-Pilot: Polymarket + Kalshi + Manifold vs. Community Archive (25.6M tweets, jev-1.14.0)",
        draws=200,
    )
    write_models_jsonl(listings, output_dir / "listings.jsonl")
    manifest = RunManifest(
        run_id=f"live-mini-pilot-{now.strftime('%Y%m%dT%H%M%SZ')}",
        stage="S1-S9-LIVE",
        schema_version=SCHEMA_VERSION,
        created_at=now,
        config_hash=sha256_canonical(
            {
                "mode": "live_mini_pilot",
                "max_per_venue": max_per_venue,
                "max_tweets_per_checkpoint": max_tweets_per_checkpoint,
                "use_semantic": use_semantic,
            }
        ),
        archive_cutoff_utc=ARCHIVE_SNAPSHOT_MAX_UTC,
        jev_model_id=PINNED_JEV_MODEL,
        row_counts={
            "listings": len(listings),
            "observations": len(observations),
            "candidates": total_candidates,
            "jev_tokens": total_jev_tokens,
            "controls": len(controls),
        },
        notes=[f"metaculus_status={meta_cap.status.value}: {meta_cap.reason}"],
    )
    (output_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return {
        "output_dir": str(output_dir),
        "n_listings": len(listings),
        "n_observations": len(observations),
        "total_candidates": total_candidates,
        "total_jev_tokens": total_jev_tokens,
        "controls_passed": all(c.passed for c in controls),
        "metaculus_status": meta_cap.status.value,
        "report": report_out,
    }
