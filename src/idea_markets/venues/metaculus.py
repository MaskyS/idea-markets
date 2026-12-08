"""Metaculus S1 adapter, token-gated, with an explicit history capability check.

A token alone is not enough: restricted tiers get ``aggregations.<method>.history = null``
even when metadata is visible. ``capability_check`` probes one resolved binary question and
only reports ``available`` when a non-empty history list comes back. Otherwise every listing
is emitted with ``ListingStatus.PENDING_AUTH`` and ``fetch_history`` raises
``MetaculusPendingAuth``. The adapter never substitutes ``latest`` for ``history``.

Aggregate points become public at ``cp_reveal_time``; ``effective_at`` is therefore
``max(start_time, cp_reveal_time)``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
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
    VenueHTTPError,
    VenueResolution,
    dedupe_sorted_points,
    parse_ts,
)
from idea_markets.venues.domain import map_domain

METACULUS_BASE = "https://www.metaculus.com/api"
TOKEN_ENV = "METACULUS_API_TOKEN"
DEFAULT_METHOD = "recency_weighted"
TYPE_MAP: dict[str, OutcomeType] = {
    "binary": OutcomeType.BINARY,
    "multiple_choice": OutcomeType.MULTI_CHOICE,
    "numeric": OutcomeType.NUMERIC,
    "discrete": OutcomeType.NUMERIC,
    "date": OutcomeType.DATE,
}


class MetaculusPendingAuth(VenueError):
    """History is not available with the current credentials / access tier."""


@dataclass(frozen=True)
class MetaculusCapability:
    authenticated: bool
    history_available: bool
    status: ListingStatus
    reason: str
    probe_post_id: int | None = None


def listing_key(question_id: int | str) -> str:
    return f"metaculus:{question_id}"


def _history_list(question: Mapping[str, Any], method: str) -> list[dict[str, Any]] | None:
    agg = (question.get("aggregations") or {}).get(method) or {}
    hist = agg.get("history")
    return hist if isinstance(hist, list) else None


def _question_category(post: Mapping[str, Any]) -> tuple[str, list[str]]:
    projects = post.get("projects") or {}
    labels: list[str] = []
    for key in ("category", "tag"):
        for item in projects.get(key) or []:
            if isinstance(item, dict) and item.get("name"):
                labels.append(str(item["name"]))
    return (labels[0] if labels else ""), labels[1:]


def parse_question(
    post: Mapping[str, Any],
    question: Mapping[str, Any],
    fetched_at: datetime,
    *,
    capability: MetaculusCapability,
    raw_sha256: str = "",
) -> MarketListing | None:
    otype = TYPE_MAP.get(str(question.get("type")))
    if otype is None:
        return None
    qid = question.get("id")
    title = str(question.get("title") or post.get("title") or "")
    rules = "\n\n".join(
        str(x)
        for x in (question.get("resolution_criteria"), question.get("fine_print"))
        if x
    )
    open_ts = parse_ts(question.get("open_time") or post.get("open_time"))
    if open_ts is None:
        raise VenueError(f"metaculus {qid}: no open_time")
    category, tags = _question_category(post)
    if not capability.history_available:
        status = ListingStatus.PENDING_AUTH
    elif post.get("resolved") or question.get("resolution") not in (None, ""):
        res = str(question.get("resolution") or "")
        status = (
            ListingStatus.CANCELLED
            if res in ("annulled", "ambiguous")
            else ListingStatus.RESOLVED
        )
    else:
        status = ListingStatus.OPEN
    return MarketListing(
        listing_key=listing_key(qid),
        platform=Platform.METACULUS,
        native_id=str(qid),
        event_id=str(post.get("id")),
        title=title,
        description=str(question.get("description") or ""),
        rules_text=rules,
        rules_sha256=sha256_canonical(rules),
        outcome_type=otype,
        options=[str(o) for o in (question.get("options") or [])]
        if otype == OutcomeType.MULTI_CHOICE
        else (["YES", "NO"] if otype == OutcomeType.BINARY else []),
        open_ts=open_ts,
        scheduled_close_ts=parse_ts(question.get("scheduled_close_time")),
        actual_close_ts=parse_ts(question.get("actual_close_time")),
        status=status,
        native_volume=None,
        native_volume_unit="forecasters",
        participants_count=post.get("nr_forecasters"),
        platform_category=category,
        domain=map_domain(Platform.METACULUS, category, tags, title).domain,
        fetched_at=fetched_at,
        raw_sha256=raw_sha256 or sha256_canonical(dict(question)),
    )


def parse_resolution(question: Mapping[str, Any]) -> VenueResolution:
    res = question.get("resolution")
    key = listing_key(question.get("id", ""))
    ts = parse_ts(question.get("actual_resolve_time") or question.get("resolution_set_time"))
    if res in (None, "", "annulled", "ambiguous"):
        return VenueResolution(listing_key=key, is_decisive=False, resolution_ts=ts,
                               native_label=str(res or ""), source="metaculus.resolution")
    if question.get("type") == "binary":
        return VenueResolution(listing_key=key, is_decisive=res in ("yes", "no"),
                               y_binary=1 if res == "yes" else 0 if res == "no" else None,
                               resolution_ts=ts, settlement_ts=ts, native_label=str(res),
                               source="metaculus.resolution")
    if question.get("type") == "multiple_choice":
        opts = [str(o) for o in (question.get("options") or [])]
        idx = opts.index(str(res)) if str(res) in opts else None
        return VenueResolution(listing_key=key, is_decisive=idx is not None,
                               y_option_index=idx, resolution_ts=ts, settlement_ts=ts,
                               native_label=str(res), source="metaculus.resolution")
    try:
        val = float(res)
    except (TypeError, ValueError):
        return VenueResolution(listing_key=key, is_decisive=False, resolution_ts=ts,
                               native_label=str(res))
    return VenueResolution(listing_key=key, is_decisive=True, y_numeric=val, resolution_ts=ts,
                           settlement_ts=ts, native_label=str(res),
                           source="metaculus.resolution")


def parse_history(
    question: Mapping[str, Any], *, method: str = DEFAULT_METHOD
) -> list[PricePoint]:
    """Binary / multiple-choice community aggregate history -> PricePoints.

    Raises MetaculusPendingAuth when history is null (restricted tier); ``latest`` is never
    used as a stand-in.
    """
    hist = _history_list(question, method)
    if hist is None:
        raise MetaculusPendingAuth(
            f"metaculus {question.get('id')}: aggregations.{method}.history unavailable"
        )
    qtype = question.get("type")
    if qtype not in ("binary", "multiple_choice"):
        raise VenueError(f"metaculus {question.get('id')}: type {qtype} needs a CDF adapter")
    reveal = parse_ts(question.get("cp_reveal_time"))
    key = listing_key(question.get("id", ""))
    points: list[PricePoint] = []
    for entry in hist:
        start = parse_ts(entry.get("start_time"))
        if start is None:
            continue
        eff = max(start, reveal) if reveal is not None else start
        centers = entry.get("centers") or entry.get("means")
        if not centers:
            continue
        if qtype == "binary":
            prob = float(centers[0])
            vec = None
        else:
            vec = [float(x) for x in centers]
            total = sum(vec)
            vec = [x / total for x in vec] if total > 0 else vec
            prob = max(vec)
        points.append(
            PricePoint(
                listing_key=key,
                platform=Platform.METACULUS,
                effective_at=eff,
                prob=prob,
                probs_vector=vec,
                source_kind="community_aggregate",
                is_substantive_update=True,
            )
        )
    return dedupe_sorted_points(points)


class MetaculusAdapter:
    def __init__(
        self,
        client: HttpClient,
        *,
        token: str | None = None,
        base: str = METACULUS_BASE,
        method: str = DEFAULT_METHOD,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.client = client
        self.base = base.rstrip("/")
        self.method = method
        source = os.environ if env is None else env
        self.token = token if token is not None else (source.get(TOKEN_ENV) or None)
        self._capability: MetaculusCapability | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Token {self.token}"} if self.token else {}

    def _get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        # Responses depend on the caller's tier, so never cache authenticated reads blindly.
        return self.client.get_json(
            f"{self.base}{path}", params, self.headers, use_cache=not self.token
        ).data

    def capability_check(self, refresh: bool = False) -> MetaculusCapability:
        if self._capability is not None and not refresh:
            return self._capability
        if not self.token:
            cap = MetaculusCapability(False, False, ListingStatus.PENDING_AUTH, "no_token")
        else:
            try:
                data = self._get(
                    "/posts/",
                    {
                        "statuses": "resolved",
                        "forecast_type": "binary",
                        "order_by": "-forecasters_count",
                        "limit": 1,
                        "include_cp_history": "true",
                    },
                )
            except VenueHTTPError as exc:
                reason = "token_rejected" if exc.status_code in (401, 403) else "http_error"
                cap = MetaculusCapability(True, False, ListingStatus.PENDING_AUTH, reason)
            else:
                results = (data or {}).get("results") or []
                post = results[0] if results else {}
                question = post.get("question") or {}
                hist = _history_list(question, self.method)
                if hist:
                    cap = MetaculusCapability(
                        True, True, ListingStatus.RESOLVED, "history_ok", post.get("id")
                    )
                else:
                    cap = MetaculusCapability(
                        True, False, ListingStatus.PENDING_AUTH, "restricted_tier",
                        post.get("id"),
                    )
        self._capability = cap
        return cap

    def iter_questions(self, post: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        if post.get("question"):
            return [post["question"]]
        group = post.get("group_of_questions") or {}
        return list(group.get("questions") or [])

    def discover(
        self,
        *,
        statuses: str = "resolved",
        forecast_type: str | None = None,
        order_by: str = "-forecasters_count",
        limit: int = 20,
        offset: int = 0,
    ) -> list[tuple[MarketListing, dict[str, Any]]]:
        cap = self.capability_check()
        params: dict[str, Any] = {
            "statuses": statuses,
            "order_by": order_by,
            "limit": limit,
            "offset": offset,
        }
        if forecast_type:
            params["forecast_type"] = forecast_type
        data = self._get("/posts/", params) or {}
        fetched_at = datetime.now(UTC)
        out = []
        for post in data.get("results") or []:
            for q in self.iter_questions(post):
                listing = parse_question(post, q, fetched_at, capability=cap)
                if listing is not None:
                    out.append((listing, {"post": post, "question": q}))
        return out

    def fetch_history(self, post_id: int) -> list[PricePoint]:
        cap = self.capability_check()
        if not cap.history_available:
            raise MetaculusPendingAuth(f"history unavailable: {cap.reason}")
        post = self._get(f"/posts/{post_id}/", {"include_cp_history": "true"}) or {}
        points: list[PricePoint] = []
        for q in self.iter_questions(post):
            points.extend(parse_history(q, method=self.method))
        return points
