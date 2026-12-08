"""S3 seeded stratified frame builder, pilot sampler, and checkpoint generator.

Frame rules (STUDY_SPEC 3.1, REVIEW_FABLE frame section):
- liquidity floors on cumulative native volume / participants, per platform;
- the as-of market price at the *first* checkpoint must lie in [0.05, 0.95];
- each exclusion is counted once, at the first rule it fails (an ordered waterfall);
- inclusion probabilities are recorded: certainty units get 1.0, the stratified tail gets
  n_h / N_h (simple random sampling without replacement within stratum h).

The sampler never reads outcomes. Checkpoints that need t_star (life fractions on
retrospective trajectories) take an explicit ``life_end`` argument from the caller.
"""

from __future__ import annotations

import random
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from idea_markets.contracts import (
    CheckpointSpec,
    ListingStatus,
    MarketListing,
    OutcomeType,
    Platform,
    PricePoint,
    sha256_canonical,
)
from idea_markets.venues.base import DEFAULT_MAX_STALENESS, as_of_price
from idea_markets.venues.domain import domain_group

CLEAN_CUTOFF_UTC = datetime(2026, 10, 14, tzinfo=UTC)
ARCHIVE_CUTOFF_UTC = datetime(2026, 11, 22, 7, 11, 27, tzinfo=UTC)
DEFAULT_SEED = 20261208
FIXED_HORIZONS: tuple[tuple[str, timedelta], ...] = (
    ("fixed_90d", timedelta(days=90)),
    ("fixed_30d", timedelta(days=30)),
    ("fixed_7d", timedelta(days=7)),
    ("fixed_1d", timedelta(days=1)),
)
LIFE_FRACTIONS: tuple[tuple[str, float], ...] = (
    ("life_25", 0.25),
    ("life_50", 0.50),
    ("life_75", 0.75),
    ("life_90", 0.90),
)
WATERFALL_ORDER: tuple[str, ...] = (
    "input",
    "not_resolved",
    "unsupported_outcome_type",
    "missing_deadline",
    "below_liquidity_floor",
    "resolves_after_archive_cutoff",
    "no_checkpoint_in_life",
    "no_price_at_first_checkpoint",
    "stale_price_at_first_checkpoint",
    "outside_uncertainty_band",
    "eligible",
)


@dataclass(frozen=True)
class LiquidityFloor:
    min_volume: Decimal | None = None
    min_participants: int | None = None


DEFAULT_FLOORS: dict[Platform, LiquidityFloor] = {
    Platform.POLYMARKET: LiquidityFloor(min_volume=Decimal(50_000)),
    Platform.KALSHI: LiquidityFloor(min_volume=Decimal(50_000)),
    Platform.MANIFOLD: LiquidityFloor(min_participants=50),
    Platform.METACULUS: LiquidityFloor(min_participants=50),
}


@dataclass(frozen=True)
class FrameConfig:
    seed: int = DEFAULT_SEED
    floors: Mapping[Platform, LiquidityFloor] = field(default_factory=lambda: DEFAULT_FLOORS)
    uncertainty_band: tuple[float, float] = (0.05, 0.95)
    max_staleness: timedelta = DEFAULT_MAX_STALENESS
    clean_cutoff: datetime = CLEAN_CUTOFF_UTC
    archive_cutoff: datetime = ARCHIVE_CUTOFF_UTC
    embargo_seconds: int = 3600
    allowed_types: frozenset[OutcomeType] = frozenset({OutcomeType.BINARY})

    def config_hash(self) -> str:
        return sha256_canonical(
            {
                "seed": self.seed,
                "floors": {
                    str(k): [str(v.min_volume), v.min_participants] for k, v in self.floors.items()
                },
                "band": list(self.uncertainty_band),
                "max_staleness_s": self.max_staleness.total_seconds(),
                "clean_cutoff": self.clean_cutoff.isoformat(),
                "archive_cutoff": self.archive_cutoff.isoformat(),
                "embargo_seconds": self.embargo_seconds,
                "types": sorted(str(t) for t in self.allowed_types),
            }
        )


class ExclusionWaterfall:
    """Ordered counters. Each listing increments ``input`` and exactly one terminal bucket."""

    def __init__(self) -> None:
        self.counts: OrderedDict[str, int] = OrderedDict((k, 0) for k in WATERFALL_ORDER)
        self.reasons: dict[str, str] = {}

    def record(self, listing_key: str, bucket: str) -> None:
        if bucket not in self.counts:
            raise KeyError(bucket)
        self.counts["input"] += 1
        self.counts[bucket] += 1
        self.reasons[listing_key] = bucket

    def remaining_after_each_step(self) -> OrderedDict[str, int]:
        """Survivors after each exclusion step (classic CONSORT-style waterfall)."""
        out: OrderedDict[str, int] = OrderedDict()
        left = self.counts["input"]
        for k in WATERFALL_ORDER[1:-1]:
            left -= self.counts[k]
            out[k] = left
        return out

    def check(self) -> None:
        terminal = sum(v for k, v in self.counts.items() if k != "input")
        if terminal != self.counts["input"]:
            raise AssertionError(f"waterfall leak: {terminal} != {self.counts['input']}")


def _floor_ok(listing: MarketListing, floor: LiquidityFloor | None) -> bool:
    if floor is None:
        return True
    if floor.min_volume is not None and (
        listing.native_volume is None or listing.native_volume < floor.min_volume
    ):
        return False
    return not (
        floor.min_participants is not None
        and (listing.participants_count is None or listing.participants_count < floor.min_participants)
    )


def _cp_id(claim_id: str, clock_kind: str) -> str:
    return f"{claim_id}:{clock_kind}"


def generate_checkpoints(
    claim_id: str,
    cluster_id: str,
    open_ts: datetime,
    deadline_ts: datetime,
    *,
    life_end: datetime | None = None,
    embargo_seconds: int = 3600,
    clean_cutoff: datetime = CLEAN_CUTOFF_UTC,
) -> list[CheckpointSpec]:
    """Fixed 90d/30d/7d/1d before the scheduled deadline plus 25/50/75/90% life fractions.

    Life fractions span ``[open_ts, life_end]`` (default: the scheduled deadline). Every
    checkpoint satisfies ``open_ts < t < end``; ones outside the window are dropped, never
    moved. ``remaining_life_frac`` is the share of ``[open_ts, end]`` still ahead of t.
    """
    end = life_end or deadline_ts
    out: list[CheckpointSpec] = []
    span = (end - open_ts).total_seconds()

    def _remaining(t: datetime, stop: datetime) -> float | None:
        total = (stop - open_ts).total_seconds()
        if total <= 0:
            return None
        return min(1.0, max(0.0, (stop - t).total_seconds() / total))

    for kind, delta in FIXED_HORIZONS:
        t = deadline_ts - delta
        if open_ts < t < deadline_ts and (life_end is None or t < life_end):
            out.append(
                CheckpointSpec(
                    checkpoint_id=_cp_id(claim_id, kind),
                    claim_id=claim_id,
                    cluster_id=cluster_id,
                    clock_kind=kind,
                    t_utc=t,
                    embargo_seconds=embargo_seconds,
                    remaining_life_frac=_remaining(t, deadline_ts),
                    is_clean_post_cutoff=t >= clean_cutoff,
                )
            )
    if span > 0:
        for kind, frac in LIFE_FRACTIONS:
            t = open_ts + timedelta(seconds=span * frac)
            out.append(
                CheckpointSpec(
                    checkpoint_id=_cp_id(claim_id, kind),
                    claim_id=claim_id,
                    cluster_id=cluster_id,
                    clock_kind=kind,
                    t_utc=t,
                    embargo_seconds=embargo_seconds,
                    remaining_life_frac=1.0 - frac,
                    is_clean_post_cutoff=t >= clean_cutoff,
                )
            )
    return sorted(out, key=lambda c: (c.t_utc, c.clock_kind))


@dataclass(frozen=True)
class FrameRow:
    listing: MarketListing
    stratum: str
    domain_group: str
    first_checkpoint: CheckpointSpec
    first_checkpoint_price: float
    checkpoints: tuple[CheckpointSpec, ...]
    is_clean_post_cutoff: bool


@dataclass
class FrameResult:
    rows: list[FrameRow]
    waterfall: ExclusionWaterfall
    config_hash: str


def stratum_of(listing: MarketListing, is_clean: bool) -> str:
    return f"{listing.platform}|{domain_group(listing.domain)}|{'clean' if is_clean else 'pre'}"


def build_frame(
    listings: Sequence[MarketListing],
    prices: Mapping[str, Sequence[PricePoint]],
    config: FrameConfig | None = None,
    *,
    cluster_ids: Mapping[str, str] | None = None,
) -> FrameResult:
    """Apply the ordered exclusion waterfall and return eligible rows sorted by listing_key."""
    cfg = config or FrameConfig()
    wf = ExclusionWaterfall()
    rows: list[FrameRow] = []
    lo, hi = cfg.uncertainty_band
    for listing in sorted(listings, key=lambda x: x.listing_key):
        key = listing.listing_key
        if listing.status != ListingStatus.RESOLVED:
            wf.record(key, "not_resolved")
            continue
        if listing.outcome_type not in cfg.allowed_types:
            wf.record(key, "unsupported_outcome_type")
            continue
        if listing.scheduled_close_ts is None:
            wf.record(key, "missing_deadline")
            continue
        if not _floor_ok(listing, cfg.floors.get(listing.platform)):
            wf.record(key, "below_liquidity_floor")
            continue
        close = listing.actual_close_ts or listing.scheduled_close_ts
        if close > cfg.archive_cutoff:
            wf.record(key, "resolves_after_archive_cutoff")
            continue
        cluster = (cluster_ids or {}).get(key, key)
        cps = generate_checkpoints(
            key,
            cluster,
            listing.open_ts,
            listing.scheduled_close_ts,
            life_end=listing.actual_close_ts,
            embargo_seconds=cfg.embargo_seconds,
            clean_cutoff=cfg.clean_cutoff,
        )
        if not cps:
            wf.record(key, "no_checkpoint_in_life")
            continue
        first = cps[0]
        quote = as_of_price(list(prices.get(key, ())), first.t_utc, max_staleness=cfg.max_staleness)
        if quote.status == "no_data":
            wf.record(key, "no_price_at_first_checkpoint")
            continue
        if quote.status == "stale":
            wf.record(key, "stale_price_at_first_checkpoint")
            continue
        p = quote.prob
        assert p is not None
        if not lo <= p <= hi:
            wf.record(key, "outside_uncertainty_band")
            continue
        clean = listing.scheduled_close_ts >= cfg.clean_cutoff
        wf.record(key, "eligible")
        rows.append(
            FrameRow(
                listing=listing,
                stratum=stratum_of(listing, clean),
                domain_group=domain_group(listing.domain),
                first_checkpoint=first,
                first_checkpoint_price=p,
                checkpoints=tuple(cps),
                is_clean_post_cutoff=clean,
            )
        )
    wf.check()
    return FrameResult(rows=rows, waterfall=wf, config_hash=cfg.config_hash())


@dataclass(frozen=True)
class SampledRow:
    row: FrameRow
    inclusion_prob: float
    selection: str  # certainty | stratified
    stratum_population: int
    stratum_sample_size: int


def _stratum_rng(seed: int, stratum: str) -> random.Random:
    return random.Random(int(sha256_canonical({"seed": seed, "stratum": stratum})[:16], 16))


def draw_pilot(
    frame: FrameResult,
    per_stratum_n: int | Mapping[str, int],
    *,
    seed: int = DEFAULT_SEED,
    certainty_top_k_per_platform: int = 0,
) -> list[SampledRow]:
    """Seeded stratified SRSWOR pilot with optional certainty top-K by volume per platform.

    Certainty units are removed from their stratum before the tail draw, so every unit's
    inclusion probability is exact: 1.0 for certainty, n_h / N_h for tail units.
    """
    certainty: set[str] = set()
    if certainty_top_k_per_platform > 0:
        by_platform: dict[str, list[FrameRow]] = {}
        for r in frame.rows:
            by_platform.setdefault(str(r.listing.platform), []).append(r)
        for rows in by_platform.values():
            ranked = sorted(
                rows,
                key=lambda r: (
                    -(r.listing.native_volume or Decimal(r.listing.participants_count or 0)),
                    r.listing.listing_key,
                ),
            )
            certainty.update(r.listing.listing_key for r in ranked[:certainty_top_k_per_platform])
    out: list[SampledRow] = []
    strata: dict[str, list[FrameRow]] = {}
    for r in frame.rows:
        if r.listing.listing_key in certainty:
            out.append(SampledRow(r, 1.0, "certainty", 1, 1))
        else:
            strata.setdefault(r.stratum, []).append(r)
    for stratum in sorted(strata):
        pool = sorted(strata[stratum], key=lambda r: r.listing.listing_key)
        n_target = (
            per_stratum_n if isinstance(per_stratum_n, int) else per_stratum_n.get(stratum, 0)
        )
        n = min(n_target, len(pool))
        if n <= 0:
            continue
        chosen = _stratum_rng(seed, stratum).sample(pool, n)
        for r in sorted(chosen, key=lambda r: r.listing.listing_key):
            out.append(SampledRow(r, n / len(pool), "stratified", len(pool), n))
    return sorted(out, key=lambda s: s.row.listing.listing_key)
