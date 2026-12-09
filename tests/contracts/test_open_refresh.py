import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


def load_refresh():
    path = Path(__file__).resolve().parents[2] / "scripts/refresh_open_questions.py"
    spec = importlib.util.spec_from_file_location("refresh_open_questions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


refresh = load_refresh()


def inputs():
    markets = {
        "schema_version": 1,
        "as_of": "2026-12-09T06:00:00Z",
        "claims": [{"id": "a", "venues": [{"platform": "manifold"}, {"platform": "kalshi"}]}],
    }
    raw = json.dumps(markets).encode()
    evidence = {
        "schema_version": 1,
        "as_of": markets["as_of"],
        "market_snapshot_sha256": hashlib.sha256(raw).hexdigest(),
        "archive_as_of": "2026-12-08T06:00:00Z",
        "by_id": {
            "a": {
                "status": "no_qualifying_evidence",
                "p_yes": None,
                "n_authors": 0,
                "as_of": "2026-12-08T06:00:00Z",
                "latest_post_at": None,
            }
        },
    }
    return raw, evidence


def test_paired_snapshot_requires_matching_scores_and_keeps_missing_signal():
    raw, evidence = inputs()
    snapshot = refresh.combine(raw, evidence)
    assert snapshot["claims"][0]["archive"]["p_yes"] is None
    with pytest.raises(ValueError, match="another market snapshot"):
        refresh.combine(raw + b" ", evidence)
    evidence["by_id"] = {}
    with pytest.raises(ValueError, match="one archive result"):
        refresh.combine(raw, evidence)


def test_failed_refresh_preserves_last_public_snapshot(tmp_path):
    out = tmp_path / "snapshot.json"
    raw, evidence = inputs()
    snapshot = refresh.combine(raw, evidence)
    refresh.publish(snapshot, out)
    before = out.read_bytes()
    older = {**snapshot, "archive_as_of": "2026-11-22T06:00:00Z"}
    with pytest.raises(ValueError, match="older"):
        refresh.publish(older, out)
    with pytest.raises(ValueError, match="JSON"):
        refresh.publish({**snapshot, "bad": float("nan")}, out)
    assert out.read_bytes() == before


def test_near_match_is_kept_separate_and_requires_a_reviewed_difference():
    raw, evidence = inputs()
    markets = json.loads(raw)
    markets["near_matches"] = [{**markets["claims"][0], "id": "b"}]
    evidence["by_id"]["b"] = evidence["by_id"]["a"]

    def joined():
        candidate = json.dumps(markets).encode()
        evidence["market_snapshot_sha256"] = hashlib.sha256(candidate).hexdigest()
        return refresh.combine(candidate, evidence)

    with pytest.raises(ValueError, match="settlement difference"):
        joined()
    markets["near_matches"][0]["rule_difference"] = "The contracts treat cancellation differently."
    snapshot = joined()
    assert [row["id"] for row in snapshot["near_matches"]] == ["b"]
    assert [row["id"] for row in snapshot["claims"]] == ["a"]
