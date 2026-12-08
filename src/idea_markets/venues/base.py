"""Shared S1 venue plumbing: HTTP client, raw cache, parsers, and the as-of price selector.

Design rules (STUDY_SPEC Section 3.1 and 2.6):
- Every raw response is content-hashed so a listing can carry ``raw_sha256``.
- The as-of selector only ever looks at ``effective_at <= t``. It never interpolates
  and never reads a tick from the future, even when the next tick is one second away.
- Resolution data is returned in a separate ``VenueResolution`` object and never written
  into ``MarketListing``; only ``frame.outcomes`` turns it into a sealed ``OutcomeRecord``.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlparse

import httpx

from idea_markets.contracts import PricePoint, sha256_canonical

DEFAULT_USER_AGENT = "idea-markets-research/0.1 (+offline-reproducible study client)"
RETRY_STATUS: frozenset[int] = frozenset({408, 425, 429, 500, 502, 503, 504})
DEFAULT_MAX_STALENESS = timedelta(days=7)


class VenueError(RuntimeError):
    """A venue returned something the adapter cannot interpret safely."""


class VenueHTTPError(VenueError):
    def __init__(self, status_code: int, url: str, body: str = "") -> None:
        super().__init__(f"HTTP {status_code} for {url}: {body[:200]}")
        self.status_code = status_code
        self.url = url


# --------------------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------------------


def parse_ts(value: Any) -> datetime | None:
    """Parse ISO-8601 strings, Postgres-style ``+00`` offsets, epoch seconds or epoch ms."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, bool):
        raise TypeError(f"not a timestamp: {value!r}")
    if isinstance(value, (int, float)):
        seconds = float(value) / 1000.0 if abs(float(value)) >= 1e11 else float(value)
        return datetime.fromtimestamp(seconds, tz=UTC)
    if isinstance(value, str):
        s = value.strip()
        if s.lstrip("-").replace(".", "", 1).isdigit():
            return parse_ts(float(s))
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        # Gamma's closedTime looks like "2024-11-06 15:17:41+00"
        if len(s) >= 3 and s[-3] in "+-" and s[-2:].isdigit() and ":" not in s[-3:]:
            s = s + ":00"
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    raise ValueError(f"unsupported timestamp: {value!r}")


def parse_json_array_field(value: Any) -> list[Any]:
    """Polymarket serializes arrays as JSON strings (``'["Yes", "No"]'``). Parse either form."""
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise VenueError(f"malformed JSON array field: {value[:80]!r}") from exc
        if not isinstance(parsed, list):
            raise VenueError(f"expected JSON array, got {type(parsed).__name__}")
        return parsed
    raise VenueError(f"expected list or JSON string, got {type(value).__name__}")


def parse_decimal(value: Any) -> Decimal | None:
    """Parse fixed-point strings (``"117.93"``) or numbers without float round-trip noise."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def utc_epoch(dt: datetime) -> int:
    return int(dt.astimezone(UTC).timestamp())


# --------------------------------------------------------------------------------------
# Content-hash raw cache
# --------------------------------------------------------------------------------------


def request_key(url: str, params: Mapping[str, Any] | None) -> str:
    return sha256_canonical({"url": url, "params": dict(sorted((params or {}).items()))})


@dataclass(frozen=True)
class RawResponse:
    url: str
    params: dict[str, Any]
    data: Any
    raw_sha256: str
    from_cache: bool
    status_code: int = 200


class RawCache:
    """Disk cache keyed by sha256(url, params); stores the body and its own sha256.

    Secrets are never part of the key or stored payload (headers are excluded).
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, url: str, params: Mapping[str, Any] | None) -> RawResponse | None:
        path = self._path(request_key(url, params))
        if not path.exists():
            return None
        blob = json.loads(path.read_text(encoding="utf-8"))
        body: str = blob["body"]
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if digest != blob["body_sha256"]:
            raise VenueError(f"raw cache corruption at {path}")
        return RawResponse(
            url=url,
            params=dict(params or {}),
            data=json.loads(body),
            raw_sha256=digest,
            from_cache=True,
            status_code=int(blob.get("status_code", 200)),
        )

    def put(
        self, url: str, params: Mapping[str, Any] | None, body: str, status_code: int = 200
    ) -> str:
        key = request_key(url, params)
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "url": url,
                    "params": dict(sorted((params or {}).items())),
                    "status_code": status_code,
                    "body_sha256": digest,
                    "body": body,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        tmp.replace(path)
        return digest


# --------------------------------------------------------------------------------------
# HTTP client with retries, backoff, and per-host rate limiting
# --------------------------------------------------------------------------------------


class HostRateLimiter:
    """Minimum spacing between requests to the same host."""

    def __init__(
        self,
        min_interval_s: float = 0.25,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        with self._lock:
            now = self._clock()
            last = self._last.get(host)
            if last is not None:
                delay = self.min_interval_s - (now - last)
                if delay > 0:
                    self._sleep(delay)
                    now = self._clock()
            self._last[host] = now


@dataclass
class RetryPolicy:
    max_attempts: int = 5
    base_delay_s: float = 0.5
    max_delay_s: float = 30.0
    jitter: float = 0.25

    def delay(self, attempt: int, retry_after: float | None, rng: random.Random) -> float:
        if retry_after is not None:
            return min(self.max_delay_s, max(0.0, retry_after))
        raw = self.base_delay_s * (2 ** (attempt - 1))
        return min(self.max_delay_s, raw * (1.0 + self.jitter * rng.random()))


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    val = resp.headers.get("Retry-After")
    if not val:
        return None
    try:
        return float(val)
    except ValueError:
        return None


class HttpClient:
    """Small JSON GET client shared by all venue adapters.

    ``transport`` lets tests inject ``httpx.MockTransport``; ``sleep`` lets tests skip waits.
    """

    def __init__(
        self,
        *,
        cache: RawCache | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 30.0,
        retry: RetryPolicy | None = None,
        rate_limiter: HostRateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
        user_agent: str = DEFAULT_USER_AGENT,
        seed: int = 20261208,
    ) -> None:
        self.cache = cache
        self.retry = retry or RetryPolicy()
        self._sleep = sleep
        self.rate_limiter = rate_limiter or HostRateLimiter(sleep=sleep)
        self._rng = random.Random(seed)
        self._client = httpx.Client(
            transport=transport,
            timeout=timeout_s,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )
        self.request_count = 0

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get_json(
        self,
        url: str,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        *,
        use_cache: bool = True,
        allow_status: Iterable[int] = (),
    ) -> RawResponse:
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        if use_cache and self.cache is not None:
            hit = self.cache.get(url, clean_params)
            if hit is not None:
                return hit
        allowed = set(allow_status)
        host = urlparse(url).netloc
        last_exc: Exception | None = None
        for attempt in range(1, self.retry.max_attempts + 1):
            self.rate_limiter.wait(host)
            self.request_count += 1
            try:
                resp = self._client.get(url, params=clean_params, headers=dict(headers or {}))
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                if attempt == self.retry.max_attempts:
                    break
                self._sleep(self.retry.delay(attempt, None, self._rng))
                continue
            if resp.status_code in RETRY_STATUS and attempt < self.retry.max_attempts:
                self._sleep(self.retry.delay(attempt, _retry_after_seconds(resp), self._rng))
                continue
            if resp.status_code >= 400 and resp.status_code not in allowed:
                raise VenueHTTPError(resp.status_code, str(resp.url), resp.text)
            body = resp.text
            try:
                data = json.loads(body) if body else None
            except json.JSONDecodeError as exc:
                raise VenueError(f"non-JSON body from {resp.url}: {body[:120]!r}") from exc
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            # Only successful bodies are cached: an auth failure must not be replayed later.
            if use_cache and self.cache is not None and resp.status_code < 400:
                self.cache.put(url, clean_params, body, resp.status_code)
            return RawResponse(
                url=url,
                params=clean_params,
                data=data,
                raw_sha256=digest,
                from_cache=False,
                status_code=resp.status_code,
            )
        raise VenueError(f"exhausted retries for {url}: {last_exc!r}")


# --------------------------------------------------------------------------------------
# Resolution carrier (kept out of MarketListing on purpose)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VenueResolution:
    """Venue-reported resolution. Consumed only by ``frame.outcomes`` (sealed S3x)."""

    listing_key: str
    is_decisive: bool
    y_binary: int | None = None
    y_option_index: int | None = None
    y_numeric: float | None = None
    resolution_ts: datetime | None = None
    settlement_ts: datetime | None = None
    native_label: str = ""
    source: str = ""


# --------------------------------------------------------------------------------------
# As-of price selection
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AsOfQuote:
    """Result of an as-of lookup. ``point`` is None when no tick exists at or before t."""

    t: datetime
    status: str  # ok | stale | no_data
    point: PricePoint | None = None
    age: timedelta | None = None
    age_since_substantive: timedelta | None = None
    n_future_ticks_ignored: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def prob(self) -> float | None:
        return None if self.point is None or not self.ok else self.point.prob


def as_of_price(
    points: Sequence[PricePoint],
    t: datetime,
    *,
    max_staleness: timedelta = DEFAULT_MAX_STALENESS,
) -> AsOfQuote:
    """Return the last observation with ``effective_at <= t`` (strict causal selection).

    Staleness is measured from the last *substantive* update at or before t, so a run of
    synthetic carry-forward bars cannot make a dead market look fresh. Ticks after t are
    counted and ignored; nothing is interpolated.
    """
    t_utc = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    past = [p for p in points if p.effective_at <= t_utc]
    n_future = len(points) - len(past)
    if not past:
        return AsOfQuote(t=t_utc, status="no_data", n_future_ticks_ignored=n_future)
    ordered = sorted(enumerate(past), key=lambda ip: (ip[1].effective_at, ip[0]))
    latest = ordered[-1][1]
    substantive = [p for _, p in ordered if p.is_substantive_update]
    last_sub = substantive[-1] if substantive else None
    age = t_utc - latest.effective_at
    age_sub = (t_utc - last_sub.effective_at) if last_sub is not None else None
    stale = age > max_staleness or age_sub is None or age_sub > max_staleness
    return AsOfQuote(
        t=t_utc,
        status="stale" if stale else "ok",
        point=latest,
        age=age,
        age_since_substantive=age_sub,
        n_future_ticks_ignored=n_future,
    )


def dedupe_sorted_points(points: Iterable[PricePoint]) -> list[PricePoint]:
    """Sort by effective_at and keep the last observation per instant (stable)."""
    by_ts: dict[datetime, PricePoint] = {}
    for p in points:
        by_ts[p.effective_at] = p
    return [by_ts[k] for k in sorted(by_ts)]


def first_settled_ts(
    series: Sequence[tuple[datetime, float]],
    resolution_ts: datetime,
    hi: float = 0.97,
    lo: float = 0.03,
) -> datetime | None:
    """Earliest tick after which the price stays >= hi (or <= lo) through resolution_ts.

    Only ticks with ts <= resolution_ts count. Returns None when the final tick is not
    beyond either threshold.
    """
    usable = sorted((ts, p) for ts, p in series if ts <= resolution_ts)
    if not usable:
        return None
    for side in ("hi", "lo"):
        start: datetime | None = None
        for ts, p in reversed(usable):
            beyond = p >= hi if side == "hi" else p <= lo
            if not beyond:
                break
            start = ts
        if start is not None:
            return start
    return None
