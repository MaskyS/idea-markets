"""Manifold S1 adapter: search, detail, and price curves rebuilt from ``/v0/bets``.

Price curve: each executed, price-moving bet contributes one point at ``createdTime`` with
``prob = probAfter``. The opening state (``probBefore`` of the first bet) is added at the
market's ``createdTime``. Bets are sorted by (createdTime, native newest-first order
reversed). Adjacent ``probAfter -> probBefore`` mismatches are counted as discontinuities.

Objective binary track: ``BINARY`` markets resolved ``YES``/``NO`` only. ``CANCEL`` and
``MKT`` (and ``CHOOSE_MULTIPLE`` for multiple choice) are excluded from decisive panels.
Multiple-choice markets need a fixed answer set: markets whose ``addAnswersMode`` is not
``DISABLED`` are flagged so categorical scoring can drop them.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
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
    parse_decimal,
    parse_ts,
)
from idea_markets.venues.domain import map_domain

MANIFOLD_BASE = "https://api.manifold.markets/v0"
OUTCOME_TYPES: dict[str, OutcomeType] = {
    "BINARY": OutcomeType.BINARY,
    "MULTIPLE_CHOICE": OutcomeType.MULTI_CHOICE,
    "PSEUDO_NUMERIC": OutcomeType.NUMERIC,
}
NON_DECISIVE = frozenset({"CANCEL", "MKT", "CHOOSE_MULTIPLE"})
CONTINUITY_TOL = 1e-6


def listing_key(contract_id: str) -> str:
    return f"manifold:{contract_id}"


def is_objective_binary(raw: dict[str, Any]) -> bool:
    return raw.get("outcomeType") == "BINARY" and raw.get("resolution") in ("YES", "NO")


def has_fixed_answer_set(raw: dict[str, Any]) -> bool:
    mode = raw.get("addAnswersMode")
    return mode in (None, "DISABLED")


def _status(raw: dict[str, Any]) -> ListingStatus:
    if not raw.get("isResolved"):
        return ListingStatus.OPEN
    res = raw.get("resolution")
    if res == "CANCEL":
        return ListingStatus.CANCELLED
    if res in NON_DECISIVE or res is None:
        return ListingStatus.AMBIGUOUS
    return ListingStatus.RESOLVED


def parse_market(
    raw: dict[str, Any], fetched_at: datetime, raw_sha256: str = ""
) -> MarketListing | None:
    """Normalize a market; returns None for types outside the study (POLL, STONK, ...)."""
    otype = OUTCOME_TYPES.get(str(raw.get("outcomeType")))
    if otype is None:
        return None
    cid = str(raw["id"])
    answers = sorted(raw.get("answers") or [], key=lambda a: a.get("index", 0))
    options = (
        [str(a.get("text", "")) for a in answers]
        if otype == OutcomeType.MULTI_CHOICE
        else ["YES", "NO"] if otype == OutcomeType.BINARY else []
    )
    description = str(raw.get("textDescription") or "")
    title = str(raw.get("question") or "")
    groups = [str(g) for g in (raw.get("groupSlugs") or [])]
    open_ts = parse_ts(raw.get("createdTime"))
    if open_ts is None:
        raise VenueError(f"manifold {cid}: no createdTime")
    close_ts = parse_ts(raw.get("closeTime"))
    res_ts = parse_ts(raw.get("resolutionTime"))
    actual_close = None
    if raw.get("isResolved"):
        actual_close = min(x for x in (close_ts, res_ts) if x is not None) if (
            close_ts or res_ts
        ) else None
    token = str(raw.get("token") or "MANA").upper()
    return MarketListing(
        listing_key=listing_key(cid),
        platform=Platform.MANIFOLD,
        native_id=cid,
        title=title,
        description=description,
        rules_text=description,
        rules_sha256=sha256_canonical(description),
        outcome_type=otype,
        options=options,
        open_ts=open_ts,
        scheduled_close_ts=close_ts,
        actual_close_ts=actual_close,
        status=_status(raw),
        native_volume=parse_decimal(raw.get("volume")),
        native_volume_unit="mana" if token == "MANA" else token.lower(),
        participants_count=raw.get("uniqueBettorCount"),
        platform_category=",".join(groups),
        domain=map_domain(Platform.MANIFOLD, "", groups, title).domain,
        fetched_at=fetched_at,
        raw_sha256=raw_sha256 or sha256_canonical(raw),
    )


def parse_resolution(raw: dict[str, Any]) -> VenueResolution:
    res = raw.get("resolution")
    key = listing_key(str(raw["id"]))
    res_ts = parse_ts(raw.get("resolutionTime"))
    otype = raw.get("outcomeType")
    if not raw.get("isResolved") or res is None or res in NON_DECISIVE:
        return VenueResolution(
            listing_key=key, is_decisive=False, resolution_ts=res_ts,
            native_label=str(res or ""), source="manifold.resolution",
        )
    if otype == "BINARY":
        return VenueResolution(
            listing_key=key, is_decisive=True, y_binary=1 if res == "YES" else 0,
            resolution_ts=res_ts, settlement_ts=res_ts, native_label=str(res),
            source="manifold.resolution",
        )
    if otype == "MULTIPLE_CHOICE":
        answers = sorted(raw.get("answers") or [], key=lambda a: a.get("index", 0))
        idx = next((i for i, a in enumerate(answers) if a.get("id") == res), None)
        return VenueResolution(
            listing_key=key, is_decisive=idx is not None, y_option_index=idx,
            resolution_ts=res_ts, settlement_ts=res_ts, native_label=str(res),
            source="manifold.resolution",
        )
    if otype == "PSEUDO_NUMERIC":
        val = raw.get("resolutionValue")
        return VenueResolution(
            listing_key=key, is_decisive=val is not None,
            y_numeric=float(val) if val is not None else None,
            resolution_ts=res_ts, settlement_ts=res_ts, native_label=str(res),
            source="manifold.resolutionValue",
        )
    return VenueResolution(listing_key=key, is_decisive=False, resolution_ts=res_ts)


def _is_executed(bet: dict[str, Any]) -> bool:
    if bet.get("isCancelled") or bet.get("isRedemption"):
        return False
    if bet.get("probAfter") is None or bet.get("probBefore") is None:
        return False
    # Unfilled limit orders carry amount 0 and never moved the price.
    return not (bet.get("limitProb") is not None and not bet.get("fills") and not bet.get("amount"))


@dataclass
class ManifoldCurve:
    points: list[PricePoint]
    n_bets_used: int = 0
    n_discontinuities: int = 0
    n_timestamp_ties: int = 0
    notes: list[str] = field(default_factory=list)


def reconstruct_curve(
    bets: Sequence[dict[str, Any]],
    key: str,
    *,
    market_created: datetime | None = None,
    answer_id: str | None = None,
) -> ManifoldCurve:
    """Chronological price curve from bets. ``bets`` may be in API (newest-first) order."""
    indexed = list(enumerate(bets))
    chosen = [
        (i, b)
        for i, b in indexed
        if _is_executed(b) and (answer_id is None or b.get("answerId") == answer_id)
    ]
    # Native order is newest-first; for equal createdTime keep later index as earlier event.
    chosen.sort(key=lambda ib: (int(ib[1]["createdTime"]), -ib[0]))
    curve = ManifoldCurve(points=[])
    if not chosen:
        return curve
    first = chosen[0][1]
    if market_created is not None:
        first_ts = parse_ts(first["createdTime"])
        assert first_ts is not None
        if market_created < first_ts:
            curve.points.append(
                PricePoint(
                    listing_key=key,
                    platform=Platform.MANIFOLD,
                    effective_at=market_created,
                    prob=float(first["probBefore"]),
                    source_kind="bet_prob_before_initial",
                    is_substantive_update=True,
                )
            )
    prev_after: float | None = None
    prev_ts: int | None = None
    for _, bet in chosen:
        ts_ms = int(bet["createdTime"])
        before = float(bet["probBefore"])
        after = float(bet["probAfter"])
        if prev_after is not None and abs(before - prev_after) > CONTINUITY_TOL:
            curve.n_discontinuities += 1
        if prev_ts is not None and ts_ms == prev_ts:
            curve.n_timestamp_ties += 1
        point = PricePoint(
            listing_key=key,
            platform=Platform.MANIFOLD,
            effective_at=parse_ts(ts_ms),  # type: ignore[arg-type]
            prob=after,
            volume_native=parse_decimal(bet.get("amount")),
            source_kind="bet_prob_after",
            is_substantive_update=abs(after - before) > 1e-12,
        )
        # Several bets in one millisecond: the last one is the state at that instant.
        if curve.points and curve.points[-1].effective_at == point.effective_at:
            merged_sub = curve.points[-1].is_substantive_update or point.is_substantive_update
            curve.points[-1] = point.model_copy(update={"is_substantive_update": merged_sub})
        else:
            curve.points.append(point)
        prev_after = after
        prev_ts = ts_ms
        curve.n_bets_used += 1
    if curve.n_discontinuities:
        curve.notes.append(f"{curve.n_discontinuities} probBefore/probAfter discontinuities")
    return curve


class ManifoldAdapter:
    def __init__(self, client: HttpClient, base: str = MANIFOLD_BASE) -> None:
        self.client = client
        self.base = base.rstrip("/")

    def search(
        self,
        *,
        term: str = "",
        filter: str = "resolved",
        sort: str = "most-popular",
        contract_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "term": term,
            "filter": filter,
            "sort": sort,
            "limit": limit,
            "offset": offset,
        }
        if contract_type:
            params["contractType"] = contract_type
        resp = self.client.get_json(f"{self.base}/search-markets", params)
        if not isinstance(resp.data, list):
            raise VenueError("search-markets did not return a list")
        return resp.data

    def market(self, contract_id: str) -> dict[str, Any]:
        return self.client.get_json(f"{self.base}/market/{contract_id}").data

    def iter_bets(
        self, contract_id: str, *, page_size: int = 1000, max_pages: int = 50
    ) -> Iterator[dict[str, Any]]:
        """Newest-first pages chained with ``before=<oldest bet id on the page>``."""
        before: str | None = None
        for _ in range(max_pages):
            params: dict[str, Any] = {"contractId": contract_id, "limit": page_size}
            if before:
                params["before"] = before
            page = self.client.get_json(f"{self.base}/bets", params).data or []
            yield from page
            if len(page) < page_size:
                return
            before = str(page[-1]["id"])
        raise VenueError(f"manifold {contract_id}: bets exceed {max_pages} pages")

    def price_curve(
        self, raw: dict[str, Any], *, answer_id: str | None = None, max_pages: int = 50
    ) -> ManifoldCurve:
        bets = list(self.iter_bets(str(raw["id"]), max_pages=max_pages))
        return reconstruct_curve(
            bets,
            listing_key(str(raw["id"])),
            market_created=parse_ts(raw.get("createdTime")),
            answer_id=answer_id,
        )

    def discover(self, **kwargs: Any) -> list[tuple[MarketListing, dict[str, Any]]]:
        fetched_at = datetime.now(UTC)
        out = []
        for raw in self.search(**kwargs):
            listing = parse_market(raw, fetched_at)
            if listing is not None:
                out.append((listing, raw))
        return out
