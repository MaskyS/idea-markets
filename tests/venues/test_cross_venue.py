"""Offline unit tests for 7-domain mapping and cross-venue pre-event equivalence matching."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from idea_markets.contracts import (
    OUTCOME_FORBIDDEN_FIELDS,
    Domain,
    MarketListing,
    MatchGrade,
    OutcomeType,
    Platform,
    PricePoint,
)
from idea_markets.matching.cross_venue import (
    DOMAIN_LABELS,
    SEVEN_DOMAINS,
    CanonicalClaimBundle,
    JevEquivalenceVerifier,
    KalshiSeriesIndex,
    VenueLeg,
    _build_search_query,
    _family_key,
    _has_comparable_curve,
    _has_early_uncertainty,
    _is_fluff_question,
    _kalshi_question,
    _parse_kalshi_listing,
    discover_stratified_cross_venue_claims,
)
from idea_markets.venues.base import HttpClient, VenueResolution
from idea_markets.venues.domain import DOMAIN_MAPPER_VERSION, map_domain


def _listing(
    *,
    platform: Platform = Platform.POLYMARKET,
    native_id: str = "m1",
    title: str = "Will GPT-5 be released by July 31, 2025?",
    rules: str = "Resolves YES if OpenAI publicly releases GPT-5 before deadline.",
    open_ts: datetime | None = None,
    scheduled_close_ts: datetime | None = None,
    domain: Domain = Domain.AI_ML,
    volume: Decimal = Decimal(100000),
) -> MarketListing:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    return MarketListing(
        listing_key=f"{platform.value}:{native_id}",
        platform=platform,
        native_id=native_id,
        title=title,
        description=rules,
        rules_text=rules,
        outcome_type=OutcomeType.BINARY,
        open_ts=open_ts or datetime(2025, 1, 1, tzinfo=UTC),
        scheduled_close_ts=scheduled_close_ts or datetime(2025, 7, 31, tzinfo=UTC),
        native_volume=volume,
        domain=domain,
        fetched_at=now,
    )


# --------------------------------------------------------------------------------------
# 1. Seven-domain delineation & broad-category deferral
# --------------------------------------------------------------------------------------


class TestSevenDomainDelineation:
    def test_seven_domains_and_labels_complete(self) -> None:
        assert len(SEVEN_DOMAINS) == 7
        assert set(SEVEN_DOMAINS) == {
            Domain.AI_ML,
            Domain.TECH_STARTUPS,
            Domain.CRYPTO,
            Domain.SCIENCE_HEALTH,
            Domain.MACRO_FINANCE,
            Domain.US_POLITICS,
            Domain.GEOPOLITICS,
        }
        assert set(DOMAIN_LABELS) == set(SEVEN_DOMAINS)
        assert DOMAIN_MAPPER_VERSION == "domain-v2"

    @pytest.mark.parametrize(
        ("platform", "category", "tags", "title", "expected"),
        [
            # Broad "tech" defers to AI keyword "gemini"
            (
                Platform.POLYMARKET,
                "tech",
                ["tech"],
                "Will Gemini 3.0 be released by November 30?",
                Domain.AI_ML,
            ),
            (Platform.POLYMARKET, "", ["AI", "Tesla"], "Will Tesla launch a robotaxi?", Domain.TECH_STARTUPS),
            (Platform.POLYMARKET, "AI", [], "Will Tesla launch unsupervised FSD?", Domain.TECH_STARTUPS),
            # Broad "science" defers to AI keyword "gpt-5"
            (
                Platform.POLYMARKET,
                "science",
                ["science"],
                "Will GPT-5 be released by July 31?",
                Domain.AI_ML,
            ),
            # Broad "Companies"/"Financials" defers to AI keyword "openai"/"anthropic"
            (
                Platform.KALSHI,
                "Financials",
                [],
                "Will OpenAI or Anthropic IPO first?",
                Domain.AI_ML,
            ),
            # Tech & Companies
            (
                Platform.POLYMARKET,
                "tech",
                ["tech"],
                "TikTok banned in the US before May 2025?",
                Domain.TECH_STARTUPS,
            ),
            (
                Platform.KALSHI,
                "Financials",
                [],
                "When will Jensen Huang leave as Nvidia CEO?",
                Domain.TECH_STARTUPS,
            ),
            # Broad "economics" defers to Crypto keywords "microstrategy"/"bitcoin"
            (
                Platform.POLYMARKET,
                "economics",
                ["economics"],
                "MicroStrategy sells any Bitcoin by May 31, 2026?",
                Domain.CRYPTO,
            ),
            (
                Platform.KALSHI,
                "Crypto",
                [],
                "Will Bitcoin be above $100,000 by July 1, 2026?",
                Domain.CRYPTO,
            ),
            # Science & Health
            (
                Platform.POLYMARKET,
                "science",
                ["science"],
                "Will 2025 be the hottest year on record?",
                Domain.SCIENCE_HEALTH,
            ),
            (
                Platform.KALSHI,
                "Climate and Weather",
                [],
                "Will there be more than 15 tropical storms in 2024?",
                Domain.SCIENCE_HEALTH,
            ),
            # Macro & Fed
            (
                Platform.KALSHI,
                "Economics",
                [],
                "Will there be a recession in 2025?",
                Domain.MACRO_FINANCE,
            ),
            (
                Platform.POLYMARKET,
                "politics",
                ["politics", "fed"],
                "Who will be confirmed as Fed Chair?",
                Domain.MACRO_FINANCE,
            ),
            # US Politics
            (
                Platform.POLYMARKET,
                "politics",
                ["politics"],
                "Which party will win the House in 2026?",
                Domain.US_POLITICS,
            ),
            (
                Platform.KALSHI,
                "Elections",
                [],
                "Will Donald Trump win the 2024 US Presidential Election?",
                Domain.US_POLITICS,
            ),
            # Broad "Elections"/"Politics" defers to Geopolitics for foreign elections & Pope
            (
                Platform.KALSHI,
                "Elections",
                [],
                "Who will be the next new Prime Minister of Romania?",
                Domain.GEOPOLITICS,
            ),
            (
                Platform.KALSHI,
                "Elections",
                [],
                "Who will the next Pope be?",
                Domain.GEOPOLITICS,
            ),
            (
                Platform.POLYMARKET,
                "politics",
                ["politics", "elections"],
                "Brazil Presidential Election Winner 2026",
                Domain.GEOPOLITICS,
            ),
            # Entertainment & Internet Culture stay out of the 7 core study domains
            (
                Platform.POLYMARKET,
                "geopolitics",
                ["geopolitics"],
                "Will Zelenskyy wear a suit before July?",
                Domain.INTERNET_CULTURE,
            ),
            (
                Platform.POLYMARKET,
                "tech",
                ["tech"],
                "Game of the Year 2025",
                Domain.ENTERTAINMENT,
            ),
            # Sports sentinel always wins regardless of other tags/keywords
            (
                Platform.POLYMARKET,
                "politics",
                ["sports", "ai"],
                "Will OpenAI sponsor the NBA Finals?",
                Domain.SPORTS_SENTINEL,
            ),
        ],
    )
    def test_domain_classification(
        self,
        platform: Platform,
        category: str,
        tags: list[str],
        title: str,
        expected: Domain,
    ) -> None:
        assignment = map_domain(platform, category, tags, title)
        assert assignment.domain == expected


# --------------------------------------------------------------------------------------
# 2. Outcome Firewall enforcement in JevEquivalenceVerifier
# --------------------------------------------------------------------------------------


class TestOutcomeFirewall:
    def test_pre_event_state_contains_only_pre_event_fields(self, tmp_path: Path) -> None:
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(platform=Platform.POLYMARKET, native_id="p1")
        b = _listing(platform=Platform.MANIFOLD, native_id="m1", title="GPT-5 released by July 31?")
        state = verifier._pre_event_state(a, b)

        allowed_keys = {
            "market_a_platform",
            "market_a_question",
            "market_a_deadline",
            "market_a_rules",
            "market_b_platform",
            "market_b_question",
            "market_b_deadline",
            "market_b_rules",
            "instructions",
        }
        assert set(state.keys()) == allowed_keys
        assert not (set(state.keys()) & OUTCOME_FORBIDDEN_FIELDS)
        for forbidden in ("y_binary", "outcome", "resolution", "actual_close_ts", "price"):
            assert all(forbidden not in k for k in state)

    def test_pre_event_state_rejects_injected_outcome_field(self, tmp_path: Path) -> None:
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(platform=Platform.POLYMARKET, native_id="p1")
        tainted_b = SimpleNamespace(
            platform=Platform.KALSHI,
            title="Test",
            scheduled_close_ts=datetime(2025, 7, 31, tzinfo=UTC),
            rules_text="rules",
            description="desc",
            y_binary=1,  # Forbidden outcome field!
        )
        with pytest.raises(AssertionError, match="Outcome firewall violation"):
            verifier._pre_event_state(a, tainted_b)  # type: ignore[arg-type]

    def test_offline_verify_one_still_enforces_firewall(self, tmp_path: Path) -> None:
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(platform=Platform.POLYMARKET, native_id="p1")
        tainted_b = SimpleNamespace(
            platform=Platform.MANIFOLD,
            title="GPT-5 released by July 31?",
            scheduled_close_ts=datetime(2025, 7, 31, tzinfo=UTC),
            rules_text="",
            description="",
            outcome="YES",
        )
        with pytest.raises(AssertionError, match="Outcome firewall violation"):
            verifier.verify_one(a, tainted_b)  # type: ignore[arg-type]

    def test_live_http_payload_never_transmits_outcome_fields(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            captured.append(body)
            return httpx.Response(
                200,
                json={
                    "model": body["model"],
                    "answers": {
                        "relation": {"type": "choice", "choice": "exact_same_event", "confidence": 0.9},
                        "same_event_prob": {"type": "noul", "noul": 0.91},
                    },
                },
            )

        monkeypatch.setenv("TYPESAFE_API_KEY", "test-key-offline")
        verifier = JevEquivalenceVerifier(tmp_path, offline=False, workers=1)
        verifier._http = httpx.Client(transport=httpx.MockTransport(handler))
        try:
            a = _listing(platform=Platform.POLYMARKET, native_id="p1")
            b = _listing(platform=Platform.MANIFOLD, native_id="m1", title="GPT-5 released by July 31?")
            judgment = verifier.verify_one(a, b)
            assert judgment.grade == MatchGrade.A_EXACT
            assert len(captured) == 1
            sent_state = captured[0]["state"]
            assert not (set(sent_state.keys()) & OUTCOME_FORBIDDEN_FIELDS)
            # Second call hits disk cache (no second HTTP request)
            judgment_cached = verifier.verify_one(a, b)
            assert judgment_cached.grade == MatchGrade.A_EXACT
            assert len(captured) == 1
        finally:
            verifier.close()


# --------------------------------------------------------------------------------------
# 3. Polarity inversion, deadline guardrails, and year-conflict rejection
# --------------------------------------------------------------------------------------


class TestGradingGuardrailsAndPolarity:
    @pytest.mark.parametrize(("strike", "expected"), [
        ("1.29999 or below", -1),
        ("1.29999 or above", 1),
    ])
    def test_shifted_numeric_strikes_align_to_anchor(self, tmp_path, strike, expected):
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(title="Will temperature increase by more than 1.34ºC in January?")
        b = _listing(platform=Platform.KALSHI, title=f"January temperature increase? ({strike})")
        for left, right in ((a, b), (b, a)):
            j = verifier._grade_from_response(left, right, "shifted_window_or_threshold", .9, .9)
            assert (j.grade, j.polarity) == (MatchGrade.B_SHIFTED, expected)

    @pytest.mark.parametrize(("title", "relation", "expected"), [
        ("Fewer than 16 named storms?", "inverted_polarity", -1),
        ("More than 15 named storms?", "exact_same_event", 1),
    ])
    def test_different_storm_windows_are_benchmarks(self, tmp_path, title, relation, expected):
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(title=title)
        b = _listing(platform=Platform.KALSHI, title="More than 15 tropical storms?").model_copy(
            update={"series_ticker": "KXTROPSTORM"}
        )
        j = verifier._grade_from_response(a, b, relation, .95, .95)
        assert (j.grade, j.polarity) == (MatchGrade.B_SHIFTED, expected)

    @pytest.mark.parametrize("relation", ["shifted_window_or_threshold", "inverted_polarity"])
    def test_materially_different_temperature_strikes_are_rejected(self, tmp_path, relation):
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(title="Will global temperature increase by more than 1.34ºC in January?")
        b = _listing(platform=Platform.KALSHI, title="Jan temperature increase? (1.02999 or below)")
        j = verifier._grade_from_response(a, b, relation, .95, .95)
        assert j.grade == MatchGrade.REJECTED

    def test_bilateral_agreement_and_unilateral_announcement_are_shifted(self, tmp_path):
        verifier = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(native_id="2036399", title="US x Iran ceasefire extended?")
        b = _listing(platform=Platform.MANIFOLD, native_id="NSlgpyPyyZ", title="Ceasefire extended?")
        for left, right in ((a, b), (b, a)):
            j = verifier._grade_from_response(left, right, "exact_same_event", .95, .95)
            assert (j.grade, j.polarity) == (MatchGrade.B_SHIFTED, 1)
            rejected = verifier._grade_from_response(left, right, "different", .1, .95)
            assert rejected.grade == MatchGrade.REJECTED

    def test_exact_match_within_45d_deadline(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(
            title="Will 2025 be the hottest year on record?",
            scheduled_close_ts=datetime(2025, 12, 31, tzinfo=UTC),
        )
        b = _listing(
            platform=Platform.KALSHI,
            title="Will 2025 be the hottest year on record? (Hottest)",
            scheduled_close_ts=datetime(2026, 1, 1, tzinfo=UTC),
        )
        j = v._grade_from_response(a, b, "exact_same_event", 0.93, 0.95)
        assert j.grade == MatchGrade.A_EXACT
        assert j.polarity == 1

    def test_inverted_polarity_within_45d_and_aligned_outcome(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(
            title="Will Donald Trump be inaugurated?",
            scheduled_close_ts=datetime(2025, 1, 20, tzinfo=UTC),
        )
        b = _listing(
            platform=Platform.MANIFOLD,
            title="Will Donald Trump NOT be inaugurated?",
            scheduled_close_ts=datetime(2025, 1, 21, tzinfo=UTC),
        )
        j = v._grade_from_response(a, b, "inverted_polarity", 0.95, 0.98)
        assert j.grade == MatchGrade.A_INVERTIBLE
        assert j.polarity == -1

        # Verify curve probability inversion and aligned_y_binary consistency
        raw_pts = [
            PricePoint(
                listing_key=b.listing_key,
                platform=b.platform,
                effective_at=datetime(2024, 12, 1, tzinfo=UTC),
                prob=0.12,
                source_kind="test",
            )
        ]
        flipped_pts = [p.model_copy(update={"prob": round(1.0 - p.prob, 6)}) for p in raw_pts]
        leg = VenueLeg(
            listing=b,
            points=flipped_pts,
            resolution=VenueResolution(
                listing_key=b.listing_key,
                is_decisive=True,
                y_binary=0,  # Raw NO on "NOT be inaugurated"
                resolution_ts=datetime(2025, 1, 21, tzinfo=UTC),
            ),
            match_grade=j.grade.value,
            polarity=j.polarity,
            same_event_prob=j.same_event_prob,
        )
        assert leg.points[0].prob == pytest.approx(0.88)
        assert leg.aligned_y_binary == 1  # Canonical YES on "be inaugurated"

    def test_deadline_gap_over_45d_downgrades_exact_and_inverted_to_b_shifted(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(
            title="Will Donald Trump win the 2024 US Presidential Election?",
            scheduled_close_ts=datetime(2024, 11, 5, tzinfo=UTC),
        )
        b = _listing(
            platform=Platform.KALSHI,
            title="Will Donald Trump or another Republican win the 2024 Presidency?",
            scheduled_close_ts=datetime(2025, 1, 21, tzinfo=UTC),  # 77 days gap
        )
        j_exact = v._grade_from_response(a, b, "exact_same_event", 0.92, 0.9)
        assert j_exact.grade == MatchGrade.B_SHIFTED
        assert j_exact.polarity == 1

        j_inv = v._grade_from_response(a, b, "inverted_polarity", 0.90, 0.9)
        assert j_inv.grade == MatchGrade.B_SHIFTED
        assert j_inv.polarity == -1

    def test_deadline_gap_over_120d_without_shared_named_year_rejected(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(
            title="Will Tesla launch unsupervised FSD?",
            scheduled_close_ts=datetime(2025, 6, 30, tzinfo=UTC),
        )
        b = _listing(
            platform=Platform.KALSHI,
            title="Will Tesla launch unsupervised FSD?",
            scheduled_close_ts=datetime(2025, 12, 31, tzinfo=UTC),  # 184d gap, no year in title
        )
        j = v._grade_from_response(a, b, "exact_same_event", 0.85, 0.9)
        assert j.grade == MatchGrade.REJECTED

    def test_year_conflict_always_rejected_even_at_high_prob(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(
            title="Will there be a US recession in 2024?",
            scheduled_close_ts=datetime(2024, 12, 31, tzinfo=UTC),
        )
        b = _listing(
            platform=Platform.KALSHI,
            title="Will there be a US recession in 2025?",
            scheduled_close_ts=datetime(2025, 1, 15, tzinfo=UTC),
        )
        j = v._grade_from_response(a, b, "exact_same_event", 0.99, 0.99)
        assert j.grade == MatchGrade.REJECTED
        assert "year conflict" in j.reason

    def test_b_shifted_requires_same_event_prob_at_least_072(self, tmp_path: Path) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        a = _listing(title="Will TikTok be banned in the US before May 2025?")
        b = _listing(
            platform=Platform.KALSHI,
            title="Will TikTok be banned in the US before June 2025?",
        )
        assert v._grade_from_response(a, b, "shifted_window_or_threshold", 0.71, 0.9).grade == MatchGrade.REJECTED
        assert v._grade_from_response(a, b, "shifted_window_or_threshold", 0.72, 0.9).grade == MatchGrade.B_SHIFTED

    def test_threshold_conflict_rejects_opposite_buckets_but_allows_adjacent_inversion(
        self, tmp_path: Path
    ) -> None:
        v = JevEquivalenceVerifier(tmp_path, offline=True)
        # Opposite temperature buckets (>1.34°C vs <=1.02999°C) MUST be rejected!
        t_hi = _listing(
            title="Will global temperature increase by more than 1.34ºC in January 2025?",
            scheduled_close_ts=datetime(2025, 1, 31, tzinfo=UTC),
        )
        t_lo = _listing(
            platform=Platform.KALSHI,
            title="Jan 2025 temperature increase? (1.02999 or below)",
            scheduled_close_ts=datetime(2025, 2, 15, tzinfo=UTC),
        )
        res_bad = v._grade_from_response(t_hi, t_lo, "shifted_window_or_threshold", 0.76, 0.9)
        assert res_bad.grade == MatchGrade.REJECTED
        assert "threshold conflict" in res_bad.reason

        # Nearly identical temperature range (1.25-1.29 vs 1.24 to 1.30) is allowed as B_shifted
        t_mid_a = _listing(
            title="Will global temperature increase by between 1.25-1.29ºC in January 2025?",
            scheduled_close_ts=datetime(2025, 1, 31, tzinfo=UTC),
        )
        t_mid_b = _listing(
            platform=Platform.KALSHI,
            title="Jan 2025 temperature increase? (1.24 to 1.30)",
            scheduled_close_ts=datetime(2025, 2, 15, tzinfo=UTC),
        )
        assert v._grade_from_response(t_mid_a, t_mid_b, "shifted_window_or_threshold", 0.77, 0.9).grade == MatchGrade.B_SHIFTED

        # Adjacent integer inversion (<16 storms vs >15 storms) stays A_invertible!
        s_a = _listing(
            title="Will there be less than 16 named storms during Atlantic Hurricane Season?",
            scheduled_close_ts=datetime(2024, 12, 1, tzinfo=UTC),
        )
        s_b = _listing(
            platform=Platform.KALSHI,
            title="Will there be more than 15 tropical storms in 2024? (Above 15)",
            scheduled_close_ts=datetime(2024, 12, 2, tzinfo=UTC),
        )
        res_inv = v._grade_from_response(s_a, s_b, "inverted_polarity", 0.90, 0.95)
        assert res_inv.grade == MatchGrade.A_INVERTIBLE
        assert res_inv.polarity == -1

        # Same named year with late administrative settlement allowed as B_shifted at p>=0.88
        br_a = _listing(
            title="Will Flávio Bolsonaro win the 2026 Brazilian presidential election?",
            scheduled_close_ts=datetime(2026, 10, 26, tzinfo=UTC),
        )
        br_b = _listing(
            platform=Platform.KALSHI,
            title="Will Flávio Bolsonaro win the 2026 Brazilian presidential election?",
            scheduled_close_ts=datetime(2027, 10, 25, tzinfo=UTC),
        )
        assert v._grade_from_response(br_a, br_b, "exact_same_event", 0.94, 0.95).grade == MatchGrade.B_SHIFTED

    def test_kalshi_expected_expiration_overrides_late_settlement_buffer(self) -> None:
        raw = {
            "ticker": "KXGTEMP-25-P0",
            "title": "Will 2025 be the hottest year on record?",
            "yes_sub_title": "Hottest",
            "open_time": "2025-01-02T00:00:00Z",
            "close_time": "2025-12-31T23:59:00Z",
            "expected_expiration_time": "2026-01-01T05:00:00Z",
            "latest_expiration_time": "2026-04-01T05:00:00Z",
            "result": "no",
            "volume": 260013,
        }
        listing = _parse_kalshi_listing(raw, datetime(2026, 12, 1, tzinfo=UTC), category="Climate and Weather")
        assert listing.scheduled_close_ts == datetime(2026, 1, 1, 5, 0, tzinfo=UTC)
        assert listing.domain == Domain.SCIENCE_HEALTH


# --------------------------------------------------------------------------------------
# 4. Family deduplication, fluff filter, query builder & KalshiSeriesIndex
# --------------------------------------------------------------------------------------


class TestFamilyDeduplicationAndSearch:
    def test_family_key_collapses_repetitive_clones(self) -> None:
        # Monthly hottest-on-record collapse into one family, distinct from annual hottest year
        assert _family_key("2024 August hottest on record?", Domain.SCIENCE_HEALTH) == "fam:hottest-month"
        assert _family_key("2024 July hottest on record?", Domain.SCIENCE_HEALTH) == "fam:hottest-month"
        assert _family_key("2025 January hottest on record?", Domain.SCIENCE_HEALTH) == "fam:hottest-month"
        assert _family_key("Will 2025 be the hottest year on record?", Domain.SCIENCE_HEALTH) == "fam:hottest-year-2025"

        # Monthly Fed decisions collapse to one family, distinct from Fed Chair
        f1 = _family_key("Fed decreases interest rates by 50+ bps after January 2026 meeting?", Domain.MACRO_FINANCE)
        f2 = _family_key("Will there be no change in Fed interest rates after the April 2026 meeting?", Domain.MACRO_FINANCE)
        assert f1 == f2 == "fam:fed-rate-decision"
        assert _family_key("Who will be confirmed as Fed Chair?", Domain.MACRO_FINANCE) == "fam:fed-chair"

        # ARC-AGI and Aliens annual clones collapse
        assert _family_key("Will the ARC-AGI Grand Prize be claimed in 2024?", Domain.AI_ML) == "fam:arc-agi"
        assert _family_key("Will the ARC-AGI grand prize (v1) be claimed by end of 2025?", Domain.AI_ML) == "fam:arc-agi"
        assert _family_key("Will the US confirm that aliens exist in 2024?", Domain.SCIENCE_HEALTH) == "fam:aliens-exist"
        assert _family_key("Will the US confirm that aliens exist in 2025?", Domain.SCIENCE_HEALTH) == "fam:aliens-exist"

        # Foreign presidential elections do NOT collide with US 2024 presidential election
        assert _family_key("Will Donald Trump win the 2024 US Presidential Election?", Domain.US_POLITICS) == "fam:us-pres-2024"
        assert _family_key("Brazil Presidential Election Winner 2026", Domain.GEOPOLITICS) == "fam:brazil-pres-2026"

        # 2026 midterms House vs Senate stay distinct
        assert _family_key("Which party will win the House in 2026?", Domain.US_POLITICS) == "fam:us-house-2026"
        assert _family_key("Which party will win the Senate in 2026?", Domain.US_POLITICS) == "fam:us-senate-2026"

    def test_fluff_filter_and_query_builder(self) -> None:
        assert _is_fluff_question("Will Zelenskyy wear a suit before July?")
        assert _is_fluff_question("What will Zohran Mamdani say?")
        assert _is_fluff_question("BTC 15 min up or down?")
        assert not _is_fluff_question("Will 2025 be the hottest year on record?")
        q = _build_search_query("Will Bitcoin reach $100,000 by December 31, 2025?", max_terms=4)
        assert "Bitcoin" in q and "100000" in q

    def test_early_uncertainty_check(self) -> None:
        t0 = datetime(2025, 1, 1, tzinfo=UTC)
        flat = [
            PricePoint(
                listing_key="polymarket:1",
                platform=Platform.POLYMARKET,
                effective_at=t0 + timedelta(days=i),
                prob=0.99,
                source_kind="test",
            )
            for i in range(6)
        ]
        uncertain = [
            PricePoint(
                listing_key="polymarket:1",
                platform=Platform.POLYMARKET,
                effective_at=t0 + timedelta(days=i),
                prob=0.45 if i < 2 else 0.99,
                source_kind="test",
            )
            for i in range(6)
        ]
        assert not _has_early_uncertainty(flat)
        assert _has_early_uncertainty(uncertain)

    def test_kalshi_series_index_excludes_sports_and_mentions_and_hits_canonical_series(self) -> None:
        payload = {
            "series": [
                {"ticker": "PRES", "title": "Presidential Election", "category": "Elections"},
                {"ticker": "KXPRESURUGUAY", "title": "2024 Uruguayan presidential election", "category": "Elections"},
                {"ticker": "POPVOTE", "title": "Popular vote winner", "category": "Elections"},
                {"ticker": "KXMAYORNYCPARTY", "title": "NYC Mayor party", "category": "Elections"},
                {"ticker": "KXMAMDANIMENTION", "title": "What will Zohran Mamdani say?", "category": "Mentions"},
                {"ticker": "KXNBAFINALS", "title": "NBA Finals winner", "category": "Sports"},
                {"ticker": "KXRECSSNBER", "title": "Recession", "category": "Economics"},
                {"ticker": "CONTROLH", "title": "House winner", "category": "Elections"},
            ]
        }

        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        client = HttpClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)
        idx = KalshiSeriesIndex(client)
        tickers = {s["ticker"] for s in idx.series}
        assert "KXNBAFINALS" not in tickers
        assert "KXMAMDANIMENTION" not in tickers

        assert idx.search_series("Will Donald Trump win the 2024 US Presidential Election?")[0]["ticker"] == "PRES"
        assert idx.search_series("Kamala Harris wins the popular vote?")[0]["ticker"] == "POPVOTE"
        assert idx.search_series("Will Zohran Mamdani win the 2025 NYC mayoral election?")[0]["ticker"] == "KXMAYORNYCPARTY"
        assert idx.search_series("Which party will win the House in 2026?")[0]["ticker"] == "CONTROLH"
        assert idx.search_series("US recession in 2025?")[0]["ticker"] == "KXRECSSNBER"

    def test_canonical_bundle_properties(self) -> None:
        anchor_l = _listing(platform=Platform.POLYMARKET, native_id="a1")
        exact_l = _listing(platform=Platform.MANIFOLD, native_id="m1")
        shifted_l = _listing(platform=Platform.KALSHI, native_id="k1")
        res = VenueResolution(listing_key="x", is_decisive=True, y_binary=1, resolution_ts=datetime(2025, 8, 1, tzinfo=UTC))
        bundle = CanonicalClaimBundle(
            canonical_id=anchor_l.listing_key,
            canonical_title=anchor_l.title,
            domain=Domain.AI_ML,
            anchor=VenueLeg(listing=anchor_l, points=[], resolution=res, match_grade="anchor"),
            counterparts=[
                VenueLeg(listing=exact_l, points=[], resolution=res, match_grade=MatchGrade.A_EXACT.value),
                VenueLeg(listing=shifted_l, points=[], resolution=res, match_grade=MatchGrade.B_SHIFTED.value),
            ],
            family_key="fam:gpt-5",
        )
        assert bundle.platforms == ["polymarket", "manifold", "kalshi"]
        assert len(bundle.all_legs) == 3
        assert len(bundle.exact_legs) == 2


# --------------------------------------------------------------------------------------
# 5. End-to-end offline discovery (polarity inversion + family deduplication)
# --------------------------------------------------------------------------------------


def test_offline_discover_inverts_polarity_curve_and_deduplicates_families(tmp_path: Path) -> None:
    """End-to-end offline discovery with mocked Polymarket/Kalshi/Manifold responses."""
    open_ms = int(datetime(2024, 11, 10, tzinfo=UTC).timestamp() * 1000)
    res_ms = int(datetime(2025, 1, 20, tzinfo=UTC).timestamp() * 1000)

    poly_inaug = {
        "id": "p_inaug",
        "question": "Will Donald Trump be inaugurated?",
        "description": "Resolves YES if Trump is inaugurated in Jan 2025.",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["1", "0"]',
        "clobTokenIds": '["tok_inaug_yes", "tok_inaug_no"]',
        "startDate": "2024-11-10T00:00:00Z",
        "endDate": "2025-01-20T00:00:00Z",
        "closedTime": "2025-01-20T18:00:00Z",
        "closed": True,
        "volumeNum": 500000,
    }
    # Two monthly hottest-on-record clones -> only ONE should survive family dedup!
    poly_jul = {
        "id": "p_jul",
        "question": "2024 July hottest on record?",
        "description": "NASA GISS July 2024 hottest.",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["1", "0"]',
        "clobTokenIds": '["tok_jul_yes", "tok_jul_no"]',
        "startDate": "2024-06-01T00:00:00Z",
        "endDate": "2024-08-10T00:00:00Z",
        "closedTime": "2024-08-10T00:00:00Z",
        "closed": True,
        "volumeNum": 150000,
    }
    poly_aug = {
        "id": "p_aug",
        "question": "2024 August hottest on record?",
        "description": "NASA GISS August 2024 hottest.",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["1", "0"]',
        "clobTokenIds": '["tok_aug_yes", "tok_aug_no"]',
        "startDate": "2024-07-01T00:00:00Z",
        "endDate": "2024-09-10T00:00:00Z",
        "closedTime": "2024-09-10T00:00:00Z",
        "closed": True,
        "volumeNum": 200000,
    }

    manifold_not_inaug = {
        "id": "mf_not_inaug",
        "question": "Will Donald Trump NOT be inaugurated?",
        "textDescription": "Resolves YES if Donald Trump is NOT inaugurated.",
        "outcomeType": "BINARY",
        "mechanism": "cpmm-1",
        "isResolved": True,
        "resolution": "NO",
        "createdTime": open_ms,
        "closeTime": res_ms,
        "resolutionTime": res_ms,
        "uniqueBettorCount": 250,
        "volume": 50000,
        "groupSlugs": ["us-politics"],
    }
    manifold_bets = [
        {
            "id": f"b{i}",
            "createdTime": open_ms + i * 86_400_000 * 5,
            "probBefore": 0.25 if i == 0 else 0.20,
            "probAfter": 0.20 - i * 0.02,
            "amount": 50,
            "isFilled": True,
            "isCancelled": False,
        }
        for i in range(6)
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "kalshi.com" in url and "/series" in url:
            return httpx.Response(200, json={"series": []})
        if "kalshi.com" in url and "/events" in url:
            return httpx.Response(200, json={"events": []})
        if "gamma-api.polymarket.com/events" in url:
            tag = req.url.params.get("tag_slug")
            if tag == "politics":
                return httpx.Response(200, json=[{"title": "Inauguration", "tags": [{"slug": "politics"}], "markets": [poly_inaug]}])
            if tag == "science":
                return httpx.Response(
                    200,
                    json=[
                        {"title": "August hottest", "tags": [{"slug": "science"}], "markets": [poly_aug]},
                        {"title": "July hottest", "tags": [{"slug": "science"}], "markets": [poly_jul]},
                    ],
                )
            return httpx.Response(200, json=[])
        if "gamma-api.polymarket.com/markets" in url:
            return httpx.Response(200, json=[])
        if "gamma-api.polymarket.com/public-search" in url:
            return httpx.Response(200, json={"events": []})
        if "clob.polymarket.com/prices-history" in url:
            tok = req.url.params.get("market")
            base_t = int(datetime(2024, 11, 15, tzinfo=UTC).timestamp())
            if tok in ("tok_jul_yes", "tok_aug_yes"):
                base_t = int(datetime(2024, 7, 5, tzinfo=UTC).timestamp())
            hist = [{"t": base_t + i * 86400 * 4, "p": 0.35 + i * 0.12} for i in range(5)]
            return httpx.Response(200, json={"history": hist})
        if "api.manifold.markets/v0/search-markets" in url:
            term = (req.url.params.get("term") or "").lower()
            if "inaugurated" in term or "trump" in term:
                return httpx.Response(200, json=[manifold_not_inaug])
            return httpx.Response(200, json=[])
        if "api.manifold.markets/v0/bets" in url:
            return httpx.Response(200, json=list(reversed(manifold_bets)))
        return httpx.Response(200, json={})

    client = HttpClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)
    bundles = discover_stratified_cross_venue_claims(
        client, tmp_path / "jev_cache", per_domain=5, verify_with_jev=False
    )

    # 1. Repetitive monthly hottest-on-record clones collapsed to ONE bundle
    hottest = [b for b in bundles if b.family_key == "fam:hottest-month"]
    assert len(hottest) == 1

    # 2. Inverted Manifold counterpart matched as A_invertible with 1 - p flipped probabilities
    inaug = next(b for b in bundles if "inaugurated" in b.canonical_title.lower())
    assert len(inaug.counterparts) == 1
    leg = inaug.counterparts[0]
    assert leg.listing.platform == Platform.MANIFOLD
    assert leg.match_grade == MatchGrade.A_INVERTIBLE.value
    assert leg.polarity == -1
    assert leg.aligned_y_binary == 1  # Raw Manifold NO flipped to canonical YES
    # Raw Manifold bets were 0.20..0.10 -> inverted curve must be 0.80..0.90!
    assert all(p.prob >= 0.74 for p in leg.points)

def test_comparable_curve_requires_two_visible_times():
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=1)
    points = [
        PricePoint(
            listing_key="kalshi:example", platform=Platform.KALSHI,
            effective_at=start + timedelta(days=i), prob=.4, source_kind="test",
        )
        for i in (-2, -1, 2)
    ]
    assert not _has_comparable_curve(points, start, end)
    assert _has_comparable_curve([*points, points[0].model_copy(update={"effective_at": end})], start, end)


def test_kalshi_either_or_question_identifies_binary_yes_option():
    assert _kalshi_question("Will OpenAI or Anthropic IPO first?", "OpenAI").endswith("(OpenAI)")
    assert _kalshi_question("Will Trump win?", "Trump") == "Will Trump win?"
