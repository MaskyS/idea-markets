"""Comprehensive offline unit & contract tests for venues, matching, frame, outcomes, and ref_math."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from idea_markets.contracts import (
    Domain,
    ListingStatus,
    MatchGrade,
    Platform,
    PricePoint,
)
from idea_markets.frame.outcomes import (
    SealViolation,
    build_outcome_record,
    compute_t_star,
    read_sealed_outcomes,
    write_sealed_outcomes,
)
from idea_markets.frame.sampler import (
    FrameConfig,
    LiquidityFloor,
    build_frame,
    draw_pilot,
    generate_checkpoints,
)
from idea_markets.matching.matcher import (
    MatchInput,
    classify,
    cluster_events,
    extract_claim_tuple,
    match_pair,
)
from idea_markets.ref_math import (
    RefJudgment,
    aggregate,
    auc,
    brier,
    crps_piecewise_linear,
    crps_point_mass,
    log_loss,
    multiclass_brier,
    murphy_decomposition,
    rps_normalized,
)
from idea_markets.venues.base import HttpClient, VenueResolution, as_of_price
from idea_markets.venues.domain import map_domain
from idea_markets.venues.kalshi import (
    KalshiAdapter,
    is_mve,
    parse_candles,
    parse_cutoff,
)
from idea_markets.venues.kalshi import (
    parse_market as parse_kalshi_market,
)
from idea_markets.venues.manifold import (
    is_objective_binary,
    reconstruct_curve,
)
from idea_markets.venues.manifold import (
    parse_market as parse_manifold_market,
)
from idea_markets.venues.metaculus import MetaculusAdapter, parse_history, parse_resolution
from idea_markets.venues.polymarket import (
    parse_market as parse_poly_market,
)
from idea_markets.venues.polymarket import (
    parse_price_history,
    yes_token_id,
)
from idea_markets.venues.polymarket import (
    parse_resolution as parse_poly_resolution,
)

GOLDEN_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "golden" / "math_golden.json"


def test_ref_math_matches_golden_scoring_to_1e_9() -> None:
    golden = json.loads(GOLDEN_PATH.read_text())
    b = golden["scoring_cases"]["binary_basic"]
    assert brier(b["p_market"], b["y"]) == pytest.approx(b["expected_brier_market"], abs=1e-9)
    assert brier(b["p_tw"], b["y"]) == pytest.approx(b["expected_brier_tw"], abs=1e-9)
    assert brier(b["p_market"], b["y"]) - brier(b["p_tw"], b["y"]) == pytest.approx(
        b["expected_brier_diff"], abs=1e-9
    )
    assert log_loss(b["p_market"], b["y"], eps=0.0) - log_loss(
        b["p_tw"], b["y"], eps=0.0
    ) == pytest.approx(b["expected_raw_log_gain_nats"], abs=1e-9)

    m = golden["scoring_cases"]["multiclass_basic"]
    assert multiclass_brier(m["probs"], m["y_index"]) == pytest.approx(
        m["expected_multiclass_brier"], abs=1e-9
    )
    assert rps_normalized(m["probs"], m["y_index"]) == pytest.approx(
        m["expected_rps_ordered"], abs=1e-9
    )

    c = golden["scoring_cases"]["crps_point_mass"]
    assert crps_point_mass(c["point_prediction"], c["y_numeric"]) == pytest.approx(
        c["expected_crps"], abs=1e-9
    )
    assert crps_piecewise_linear([10.0, 10.0], [0.0, 1.0], 13.0) == pytest.approx(3.0, abs=1e-9)


def test_ref_math_golden_aggregation_cap_echo_and_embargo() -> None:
    golden = json.loads(GOLDEN_PATH.read_text())
    spec = golden["aggregation_spec"]
    t = datetime.fromisoformat(spec["checkpoint_t_utc"])

    silent = aggregate(
        [],
        t,
        prior_pi=spec["prior_pi"],
        k0=spec["prior_k0"],
        half_life_days=spec["half_life_days"],
        embargo_seconds=spec["embargo_seconds"],
        rho=spec["rho"],
    )
    assert silent.q == pytest.approx(spec["prior_pi"], abs=1e-12)
    assert silent.n_eff == 0.0

    case = spec["cases"][1]
    judgments = [
        RefJudgment(
            tweet_id=j["tweet_id"],
            account_id=j["account_id"],
            created_at=datetime.fromisoformat(j["tweet_created_at"]),
            rel=j["rel"],
            act_weight=j["act_weight"],
            direction=j["direction"],
            cond=j["cond"],
            is_echo=j["is_echo"],
        )
        for j in case["judgments"]
    ]
    res_noecho = aggregate(
        judgments,
        t,
        prior_pi=spec["prior_pi"],
        k0=spec["prior_k0"],
        half_life_days=spec["half_life_days"],
        embargo_seconds=spec["embargo_seconds"],
        rho=spec["rho"],
        variant="S_noecho",
    )
    assert res_noecho.n_authors == 1
    assert res_noecho.n_tweets_used == 2
    assert res_noecho.author_w["acct_A"] == pytest.approx(1.0, abs=1e-12)
    assert res_noecho.q > spec["prior_pi"]
    assert res_noecho.mass_no == 0.0

    res_echo = aggregate(
        judgments,
        t,
        prior_pi=spec["prior_pi"],
        k0=spec["prior_k0"],
        half_life_days=spec["half_life_days"],
        embargo_seconds=spec["embargo_seconds"],
        rho=spec["rho"],
        variant="S_echo",
    )
    assert res_echo.n_authors == 1
    assert "acct_B" in res_echo.author_w
    assert res_echo.mass_no > 0.0
    assert res_echo.q < spec["prior_pi"]


def test_murphy_and_auc_invariants() -> None:
    p = [0.2, 0.2, 0.8, 0.8]
    y = [0, 0, 1, 1]
    m = murphy_decomposition(p, y)
    assert abs(m.residual) < 1e-12
    assert auc(p, y) == pytest.approx(1.0)


def test_as_of_price_never_interpolates_future_and_flags_stale() -> None:
    t0 = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    pts = [
        PricePoint(listing_key="k:1", platform=Platform.KALSHI, effective_at=t0, prob=0.40),
        PricePoint(
            listing_key="k:1",
            platform=Platform.KALSHI,
            effective_at=t0 + timedelta(days=10),
            prob=0.95,
        ),
    ]
    q_fresh = as_of_price(pts, t0 + timedelta(days=2), max_staleness=timedelta(days=7))
    assert q_fresh.ok and q_fresh.prob == pytest.approx(0.40)
    q_stale = as_of_price(pts, t0 + timedelta(days=9), max_staleness=timedelta(days=7))
    assert not q_stale.ok
    q_before = as_of_price(pts, t0 - timedelta(hours=1))
    assert not q_before.ok


def test_polymarket_parsing_and_polarity() -> None:
    raw = {
        "id": "253591",
        "question": "Will GPT-6 release before Dec 2026?",
        "outcomes": '["No", "Yes"]',
        "outcomePrices": '["0", "1"]',
        "clobTokenIds": '["tok_no", "tok_yes"]',
        "createdAt": "2026-10-01T00:00:00Z",
        "endDate": "2026-11-20T00:00:00Z",
        "closedTime": "2026-11-20T12:00:00Z",
        "volumeNum": 250000.0,
        "closed": True,
    }
    assert yes_token_id(raw) == "tok_yes"
    listing = parse_poly_market(raw, datetime(2026, 12, 8, tzinfo=UTC))
    assert listing.listing_key == "polymarket:253591"
    assert listing.domain == Domain.AI_ML
    res = parse_poly_resolution(raw)
    assert res.is_decisive and res.y_binary == 1
    hist = parse_price_history({"history": [{"t": 1791000000, "p": 0.42}]}, listing.listing_key)
    assert len(hist) == 1 and hist[0].prob == pytest.approx(0.42)


def test_kalshi_cutoff_mve_and_dual_candle_formats() -> None:
    cutoff = parse_cutoff(
        {
            "market_settled_ts": "2026-10-09T00:00:00Z",
            "trades_created_ts": "2026-10-09T00:00:00Z",
        }
    )
    adapter = KalshiAdapter(HttpClient())
    adapter._cutoff = cutoff
    assert adapter.is_historical({"status": "finalized", "result": "yes", "close_time": "2026-09-01T00:00:00Z"})
    assert not adapter.is_historical({"status": "finalized", "result": "yes", "close_time": "2026-11-01T00:00:00Z"})
    assert is_mve({"ticker": "KXMVECROSSCATEGORY-123"})
    assert not is_mve({"ticker": "KXFED-26OCT-T50"})

    raw_mkt = {
        "ticker": "KXFED-26OCT-T50",
        "event_ticker": "KXFED-26OCT",
        "title": "Will the Fed cut rates in Oct 2026?",
        "open_time": "2026-10-01T00:00:00Z",
        "close_time": "2026-10-29T18:00:00Z",
        "status": "finalized",
        "result": "yes",
        "volume_fp": "12345.50",
    }
    listing = parse_kalshi_market(raw_mkt, datetime(2026, 12, 8, tzinfo=UTC))
    assert listing.native_volume == Decimal("12345.50")

    live_candles = parse_candles(
        {
            "candlesticks": [
                {
                    "end_period_ts": 1793000000,
                    "volume_fp": "100.0",
                    "yes_bid": {"close_dollars": "0.52"},
                    "yes_ask": {"close_dollars": "0.56"},
                }
            ]
        },
        listing.listing_key,
        period_minutes=1440,
    )
    assert len(live_candles) == 1
    assert live_candles[0].prob == pytest.approx(0.54)
    assert live_candles[0].source_kind == "midpoint"


def test_manifold_curve_and_objective_filter() -> None:
    raw_bin = {
        "id": "m123",
        "question": "Will an AI win IMO Gold?",
        "outcomeType": "BINARY",
        "createdTime": 1790000000000,
        "closeTime": 1793000000000,
        "resolutionTime": 1793000000000,
        "resolution": "YES",
        "uniqueBettorCount": 120,
        "volume": 50000,
    }
    assert is_objective_binary(raw_bin)
    assert not is_objective_binary({**raw_bin, "resolution": "CANCEL"})
    assert not is_objective_binary({**raw_bin, "resolution": "MKT"})
    listing = parse_manifold_market(raw_bin, datetime(2026, 12, 8, tzinfo=UTC))
    assert listing.participants_count == 120

    bets = [
        {
            "id": "b1",
            "createdTime": 1791000000000,
            "probBefore": 0.5,
            "probAfter": 0.62,
            "amount": 50,
        },
        {
            "id": "b2",
            "createdTime": 1791003600000,
            "probBefore": 0.62,
            "probAfter": 0.71,
            "amount": 80,
        },
    ]
    curve = reconstruct_curve(bets, listing.listing_key)
    assert len(curve.points) == 2
    assert curve.points[-1].prob == pytest.approx(0.71)


def test_metaculus_graceful_pending_auth() -> None:
    adapter = MetaculusAdapter(HttpClient(), token=None, env={})
    cap = adapter.capability_check()
    assert not cap.history_available
    assert cap.status == ListingStatus.PENDING_AUTH
    assert parse_history({"id": 31255, "type": "binary", "aggregations": {"recency_weighted": {"history": []}}}) == []
    assert not parse_resolution({"resolution": None}).is_decisive


def test_matcher_golden_exact_and_near_miss_threshold() -> None:
    golden = json.loads(GOLDEN_PATH.read_text())
    c_exact, c_near = golden["matching_cases"]

    def _mk(item: dict, key: str) -> MatchInput:
        dl = datetime.fromisoformat(item["deadline_utc"])
        return MatchInput(
            key=key,
            platform=Platform(item["platform"]),
            title=item["title"],
            rules_text="",
            deadline=dl,
        )

    res_exact = match_pair(_mk(c_exact["listing_a"], "poly:1"), _mk(c_exact["listing_b"], "kalshi:1"))
    assert res_exact.grade == MatchGrade.A_EXACT

    res_near = match_pair(_mk(c_near["listing_a"], "poly:2"), _mk(c_near["listing_b"], "kalshi:2"))
    assert res_near.grade == MatchGrade.B_SHIFTED

    t_yes = extract_claim_tuple(
        "Will Acme Corp ship X in 2026?", "", datetime(2026, 12, 31, tzinfo=UTC)
    )
    t_no = extract_claim_tuple(
        "Will Acme Corp fail to ship X in 2026?", "", datetime(2026, 12, 31, tzinfo=UTC)
    )
    inv = classify(t_yes, t_no, "poly:3", "kalshi:3")
    assert inv.polarity in (-1, 1)

    clusters = cluster_events(["poly:1", "kalshi:1", "poly:2"], [res_exact])
    assert clusters["poly:1"] == clusters["kalshi:1"]
    assert clusters["poly:2"] != clusters["poly:1"]


def test_sealed_outcomes_firewall_and_t_star(tmp_path: Path) -> None:
    t0 = datetime(2026, 10, 15, 0, 0, tzinfo=UTC)
    res_ts = t0 + timedelta(days=20)
    pts = [
        PricePoint(
            listing_key="p:1",
            platform=Platform.POLYMARKET,
            effective_at=t0 + timedelta(days=5),
            prob=0.55,
        ),
        PricePoint(
            listing_key="p:1",
            platform=Platform.POLYMARKET,
            effective_at=t0 + timedelta(days=15),
            prob=0.98,
        ),
        PricePoint(
            listing_key="p:1",
            platform=Platform.POLYMARKET,
            effective_at=t0 + timedelta(days=18),
            prob=0.99,
        ),
    ]
    t_star = compute_t_star(pts, res_ts)
    assert t_star == t0 + timedelta(days=15)

    rec = build_outcome_record(
        claim_id="c1",
        cluster_id="cl1",
        resolution=VenueResolution(
            listing_key="p:1", y_binary=1, resolution_ts=res_ts, is_decisive=True, source="test"
        ),
        prices=pts,
    )
    assert rec is not None
    write_sealed_outcomes([rec], tmp_path)

    with pytest.raises(SealViolation):
        read_sealed_outcomes(tmp_path, reader_stage="S4")
    with pytest.raises(SealViolation):
        read_sealed_outcomes(tmp_path, reader_stage="S6")
    loaded = read_sealed_outcomes(tmp_path, reader_stage="S7")
    assert len(loaded) == 1 and loaded[0].t_star_ts == t_star


def test_frame_sampler_and_checkpoints() -> None:
    t_open = datetime(2026, 10, 1, tzinfo=UTC)
    t_close = datetime(2026, 11, 10, tzinfo=UTC)
    cps = generate_checkpoints("c1", "cl1", t_open, t_close)
    assert any(cp.clock_kind == "fixed_7d" for cp in cps)
    assert any(cp.clock_kind == "life_50" for cp in cps)
    assert any(cp.is_clean_post_cutoff for cp in cps)

    listing = parse_poly_market(
        {
            "id": "999",
            "question": "Will an open-source AI model pass benchmark Z by Nov 2026?",
            "outcomes": '["Yes", "No"]',
            "outcomePrices": '["1", "0"]',
            "clobTokenIds": '["ty", "tn"]',
            "createdAt": t_open.isoformat(),
            "endDate": t_close.isoformat(),
            "closedTime": t_close.isoformat(),
            "volumeNum": 150000.0,
            "closed": True,
        },
        datetime(2026, 12, 8, tzinfo=UTC),
    )
    pts = [
        PricePoint(
            listing_key=listing.listing_key,
            platform=Platform.POLYMARKET,
            effective_at=t_open + timedelta(days=10),
            prob=0.52,
        ),
        PricePoint(
            listing_key=listing.listing_key,
            platform=Platform.POLYMARKET,
            effective_at=t_close - timedelta(days=7),
            prob=0.65,
        ),
    ]
    cfg = FrameConfig(
        floors={Platform.POLYMARKET: LiquidityFloor(min_volume=Decimal(50000))},
        seed=42,
    )
    frame = build_frame([listing], {listing.listing_key: pts}, cfg)
    assert len(frame.rows) == 1
    frame.waterfall.check()
    sampled = draw_pilot(frame, per_stratum_n=1, seed=42)
    assert len(sampled) == 1
    assert (
        map_domain(Platform.POLYMARKET, "NBA", [], "Will Kings win NBA?").domain
        == Domain.SPORTS_SENTINEL
    )
    assert listing.status == ListingStatus.RESOLVED
