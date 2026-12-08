"""S0 contract, outcome-firewall, Snowflake timestamp, and I/O tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from idea_markets.contracts import (
    ClaimRule,
    Domain,
    MarketListing,
    OutcomeType,
    Platform,
    PricePoint,
    assert_as_of_causal,
    assert_no_outcome_fields,
    read_models_jsonl,
    scan_package_for_outcome_imports,
    sha256_canonical,
    verify_snowflake_timestamp,
    write_models_jsonl,
    write_models_parquet,
)

REPO_RESEARCH_ROOT = Path(__file__).resolve().parents[2]


def test_claim_rule_has_zero_forbidden_outcome_fields() -> None:
    assert_no_outcome_fields(ClaimRule.model_fields.keys(), context="ClaimRule")


def test_outcome_firewall_rejects_leaky_fields() -> None:
    for bad in ("y_binary", "resolution_ts", "favorite_count", "num_followers"):
        with pytest.raises(AssertionError, match="Outcome firewall violation"):
            assert_no_outcome_fields(["claim_id", bad], context="test")


def test_causal_clock_enforcement() -> None:
    t = datetime(2026, 11, 10, 12, 0, 0, tzinfo=UTC)
    # Exactly at t - 1h passes
    assert_as_of_causal(datetime(2026, 11, 10, 11, 0, 0, tzinfo=UTC), t, 3600)
    # 1 second inside embargo fails
    with pytest.raises(AssertionError, match="Causal clock violation"):
        assert_as_of_causal(datetime(2026, 11, 10, 11, 0, 1, tzinfo=UTC), t, 3600)
    # 1 millisecond after t fails with 0 embargo
    with pytest.raises(AssertionError, match="Causal clock violation"):
        assert_as_of_causal(datetime(2026, 11, 10, 12, 0, 0, 1000, tzinfo=UTC), t, 0)


def test_snowflake_timestamp_consistency() -> None:
    # Real tweet ID from docs/api-doc.md: 2043501488530653671 -> 2026-04-13 01:28:15 UTC
    tid = "2043501488530653671"
    good_ts = datetime(2026, 4, 13, 1, 28, 15, tzinfo=UTC)
    bad_ts = datetime(2026, 4, 14, 1, 28, 15, tzinfo=UTC)
    assert verify_snowflake_timestamp(tid, good_ts)
    assert not verify_snowflake_timestamp(tid, bad_ts)


def test_price_point_spread_and_vector_validation() -> None:
    pt = PricePoint(
        listing_key="kalshi:KXTEST-1",
        platform=Platform.KALSHI,
        effective_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
        prob=0.55,
        bid=0.53,
        ask=0.57,
        source_kind="midpoint",
    )
    assert pt.prob == 0.55
    with pytest.raises(ValueError, match="bid"):
        PricePoint(
            listing_key="kalshi:KXTEST-1",
            platform=Platform.KALSHI,
            effective_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
            prob=0.55,
            bid=0.60,
            ask=0.50,
        )


def test_roundtrip_jsonl_and_parquet(tmp_path: Path) -> None:
    listing = MarketListing(
        listing_key="polymarket:253591",
        platform=Platform.POLYMARKET,
        native_id="253591",
        title="Test resolved question",
        outcome_type=OutcomeType.BINARY,
        open_ts=datetime(2026, 10, 15, 0, 0, tzinfo=UTC),
        native_volume=Decimal("125000.50"),
        native_volume_unit="USD",
        domain=Domain.AI_ML,
        fetched_at=datetime(2026, 12, 8, 0, 0, tzinfo=UTC),
    )
    jpath = tmp_path / "listings.jsonl"
    ppath = tmp_path / "listings.parquet"
    h1 = write_models_jsonl([listing], jpath)
    h2 = write_models_parquet([listing], ppath)
    assert len(h1) == 64 and len(h2) == 64
    loaded = read_models_jsonl(jpath, MarketListing)
    assert loaded == [listing]
    assert sha256_canonical({"b": 2, "a": 1}) == sha256_canonical({"a": 1, "b": 2})


def test_static_ast_firewall_on_clean_stages() -> None:
    src_root = REPO_RESEARCH_ROOT / "src" / "idea_markets"
    for stage in ("retrieval", "stance", "signal"):
        violations = scan_package_for_outcome_imports(src_root / stage)
        assert violations == [], f"Outcome firewall import violation in {stage}: {violations}"


def test_golden_fixture_parses() -> None:
    golden = json.loads((REPO_RESEARCH_ROOT / "fixtures" / "golden" / "math_golden.json").read_text())
    assert golden["scoring_cases"]["binary_basic"]["expected_brier_diff"] == pytest.approx(0.07)
    assert golden["scoring_cases"]["multiclass_basic"]["expected_rps_ordered"] == pytest.approx(0.065)
