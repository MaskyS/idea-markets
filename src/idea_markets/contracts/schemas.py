"""Frozen S0 Pydantic v2 data contracts for the Idea Markets study.

CRITICAL INVARIANT (Outcome Firewall):
- S4 (retrieval), S5 (stance), and S6 (signal) MUST NEVER import OutcomeRecord
  or receive resolution/outcome/close_ts fields.
- All IDs are strings. All timestamps are timezone-aware UTC datetimes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from math import isclose
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Platform(StrEnum):
    POLYMARKET = "polymarket"
    KALSHI = "kalshi"
    MANIFOLD = "manifold"
    METACULUS = "metaculus"


class OutcomeType(StrEnum):
    BINARY = "binary"
    MULTI_CHOICE = "multi_choice"
    ORDERED_BRACKETS = "ordered_brackets"
    NUMERIC = "numeric"
    DATE = "date"


class Domain(StrEnum):
    AI_ML = "ai_ml"
    TECH_STARTUPS = "tech_startups"
    CRYPTO = "crypto"
    SCIENCE_HEALTH = "science_health"
    INTERNET_CULTURE = "internet_culture"
    US_POLITICS = "us_politics"
    GEOPOLITICS = "geopolitics"
    MACRO_FINANCE = "macro_finance"
    ENTERTAINMENT = "entertainment"
    SPORTS_SENTINEL = "sports_sentinel"
    MIXED_OTHER = "mixed_other"


IN_DOMAIN_SET: frozenset[Domain] = frozenset(
    {
        Domain.AI_ML,
        Domain.TECH_STARTUPS,
        Domain.CRYPTO,
        Domain.SCIENCE_HEALTH,
        Domain.INTERNET_CULTURE,
    }
)


class MatchGrade(StrEnum):
    A_EXACT = "A_exact"
    A_INVERTIBLE = "A_invertible"
    B_SHIFTED = "B_shifted"
    C_CLUSTER = "C_cluster"
    REJECTED = "rejected"


class EchoTier(StrEnum):
    NONE = "none"
    X1_EXPLICIT = "X1_explicit"
    X2_ATTRIBUTED_ODDS = "X2_attributed_odds"
    X3_MEDIA_JUMP = "X3_media_jump"
    X4_EXPOSED_GRAPH = "X4_exposed_graph"


class SignalVariant(StrEnum):
    NOECHO = "S_noecho"
    ALL = "S_all"
    ECHO_ONLY = "S_echo"
    MASKED = "S_masked"
    TIER1_AND_TIER2 = "S_tier1_tier2"
    PLACEBO = "S_placebo"


class SpeechAct(StrEnum):
    OWN_FORECAST = "own_forecast"
    PRIMARY_EVIDENCE = "primary_evidence"
    MARKET_RELAY = "market_relay"
    QUESTION = "question"
    IRONY_JOKE = "irony_joke"
    WISH_NORMATIVE = "wish_normative"
    ALREADY_DECIDED = "already_decided"
    OTHER = "other"


class ListingStatus(StrEnum):
    RESOLVED = "resolved"
    OPEN = "open"
    CANCELLED = "cancelled"
    AMBIGUOUS = "ambiguous"
    PENDING_AUTH = "pending_auth"


class MarketListing(StrictModel):
    """S1 normalized platform market record (pre-outcome metadata + native metrics)."""

    listing_key: str  # "<platform>:<native_id>"
    platform: Platform
    native_id: str
    event_id: str | None = None
    series_ticker: str | None = None
    title: str
    description: str = ""
    rules_text: str = ""
    rules_sha256: str = ""
    outcome_type: OutcomeType
    options: list[str] = Field(default_factory=lambda: ["YES", "NO"])
    clob_token_ids: list[str] = Field(default_factory=list)
    open_ts: datetime
    scheduled_close_ts: datetime | None = None
    actual_close_ts: datetime | None = None
    status: ListingStatus = ListingStatus.RESOLVED
    native_volume: Decimal | None = None
    native_volume_unit: str = "unknown"
    participants_count: int | None = None
    platform_category: str = ""
    domain: Domain = Domain.MIXED_OTHER
    fetched_at: datetime
    raw_sha256: str = ""

    @field_validator("open_ts", "scheduled_close_ts", "actual_close_ts", "fetched_at")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class PricePoint(StrictModel):
    """S1 normalized market probability observation at UTC instant effective_at."""

    listing_key: str
    platform: Platform
    effective_at: datetime
    candle_start_at: datetime | None = None
    prob: float = Field(ge=0.0, le=1.0)
    probs_vector: list[float] | None = None
    bid: float | None = Field(default=None, ge=0.0, le=1.0)
    ask: float | None = Field(default=None, ge=0.0, le=1.0)
    volume_native: Decimal | None = None
    source_kind: str = "unknown"  # midpoint | last_trade | bet_prob_after | community_aggregate
    is_substantive_update: bool = True

    @field_validator("effective_at", "candle_start_at")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)

    @model_validator(mode="after")
    def _check_spread(self) -> PricePoint:
        if self.bid is not None and self.ask is not None and self.bid > self.ask + 1e-9:
            raise ValueError(f"bid {self.bid} > ask {self.ask}")
        if self.probs_vector is not None:
            total = sum(self.probs_vector)
            if abs(total - 1.0) > 1e-3:
                raise ValueError(f"probs_vector must sum to 1.0, got {total}")
        return self


class ClaimRule(StrictModel):
    """S2 canonical claim view SAFE for S4/S5/S6 (strictly NO outcome or close_ts fields)."""

    claim_id: str
    cluster_id: str
    canonical_question: str
    negated_question: str
    native_question: str = ""
    subject: str = ""
    predicate: str = ""
    aliases: list[str] = Field(default_factory=list)
    opposing_terms: list[str] = Field(default_factory=list)
    outcome_type: OutcomeType = OutcomeType.BINARY
    options: list[str] = Field(default_factory=lambda: ["YES", "NO"])
    domain: Domain = Domain.MIXED_OTHER
    open_ts: datetime
    scheduled_deadline_ts: datetime | None = None
    rule_version: str = "v1"
    rule_sha256: str = ""

    @field_validator("open_ts", "scheduled_deadline_ts")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class ClaimMarketLink(StrictModel):
    """S2 mapping between a canonical ClaimRule and a platform MarketListing."""

    claim_id: str
    listing_key: str
    platform: Platform
    match_grade: MatchGrade
    polarity: int = Field(default=1)  # +1 same polarity, -1 inverted YES/NO
    option_map: dict[str, str] = Field(default_factory=dict)
    reason: str = ""
    reviewer_id: str = "auto"

    @field_validator("polarity")
    @classmethod
    def _check_polarity(cls, v: int) -> int:
        if v not in (-1, 1):
            raise ValueError("polarity must be +1 or -1")
        return v


class OutcomeRecord(StrictModel):
    """S3x SEALED outcome partition — ONLY readable by S7 evaluation & S8 controls."""

    claim_id: str
    cluster_id: str
    label_version: str = "v1"
    outcome_type: OutcomeType = OutcomeType.BINARY
    y_binary: int | None = Field(default=None, ge=0, le=1)
    y_option_index: int | None = Field(default=None, ge=0)
    y_numeric: float | None = None
    resolution_ts: datetime
    t_star_ts: datetime
    disclosure_source: str = ""
    is_disputed: bool = False

    @field_validator("resolution_ts", "t_star_ts")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class CheckpointSpec(StrictModel):
    """Pre-outcome evaluation checkpoint instant t for a claim."""

    checkpoint_id: str
    claim_id: str
    cluster_id: str
    clock_kind: (
        str  # fixed_7d | fixed_30d | fixed_90d | fixed_1d | life_25 | life_50 | life_75 | life_90
    )
    t_utc: datetime
    embargo_seconds: int = 3600
    remaining_life_frac: float | None = Field(default=None, ge=0.0, le=1.0)
    is_clean_post_cutoff: bool = False

    @field_validator("t_utc")
    @classmethod
    def _utc_fields(cls, v: datetime) -> datetime:
        res = _ensure_utc(v)
        assert res is not None
        return res


class CandidateTweet(StrictModel):
    """S4 causal tweet candidate retrieved strictly with created_at <= t - embargo."""

    checkpoint_id: str
    claim_id: str
    tweet_id: str
    account_id: str
    created_at: datetime
    full_text: str
    parent_tweet_id: str | None = None
    parent_text: str | None = None
    parent_created_at: datetime | None = None
    quoted_tweet_id: str | None = None
    quoted_text: str | None = None
    conversation_id: str | None = None
    expanded_urls: list[str] = Field(default_factory=list)
    has_media: bool = False
    is_reply: bool = False
    context_tier: int = Field(default=1, ge=1, le=2)
    channel: str = "hybrid"  # lexical | semantic | graph | hybrid
    rrf_score: float = 0.0
    time_bin: str = ""
    echo_tier: EchoTier = EchoTier.NONE
    copy_cluster_id: str | None = None
    has_archive: bool = False

    @field_validator("created_at", "parent_created_at")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class ClauseGrounding(StrictModel):
    version: str
    scope: Literal["not_applicable", "quantity", "attribution"]
    input_sha256: str
    veto: (
        Literal["numerical forecast lacks a referent", "contract expectation attributed to others"]
        | None
    ) = None
    request_sha256: str | None = None
    residual_request_sha256: str | None = None
    attribution: Literal["reported", "own", "unrelated"] | None = None
    attribution_probs: dict[str, float] = Field(default_factory=dict)
    endorsement: Literal["present", "absent", "unclear"] | None = None
    endorsement_probs: dict[str, float] = Field(default_factory=dict)
    input_tokens: int = Field(ge=0, default=0)
    output_tokens: int = Field(ge=0, default=0)


class ForecastConfirmation(StrictModel):
    clause_grounding: ClauseGrounding | None = None
    version: str
    request_sha256: str
    position: Literal["yes", "no", "insufficient"]
    position_probs: dict[str, float]
    voice: Literal["forecast", "other"]
    voice_probs: dict[str, float]
    basis: (
        Literal[
            "direct", "different_outcome", "scenario", "attribution", "unidentified", "nonforecast"
        ]
        | None
    ) = None
    basis_probs: dict[str, float] = Field(default_factory=dict)
    context: Literal["self_contained", "dependent"] | None = None
    context_probs: dict[str, float] = Field(default_factory=dict)
    odds_source: Literal["external", "non_odds", "unclear"] | None = None
    odds_source_probs: dict[str, float] = Field(default_factory=dict)
    textual_limitation: str | None = None
    corroborating: ForecastConfirmation | None = None
    sentence_witness: ForecastConfirmation | None = None
    context_limitation: str | None = None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def _valid_choices(self) -> ForecastConfirmation:
        for choice, probs, labels in (
            (self.position, self.position_probs, {"yes", "no", "insufficient"}),
            (self.voice, self.voice_probs, {"forecast", "other"}),
            (
                self.basis,
                self.basis_probs,
                {
                    "direct",
                    "different_outcome",
                    "scenario",
                    "attribution",
                    "unidentified",
                    "nonforecast",
                },
            ),
            (self.context, self.context_probs, {"self_contained", "dependent"}),
            (self.odds_source, self.odds_source_probs, {"external", "non_odds", "unclear"}),
        ):
            if choice is None and not probs and self.version == "jev-direct-forecast-v1":
                continue
            if (
                choice not in probs
                or set(probs) != labels
                or any(not 0 <= value <= 1 for value in probs.values())
                or not isclose(sum(probs.values()), 1, abs_tol=1e-5)
                or probs[choice] < max(probs.values()) - 1e-5
            ):
                raise ValueError("Invalid confirmation distribution")
        return self


class ElectionContestReading(StrictModel):
    request_sha256: str
    choice: str
    probabilities: dict[str, float]


class ElectionContestReceipt(StrictModel):
    version: str
    method_version: str
    mode: Literal["review", "witness", "not_applicable"]
    contest: str | None = None
    input_sha256: str
    basis: str | None = None
    veto: Literal["different_contest", "reported_only", "unobserved"] | None = None
    side: Literal["yes", "no"] | None = None
    sentence_sha256: str | None = None
    checks: dict[str, ElectionContestReading] = Field(default_factory=dict)
    input_tokens: int = Field(ge=0, default=0)
    output_tokens: int = Field(ge=0, default=0)


class ForecastReview(StrictModel):
    version: str
    input_sha256: str
    side: Literal["yes", "no"] | None
    basis: str | None
    phase: dict | None = None
    standalone: bool = False
    checks: dict[str, ElectionContestReading]
    direct_direction: float | None = Field(default=None, ge=-1, le=1)
    direct_relevance: float | None = Field(default=None, ge=0, le=1)
    direct_act_weight: float | None = Field(default=None, ge=0, le=1)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def _consistent_decision(self) -> ForecastReview:
        weights = (self.direct_direction, self.direct_relevance, self.direct_act_weight)
        if self.side is None:
            if any(value is not None for value in weights) or self.standalone:
                raise ValueError(
                    "An abstention cannot supply direct evidence weights or certify context"
                )
        elif (
            any(value is None for value in weights)
            or not self.basis
            or not self.checks
            or self.direct_relevance <= 0
            or self.direct_act_weight <= 0
            or self.direct_direction == 0
            or (self.direct_direction > 0) != (self.side == "yes")
        ):
            raise ValueError(
                "An admitted forecast needs positive evidence weights, a matching direction and supporting checks"
            )
        return self


class JevJudgment(StrictModel):
    """S5 TypeSafe Jev System One structured per-tweet judgment (no outcome leakage)."""

    request_sha256: str | None = None
    election_contest: ElectionContestReceipt | None = None
    forecast_review: ForecastReview | None = None
    judgment_key: str  # sha256(model_id|question_version|claim_id|tweet_id|variant)
    claim_id: str
    tweet_id: str
    account_id: str
    tweet_created_at: datetime
    variant: str = "original"  # original | masked | placebo
    model_id: str = "jev-1.14.0"
    question_version: str = "jev-stance-v1"
    rel: float = Field(ge=0.0, le=1.0)
    act: SpeechAct
    act_probs: dict[str, float]
    dir_score_probs: list[float] = Field(min_length=5, max_length=5)
    dir_neg_score_probs: list[float] = Field(min_length=5, max_length=5)
    direction: float = Field(ge=-1.0, le=1.0)  # (E[v_dir] - E[v_dir_neg]) / 2
    acquiescence: float = Field(ge=-1.0, le=1.0)  # (E[v_dir] + E[v_dir_neg]) / 2
    attr_market_odds: float = Field(ge=0.0, le=1.0)
    already_done: float = Field(ge=0.0, le=1.0)
    conditional: float = Field(ge=0.0, le=1.0)
    echo_tier: EchoTier = EchoTier.NONE
    context_tier: int = Field(default=1, ge=1, le=2)
    copy_cluster_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    confirmation: ForecastConfirmation | None = None
    standalone_context: bool = False

    @field_validator("tweet_created_at")
    @classmethod
    def _utc_fields(cls, v: datetime) -> datetime:
        res = _ensure_utc(v)
        assert res is not None
        return res


class SignalPoint(StrictModel):
    """S6 causal aggregated Twitter signal at checkpoint t."""

    checkpoint_id: str
    claim_id: str
    cluster_id: str
    t_utc: datetime
    variant: SignalVariant
    prior_pi: float = Field(ge=0.0, le=1.0)
    raw_stance_q: float = Field(ge=0.0, le=1.0)
    p_tw_uncalibrated: float = Field(ge=0.0, le=1.0)
    p_tw: float = Field(ge=0.0, le=1.0)
    mass_yes: float = Field(ge=0.0)
    mass_no: float = Field(ge=0.0)
    n_tweets_used: int = Field(ge=0)
    n_authors: int = Field(ge=0)
    n_eff: float = Field(ge=0.0)
    n_ind: float = Field(ge=0.0)
    z_vol: float = 0.0
    echo_share: float = Field(default=0.0, ge=0.0, le=1.0)
    covered: bool = False
    max_tweet_ts: datetime | None = None
    config_hash: str = ""

    @field_validator("t_utc", "max_tweet_ts")
    @classmethod
    def _utc_fields(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc(v)


class ScoreRecord(StrictModel):
    """S7 paired evaluation row (the ONLY place SignalPoint meets OutcomeRecord)."""

    checkpoint_id: str
    claim_id: str
    cluster_id: str
    platform: Platform
    domain: Domain
    clock_kind: str
    variant: SignalVariant
    is_clean_post_cutoff: bool
    covered: bool
    y_binary: int = Field(ge=0, le=1)
    p_market: float = Field(ge=0.0, le=1.0)
    p_tw: float = Field(ge=0.0, le=1.0)
    p_combined: float | None = Field(default=None, ge=0.0, le=1.0)
    brier_market: float
    brier_tw: float
    brier_diff: float  # brier_market - brier_tw (>0 means Twitter better)
    logloss_market: float
    logloss_tw: float
    logloss_diff: float  # logloss_market - logloss_tw (>0 means Twitter better)
    logloss_combined: float | None = None
    residual_logloss_gain: float | None = None  # logloss_m0 - logloss_m1 (>0 means tweets add info)


class ControlResult(StrictModel):
    """S8 falsification / leakage control diagnostic."""

    control_name: str
    passed: bool
    metric_name: str
    observed_value: float
    threshold_desc: str
    details: dict[str, Any] = Field(default_factory=dict)


class RunManifest(StrictModel):
    """Reproducibility manifest written at the end of every stage."""

    run_id: str
    stage: str
    schema_version: str = "1.0.0"
    created_at: datetime
    git_sha: str = ""
    config_hash: str
    archive_cutoff_utc: str = "2026-11-22T07:11:27Z"
    jev_model_id: str = "jev-1.14.0"
    seed: int = 20261208
    row_counts: dict[str, int] = Field(default_factory=dict)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @field_validator("created_at")
    @classmethod
    def _utc_fields(cls, v: datetime) -> datetime:
        res = _ensure_utc(v)
        assert res is not None
        return res
