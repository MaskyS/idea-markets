"""Range-filtered semantic ranks. Only IDs surviving the local export intersection leave here."""

import threading
import time

import httpx

from .clickhouse import utc


class TokenBucket:
    """Capacity one prevents bursts; retries consume the same 60/minute budget."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.clock, self.sleep = clock, sleep
        self.next_token = float("-inf")
        self.lock = threading.Lock()

    def take(self):
        with self.lock:
            delay = self.next_token - self.clock()
            if delay > 0:
                self.sleep(delay)
            self.next_token = self.clock() + 1.0


_SHARED_BUCKET = TokenBucket()


class SemanticSearch:
    def __init__(self, *, bucket=_SHARED_BUCKET, transport=None, attempts=3, sleep=time.sleep):
        if not 1 <= attempts <= 5:
            raise ValueError("attempts must be between 1 and 5")
        self.bucket, self.attempts, self.sleep = bucket, attempts, sleep
        self.http = httpx.Client(transport=transport, timeout=30)

    def close(self):
        self.http.close()

    def search(self, term, start, end, limit, *, export_ids):
        """export_ids is a membership lookup on the run's frozen local snapshot."""
        if start > end or not 1 <= limit <= 1000:
            raise ValueError("invalid semantic search window or limit")
        payload = {
            "searchTerm": term,
            "k": limit,
            "with_payload": False,
            "filter": {
                "must": [{"key": "created_at", "range": {"gte": utc(start), "lte": utc(end)}}]
            },
        }
        for attempt in range(self.attempts):
            self.bucket.take()
            delay = 2**attempt
            try:
                res = self.http.post("https://embed.tweetstack.app/embeddings/search", json=payload)
                res.raise_for_status()
                break
            except httpx.HTTPStatusError:
                if res.status_code not in (429, 500, 502, 503, 504) or attempt + 1 == self.attempts:
                    raise
                retry = res.headers.get("Retry-After", "")
                if retry.isdigit():
                    delay = max(delay, int(retry))
                    if delay > 30:
                        raise
            except httpx.TransportError:
                if attempt + 1 == self.attempts:
                    raise
            self.sleep(delay)
        data = res.json()
        if data.get("success") is not True or not isinstance(data.get("results"), list):
            raise ValueError("invalid semantic search response")
        ids = list(dict.fromkeys(str(r["key"]) for r in data["results"]))
        allowed = export_ids(ids, start, end)
        return [i for i in ids if i in allowed]
