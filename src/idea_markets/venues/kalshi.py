"""Kalshi S1 adapter: historical/live split, MVE exclusion, and closing-quote midpoints.

Kalshi moves settled markets behind ``GET /historical/cutoff``. Markets settled before
``market_settled_ts`` are served by ``/historical/markets`` and their candles by
``/historical/markets/{ticker}/candlesticks``; newer ones by ``/markets`` and
``/series/{series}/markets/{ticker}/candlesticks``. Discovery unions both and dedupes by
ticker.

``/historical/markets`` ignores ``mve_filter``, so multivariate (parlay) markets are also
excluded client-side via ``is_mve``.

Candle schemas differ by route (observed 2026-12-08):
- live:       ``yes_bid.close_dollars``, ``volume_fp``, ``open_interest_fp``
- historical: ``yes_bid.close`` (fixed-point dollar string), ``volume``, ``open_interest``
Integer quote values are treated as legacy cents.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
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
    parse_decimal,
    parse_ts,
    utc_epoch,
)
from idea_markets.venues.domain import map_domain

KALSHI_BASE = "https://api.elections.kalshi.com/trade-api/v2"
PERIOD_MINUTES = (1, 60, 1440)
MAX_CANDLES_PER_REQUEST = 4000


def listing_key(ticker: str) -> str:
    return f"kalshi:{ticker}"


@dataclass(frozen=True)
class KalshiCutoff:
    market_settled_ts: datetime
    trades_created_ts: datetime | None
    orders_updated_ts: datetime | None
    raw: dict[str, Any]


def parse_cutoff(payload: dict[str, Any]) -> KalshiCutoff:
    settled = parse_ts(payload.get("market_settled_ts"))
    if settled is None:
        raise VenueError(f"historical/cutoff missing market_settled_ts: {payload}")
    return KalshiCutoff(
        market_settled_ts=settled,
        trades_created_ts=parse_ts(payload.get("trades_created_ts")),
        orders_updated_ts=parse_ts(payload.get("orders_updated_ts")),
        raw=payload,
    )


def is_mve(raw: dict[str, Any]) -> bool:
    """Multivariate / combo (parlay) market detection."""
    if raw.get("mve_collection_ticker") or raw.get("mve_selected_legs"):
        return True
    if "allowed_leg_misses" in raw:
        return True
    ticker = str(raw.get("ticker", ""))
    return ticker.startswith("KXMVE")


def series_ticker_of(raw: dict[str, Any]) -> str:
    if raw.get("series_ticker"):
        return str(raw["series_ticker"])
    event = str(raw.get("event_ticker") or raw.get("ticker") or "")
    return event.split("-", 1)[0]


def volume_of(raw: dict[str, Any]) -> Decimal | None:
    """Prefer the fixed-point ``volume_fp`` string; legacy integer ``volume`` is often null."""
    vol = parse_decimal(raw.get("volume_fp"))
    if vol is None:
        vol = parse_decimal(raw.get("volume"))
    return vol


def _status(raw: dict[str, Any]) -> ListingStatus:
    result = str(raw.get("result") or "").lower()
    status = str(raw.get("status") or "").lower()
    if result in ("yes", "no"):
        return ListingStatus.RESOLVED
    if status in ("active", "open", "initialized", "unopened", "closed", "inactive"):
        return ListingStatus.OPEN
    if result == "void" or status == "voided":
        return ListingStatus.CANCELLED
    return ListingStatus.AMBIGUOUS


def parse_market(
    raw: dict[str, Any],
    fetched_at: datetime,
    *,
    category: str = "",
    raw_sha256: str = "",
) -> MarketListing:
    ticker = str(raw["ticker"])
    rules = "\n\n".join(x for x in (raw.get("rules_primary"), raw.get("rules_secondary")) if x)
    open_ts = parse_ts(raw.get("open_time")) or parse_ts(raw.get("created_time"))
    if open_ts is None:
        raise VenueError(f"kalshi {ticker}: no open_time")
    title = str(raw.get("title") or "")
    status = _status(raw)
    close_ts = parse_ts(raw.get("close_time"))
    return MarketListing(
        listing_key=listing_key(ticker),
        platform=Platform.KALSHI,
        native_id=ticker,
        event_id=str(raw.get("event_ticker") or "") or None,
        series_ticker=series_ticker_of(raw),
        title=title,
        description=str(raw.get("yes_sub_title") or ""),
        rules_text=rules,
        rules_sha256=sha256_canonical(rules),
        outcome_type=OutcomeType.BINARY,
        options=["YES", "NO"],
        open_ts=open_ts,
        scheduled_close_ts=parse_ts(raw.get("latest_expiration_time")) or close_ts,
        actual_close_ts=close_ts if status != ListingStatus.OPEN else None,
        status=status,
        native_volume=volume_of(raw),
        native_volume_unit="contracts",
        platform_category=category,
        domain=map_domain(Platform.KALSHI, category, [], title).domain,
        fetched_at=fetched_at,
        raw_sha256=raw_sha256 or sha256_canonical(raw),
    )


def parse_resolution(raw: dict[str, Any]) -> VenueResolution:
    result = str(raw.get("result") or "").lower()
    decisive = result in ("yes", "no")
    return VenueResolution(
        listing_key=listing_key(str(raw["ticker"])),
        is_decisive=decisive,
        y_binary=(1 if result == "yes" else 0) if decisive else None,
        resolution_ts=parse_ts(raw.get("close_time")),
        settlement_ts=parse_ts(raw.get("settlement_ts")),
        native_label=result,
        source="kalshi.result",
    )


def _quote_dollars(block: dict[str, Any] | None, field: str = "close") -> float | None:
    """Read a quote in dollars from either schema (``close_dollars`` or ``close``)."""
    if not block:
        return None
    if f"{field}_dollars" in block and block[f"{field}_dollars"] is not None:
        return float(Decimal(str(block[f"{field}_dollars"])))
    val = block.get(field)
    if val is None:
        return None
    if isinstance(val, int) and not isinstance(val, bool):
        return val / 100.0  # legacy integer cents
    if isinstance(val, str) and "." not in val:
        return int(val) / 100.0
    return float(Decimal(str(val)))


def _candle_volume(c: dict[str, Any]) -> Decimal:
    vol = parse_decimal(c.get("volume_fp"))
    if vol is None:
        vol = parse_decimal(c.get("volume"))
    return vol or Decimal(0)


def valid_two_sided(bid: float | None, ask: float | None) -> bool:
    """0 < bid <= ask < 1. A 0 bid or a 1 ask means that side of the book is empty."""
    return bid is not None and ask is not None and 0.0 < bid <= ask < 1.0


def parse_candles(
    payload: dict[str, Any],
    key: str,
    *,
    period_minutes: int,
    price_mode: str = "midpoint",
) -> list[PricePoint]:
    """Closing YES midpoint (default) or last trade per completed bar.

    Midpoint mode skips bars without a valid two-sided quote. A bar is a substantive update
    when it traded or its closing quote changed; otherwise it is a carry-forward bar.
    """
    if price_mode not in ("midpoint", "last_trade"):
        raise ValueError(price_mode)
    candles = payload.get("candlesticks")
    if candles is None:
        raise VenueError("candlesticks payload missing 'candlesticks'")
    out: list[PricePoint] = []
    prev_quote: tuple[float, float] | None = None
    prev_trade: float | None = None
    for c in candles:
        end = parse_ts(c["end_period_ts"])
        assert end is not None
        start = end - timedelta(minutes=period_minutes)
        bid = _quote_dollars(c.get("yes_bid"))
        ask = _quote_dollars(c.get("yes_ask"))
        vol = _candle_volume(c)
        if price_mode == "midpoint":
            if not valid_two_sided(bid, ask):
                continue
            assert bid is not None and ask is not None
            quote = (bid, ask)
            out.append(
                PricePoint(
                    listing_key=key,
                    platform=Platform.KALSHI,
                    effective_at=end,
                    candle_start_at=start,
                    prob=(bid + ask) / 2.0,
                    bid=bid,
                    ask=ask,
                    volume_native=vol,
                    source_kind="midpoint",
                    is_substantive_update=vol > 0 or quote != prev_quote,
                )
            )
            prev_quote = quote
        else:
            trade = _quote_dollars(c.get("price"))
            if trade is None:
                continue
            out.append(
                PricePoint(
                    listing_key=key,
                    platform=Platform.KALSHI,
                    effective_at=end,
                    candle_start_at=start,
                    prob=trade,
                    bid=bid if valid_two_sided(bid, ask) else None,
                    ask=ask if valid_two_sided(bid, ask) else None,
                    volume_native=vol,
                    source_kind="last_trade",
                    is_substantive_update=vol > 0 and trade != prev_trade,
                )
            )
            prev_trade = trade
    return dedupe_sorted_points(out)


def spread_width(point: PricePoint) -> float | None:
    if point.bid is None or point.ask is None:
        return None
    return point.ask - point.bid


class KalshiAdapter:
    def __init__(self, client: HttpClient, base: str = KALSHI_BASE) -> None:
        self.client = client
        self.base = base.rstrip("/")
        self._cutoff: KalshiCutoff | None = None
        self._series_category: dict[str, str] = {}

    # -- cutoff and routing ---------------------------------------------------------------

    def cutoff(self, refresh: bool = False) -> KalshiCutoff:
        if self._cutoff is None or refresh:
            resp = self.client.get_json(f"{self.base}/historical/cutoff", use_cache=False)
            self._cutoff = parse_cutoff(resp.data)
        return self._cutoff

    def is_historical(self, raw: dict[str, Any]) -> bool:
        """Settled before the cutoff -> historical tier. Open markets are always live."""
        if _status(raw) == ListingStatus.OPEN:
            return False
        settled = parse_ts(raw.get("settlement_ts")) or parse_ts(raw.get("close_time"))
        return settled is not None and settled < self.cutoff().market_settled_ts

    def candlestick_url(self, raw: dict[str, Any]) -> str:
        ticker = str(raw["ticker"])
        if self.is_historical(raw):
            return f"{self.base}/historical/markets/{ticker}/candlesticks"
        return f"{self.base}/series/{series_ticker_of(raw)}/markets/{ticker}/candlesticks"

    # -- discovery -------------------------------------------------------------------------

    def series_category(self, series_ticker: str) -> str:
        if series_ticker not in self._series_category:
            try:
                resp = self.client.get_json(f"{self.base}/series/{series_ticker}")
                self._series_category[series_ticker] = str(
                    (resp.data or {}).get("series", {}).get("category") or ""
                )
            except VenueError:
                self._series_category[series_ticker] = ""
        return self._series_category[series_ticker]

    def _iter_pages(
        self, path: str, params: dict[str, Any], max_pages: int
    ) -> Iterator[dict[str, Any]]:
        cursor: str | None = None
        for _ in range(max_pages):
            page_params = dict(params)
            if cursor:
                page_params["cursor"] = cursor
            resp = self.client.get_json(f"{self.base}{path}", page_params)
            data = resp.data or {}
            yield from data.get("markets") or []
            cursor = data.get("cursor") or None
            if not cursor:
                return

    def discover_raw(
        self,
        *,
        status: str | None = "settled",
        series_ticker: str | None = None,
        event_ticker: str | None = None,
        min_close_ts: datetime | None = None,
        max_close_ts: datetime | None = None,
        page_size: int = 200,
        max_pages: int = 5,
        include_historical: bool = True,
    ) -> list[tuple[dict[str, Any], str]]:
        """Union live ``/markets`` (mve_filter=exclude) and ``/historical/markets``.

        Returns (raw, tier) pairs deduplicated by ticker; MVE markets are dropped in both.
        When a ticker appears in both tiers the record with the later ``updated_time`` wins.
        """
        common: dict[str, Any] = {"limit": page_size}
        if series_ticker:
            common["series_ticker"] = series_ticker
        if event_ticker:
            common["event_ticker"] = event_ticker
        if min_close_ts:
            common["min_close_ts"] = utc_epoch(min_close_ts)
        if max_close_ts:
            common["max_close_ts"] = utc_epoch(max_close_ts)
        live_params = dict(common, mve_filter="exclude")
        if status:
            live_params["status"] = status
        merged: dict[str, tuple[dict[str, Any], str]] = {}

        def _take(raw: dict[str, Any], tier: str) -> None:
            if is_mve(raw):
                return
            ticker = str(raw["ticker"])
            prior = merged.get(ticker)
            if prior is not None:
                old = parse_ts(prior[0].get("updated_time")) or datetime.min.replace(tzinfo=UTC)
                new = parse_ts(raw.get("updated_time")) or datetime.min.replace(tzinfo=UTC)
                if new < old:
                    return
            merged[ticker] = (raw, tier)

        for raw in self._iter_pages("/markets", live_params, max_pages):
            _take(raw, "live")
        if include_historical:
            for raw in self._iter_pages("/historical/markets", common, max_pages):
                _take(raw, "historical")
        return [merged[k] for k in sorted(merged)]

    def discover(
        self, *, with_category: bool = False, **kwargs: Any
    ) -> list[tuple[MarketListing, dict[str, Any]]]:
        fetched_at = datetime.now(UTC)
        out = []
        for raw, _tier in self.discover_raw(**kwargs):
            cat = self.series_category(series_ticker_of(raw)) if with_category else ""
            out.append((parse_market(raw, fetched_at, category=cat), raw))
        return out

    # -- prices ----------------------------------------------------------------------------

    def fetch_candles(
        self,
        raw: dict[str, Any],
        start: datetime,
        end: datetime,
        *,
        period_minutes: int = 1440,
        price_mode: str = "midpoint",
    ) -> list[PricePoint]:
        if period_minutes not in PERIOD_MINUTES:
            raise ValueError(f"period_minutes must be one of {PERIOD_MINUTES}")
        url = self.candlestick_url(raw)
        key = listing_key(str(raw["ticker"]))
        step = timedelta(minutes=period_minutes * MAX_CANDLES_PER_REQUEST)
        points: list[PricePoint] = []
        cursor = start
        while cursor < end:
            chunk_end = min(end, cursor + step)
            resp = self.client.get_json(
                url,
                {
                    "start_ts": utc_epoch(cursor),
                    "end_ts": utc_epoch(chunk_end),
                    "period_interval": period_minutes,
                },
            )
            points.extend(
                parse_candles(resp.data, key, period_minutes=period_minutes, price_mode=price_mode)
            )
            cursor = chunk_end
        return _recompute_substantive(dedupe_sorted_points(points))


def _recompute_substantive(points: list[PricePoint]) -> list[PricePoint]:
    """Chunk boundaries reset the 'quote changed' memory; recompute over the merged series."""
    out: list[PricePoint] = []
    prev: tuple[float | None, float | None] | None = None
    for p in points:
        quote = (p.bid, p.ask)
        traded = p.volume_native is not None and p.volume_native > 0
        if p.source_kind == "midpoint":
            sub = traded or quote != prev
        else:
            sub = p.is_substantive_update
        out.append(p.model_copy(update={"is_substantive_update": sub}))
        prev = quote
    return out
