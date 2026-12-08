"""Polymarket S1 adapter: Gamma discovery + CLOB ``/prices-history``.

Gamma serializes ``outcomes``, ``outcomePrices`` and ``clobTokenIds`` as JSON strings. Token
order follows ``outcomes``; the YES token is found by label, never assumed to be index 0.
CLOB history is fetched for the YES token. If only the NO token history is available the
series is inverted (``1 - p``) and marked in ``source_kind``.

Price basis: ``/prices-history`` does not document whether ``p`` is a midpoint or a last
trade, so points carry ``source_kind="clob_history_unknown_basis"``.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from idea_markets.contracts import (
    ListingStatus,
    MarketListing,
    OutcomeType,
    Platform,
    PricePoint,
    sha256_canonical,
)
from idea_markets.venues.base import (
    HttpClient,
    VenueError,
    VenueResolution,
    dedupe_sorted_points,
    first_settled_ts,
    parse_decimal,
    parse_json_array_field,
    parse_ts,
    utc_epoch,
)
from idea_markets.venues.domain import map_domain

GAMMA_BASE = "https://gamma-api.polymarket.com"
CLOB_BASE = "https://clob.polymarket.com"
SOURCE_KIND = "clob_history_unknown_basis"


def listing_key(native_id: str) -> str:
    return f"polymarket:{native_id}"


def _labels(raw: dict[str, Any]) -> list[str]:
    return [str(x).strip() for x in parse_json_array_field(raw.get("outcomes"))]


def token_map(raw: dict[str, Any]) -> dict[str, str]:
    """Map outcome label -> CLOB token id, verifying both arrays have equal length."""
    labels = _labels(raw)
    tokens = [str(x) for x in parse_json_array_field(raw.get("clobTokenIds"))]
    if tokens and len(tokens) != len(labels):
        raise VenueError(
            f"polymarket {raw.get('id')}: {len(labels)} outcomes but {len(tokens)} tokens"
        )
    return dict(zip(labels, tokens, strict=False))


def yes_no_indices(raw: dict[str, Any]) -> tuple[int, int] | None:
    """Indices of the YES and NO outcomes, or None when the market is not Yes/No."""
    lowered = [lbl.lower() for lbl in _labels(raw)]
    if sorted(lowered) != ["no", "yes"]:
        return None
    return lowered.index("yes"), lowered.index("no")


def yes_token_id(raw: dict[str, Any]) -> str | None:
    idx = yes_no_indices(raw)
    tokens = [str(x) for x in parse_json_array_field(raw.get("clobTokenIds"))]
    if idx is None or not tokens:
        return None
    return tokens[idx[0]]


def no_token_id(raw: dict[str, Any]) -> str | None:
    idx = yes_no_indices(raw)
    tokens = [str(x) for x in parse_json_array_field(raw.get("clobTokenIds"))]
    if idx is None or not tokens:
        return None
    return tokens[idx[1]]


def _category_and_tags(raw: dict[str, Any]) -> tuple[str, list[str]]:
    category = str(raw.get("category") or "")
    tags: list[str] = []
    for ev in raw.get("events") or []:
        if not category and ev.get("category"):
            category = str(ev["category"])
        for tag in ev.get("tags") or []:
            if isinstance(tag, dict) and tag.get("label"):
                tags.append(str(tag["label"]))
    for tag in raw.get("tags") or []:
        if isinstance(tag, dict) and tag.get("label"):
            tags.append(str(tag["label"]))
    return category, tags


def _status(raw: dict[str, Any]) -> ListingStatus:
    if not raw.get("closed"):
        return ListingStatus.OPEN
    res = parse_resolution(raw)
    return ListingStatus.RESOLVED if res.is_decisive else ListingStatus.AMBIGUOUS


def parse_market(raw: dict[str, Any], fetched_at: datetime, raw_sha256: str = "") -> MarketListing:
    """Normalize one Gamma market. Final ``outcomePrices`` are NOT copied into the listing."""
    native_id = str(raw["id"])
    labels = _labels(raw)
    tokens = [str(x) for x in parse_json_array_field(raw.get("clobTokenIds"))]
    token_map(raw)  # length check
    is_yes_no = yes_no_indices(raw) is not None
    category, tags = _category_and_tags(raw)
    title = str(raw.get("question") or raw.get("title") or "")
    description = str(raw.get("description") or "")
    open_ts = parse_ts(raw.get("startDate")) or parse_ts(raw.get("createdAt"))
    if open_ts is None:
        raise VenueError(f"polymarket {native_id}: no startDate/createdAt")
    events = raw.get("events") or []
    status = _status(raw)
    return MarketListing(
        listing_key=listing_key(native_id),
        platform=Platform.POLYMARKET,
        native_id=native_id,
        event_id=str(events[0]["id"]) if events and events[0].get("id") is not None else None,
        title=title,
        description=description,
        rules_text=description,
        rules_sha256=sha256_canonical(description),
        outcome_type=OutcomeType.BINARY if is_yes_no else OutcomeType.MULTI_CHOICE,
        options=["YES", "NO"] if is_yes_no else labels,
        clob_token_ids=(
            [yes_token_id(raw) or "", no_token_id(raw) or ""] if is_yes_no and tokens else tokens
        ),
        open_ts=open_ts,
        scheduled_close_ts=parse_ts(raw.get("endDate")),
        actual_close_ts=parse_ts(raw.get("closedTime")) if raw.get("closed") else None,
        status=status,
        native_volume=parse_decimal(raw.get("volumeNum", raw.get("volume"))),
        native_volume_unit="usdc",
        participants_count=None,
        platform_category=category or ",".join(tags),
        domain=map_domain(Platform.POLYMARKET, category, tags, title).domain,
        fetched_at=fetched_at,
        raw_sha256=raw_sha256 or sha256_canonical(raw),
    )


def parse_resolution(raw: dict[str, Any]) -> VenueResolution:
    """Decisive when closed and exactly one outcome settles at ~1 and the rest at ~0."""
    prices = [float(x) for x in parse_json_array_field(raw.get("outcomePrices"))]
    labels = _labels(raw)
    key = listing_key(str(raw["id"]))
    closed = bool(raw.get("closed"))
    winners = [i for i, p in enumerate(prices) if p >= 0.999]
    losers = [i for i, p in enumerate(prices) if p <= 0.001]
    decisive = closed and len(winners) == 1 and len(losers) == len(prices) - 1
    resolution_ts = parse_ts(raw.get("closedTime")) or parse_ts(raw.get("umaEndDate"))
    y_binary = None
    y_idx = winners[0] if decisive else None
    idx = yes_no_indices(raw)
    if decisive and idx is not None:
        y_binary = 1 if y_idx == idx[0] else 0
    return VenueResolution(
        listing_key=key,
        is_decisive=decisive,
        y_binary=y_binary,
        y_option_index=y_idx,
        resolution_ts=resolution_ts,
        settlement_ts=resolution_ts,
        native_label=labels[y_idx] if y_idx is not None and y_idx < len(labels) else "",
        source="gamma.outcomePrices+umaResolutionStatus",
    )


def parse_price_history(
    payload: dict[str, Any], key: str, *, invert: bool = False
) -> list[PricePoint]:
    """Parse ``{"history": [{"t": epoch_s, "p": price}, ...]}`` into PricePoints."""
    hist = payload.get("history")
    if hist is None:
        raise VenueError("prices-history payload has no 'history'")
    points: list[PricePoint] = []
    prev: float | None = None
    for row in hist:
        ts = parse_ts(row["t"])
        p = float(row["p"])
        if not 0.0 <= p <= 1.0:
            raise VenueError(f"price out of range: {p}")
        prob = 1.0 - p if invert else p
        points.append(
            PricePoint(
                listing_key=key,
                platform=Platform.POLYMARKET,
                effective_at=ts,  # type: ignore[arg-type]
                prob=prob,
                source_kind=SOURCE_KIND + ("_inverted_no_token" if invert else ""),
                is_substantive_update=prev is None or abs(prob - prev) > 1e-12,
            )
        )
        prev = prob
    return dedupe_sorted_points(points)


def compute_t_star(
    points: list[PricePoint], resolution_ts: datetime, hi: float = 0.97, lo: float = 0.03
) -> datetime:
    """t_star = min(resolution_ts, first ts after which YES price stays beyond hi/lo)."""
    settled = first_settled_ts([(p.effective_at, p.prob) for p in points], resolution_ts, hi, lo)
    return min(resolution_ts, settled) if settled is not None else resolution_ts


class PolymarketAdapter:
    def __init__(
        self, client: HttpClient, gamma_base: str = GAMMA_BASE, clob_base: str = CLOB_BASE
    ) -> None:
        self.client = client
        self.gamma_base = gamma_base.rstrip("/")
        self.clob_base = clob_base.rstrip("/")

    def iter_markets(
        self,
        *,
        closed: bool = True,
        order: str = "volumeNum",
        ascending: bool = False,
        page_size: int = 100,
        max_pages: int = 10,
        extra_params: dict[str, Any] | None = None,
    ) -> Iterator[tuple[MarketListing, dict[str, Any]]]:
        """Page Gamma ``/markets`` by offset. Yields (listing, raw) for open or closed markets."""
        for page in range(max_pages):
            params: dict[str, Any] = {
                "closed": str(closed).lower(),
                "order": order,
                "ascending": str(ascending).lower(),
                "limit": page_size,
                "offset": page * page_size,
            }
            params.update(extra_params or {})
            resp = self.client.get_json(f"{self.gamma_base}/markets", params)
            rows = resp.data or []
            if not isinstance(rows, list):
                raise VenueError("gamma /markets did not return a list")
            fetched_at = datetime.now(UTC)
            for raw in rows:
                yield parse_market(raw, fetched_at, sha256_canonical(raw)), raw
            if len(rows) < page_size:
                return

    def discover(self, *, closed: bool = True, limit: int = 100) -> list[tuple[MarketListing, dict]]:
        out: list[tuple[MarketListing, dict]] = []
        for item in self.iter_markets(closed=closed, page_size=min(limit, 100)):
            out.append(item)
            if len(out) >= limit:
                break
        return out

    def fetch_price_history(
        self,
        raw: dict[str, Any],
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        fidelity_minutes: int = 60,
        window: timedelta = timedelta(days=14),
    ) -> list[PricePoint]:
        """YES-probability history. Uses the YES token; falls back to an inverted NO token."""
        key = listing_key(str(raw["id"]))
        token = yes_token_id(raw)
        invert = False
        if token is None:
            if yes_no_indices(raw) is None:
                tokens = [str(x) for x in parse_json_array_field(raw.get("clobTokenIds"))]
                if not tokens:
                    raise VenueError(f"{key}: no CLOB tokens")
                token = tokens[0]  # first named outcome for two-option non Yes/No markets
            else:
                token = no_token_id(raw)
                invert = True
        if token is None:
            raise VenueError(f"{key}: no usable CLOB token")
        if start is None or end is None:
            resp = self.client.get_json(
                f"{self.clob_base}/prices-history",
                {"market": token, "interval": "max", "fidelity": fidelity_minutes},
            )
            return parse_price_history(resp.data, key, invert=invert)
        points: list[PricePoint] = []
        cursor = start
        while cursor < end:
            chunk_end = min(end, cursor + window)
            resp = self.client.get_json(
                f"{self.clob_base}/prices-history",
                {
                    "market": token,
                    "startTs": utc_epoch(cursor),
                    "endTs": utc_epoch(chunk_end),
                    "fidelity": fidelity_minutes,
                },
            )
            points.extend(parse_price_history(resp.data, key, invert=invert))
            cursor = chunk_end
        return dedupe_sorted_points(points)
