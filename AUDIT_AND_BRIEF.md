# Idea Markets vs. Community Archive Twitter — Empirical Audit & Ideation Brief

**Date:** 2026-12-08
**Goal:** Produce a rigorous, reproducible preliminary empirical publication testing whether the Community Archive Twitter corpus is **earlier** and/or **more accurate ("more true")** than major prediction/idea markets (**Polymarket, Kalshi, Manifold, Metaculus**) — or worse, noisier, or lagging — and *where* (by domain, platform, horizon, liquidity) any edge or deficit lives.

---

## 1. Live-Verified Local Data & Infrastructure

### 1.1 Local ClickHouse (`ca-clickhouse`, OrbStack Docker, `127.0.0.1:8123` / `9000`)
Running and verified against `community_archive.tweets_serving`:
- **Total tweets:** `25,625,509` (`21,475,391` non-retweets)
- **Unique opted-in accounts:** `2,730`
- **Date span:** up to `2026-11-22 07:11:27 UTC` (latest public Parquet manifest on `2026-12-08` is `2.40 GB`, so local ClickHouse is within ~16 days of live).
- **Yearly density:**
  - 2020: 1.64M tweets (1.36M non-RT, 1,164 active accounts)
  - 2021: 2.11M tweets (1.85M non-RT, 1,400 active accounts)
  - 2022: 2.31M tweets (2.02M non-RT, 1,636 active accounts)
  - 2023: 2.61M tweets (2.28M non-RT, 1,939 active accounts)
  - 2024: 3.29M tweets (2.85M non-RT, 2,213 active accounts)
  - 2025: 3.55M tweets (3.02M non-RT, 2,496 active accounts)
  - 2026 (through Nov 22): **6.02M tweets** (4.82M non-RT, **2,697 active accounts**; ramping from ~350k/mo in Jan 2026 to ~829k/mo in Oct 2026).

### 1.2 Preliminary Horizon Density Probe (Naive Substring Only, Before Semantic Search)
Non-RT tweets before resolution time `T` for 5 iconic resolved events:

| Event (Resolution T) | T-180..90d | T-90..30d | T-30..7d | T-7..1d | T-1..0d | Unique Authors (90d) |
|---|---:|---:|---:|---:|---:|---:|
| Biden drops out (`2024-07-21`) | 33 | 21 | 127 | 26 | 30 | 87 |
| DeepSeek R1 shock (`2025-01-27`) | 29 | 119 | 134 | 366 | 275 | 229 |
| Fed Sep 2024 50bps cut (`2024-09-18`) | 39 | 58 | 23 | 26 | 30 | 31 |
| GPT-5 release (`2025-08-07`) | 101 | 86 | 78 | 51 | 235 | 149 |
| LK-99 replication (`2023-08-16`) | 0 | 0 | 103 | 16 | 0 | 61 |

Key takeaway: 90-day / 30-day / 7-day / 1-day horizons are viable for long-lived questions, while shock/short-lived events (like LK-99) require **market-lifetime-relative checkpoints** (e.g., 25%/50%/75%/90% of `[open_time, resolve_time]`) in addition to fixed wall-clock horizons.

### 1.3 Retrieval & Scoring Surfaces
- **Local ClickHouse:** `community_archive.tweets_serving`, `export_tweets`, `export_profiles`, `edges_serving` (fast SQL, lexical, thread/quote/reply walks, author profiles/follower counts).
- **Open Semantic Search API:** `POST https://embed.tweetstack.app/embeddings/search` (`Qwen/Qwen3-Embedding-4B`, `23,217,258` vectors, 1024-dim, no key needed, `100 req/min`, supports `created_at` range filters and `k <= 1000`).
- **TypeSafe Jev System One (`https://api.typesafe.ai/v1/systemone`, `jev-latest` -> `jev-1.14.0`):** Verified 200 OK with `TYPESAFE_API_KEY`. Evaluates a state against typed questions (`noul` 0–1 probability, `choice` probability distribution over named options, `score` ordered levels) in a single non-generative parallel pass (~526 in / 113 out tokens in smoke test).

---

## 2. Live-Verified Prediction Market APIs

| Platform | Discovery / Resolved List | Historical Probability Curve | Auth / Gotchas Verified Live |
|---|---|---|---|
| **Polymarket** | Gamma API `GET https://gamma-api.polymarket.com/markets?closed=true&order=volumeNum&ascending=false` | CLOB `GET https://clob.polymarket.com/prices-history?market=<clobTokenId>&interval=max&fidelity=1440` (or hourly) | **No auth needed.** Clean `volumeNum`, `outcomes`, `outcomePrices`, `endDate`, `closedTime`. |
| **Manifold** | `GET https://api.manifold.markets/v0/search-markets?filter=resolved&sort=most-popular` | `GET https://api.manifold.markets/v0/bets?contractId=<id>` (full `createdTime`, `probBefore`, `probAfter`, `amount`) | **No auth needed.** Rich `uniqueBettorCount`, `volume`, `outcomeType` (`BINARY`, `MULTIPLE_CHOICE`, etc.). Note play-money / liquidity filtering needed. |
| **Kalshi** | `GET https://api.elections.kalshi.com/trade-api/v2/events?status=settled&with_nested_markets=true` or `/markets?status=settled&mve_filter=exclude` | `GET /trade-api/v2/series/{series_ticker}/markets/{ticker}/candlesticks?start_ts=...&end_ts=...&period_interval=1440` | **No auth needed.** Must exclude MVE parlays (`mve_filter=exclude`); `volume` is null in v2 — use `volume_fp` string. Candlesticks give `yes_bid`/`yes_ask`/`price`/`volume_fp`. |
| **Metaculus** | `GET https://www.metaculus.com/api/posts/?statuses=resolved&order_by=-forecasters_count` | Requires `Authorization: Token <METACULUS_API_TOKEN>` for `resolution` and `aggregations.*.history` | **Auth required for resolutions & history.** Unauthenticated calls return metadata (`title`, `nr_forecasters`, `resolved: true`) but strip `resolution` and `history`. |

---

## 3. Core Methodological & Design Questions for Review

We need concrete, publication-grade recommendations on:

1. **Operationalizing "More Early" and "More True":**
   - What exact primary estimands should anchor the paper? (e.g., matched-horizon Brier/Log score difference, residual information / stacking test $P(Y \mid M_t, S_{\le t})$ vs $P(Y \mid M_t)$, lead-lag / cross-correlation / threshold-crossing event study around major probability moves, or time-integrated Brier area?)
   - How should we evaluate **multi-choice** and **continuous/date** questions alongside **binary** questions without distorting headline numbers? (e.g., RPS / multiclass Brier / CRPS / log-score, or primary binary + secondary multi-choice/continuous track?)

2. **Eliminating Hindsight / Pretraining Leakage (CRITICAL):**
   - Models like Jev (`jev-1.14.0`) or OpenRouter LLMs were trained on world events through 2025/2026. If we ask a model to estimate $P(\text{YES} \mid \text{tweets}_{\le t})$, **how do we guarantee the score comes from the tweets and NOT from the model's parametric memory of who won in 2024/2025?**
   - Concrete defenses to compare:
     1. **Strict tweet-level stance extraction** (extract stance/evidence direction of each tweet relative to a normalized claim, then aggregate mathematically — never asking the model for a world-knowledge prior),
     2. **Null / tweet-free & shuffled-timestamp / placebo controls** (what score does the pipeline get with *zero* tweets or *unrelated* tweets, or when entity names are anonymized/masked?),
     3. **Post-cutoff slice** (2026 questions resolved *after* the scorer model's knowledge cutoff — especially strong since Community Archive has 6M tweets in 2026!).

3. **Sampling Design & Cross-Platform Claim Matching:**
   - User wants: top-N by traders/volume per platform, **plus a matched cross-platform subset** ("common resolved prompts" tracked across multiple markets + Twitter) so we compare the *exact same claims* across Polymarket, Kalshi, Manifold, Metaculus, and Community Archive.
   - How should we structure the **Pilot (N = 50–100 claims)** vs **Main Study (N ~ 1,000–2,000 markets)**? What inclusion criteria (min traders/volume, min market duration, resolution before `2026-11-22`, non-trivial initial uncertainty, excluding sports/parlay noise or stratifying it cleanly)?

4. **Corpus Representation & Selection-Bias Controls:**
   - Community Archive is ~2,730 opted-in accounts (~25.6M tweets) heavily weighted toward TPOT / AI / tech / startup / rationalist / crypto Twitter — *not* uniform Twitter.
   - How do we explicitly characterize corpus composition (using profile bios, topic/cluster shares, and published CA demographics) and stratify results into **in-domain** (AI/tech/crypto/internet culture/science) vs **out-of-domain** (elections/macro/sports/geopolitics), plus **archive-upload survivorship bias** (accounts who uploaded later vs continuously)?

5. **Hybrid Retrieval + Tweet-to-Signal Aggregation:**
   - How to retrieve relevant tweets for each market strictly with `created_at <= t` without missing indirect/slang/implicit discussion (hybrid: query expansion + `embed.tweetstack.app` semantic search + local ClickHouse lexical/entity/thread expansion).
   - How to aggregate Jev-scored tweets into a calibrated Twitter signal $p_{\text{tw}}(t)$ (author-deduplicated pooling, log-odds / Bayesian updating, recency decay, engagement/follower/historical-accuracy weighting, handling sarcasm/echo-chambers/retweets-quoting-markets — wait: **market-echo leakage!** Tweets that literally quote Polymarket/Kalshi odds must be detected and separated so we don't measure Twitter parroting the market back to itself!).

6. **Parallel Implementation Architecture:**
   - Propose a clean modular decomposition (data contracts / schemas in `uv`-managed Python + SQL) so two coding agents (Opus 5.5 + GPT-6.2 Astra in separate git worktrees) can build and cross-verify the pilot cleanly.
