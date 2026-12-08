import json
from collections import Counter
from copy import deepcopy
from datetime import timedelta

import pytest

from idea_markets.cohorts.metadata import CONDITIONS, apply_cohort_metadata
from idea_markets.cohorts.replay import original_bundles
from idea_markets.cohorts.selection import (
    REFERENCE,
    clock_refusal,
    nomination_sha256,
    read_manifest,
)
from idea_markets.matching.cross_venue import SEVEN_DOMAINS, _terminal_years


def test_reference_and_independent_draw_are_disjoint_and_balanced():
    spec = read_manifest()
    assert (
        nomination_sha256(spec)
        == "a24480aaf16609b773183f745c889a485102597c22d446733643c398e05b2a90"
    )
    original = original_bundles(REFERENCE, spec)
    assert len(original) == 35
    assert all(b.study_cohort == "reference" for b in original)
    reference_ids = {l.listing.listing_key for b in original for l in b.all_legs}
    audit = json.loads(REFERENCE.with_name(spec["audit_file"]).read_text())
    selected = [r for r in audit["anchors"] if r["status"] == "selected"]
    keys = {r["id"] for r in selected}
    assert len(keys) == len(selected) == 35
    assert not reference_ids & keys
    assert Counter(r["domain"] for r in selected) == {d.value: 5 for d in SEVEN_DOMAINS}
    assert set(CONDITIONS) == keys
    assert all(CONDITIONS[r["id"]]["rules_sha256"] == r["rules_sha256"] for r in selected)
    sources = audit["counterpart_search"]["native_terms_review"]
    assert Counter(r["status"] for r in sources)["A_exact"] == 1
    assert Counter(r["status"] for r in sources)["B_shifted"] == 5


def test_reject_duplicate_listing_in_custom_spec(tmp_path):
    sample = read_manifest()
    sample["nominations"][0]["id"] = sample["reference"][0]["id"]
    p = tmp_path / "custom.json"
    p.write_text(json.dumps(sample))
    with pytest.raises(ValueError, match="Repeated listing"):
        read_manifest(p)


def test_price_clock_requires_week_of_observed_market_and_not_a_given_side():
    spec = read_manifest()
    b = original_bundles(REFERENCE, spec)[0]
    market = b.anchor
    from dataclasses import replace

    truncated = replace(
        market.resolution, resolution_ts=market.points[0].effective_at + timedelta(days=2)
    )
    assert clock_refusal(market.listing, truncated, market.points)
    assert clock_refusal(market.listing, market.resolution, market.points) == clock_refusal(
        market.listing,
        replace(market.resolution, y_binary=1 - market.resolution.y_binary),
        market.points,
    )
    assert not clock_refusal(market.listing, market.resolution, market.points)


def test_mutable_benchmark_omits_all_comparative_errors_but_keeps_market_and_archive_values():
    checkpoint = {
        "p_market": 0.7,
        "p_tw_noecho": 0.5,
        "brier_market": 0.09,
        "brier_tw": 0.25,
        "logloss_diff": 0.3,
        "brier_diff": -0.16,
        "venue_brier": {"manifold": 0.09},
    }
    claim = {
        "id": "manifold:kiunt04jes",
        "headline": deepcopy(checkpoint),
        "checkpoints": [deepcopy(checkpoint)],
    }
    apply_cohort_metadata(claim, "expansion")
    assert claim["accuracy_eligible"] is False
    for point in [claim["headline"], *claim["checkpoints"]]:
        assert point["venue_brier"]["manifold"] is None
        assert all(
            point[m] is None for m in ("brier_market", "brier_tw", "brier_diff", "logloss_diff")
        )
        assert point["p_market"] == 0.7 and point["p_tw_noecho"] == 0.5
    ordinary = {"id": "other", "headline": deepcopy(checkpoint), "checkpoints": []}
    assert apply_cohort_metadata(ordinary, "reference")["headline"] == checkpoint


def test_exclusive_year_boundary_and_named_election_are_distinct():
    assert _terminal_years("Public release before 2025?") == _terminal_years("Released in 2024?")
    assert _terminal_years("Release before Jan 1, 2025?") == {"2024"}
    assert _terminal_years("Nominee before 2025 election?") == {"2025"}
