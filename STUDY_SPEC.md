# Unified Study Specification: Idea Markets vs. Community Archive Twitter

**Status:** Frozen v1.0 (Pilot & Implementation Spec)  
**Date:** 2026-12-08  
**Synthesized from:** Live Surface Audit ([AUDIT_AND_BRIEF.md](AUDIT_AND_BRIEF.md)), GPT-6.2 Astra Blueprint ([REVIEW_ASTRA.md](REVIEW_ASTRA.md)), Claude Fable 5.2 Empirical Review ([REVIEW_FABLE.md](REVIEW_FABLE.md)), and Independent Epistemology Referee Report.

---

## 1. Scientific Scope & Core Claims

**Object Under Test:** An opted-in social graph of **2,730 Twitter/X accounts** (`25,625,509` tweets, `21,475,391` non-retweets through `2026-11-22 07:11:27 UTC` in local ClickHouse), composed of **432 archive-upload accounts (9.99M tweets)** and **2,298 non-archive opt-in accounts (15.64M tweets)**, processed through a frozen retrieval, stance-extraction, and aggregation pipeline. Every publication table, title, and abstract explicitly scopes findings to this community corpus—never "all of Twitter."

**Four Pre-Registered Hypotheses (published regardless of sign):**
- **H1 (Primary — Residual Information):** Echo-purged Community Archive stance adds out-of-sample predictive information beyond the recalibrated market price at matched pre-disclosure checkpoints (`c > 0` in T1 on the clean post-cutoff slice).
- **H2 (Domain-Alignment Dose-Response):** Residual information gain is strictly larger **in-domain** (AI/ML, tech/startups, crypto, science/health, internet culture) than **out-of-domain** (US politics, geopolitics, macro/finance, entertainment), and increases with pre-open corpus expertise density.
- **H3 (Lead-Lag):** Bidirectional panel local projections show signed Twitter flow predicts subsequent market log-odds revisions (`gamma > 0`), reported directly alongside the mirror market-to-Twitter lag coefficient (`psi`).
- **H4 (Standalone Benchmark):** Standalone Twitter probability loses on Brier/Log Score to liquid real-money markets (Polymarket, Kalshi), with Murphy reliability/resolution decomposition exposing whether deficits stem from calibration, discrimination, or coverage.

---

## 2. Empirical Constraints Measured on Local Data (Must Be Respected in Code)

1. **Two Capture Regimes & Deletion Survivorship:** Non-archive tweets carry a median capture lag of 813d (2024), 430d (2025), 60d (2026), and 9d (2026 Q4). Archive-only vs. full-corpus robustness checks are mandatory, and a **prospective daily hash-logged arm** starts immediately.
2. **Clean Post-Cutoff Window:** `jev-1.14.0` shipped **`2026-10-14`**. Local ClickHouse holds **`1,127,684` tweets (`855,092` non-RT, `2,596` accounts)** on or after `2026-10-14`. Pin `jev-1.14.0` strictly (never `jev-latest`). Pre-`2026-10-14` results are explicitly labeled **leak-exposed / exploratory** unless validated with entity-masking + empirical cutoff curve + a time-locked open-weights scorer.
3. **Market-Echo Exposure:** 38% of active 2026 accounts (`1,030 / 2,697`) named a prediction market platform in 2026 (`4,439` tweets; `2,355` Polymarket, `1,075` Kalshi), yet only `4.7%` carry `%` in text and only `301` have expanded market URLs. Multi-tier echo detection (`X1` explicit, `X2` Jev-attributed odds, `X3` media-in-jump-window flag, `X4` quote/reply lineage) is mandatory; report `S_noecho` (primary), `S_all`, and `S_echo` (sanity check).
4. **Reply Context Gap:** `67%` of non-RT tweets since 2024 start with `@`, and only `21.5%` retain an in-corpus parent pointer. Primary signal uses **Tier 1** (self-contained root tweets, self-threads, or replies/quotes with causal parent text in-corpus); **Tier 2** (context-missing replies) is a sensitivity run.
5. **No Future-Aware Weights:** `tweets_serving.favorite_count`, `retweet_count`, and `export_profiles.num_followers` are capture-time snapshots—strictly **banned** from `p_tw(t)`. Timestamps are verified 100% consistent with Snowflake IDs within 2s (enforced as a pipeline assertion).
6. **Platform API Realities:**
   - **Polymarket:** Gamma + CLOB `/prices-history` (unauthenticated).
   - **Kalshi:** Must query `/trade-api/v2/historical/cutoff` (`2026-10-09T00:00:00Z`) and union `/historical/markets` + live `/markets`, exclude MVE parlays (`mve_filter=exclude`), parse `volume_fp`, and use closing `yes_bid`/`yes_ask` midpoint.
   - **Manifold:** `/v0/search-markets` + paginated `/v0/bets` (`probBefore`/`probAfter`). Exclude `CANCEL`/`MKT` from objective binary track.
   - **Metaculus:** Token-gated (`METACULUS_API_TOKEN`) + access-tier capability check for `aggregations.*.history`; degrades cleanly to `pending_auth` with synthetic offline fixtures when unauthenticated.

---

## 3. Estimands, Scoring Rules, and Inference

### 3.1 Five Clocks & Checkpoints
For every listing store: `open_ts`, `scheduled_close_ts`, `actual_close_ts`, `t_star` (earlier of `resolution_ts` and first timestamp after which reference price remains `>= 0.97` or `<= 0.03` until resolution, audited against public disclosure), and `settlement_ts`.
- **Primary Fixed Checkpoint:** `t = scheduled_deadline - 7d` (or `t_star - 7d` on retrospective trajectories, strictly before disclosure/close), with secondary `90d / 30d / 1d` and **market-life fractions** `25% / 50% / 75% / 90%` of `[open_ts, t_star]`.
- **Causal Embargo:** Tweets require `created_at <= t - 1h` (primary; sensitivity `0h`, `24h`). Market prices require `effective_at <= t` and staleness `<= 7d` (24h for daily lead-lag).

### 3.2 Scoring Tracks (Never Pool Across Non-Commensurable Rules)
- **Track A (Headline Binary):** Brier `(p - y)^2` + Log Loss with uniform smoothing `eps = 0.0002` (plus `[0.01, 0.99]` clip sensitivity) + Murphy Reliability/Resolution decomposition + AUC. Multi-choice events contribute **one** binary to Track A: the option with the highest market price at the first checkpoint.
- **Track B (Multi-Choice / Ordered Brackets):** Multiclass Brier `sum_k (p_k - 1{y=k})^2`, Log Loss, and Normalized Ranked Probability Score `RPS = sum_{j=1}^{K-1} (F_j - 1{y<=j})^2 / (K-1)`.
- **Track C (Numeric / Date Distributions):** CRPS for market-vs-market; threshold binaries derived from open-time contract brackets for Twitter.

### 3.3 Core Estimands
1. **T1 (Primary — Residual Information):** Forward-chained out-of-sample (cluster-grouped, 30-day embargo) Log Loss & Brier gain of `M1: logit P(Y=1) = a_h + b_h logit(m) + g z_vol + c [logit(q) - logit(pi)]` over `M0` (same without stance term), plus `M0` without `z_vol` to isolate attention vs. stance.
2. **T2 (Standalone Accuracy) & T3 (Time-Averaged Score):** Paired `L(M) - L(S)` at matched checkpoints and averaged across the 4 life-fraction checkpoints, reported both **Intention-to-Treat** (all claims, silent falls back to prior `pi`) and **Per-Protocol** (`n_eff >= 5` independent authors, with coverage reported alongside).
3. **E1 / E2 / E3 (Earlier Information):**
   - **E1:** Score-equivalent lead time `L(h) = h - B_M^{-1}(B_S(h))` in days.
   - **E2:** Bidirectional panel local projections (`Delta logit m_{t+k}` on lagged Twitter flow `u_t` controlling for market lags, plus mirror regression).
   - **E3:** Symmetric jump-precision event study (`|Delta m| >= 0.15` or `|Delta logit m| >= 1.0` in 24h) reporting both pre-jump Twitter signal AND Twitter false-alarm rate.
4. **Inference:** **Event cluster** is the unit of inference (cluster bootstrap `B=2000`, capped at 1 claim weight per cluster) + **leave-top-5-authors-out jackknife** + hierarchical in-domain vs. out-of-domain contrast.

---

## 4. Retrieval, Jev System One Coding, and Causal Aggregation

1. **Time-Sliced Hybrid Retrieval (S4):** Query expansion strictly from open-time rules (plain predicate, neutral contemporary aliases, opposing formulation). Per fixed time bin ending `<= t`: local ClickHouse lexical search (`tweets_serving`, `is_retweet = 0`) + `embed.tweetstack.app` semantic search (`created_at` range filter, intersected with local export for opt-out compliance) + 1-hop causal thread/quote expansion (`parent.created_at <= t`). Fuse via Reciprocal Rank Fusion `sum 1/(60 + rank)`. **Never** take global top-K over full market life and filter post-hoc.
2. **TypeSafe Jev System One (`jev-1.14.0`, S5):** Structured per-tweet state (no outcome, no `close_ts`, author handle masked) scored in parallel with:
   - `rel` (`noul`): is tweet about whether the claim will come true?
   - `act` (`choice`): `own_forecast`, `primary_evidence`, `market_relay`, `question`, `irony_joke`, `wish_normative`, `already_decided`, `other`.
   - `dir` (`score`, 5 levels `0..4`) and `dir_neg` (`score`, 5 levels against negated claim) for **negation symmetry** `d_i = (E[v_dir] - E[v_dir_neg]) / 2` in `[-1, 1]`.
   - `attr` (`noul`): attributes odds/probability to a market, bookmaker, poll, or model (`X2` echo).
   - `done` (`noul`): describes matter as already resolved.
   - `cond` (`noul`): conditional prediction.
   - Content-hash disk cache keyed by `(model_id, question_version, state_sha256)`.
3. **One-Author-One-Vote Causal Aggregation (S6):**
   - Evidence weight: `e_i = rel_i * P(act in {own_forecast, primary_evidence}) * (1 - echo_i) * (1 - 0.5 * cond_i)`.
   - Decay `K(dt) = 2^(-dt / H)` (`H = 14d` frozen pilot default; grid `{7d, 14d, 30d}`).
   - Copy/cascade dedup within identical URL / near-duplicate cluster (keep earliest qualifying tweet).
   - Per-author cap: `W_a(t) = sum e_i K(t - t_i)`, `X_a(t) = (sum e_i K(t - t_i) d_i) / W_a(t)`, `w_a(t) = min(1, W_a(t))`.
   - Pooled stance share: `A = sum w_a max(X_a, 0)`, `B = sum w_a max(-X_a, 0)`, `q(t) = (k0 * pi(t) + A) / (k0 + A + B)` (`k0 = 5` pilot default), Kish `n_eff = (sum w_a)^2 / sum w_a^2`, `n_ind = n_eff / (1 + (n_eff - 1) * rho)`.
   - Walk-forward deadline-aware calibration: `logit p_tw(t) = alpha(f) + beta * logit q(t) + gamma * z_vol(t)` trained strictly on clusters resolved `<= t - 30d` (zero-fit `beta=1, gamma=0` baseline reported alongside).

---

## 5. Frozen Stage Contracts & Dual-Worktree Ownership

Self-contained `uv` Python project at `research/idea-markets/`:
- **Stage S0 (`src/idea_markets/contracts/`):** Frozen by Coordinator first. Pydantic v2 models, enums, hashing/manifest utilities, outcome firewall (`assert_outcome_firewalled`), Snowflake timestamp invariant, and golden offline fixtures.
- **Worktree A (`idea-markets-venues` — Claude Opus 5.5):**
  - `src/idea_markets/venues/` (Polymarket, Kalshi live+historical, Manifold, Metaculus token-gated)
  - `src/idea_markets/matching/` (Claim tuple extraction, blocking/candidate gen, Grade A/B/C matching, event clustering)
  - `src/idea_markets/frame/` (S3 seeded stratified frame/pilot sampler + sealed S3x outcomes partition)
  - `src/idea_markets/ref_math.py` (Independent pure-math implementation of S6 aggregation + S7 scoring rules for `1e-9` cross-verification against Astra's implementation!)
- **Worktree B (`idea-markets-archive` — GPT-6.2 Astra):**
  - `src/idea_markets/retrieval/` (S4 time-sliced ClickHouse + `embed.tweetstack.app` + 1-hop graph + RRF + truncation test)
  - `src/idea_markets/stance/` (S5 `jev-1.14.0` batch client, negation symmetry, entity masking, echo tiers X1–X4, disk cache)
  - `src/idea_markets/signal/` (S6 author-capped aggregator, Kish `n_eff`, walk-forward calibrator, `S_noecho`/`S_all`/`S_echo`)
  - `src/idea_markets/evaluate/` (S7 T1/T2/T3, E1/E2/E3, Murphy decomposition, RPS/CRPS, cluster bootstrap, author jackknife)
  - `src/idea_markets/controls/` & `src/idea_markets/report/` (S8 cutoff probe, placebo/shuffle/sentinel controls, truncation audit, self-contained HTML + Markdown report)
- **Integration & E2E Gates (Coordinator + Fable 5.2 Audit):**
  - `1e-9` agreement between Opus's `ref_math.py` and Astra's `signal`/`evaluate` on golden fixtures.
  - Hard CI gates: Outcome Firewall AST/schema test, Physical Corpus Truncation Test (byte-identical `p_tw(t)`), Negation Flip Symmetry, Live Mini-Pilot E2E smoke test, and Playwright CLI headless verification of the generated HTML report (0 console errors, rendered KPI tables/charts, interactive filter state).
