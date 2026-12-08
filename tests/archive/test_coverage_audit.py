import hashlib
from datetime import UTC, datetime, timedelta

from idea_markets.report.coverage_audit import _window


def test_coverage_window_counts_and_samples_ignore_slice_boundaries():
    start = datetime(2024, 1, 1, tzinfo=UTC)
    dates = [
        start,
        start + timedelta(days=30, microseconds=-1),
        start + timedelta(days=30),
        start + timedelta(days=60),
    ]

    class Store:
        def audit_lexical_window(self, query, first, last, scored, limit):
            ids = [str(i) for i, t in enumerate(dates) if first <= t <= last]
            sample = sorted(ids, key=lambda tid: hashlib.sha256(tid.encode()).digest())[:limit]
            return {
                "matches": len(ids),
                "scored": len(set(ids) & set(scored)),
                "sample": [{"tweet_id": tid} for tid in sample],
            }

    result = _window(Store(), None, start, dates[-1], ["0", "2"], limit=2)
    assert result["matches"] == 4 and result["scored"] == 2
    assert result["sample"] == [{"tweet_id": "3"}, {"tweet_id": "0"}]
