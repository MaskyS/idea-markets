# Idea markets vs. Community Archive Twitter: methodology review and study specification

Reviewer: fable-reviewer (Claude Fable 5.2), methodology and epistemology
Date: 2026-12-08
Input: `AUDIT_AND_BRIEF.md` only. I have not read `REVIEW_ASTRA.md`.
Scope: review and specification. No production code touched. All ClickHouse reads used the
read-only `gateway_reader` user.

Evidence tags used throughout:

- MEASURED: I ran it today against local ClickHouse or a live endpoint. Queries are in the appendix.
- DOCUMENTED: stated in a doc I fetched today or in the brief.
- UNKNOWN: nobody has checked. Resolve before relying on it.
- HYPOTHESIS: my judgment, untested.

---

## 0. Verdict

The study is worth doing and can be made publishable. The design in the brief cannot yet
support its own headline. Three findings from today's measurements change the plan.

1. The clean post-cutoff slice is about 39 days long, not "2026". Jev 1.14 shipped on
   2026-10-14 (DOCUMENTED, TypeSafe models page). Its training cutoff is unpublished
   (UNKNOWN). The only date we can prove it cannot know is its release date. The corpus ends
   2026-11-22. Tweets on or after 2026-10-14 number 1.13M (MEASURED), so the window has
   volume, but it only supports checkpoints inside those 39 days. Long-horizon clean
   comparisons need an older scorer with a known cutoff, or a prospective arm.
2. The historical corpus is a retrospective capture. Every non-archive tweet dated 2019 to
   2024 carries a `latest_observed_at` in 2025 or 2026. The median gap for 2024 tweets is 813
   days (MEASURED). Anything an author deleted before capture is gone, and like counts and
   follower counts are values from long after resolution. Both push the Twitter signal toward
   looking right.
3. Half of all original tweets are replies with no parent text. 67% of non-retweets start
   with `@`, and only 21.5% of those since 2024 keep a parent pointer (MEASURED). A stance
   read from a reply without its parent is a guess.

What the study can honestly claim, strongest first:

- A. Tweets written before time t contain information about the outcome that the market
  price at t does not. This is the residual information claim. It survives market echo.
- B. Movements in the tweet signal precede movements in the market price. This is the lead
  claim.
- C. A probability built from tweets scores better than the market at the same horizon. This
  is the standalone claim. I expect it to fail against liquid markets (HYPOTHESIS), and it is
  the claim most inflated by every bias listed below.

What it cannot claim under any design here: that "Twitter" beats markets. The object under
test is one opted-in community of 2,730 accounts, run through one retrieval and scoring
pipeline that we built. A different pipeline over the same tweets would give a different
answer. The paper has to say so in its title and abstract.

### Five non-negotiables

1. Outcome firewall and as-of determinism. Retrieval, scoring and aggregation never see
   resolutions, and `p_tw(t)` must come out identical when the corpus is physically truncated
   at t. Enforce both with automated tests.
2. Confirmatory claims come only from data the scorer cannot have memorized. That means a
   pinned `jev-1.14.0` on checkpoints after 2026-10-14, a time-locked older scorer, and a
   prospective arm started now. Everything before the cutoff is exploratory and labelled
   leak-exposed.
3. The primary estimand is residual information over a recalibrated market price, with echo
   tweets removed, clustered by event. Not "beats the market on Brier".
4. No weights that know the future. No engagement weights, no follower weights, no
   in-sample accuracy weights. One author, one vote.
5. Seeded stratified random sampling from a frame defined on market-side attributes. The
   unit of inference is the event cluster. The five iconic events are a debug set and stay
   out of every statistic.

---

## 1. What I measured before writing

All numbers are from `community_archive.tweets_serving` and `export_profiles` on the local
ClickHouse, loaded from the public export ending 2026-11-22.

| # | Fact | Value | Why it matters |
|---|---|---|---|
| M1 | Accounts with any archive-upload tweet / without | 432 / 2,298 | Two populations with different capture paths |
| M2 | Tweets from archive accounts / non-archive accounts | 9.99M / 15.64M | Most of the corpus is not from archive uploads |
| M3 | Median tweets per account, archive / non-archive | 11,540 / 1,806 | Non-archive histories are shallow |
| M4 | Median year of first tweet in corpus, archive / non-archive | 2019 / 2021 | Early years rest on few accounts |
| M5 | `has_archive` share of tweets, 2023 / 2025 / 2026 | 51% / 24% / 6% | The capture regime changed over time |
| M6 | Non-archive tweets, median days from `created_at` to `latest_observed_at`, by tweet year 2019 / 2022 / 2024 / 2025 / 2026 | 2,670 / 1,589 / 813 / 430 / 60 | Retrospective capture, so deletion survivorship |
| M7 | Same lag for 2026 Q4 non-archive tweets | median 9 days, 45% within 7 days | Only the newest data is close to real time |
| M8 | Accounts in the 2026-active set with at least one tweet in 2018 / 2020 / 2022 / 2024 | 677 / 1,151 / 1,615 / 2,190 | The panel shrinks going back in time |
| M9 | Share of non-RT tweets since 2024 from the top 1% / 5% / 10% / 50% of accounts | 13.5% / 37.1% / 53.4% / 92.9% | 27 accounts write an eighth of the corpus |
| M10 | Followers, p10 / median / p90 / p99, and accounts at or above 100k | 53 / 668 / 8,887 / 69,832, and 22 | A small-account network, not influencers |
| M11 | Non-RT tweets since 2024 that start with `@` | 7.19M, about 67% | Reply-heavy corpus |
| M12 | Of those replies, share with a parent pointer | 21.5% | Parent text is missing for most replies |
| M13 | Non-RT tweets since 2024 with a quoted-tweet id / with a t.co link | 3.3% / 17.4% | Quoted content is mostly unavailable |
| M14 | Non-RT tweets since 2024 under 40 characters | 21.2%, median length 83 | Many tweets carry no readable stance |
| M15 | Non-RT tweets naming Polymarket, Kalshi, Manifold, Metaculus or PredictIt, by year 2022 / 2024 / 2025 / 2026 | 1,015 / 2,293 / 2,437 / 4,439 | Confirms the brief's echo counts |
| M16 | Authors of those tweets in 2026, out of 2,697 active | 1,030, which is 38% | Echo exposure is broad, not a few accounts |
| M17 | Accounts that ever named a platform / did so 5 or more times | 1,369 of 2,730 / 466 | Half the corpus is market-aware |
| M18 | Of the 4,439 platform tweets in 2026, share with a percent-like number | 4.7% | Keyword echo rarely states odds in text |
| M19 | Expanded URLs to market domains in 2026 | 301 | Link-based echo detection catches little |
| M20 | Tweets on or after 2026-10-14 | 1,127,684 total, 855,092 non-RT, 2,596 accounts | Volume available in the provably clean window |
| M21 | `created_at` vs. timestamp decoded from the tweet id, 20.3M non-RT tweets since 2015 | 100% within 2 s, max gap 1 s | Timestamps are trustworthy |
| M22 | Semantic search with a `created_at` range filter, k=20 | filter respected, 3.4 s then 1.1 s on repeat | Time filter works. Top hit was a bare topical tweet with no stance |
| M23 | Local `tweet_engagement_observations` and `tweet_archive_provenance` | absent locally | No first-observed time, no engagement history |

Two caveats on my own numbers. `latest_observed_at` is the latest observation, so the first
capture may be earlier than M6 implies. First-observed times exist only in production
(UNKNOWN whether we can get them). And the public export nulls reply and quote pointers to
non-member tweets, so M12 and M13 undercount what production holds.

Corrections to the brief that follow from this table:

- "2,730 opted-in accounts, 25.6M tweets" hides two populations. State both.
- "Active accounts per year" partly measures how deep each account's capture goes, not who
  was tweeting then.
- "6M tweets in 2026" reflects a capture regime change as much as growth in activity. Volume
  features are not comparable across years without normalization.

---

## 2. The object under test

A market emits a probability. Twitter emits text. `p_tw(t)` is something we manufacture:

    corpus sample  ->  retrieval  ->  stance extractor  ->  aggregator  ->  calibrator

Every arrow has free parameters, and several arrows are fit to outcomes. Three consequences.

First, the number of defensible pipelines is large, so the chance that one of them beats the
market by luck is high. The only protection is to freeze the pipeline before it meets the
confirmatory outcomes, and to write the frozen configuration down with a hash.

Second, leakage is one-sided. Pretraining memory, deletion survivorship, post-hoc
engagement, and hindsight in query writing all help Twitter. None helps the market. So a
finding that Twitter is worse is robust and can be reported from leak-exposed data. A
finding that Twitter is better needs the clean slice. This asymmetry saves work. If the
leak-exposed pipeline loses to the market in a stratum, stop there.

Third, fairness of post-processing. If Twitter's signal gets a calibration map trained on
outcomes, the market gets the same treatment. Otherwise the comparison rewards Twitter for
fixing the market's known long-dated discount and favorite-longshot bias, which tweets had
nothing to do with.

---

## 3. Brief section 1: "more early" and "more true"

### 3.1 Notation

- Claim c with binary outcome Y_c, opened at O_c, in event cluster g(c).
- T*_c is the outcome-known time, defined in 3.2. It is not the platform's close time.
- m_{c,p}(t) is platform p's probability at t. m_c(t) is the reference market, the
  real-money platform with the highest volume up to t, else the play-money or forecaster
  platform with the most participants.
- q_c(t) is the raw Twitter stance share from tweets with `created_at <= t - e`. The embargo
  e is 1 hour in the primary analysis, which is conservative against Twitter. Sensitivity
  runs use 0 and 24 hours.
- s_c(t) is q_c(t) after calibration. v_c(t) is a stance-free attention measure.
- S is a proper scoring rule, lower is better.

### 3.2 Time alignment rules

Most errors in this kind of study are timing errors, so fix these first.

- All times in UTC. A market value at t is the last observation at or before t. If the last
  trade is older than 7 days, mark the checkpoint stale and drop it from the primary set.
- Polymarket: use bid-ask midpoint when the spread is under 10 cents, else last trade.
  UNKNOWN whether `prices-history` returns midpoints or trades, and what fidelity it serves
  for closed markets. Check in the pilot.
- Kalshi: mean of `yes_bid` and `yes_ask` at candle close. Flag spreads over 10 cents.
- Manifold: `probAfter` of the last bet before t. Exact timestamps make it the best platform
  for lead-lag work.
- Metaculus: the community aggregate at t. It is not a price and nobody can trade it. Report
  it as a forecaster-crowd comparator, not a market.
- Daily candles cannot order a tweet against a price move inside the same day. Lead-lag and
  event-study analyses need hourly data or better. Where only daily data exists, give the
  market the end-of-day price and Twitter only tweets before the start of that day.
- T* matters because many questions are settled in the world days or weeks before the
  platform closes them. "T minus 1 day" measured from the close time lands after the event,
  where both forecasts sit near 0 or 1 and the comparison is empty. Define T* as the earlier
  of the official resolution time and the first time after which the reference price stays
  beyond 0.97 or 0.03 until resolution. For the pilot, also record an external event
  timestamp by hand so we can see how far the market-defined T* lags the news.
- Checkpoints: life fractions 25%, 50%, 75%, 90% of the interval from O_c to T*_c, plus
  fixed T* minus 90, 30, 7, 1 days where they fall inside the life. The brief already
  reached this from the LK-99 row. I agree.

### 3.3 "More true": three estimands

**T1, residual information. Primary.** Fit two nested logistic models on claim-checkpoint
rows:

    M0:  logit P(Y=1) = a_h + b_h * logit m(t) + g * v(t)
    M1:  M0 + c * [logit q(t) - logit pi(t)]

a_h and b_h vary by checkpoint. pi(t) is the base rate that the aggregator returns when
there are no tweets, so the Twitter term is zero under silence. The attention term v(t) sits
in both models so that c measures stance, not volume.

- Test: H0 is c = 0, Wald test with standard errors clustered by event cluster.
- Effect size: out-of-sample score gain of M1 over M0, cross-fitted with forward-chained
  folds that keep clusters intact, with a cluster bootstrap interval.

  $$\theta_{RI} = \mathbb{E}_c\left[ S(\hat p^{M0}_c, Y_c) - S(\hat p^{M1}_c, Y_c) \right]$$

- Also report M0 with and without v(t). If attention alone adds information and stance adds
  none, the language model contributes nothing and a tweet counter would do.

Why this is primary. It needs no standalone calibrated Twitter probability. An echo tweet is
a function of an earlier price, so it cannot add information beyond the current price, which
makes the test resistant to echo. It asks the question a trader or forecaster cares about:
given the price, should I also read the tweets? It also has precedent as the forecast
encompassing test.

One trap. If the reference market is thin, such as Manifold or Metaculus on a niche claim,
an echo of a sharper platform can show up as residual information. On matched claims always
condition on the sharpest available market.

**T2, standalone accuracy. Secondary.**

$$\theta_{SA}(h) = \mathbb{E}_c\left[ S(s_c(t_h), Y_c) - S(m_c(t_h), Y_c) \right]$$

Paired by claim and checkpoint, clustered by event. Report against both the raw and the
recalibrated market. Report discrimination separately with AUC, which needs no calibration,
and give the Murphy decomposition into reliability and resolution so readers can see whether
Twitter loses on calibration, on discrimination, or on both.

**T3, time-averaged score. Secondary.** The mean of S over the four life-fraction
checkpoints, one number per claim. This is the single pre-specified summary for T1 and T2.
It removes within-claim autocorrelation from the inference and avoids choosing a horizon
after seeing results.

### 3.4 "More early": three estimands

"Early" has a naive definition that fails. "Who crossed 80% first" conditions on the
outcome and rewards noise, because a noisy series crosses any threshold sooner. Do not use
first-crossing times as an estimand. Use these instead.

**E1, score-equivalent lead time.** Let B_M(h) and B_S(h) be mean scores of market and
Twitter at horizon h before T*, on the same claims, with B_M smoothed to be non-decreasing
in h. Then

$$L(h) = h - B_M^{-1}\big(B_S(h)\big)$$

L(h) of plus 5 days reads as "the Twitter signal 30 days out is as good as the market 25
days out". Negative values mean Twitter lags. When Twitter is worse than the market's worst
horizon, report the lag as censored. Interval by cluster bootstrap. This puts "early" and
"true" on one axis measured in days.

**E2, predictive lead-lag.** Panel regression at hourly or daily frequency:

$$\Delta \ell m_{c,t+1} = a_c + \sum_k \phi_k \, \Delta \ell m_{c,t-k} + \sum_k \gamma_k \, u_{c,t-k} + \varepsilon_{c,t+1}$$

Here lm is the logit of the clipped price, and u is the Twitter flow, meaning the net stance
of tweets that arrived in the interval, one vote per author, scaled by trailing volume. Use
flow, not the smoothed level. A kernel-smoothed level lags by construction and would bias
the test against Twitter. H0 is that all gamma_k are zero. Run the mirror regression of u on
lagged price changes and report both, because "Twitter leads the market" means little if the
market leads Twitter more strongly. Cluster by event.

This estimand does not use outcomes directly, so it has far more observations than T1. It is
not leak-free. A scorer that remembers the outcome reads ambiguous tweets toward the truth,
the market also converges to the truth, and the result is a false lead. E2 needs the clean
slice as much as T1 does.

**E3, event study around jumps.** Define a market jump as a move of at least 1.0 in logit
price or 15 points in probability within 24 hours, thresholds fixed in advance. Measure
signed Twitter flow in the 72 hours before the jump against matched non-jump windows from
the same claim. Run the mirror with Twitter jumps. This is where the shock events from the
brief belong. It needs hourly prices.

Optional and convincing if it works: a paper-trading rule that buys when Twitter flow
exceeds a fixed threshold, charged the quoted spread. Profit net of spread is the most
persuasive evidence of "earlier". Kalshi candles carry bid and ask, so start there.

### 3.5 Scoring rules by question type

| Type | Primary rule | Secondary | Notes |
|---|---|---|---|
| Binary | Brier | Log score, clipped to [0.01, 0.99] for both systems | Brier is bounded, so one extreme constructed probability cannot dominate. The clip is pre-registered. |
| Multi-choice, unordered | Multiclass Brier over the K options | Log score of the realized option | Normalize market prices to sum to 1 and report the overround |
| Ordered brackets, date-by ladders | Ranked probability score | Multiclass Brier | Fed rate brackets, CPI ranges, "by which month" |
| Continuous or date | CRPS | Threshold binaries | Market-vs-market only. See below |

How to keep headline numbers honest:

- One headline track, binary. Everything else is a separate table. Scores under different
  rules are not commensurable, so never average Brier with RPS or CRPS. If a pooled view is
  wanted, pool skill scores relative to each track's own reference, and label it descriptive.
- A K-option event contributes one binary to the headline track, chosen by a rule fixed in
  advance. Take the option with the highest market price at the first checkpoint and ask
  whether it wins. This stops one election from entering as 50 correlated binaries and stops
  anyone from picking the interesting option afterwards.
- Do not ask Twitter for continuous distributions. Tweets rarely support one and the
  aggregator would be inventing it. For continuous questions, score Twitter only on
  threshold binaries that the market's own bracket structure defines at open.
- Give every score next to two references: the category base rate computed from earlier
  questions, and the market.

### 3.6 Inference

- The unit is the event cluster. Markets about one event share an outcome shock, and
  checkpoints within a claim are autocorrelated. Report the number of clusters as the sample
  size, not the number of markets or rows. Cap each cluster's total weight at one claim.
- Use a cluster bootstrap for every interval. Add a second jackknife over authors to learn
  whether any edge depends on a few accounts. Report the result with the top 5 contributing
  authors removed.
- Heterogeneity by domain, platform and horizon is about 100 cells. Do not run 100 tests.
  Fit one hierarchical model of paired score differences with partial pooling across cells,
  and pre-specify a single contrast, in-domain minus out-of-domain. Everything else in that
  grid is exploratory.
- Power, as planning arithmetic under an assumed standard deviation of 0.15 for the paired
  Brier difference per cluster (HYPOTHESIS, replace with the pilot's estimate). Minimum
  detectable difference at 80% power is 2.8 * SD / sqrt(N).

  | Clusters | Detectable Brier difference |
  |---:|---:|
  | 80 (pilot) | 0.047 |
  | 150 (plausible clean slice) | 0.034 |
  | 600 (full study) | 0.017 |

  Liquid markets at mid-life score roughly 0.10 to 0.15 Brier (HYPOTHESIS). The pilot cannot
  test any hypothesis in this document, and nobody should read its score differences as
  findings.

### 3.7 Pre-registered hypotheses

- H1: c > 0 in T1 on the clean slice. Tweets add information beyond price.
- H2: the T1 gain is larger in-domain than out-of-domain.
- H3: gamma > 0 in E2 on the clean slice, and larger than the mirror coefficient.
- H4: standalone Twitter is worse than the reference market, theta_SA > 0. I include this so
  the paper commits in advance to reporting the likely unflattering result.

Commit to publishing whichever way these come out.

---

## 4. Brief section 2: leakage

The brief names one leak. There are four, and they need different defenses.

### 4.1 L1, outcome memory in the scorer

The scorer has read about the outcome. Asking it to read a tweet instead of forecasting
reduces the problem and does not remove it. A model that knows Biden withdrew will resolve
an ambiguous or sarcastic July 2024 tweet toward withdrawal.

Defenses, strongest first.

**Clean time window.** A checkpoint t is clean for a model if t is later than the model's
knowledge. Note that this is about the checkpoint, not only the resolution. A model with
knowledge through September knows what happened between a July checkpoint and September, so
a July checkpoint is contaminated even when the question resolves in November.

- `jev-1.14.0` was released 2026-10-14 (DOCUMENTED). Treat that as its cutoff until TypeSafe
  states an earlier one in writing. Clean checkpoints run from 2026-10-14 to the corpus end.
- Pin `jev-1.14.0`. `jev-latest` is an alias that moves on release (DOCUMENTED), and a
  silent upgrade would move the cutoff past our data.
- Refresh the corpus weekly from the public export. The brief notes the local copy is 16
  days behind. Each refresh lengthens the clean window with no other change. A pinned scorer
  plus a growing corpus is a study that gets cleaner every week.
- Measure the cutoff. Ask the scorer each sampled question with an empty state, a pure
  no-tweet forecast, and plot its skill against resolution month. The month where skill
  falls to the base-rate level is the empirical cutoff. Publish that curve. It costs almost
  nothing and it is the single most direct picture of how much the model remembers.

**Time-locked second scorer.** Choose a scorer by cutoff, not by quality. An open-weights
model with a documented cutoff in 2024 makes all of 2025 and 2026 clean for that model,
which is 9.5M tweets and long horizons. Run it on a subsample next to Jev. If the two agree
on the clean window, Jev's pre-cutoff results gain some credibility. If Jev looks much
better than the time-locked model on old questions and no better on new ones, that
difference is the leak. `jev-1.13.0` is a candidate only if TypeSafe will state its cutoff
(UNKNOWN).

**Prospective arm.** Freeze the pipeline, score every open sampled market each day from now
on, and commit a hash of each day's outputs to git before resolution. This is the only
design with no pretraining leak, no deletion survivorship and no post-hoc engagement at all.
Short-dated markets will give several hundred resolved claims within 60 to 90 days
(HYPOTHESIS, count the frame first). It costs a daily cron job. I rank this above any amount
of cleverness applied to old data.

**Extraction that never asks about the world.** Keep the brief's defense 1, with three
additions that turn it from a hope into a measurement.

- Negation symmetry. Score every tweet against the claim and against its negation. Use
  d = (d_plus - d_minus) / 2. The acquiescence index (d_plus + d_minus) / 2 should be near
  zero. Earlier measurement on this project found Jev 1.14 says yes more often than 1.13, so
  expect a nonzero index and correct for it.
- Entity masking. Replace the claim's entities and their aliases with typed placeholders,
  consistently in claim and tweet, and mask years. Report every headline result three ways:
  original, masked, and the gap. Masking destroys some legitimate meaning such as nicknames,
  so masked is a lower bound and original is an upper bound.
- Truth-sensitivity test. On a human-labelled gold set, regress the extractor's direction on
  the human label and the outcome:

  $$d_i = \alpha + \beta H_i + \lambda\,(2Y_{c(i)} - 1) + \varepsilon_i$$

  lambda above zero means the extractor leans toward what happened beyond what the text
  says. That coefficient is the leak, measured at the place it enters. It needs about 600 to
  1,000 labelled tweets across claims with both outcomes, clustered by claim. Labellers know
  outcomes too, so they label masked text with dates hidden.

**Controls that must appear next to every result.**

| Control | What it replaces | Expected if clean |
|---|---|---|
| No-tweet forecast | Empty state, direct question | Base-rate skill after the cutoff |
| Placebo tweets | Random same-week tweets unrelated to the claim | No direction, zero correlation with Y |
| Cross-claim shuffle | Tweets of claim j scored against matched-domain claim j' | No skill |
| Pre-window tweets | Tweets from more than a year before open | Near prior |
| Out-of-domain sentinel | Sports and other topics the corpus barely discusses | No residual information |

The sentinel deserves emphasis. The corpus has almost nothing to say about a mid-table
football match, while a language model remembers the result. Skill there is leakage by
elimination. Keep a sports stratum in the sample for this purpose and exclude it from
headline numbers.

A note on the brief's "null / tweet-free" control. With a purely arithmetic aggregator, zero
tweets returns the prior by construction, so that control passes trivially and proves
nothing. The useful null lives at the tweet level, which is the placebo row above.

### 4.2 L2, hindsight in how we build the pipeline

- Queries. An LLM asked for search terms for "Will Biden drop out?" will offer "passes the
  torch" and "Harris nominee". Retrieval then selects evidence for what happened. Build
  queries from the market's text as it stood at open. Generate expansions for both outcomes
  symmetrically. Prefer expansion mined from the corpus itself at or before t, which is safe
  by construction and catches slang.
- Claim text. Use the market's question verbatim. Do not let a model "normalize" it into
  something written with hindsight.
- Tuning. Thresholds, half-lives and calibration maps are fit on training questions only,
  and for any checkpoint t only on questions resolved before t.
- Sample choice. Covered in section 5.

Measure retrieval hindsight directly. In the human relevance audit, compare recall on tweets
that lean toward the realized outcome against recall on tweets that lean away. A gap is a
leak.

### 4.3 L3, hindsight in the corpus

- Deletion survivorship (M6). People delete predictions that aged badly, and suspended
  accounts are gone. The direction is toward Twitter looking right. Mitigations: run the
  archive-only subset as a robustness check, since an archive holds everything undeleted at
  upload time. Ask whether production keeps tombstones or dangling member-parent pointers,
  which would give a deletion rate by tweet age (UNKNOWN). Rely on the prospective arm.
- Engagement counts are as-of-capture. A tweet that called it gets liked again after the
  fact. Like and retweet counts are therefore outcome-contaminated. They stay out of the
  primary signal. So do follower counts, which are a 2026 snapshot.
- Historical-accuracy weights are legitimate only when computed from questions resolved
  before t. Even then, few authors will have 20 scored predictions. Treat as a secondary
  analysis.
- Timestamps check out (M21). Keep the check as a pipeline assertion.

### 4.4 L4, market echo

M15 to M19 confirm the brief and sharpen it. Explicit echo is rare as a share of all tweets,
about 0.09% of 2026 non-retweets. It is common where it matters, on market-relevant topics,
and it is broad, since 38% of active authors named a platform in 2026 and half of all
accounts have done so at some point. Keyword and link filters will catch little of it. Only
4.7% of platform-naming tweets carry a number, and there are 301 market links all year. Much
of it will be screenshots, which a text filter cannot see.

Tiers:

- X1 explicit. Names a platform, links a market domain, uses odds vocabulary tied to a
  source. Detect with lexical rules on text and expanded URLs.
- X2 attributed odds. States a probability and attributes it to a market, bookmaker, poll or
  model. Detect with a Jev question about attribution. Separate this from an author stating
  their own probability, which is the most valuable kind of tweet we have.
- X3 screenshots. Media attached plus short text on a market-relevant topic. Jev 1.14 reads
  images (DOCUMENTED), so a classifier is possible. Treat as optional and measure its yield
  in the pilot.
- X4 exposed. A reply to or quote of an X1 to X3 tweet.

Signals: S_noecho drops X1 to X3 and is primary. S_all keeps everything. S_echo uses only
echo tweets and should track the market with a lag, which makes it a good pipeline check.
Report X4 exclusion as a sensitivity run and the echo share per claim as a moderator.

The limit of all this. We cannot detect an author who looked at Polymarket and then tweeted
a belief without saying so. With half the corpus market-aware, assume this is common. Two
conclusions follow. The paper may never claim Twitter is independent of markets. And the
residual test T1 is the right primary estimand, because it stays valid when tweets are
partly downstream of prices.

One related finding to report plainly. This community is the user base of Manifold and
Metaculus. A comparison of CA Twitter against those two platforms is partly the same people
answering through two different instruments.

### 4.5 A clean sub-study worth adding

Tweets where the author states their own numeric probability ("I'd put this at 70%") can be
scored as forecasts with almost no model in the loop. A regex finds candidates, a Jev
question confirms attribution and target, and the number is the forecast. The sample will be
small. It is the least mediated evidence the corpus offers, and it makes a good anchor for
the rest.

---

## 5. Brief section 3: sampling and cross-platform matching

### 5.1 Three levels of unit

- Market: one contract on one platform.
- Claim: one proposition with resolution criteria and a deadline. Markets map to claims.
- Event cluster: claims whose outcomes move together, such as every state-level and
  national market in one election. Clusters are the unit of inference.

### 5.2 Frame and inclusion rules

Define the frame only from market-side attributes. Never look at Twitter coverage when
deciding what enters.

- Binary, or binarized by the fixed rule in 3.5.
- Resolved YES or NO by 2026-11-15. Exclude N/A, cancelled, 50-50 and disputed resolutions,
  and report how many were dropped.
- Life of at least 14 days from open to T* for the main track. Shorter claims go to a
  separate shock track analysed with E3.
- Liquidity floor measured before the first checkpoint, not at close. Starting values, to be
  tuned on market data alone: Polymarket and Kalshi 50k USD cumulative volume and a trade in
  the last 7 days, Manifold 50 unique bettors, Metaculus 50 forecasters.
- Uncertainty filter at the first checkpoint: reference price between 0.05 and 0.95.
  "Ever uncertain" is a hindsight filter. "Uncertain at the first checkpoint" is not.
- Exclusions from the main track: single-game sports, intraday crypto price brackets, daily
  weather, "will X say word Y" markets, parlays and Kalshi MVE, recurring short ladders.
  Keep a random sports stratum as the leak sentinel from 4.1.
- At most 3 claims per event cluster, weighted by one over cluster size.

On "top-N by volume". The user asked for it, and it should be in the paper as a descriptive
headline set. It cannot carry the inference. Final volume is partly caused by the outcome,
because surprises and close calls attract trading, and the top of Polymarket is a handful of
clusters. Draw the inferential sample as a seeded stratified random sample from the frame,
with strata of platform, domain, life length and resolution year. Publish the seed and the
frame.

The five iconic events in the brief were chosen because they happened and are remembered.
That is selection on the outcome. Use them to debug retrieval and for figures labelled as
illustrations. Keep them out of every estimate.

### 5.3 Cross-platform matching

Two markets match only if they would resolve the same way in every plausible world.

- Grade A: same proposition, same polarity, deadlines within 48 hours, compatible resolution
  sources. Only grade A enters same-claim score comparisons.
- Grade B: nested or shifted, such as "by Nov 30" against "by Dec 31", or thresholds that
  differ. Usable for lead-lag with care, not for score comparison.
- Grade C: related. Same cluster, nothing more.

Procedure: generate candidates with title embeddings, entity overlap and deadline windows.
Adjudicate pairs with an LLM against a written rubric. A human verifies every pilot match
and a stratified sample of the full set. Report agreement. As a check, grade-A pairs that
resolved differently are either matching errors or resolution disputes, and each one gets
looked at.

Expect few four-way matches (UNKNOWN, count them before designing around them; my guess is
tens). Do not require four-way coverage. Treat it as an incomplete block design with Twitter
as a fifth forecaster:

    score[c, p, h] = mu_h + platform_p + claim_c + error

with claim as a random effect. Any claim on two or more platforms contributes.

Platform caveats to carry into the paper: Polymarket prices on long-dated near-certain
events sit below 1 because capital is locked up. Manifold is play money for most of its
history. Metaculus hides the community forecast early in some questions and is not tradable.
Kalshi history depth for older series is UNKNOWN.

### 5.4 Pilot

Purpose: validate measurement. Not hypothesis testing (see 3.6).

Design: 80 claims drawn by seed, 20 in each cell of in-domain or out-of-domain crossed with
clean-window or pre-cutoff. Half of each cell on two or more platforms. Add the sports
sentinel, 20 claims. The iconic five run alongside as a debug set.

Exit gates. The full study starts only when all pass.

| Gate | Criterion |
|---|---|
| G1 retrieval | Human-audited recall of the union of channels at least 0.7, and no significant recall gap by outcome direction |
| G2 extraction | Direction AUROC at least 0.85 against human labels, relevance kappa at least 0.6, truth-sensitivity lambda not distinguishable from zero on masked text |
| G3 controls | Placebo, shuffle and pre-window controls show no skill. Sentinel shows none on clean checkpoints |
| G4 coverage | Report the share of claim-checkpoints with at least 5 independent authors. If under 30% in-domain, redesign before scaling |
| G5 variance | Paired score-difference variance estimated, power table in 3.6 recomputed |
| G6 reproducibility | Two independent implementations of aggregation and scoring agree to 1e-9 on frozen inputs. Truncation test passes |
| G7 echo | Echo share per claim measured by tier |
| G8 timing | Price granularity and midpoint questions in 3.2 answered per platform |

The thresholds in G1, G2 and G4 are my starting proposals (HYPOTHESIS). Settle them before
the pilot runs, not after.

After the gates: write the analysis plan, hash the configuration, commit both. Pilot claims
become training data and never enter the confirmatory set.

### 5.5 Full study

- 1,000 to 2,000 markets, which I expect to collapse to 500 to 900 clusters (HYPOTHESIS).
- Split by time. Calibration and stacking fit on claims resolved before a fixed date,
  evaluated on later ones, forward-chained.
- Confirmatory set: clean-window checkpoints with the pinned scorer, plus the prospective
  arm as it accrues. Exploratory set: everything earlier, labelled leak-exposed in every
  table and figure.
- Report intention-to-treat and per-protocol. Intention-to-treat includes every sampled
  claim, with Twitter falling back to the prior when the corpus is silent. Per-protocol
  keeps claim-checkpoints with at least 5 independent authors. Coverage is not random.
  People tweet about things that are happening, so the covered set leans toward YES and
  toward surprise. The paired comparison inside the covered set is still fair to both
  sides. The covered set does not represent markets in general, and the paper must say that.

---

## 6. Brief section 4: who is in this corpus

### 6.1 Selection mechanisms

| # | Mechanism | Evidence | Direction of bias |
|---|---|---|---|
| B1 | Opt-in community membership | DOCUMENTED in the brief | No external validity to Twitter at large |
| B2 | Deletion and suspension before capture | M6 | Inflates accuracy |
| B3 | Shallow history for non-archive accounts | M3, M4, M8 | Early years rest on few, long-lived accounts |
| B4 | Capture regime shift, archive to stream | M5, M7 | Volume and recency not comparable across years |
| B5 | Concentration | M9 | A few prolific accounts can drive any result |
| B6 | Missing reply and quote context | M11 to M13 | Noisy stance, possibly hindsight-prone |
| B7 | Market-aware authors | M16, M17 | Signal is partly downstream of prices |
| B8 | Insiders and position holders | HYPOTHESIS | Real information in AI and tech, plus people talking their book |
| B9 | Believers post, doubters stay quiet | HYPOTHESIS | Raw stance share runs bullish on YES |

### 6.2 Controls

- Publish a corpus card as Table 1: accounts by capture type, follower distribution,
  concentration curve, bio topic clusters, account age, yearly panel size, tweet-type mix,
  capture-lag distribution, topic shares by year. Put it next to whatever demographics the
  Community Archive has published.
- Scope every claim to "an opted-in community corpus of about 2.7k accounts". Never
  "Twitter".
- One author, one vote in the aggregator (section 7). This is the main defense against B5.
- Fixed-panel robustness. Rerun on the accounts that have tweets throughout the whole study
  window. Composition changes otherwise pass for time trends.
- Archive-only robustness for B2 and B4.
- Era handling. Normalize attention features by active accounts and total tweets in the same
  week. Add era fixed effects. Calibrate within era.
- Context tiers for B6. Tier 1 is self-contained: root tweets, self-threads, replies and
  quotes whose parent text is in the corpus. Tier 2 is replies without a parent. The primary
  signal uses tier 1. Tier 2 is a sensitivity run. Production keeps the pointers the public
  export strips. If parent text can be supplied within the consent rules, tier 1 grows.

### 6.3 In-domain and out-of-domain

Fix the split before seeing results, from the platforms' own category tags mapped to one
taxonomy.

- In-domain: AI and ML, tech and startups, crypto, science and health, internet culture.
- Out-of-domain: US politics, geopolitics, macro and finance, entertainment.
- Sentinel: sports.

A binary split invites argument about borderline categories. Add a continuous moderator,
corpus expertise density: for each claim, the number of distinct authors and tweets on the
claim's topic in a fixed window ending before the market opened, normalized by era. Then
test for dose-response. If Twitter's residual information rises with expertise density, that
is far more convincing than a two-bucket contrast, and it gives the paper its "where" answer
in a form readers can use.

Report in-domain results with the insider caveat (B8). An edge that comes from lab employees
tweeting is real, and readers should know what kind of edge it is.

---

## 7. Brief section 5: retrieval and aggregation

### 7.1 Retrieval

Channels:

1. Lexical in ClickHouse, over an alias list per claim: entities, tickers, nicknames,
   hashtags.
2. Semantic through `embed.tweetstack.app` with a `created_at` range (M22 confirms the
   filter works).
3. Graph expansion from hits: self-thread continuations, in-corpus parents, quote children,
   all filtered to the same time bound.

Rules:

- Time-sliced retrieval. Run each query inside fixed time bins with its own k per bin, and
  define the set for checkpoint t as the union of bins that end at or before t. Retrieving
  top-k over a whole market life and then filtering by date is a leak. The busy final days
  crowd early tweets out of the top k, so the set for an early checkpoint depends on tweets
  that did not exist yet.
- Re-apply the time filter client-side on every result. Decode the tweet id as a second
  check (M21 says they agree).
- Re-validate every retrieved id against the current local export, and drop ids that are
  absent. Whether the embedding service applies opt-outs is unconfirmed (earlier project
  note). The index holds 23.2M vectors against 21.5M non-retweets, so its coverage by month
  is UNKNOWN. Measure before relying on it.
- Semantic top hits skew toward short topical tweets with no stance (M22, and M14 says a
  fifth of tweets are under 40 characters). Follow retrieval with a relevance question and
  expect a large discard rate.
- Budget. Today I measured 3.4 s and 1.1 s per query. Project notes from October measured 13
  to 19 s. At 1,500 claims, 8 queries and 6 bins, that is 72,000 calls, between 12 hours and
  several days under the 100 per minute limit. In the pilot, measure the marginal recall of
  the semantic channel over lexical plus graph. If it is small, run semantic on a subsample
  only.

Recall is measured, not assumed. For pilot claims, pool the top results of every channel
with a random draw from a broad lexical superset, have humans label relevance and direction,
and estimate recall per channel, for the union, and by direction.

### 7.2 Tweet-level questions for Jev

One tweet per record, with the claim text, the tweet, and parent or quoted text when
available. Author handles masked. No resolution date and no outcome anywhere in the state.
Every question asks what the text says. None asks what will happen.

| Id | Type | Question | Use |
|---|---|---|---|
| rel | noul | Is this tweet about whether the claim will come true? | Filter |
| act | choice | Own belief or prediction, reports evidence or news, relays a market, poll or model, question, joke or sarcasm or hypothetical, wish or "should", reaction to something already decided, none of these | Evidence weight |
| dir | score, 5 levels | From "clearly implies it will not happen" to "clearly implies it will" | Direction |
| dir_neg | score, 5 levels | Same, against the negated claim | Symmetry correction |
| attr | noul | Does the tweet attribute a probability or odds to a market, bookmaker, poll or model? | Echo tier X2 |
| done | noul | Does the tweet describe the matter as already settled? | Detects T*, flags post-outcome chatter |
| cond | noul | Is the prediction conditional on something else happening? | Down-weight |

Practices carried over from this project's earlier Jev measurements and TypeSafe's docs:
Noul is a probability, not a degree, so direction uses Score. Keep questions atomic, since a
compound criterion gave 20% false yes against 7% for a plain one. Put tweets in state as
records. Keep requests under about 30 KB. Pair the Choice with a companion Noul so "none
fits" is detectable. Validate on at least two criteria against labels before changing a
payload. TypeSafe describes Jev as trained for calibrated decisions and tells users to
validate in their own domain (DOCUMENTED). Sarcasm-heavy TPOT prose is a domain it has not
been validated on.

One new check. Batching 50 tweets in one state may let records influence each other. Score
a sample in batches of 1 and of 50 with shuffled membership and confirm the answers match.

### 7.3 Aggregation into p_tw(t)

Per tweet i, with relevance r_i, level probabilities P_i(k) and level values
v = (-1, -0.5, 0, 0.5, 1):

    d_i  = [ sum_k P_i(k) v_k  -  sum_k P_i_neg(k) v_k ] / 2       direction in [-1, 1]
    e_i  = r_i * [act is own belief or evidence] * (1 - echo_i)    evidence weight

Per author a at time t, with decay K(x) = 2^(-x/H):

    W_a(t) = sum over the author's tweets up to t of  e_i * K(t - t_i)
    X_a(t) = sum of  e_i * K(t - t_i) * d_i  /  W_a(t)             the author's current lean
    w_a(t) = min(1, W_a(t))                                        one author, at most one vote

Pooled, with prior mean pi(t) and prior strength k0:

    A(t) = sum_a  w_a * max(X_a, 0)          mass leaning YES
    B(t) = sum_a  w_a * max(-X_a, 0)         mass leaning NO
    q(t) = [ k0 * pi(t) + A ] / [ k0 + A + B ]

    n_eff(t) = (sum_a w_a)^2 / sum_a w_a^2                  Kish effective authors
    n_ind(t) = n_eff / [ 1 + (n_eff - 1) * rho ]            discounted for correlated authors

Calibration, fit on training claims only, forward-chained:

    logit p_tw(t) = alpha(f) + beta * logit q(t) + gamma * z_vol(t)

where f is the remaining fraction of the claim's life and z_vol is era-normalized attention.

Design choices and their reasons:

- q(t) is a stance share. It is not a probability. Ninety percent of a community believing
  something does not make it 90% likely, and B9 says the share runs bullish. The calibration
  layer does that conversion, and beta also handles the extremizing that pooled forecasts
  usually need. Keep it to three parameters per era. With a few hundred clusters, anything
  richer will overfit.
- pi(t) and alpha(f) must know about deadlines. For "will X happen by date D", silence as
  the deadline nears is evidence for NO. Markets price this decay. A stance pooler has no
  clock unless we give it one. Estimate the base rate as a function of remaining life
  fraction from earlier questions.
- With zero tweets, q equals pi and p_tw equals the calibrated prior. Below 5 independent
  authors, mark the checkpoint uncovered.
- Decay half-life H comes from a pre-registered grid of 7 days, 30 days and a quarter of the
  claim's life, chosen on training claims. k0 comes from the grid 2, 5, 10.
- rho is the correlation between authors' leans, estimated on training claims. A follow-up
  refinement is to pool author to community to corpus using clusters from the interaction
  graph. Leave it out of the pilot.
- Retweets carry no independent evidence in the primary signal. A sensitivity run can count
  a retweet as half a vote for the retweeter.
- Self-threads collapse to one unit before scoring.
- Excluded from the primary signal for the reasons in 4.3: likes, retweet counts, follower
  counts, and any accuracy weight not built strictly from earlier questions.

Alternative aggregator for a secondary analysis: additive log-odds,
logit p = logit pi + lambda * sum_a w_a X_a / [1 + (n_eff - 1) rho]. It is the Bayesian
reading of the same inputs and is more sensitive to the dependence correction. If the two
aggregators disagree on direction of effect, report that as fragility.

A warning about fitting the calibrator on leak-exposed years and applying it to the clean
window. Leak inflates the fitted slope, which makes the clean-window signal overconfident.
That bias runs against Twitter, so it is conservative, but it muddies effect sizes. The
T1 test avoids the issue because it estimates its own coefficient inside the clean data.

### 7.4 Baselines every table needs

1. Category base rate from earlier questions.
2. Market at t, raw and recalibrated.
3. Market at t minus 24 hours, to show what a one-day lead is worth.
4. Attention only, a logistic model on z_vol with no stance.
5. No-tweet scorer forecast, the memory baseline.
6. A generative LLM reading the same tweets and giving a probability. This is an upper
   reference and is leak-exposed by design. Never primary.

If the stance signal cannot beat baseline 4, the extraction step adds nothing, and the paper
should say so.

---

## 8. Brief section 6: implementation architecture

Put everything under `research/idea-markets/` as its own `uv` project. Nothing in `src/`,
nothing that touches production Supabase or the production gateway.

### 8.1 Stages and contracts

| Stage | Output | Key fields |
|---|---|---|
| S0 contracts | pydantic models, enums, config schema, hashing helpers | Jointly owned, frozen first |
| S1 markets | `markets.parquet`, `prices.parquet`, raw JSON cache | platform, market_id, title, description, open_ts, close_ts, type, volume, participants. Prices: ts, prob, bid, ask, source_kind. Raw responses stored by content hash with fetched_at |
| S2 claims | `claims.parquet`, `claim_market.parquet`, `clusters.parquet`, audit sheets | claim_id, verbatim text, polarity, deadline, match grade, cluster_id, domain |
| S3 sampling | `frame.parquet`, `sample_pilot.parquet`, `sample_full.parquet` | stratum, inclusion probability, seed |
| S3x outcomes | `outcomes.parquet`, sealed | claim_id, y, resolution_ts, t_star |
| S4 retrieval | `candidates.parquet` | claim_id, tweet_id, channel, query_id, time_bin, score, created_at |
| S5 judgments | `judgments.parquet` | tweet_id, claim_id, variant (original, masked, negated, placebo), model_id, question_version, answers, request hash |
| S6 signal | `signal.parquet` | claim_id, t, variant, q, n_eff, n_ind, z_vol, covered, p_tw, config_hash |
| S7 evaluation | tables and figures | Joins S6, S1 and S3x. The only stage that reads outcomes |
| S8 controls | control runs through S4 to S7 | control name, expected value, observed, pass or fail |

### 8.2 Guardrails in code

- Outcome firewall. S4, S5 and S6 take a view of claims with resolution fields removed and
  with `close_ts` withheld. A test fails the build if any input to those stages has an
  outcome-like column, or if those packages import the outcomes module.
- Truncation test. Build a copy of the corpus cut at t, run S4 to S6 for checkpoint t on
  both the cut copy and the full corpus, and require byte-identical output. Run it on a
  sample of claims in CI. This one test catches top-k leakage, future-fitted normalizers and
  most timing bugs.
- Pinned everything. Model id `jev-1.14.0`, question versions, seeds, the export manifest
  date. Every output row carries a config hash. Every run writes a manifest.
- Cache raw model responses keyed by hash of model id, question version and state. Reruns
  cost nothing and results cannot drift.
- Prospective log. A daily job appends S6 output for open claims and commits its hash.

### 8.3 Dividing work between two agents

Use two kinds of cross-checking, matched to cost.

- Expensive I/O stages are built once and reviewed by the other agent. Agent A takes S1, S2,
  S3. Agent B takes S4, S5.
- Cheap pure-math stages are built twice, independently, and diffed. Both agents implement
  S6 aggregation and S7 scoring from the written spec in section 7 and section 3, without
  reading each other's code, and must agree to 1e-9 on frozen pilot inputs. Each also writes
  their own as-of filter, so one shared helper cannot hide a timing bug from both.
- S0 is agreed and frozen before either starts. Changes to it need both agents and a version
  bump.
- Golden fixtures: a 5-claim frozen input set with hand-computed expected outputs for the
  aggregator and the scoring rules.

### 8.4 Cost and privacy

- Jev costs 0.042 USD per million input tokens with free output (DOCUMENTED). Three million
  tweet judgments at roughly 600 tokens each is about 75 USD, and the control variants
  triple that (estimate). Cost does not constrain the design. The embedding API's rate limit
  does (7.1).
- The corpus is consent-filtered and opt-outs must hold at publication time. Rebuild from the
  current export before publishing. Release tweet ids and aggregates, not text.
- Do not publish per-account accuracy rankings. Members consented to an archive, not to a
  forecasting leaderboard. Author-level analysis stays aggregate unless the community agrees
  otherwise. This is a decision for the user and the archive's maintainers.
- Tweet text goes to a third-party scorer. Use the provider's zero-retention option where
  one exists. TypeSafe documents ZDR for enterprise customers only, so confirm what applies
  to this key (UNKNOWN).

---

## 9. Failure modes and guardrails

Ranked by how likely each is to produce a wrong published claim.

| # | Failure | How it shows up | Guardrail |
|---|---|---|---|
| 1 | Scorer remembers outcomes | Twitter looks prescient on famous old events | Clean window, pinned model, time-locked scorer, prospective arm, cutoff curve, lambda test |
| 2 | Forking paths in a pipeline we built | Some configuration beats the market | Freeze and hash before confirmatory data. One primary estimand |
| 3 | Deleted wrong predictions | Archive looks wiser than its authors were | Archive-only run, deletion-rate estimate, prospective arm |
| 4 | Weights that know the future | Liked tweets were the right ones | No engagement, follower or in-sample accuracy weights |
| 5 | Echo | Twitter matches the market because it quotes it | S_noecho primary, residual test, echo share reported |
| 6 | Pseudo-replication | 300 election markets read as 300 observations | Cluster as unit, weight caps, cluster bootstrap |
| 7 | Sampling on the outcome | Iconic events, top-by-final-volume | Seeded random frame sample. Showcase set excluded |
| 8 | Future data in an as-of signal | Top-k over full life, global normalizers | Time-sliced retrieval, truncation test |
| 9 | Timing misalignment | Daily candles, close time instead of T* | Rules in 3.2, hourly data for lead claims |
| 10 | Stance read as probability | Bullish community reads as likely event | Calibration layer with deadline-aware prior |
| 11 | Unequal post-processing | Twitter calibrated, market raw | Recalibrate both |
| 12 | Coverage selection | Results only where people tweeted | ITT and per-protocol both reported |
| 13 | Multiplicity | A winning cell somewhere in domain by platform by horizon | Hierarchical model, one pre-specified contrast |
| 14 | Overgeneralizing | "Twitter beats prediction markets" | Scope statement in title and abstract |
| 15 | Same crowd on both sides | CA vs. Manifold or Metaculus | Report overlap, interpret as instrument comparison |
| 16 | Context-free replies | Model fills gaps with what it knows happened | Tier 1 only in primary |
| 17 | Thin-market strawman | Twitter beats a stale 2-trader price | Liquidity floor, staleness flag, sharpest reference market |
| 18 | Story-driven reporting | A vivid early tweet stands in for evidence | Case studies labelled as illustrations, drawn by rule |

Guardrails that should block the build if missing: the outcome firewall, the truncation
test, the pinned scorer with a stated clean window, the control suite of 4.1, the seeded
frame sample, cluster-level inference, the exclusion of future-aware weights, and a written
analysis plan committed before the confirmatory run.

---

## 10. What I expect to find

All HYPOTHESIS. I state these so the team can be surprised on the record.

- Standalone, the Twitter signal loses to Polymarket and Kalshi at every horizon, and by
  more out-of-domain.
- Residual information is small and positive in AI and tech, mostly against Manifold and
  Metaculus, mostly at long horizons and in thin markets. Against liquid real-money markets
  it may be indistinguishable from zero.
- Any lead is measured in hours and concentrated in shock events. Daily data will not show
  it.
- Leak-exposed results will look much better than clean ones. The size of that gap could be
  the most cited number in the paper.

If these hold, the paper is still publishable. "Where a 2,700-account community does and
does not know more than the price, with the leakage measured" is a better paper than an
unqualified win.

---

## 11. Open unknowns to resolve before building

| # | Unknown | How to resolve | Blocks |
|---|---|---|---|
| U1 | Jev 1.14 and 1.13 training cutoffs | Ask TypeSafe. Run the cutoff curve regardless | Size of the clean window |
| U2 | Clusters available in the clean window after exclusions | Count from the market frame | Confirmatory power |
| U3 | Number of grade-A cross-platform matches | Run S2 on the frame | Matched-claim design |
| U4 | Polymarket closed-market price fidelity, midpoint vs. trade | Fetch 20 closed markets at 60-minute fidelity | E2 and E3 |
| U5 | Kalshi and Metaculus history depth and Metaculus token | Fetch and inspect | Platform coverage |
| U6 | First-observed timestamps and tombstones in production | Ask the maintainers | Deletion-bias estimate |
| U7 | Embedding index coverage by month and opt-out handling | Join returned ids against local export by month | Semantic channel |
| U8 | Whether production parent and quote text can be used | Consent question for maintainers | Tier 1 size |
| U9 | Which time-locked scorer to use | Pick an open-weights model with a documented cutoff, validate on the gold set | Long-horizon clean results |
| U10 | Zero-retention terms for the TypeSafe key | Check the account's agreement | Privacy statement |

Decisions I think belong to the user, with my recommendation:

1. Add the prospective arm now. Yes. It is cheap and it is the cleanest evidence available.
2. Run a time-locked second scorer. Yes, on a subsample.
3. Publish the standalone comparison even though it will likely be unflattering. Yes.
4. Author-level reporting. Aggregate only, unless the community agrees to more.

---

## Appendix A. Reproducing the measurements

Endpoint `http://127.0.0.1:8123/?database=community_archive`, user `gateway_reader`. All
queries read `tweets_serving` unless noted.

```sql
-- M1 to M4: account populations
WITH a AS (SELECT account_id, max(has_archive) ha, count() n, min(created_at) mn, max(created_at) mx
           FROM tweets_serving GROUP BY account_id)
SELECT ha, count(), sum(n), quantile(0.5)(n), quantile(0.9)(n), quantile(0.5)(toYear(mn))
FROM a GROUP BY ha;

-- M5: archive share by year
SELECT toYear(created_at) y, count(), round(avg(has_archive),3)
FROM tweets_serving WHERE created_at >= '2019-01-01' GROUP BY y ORDER BY y;

-- M6, M7: capture lag for non-archive tweets
SELECT toYear(created_at) y, count(),
       round(quantile(0.5)(dateDiff('hour', created_at, latest_observed_at))/24, 1),
       round(avg(dateDiff('hour', created_at, latest_observed_at) <= 168), 3)
FROM tweets_serving WHERE has_archive = 0 AND created_at >= '2019-01-01' GROUP BY y ORDER BY y;

-- M8: panel depth
WITH act AS (SELECT DISTINCT account_id FROM tweets_serving WHERE created_at >= '2026-01-01')
SELECT toYear(created_at) y, uniqExact(account_id)
FROM tweets_serving WHERE account_id IN act AND created_at >= '2018-01-01' GROUP BY y ORDER BY y;

-- M9: concentration
WITH a AS (SELECT account_id, count() n FROM tweets_serving
           WHERE is_retweet = 0 AND created_at >= '2024-01-01' GROUP BY account_id),
     r AS (SELECT n, row_number() OVER (ORDER BY n DESC) rk, count() OVER () tot, sum(n) OVER () s FROM a)
SELECT max(tot), sumIf(n, rk <= tot*0.01)/max(s), sumIf(n, rk <= tot*0.05)/max(s),
       sumIf(n, rk <= tot*0.10)/max(s), sumIf(n, rk <= tot*0.5)/max(s) FROM r;

-- M10: followers (export_profiles)
SELECT count(), quantile(0.1)(num_followers), quantile(0.5)(num_followers),
       quantile(0.9)(num_followers), quantile(0.99)(num_followers), countIf(num_followers >= 100000)
FROM export_profiles;

-- M11, M12: replies and parent pointers
SELECT count(), round(avg(reply_to_tweet_id IS NOT NULL), 3)
FROM tweets_serving WHERE is_retweet = 0 AND created_at >= '2024-01-01' AND startsWith(full_text, '@');

-- M15, M16: platform mentions by year
SELECT toYear(created_at) y,
       countIf(multiSearchAnyCaseInsensitive(full_text, ['polymarket','kalshi','manifold','metaculus','predictit'])) n,
       uniqExactIf(account_id, multiSearchAnyCaseInsensitive(full_text, ['polymarket','kalshi','manifold','metaculus','predictit'])) authors
FROM tweets_serving WHERE is_retweet = 0 AND created_at >= '2019-01-01' GROUP BY y ORDER BY y;

-- M20: clean-window volume
SELECT count(), countIf(is_retweet = 0), uniqExact(account_id)
FROM tweets_serving WHERE created_at >= '2026-10-14';

-- M21: timestamp integrity
SELECT count(),
       avg(abs(toInt64(toUnixTimestamp64Milli(created_at))
             - toInt64(bitShiftRight(toUInt64OrZero(tweet_id), 22) + 1288834974657)) <= 2000)
FROM tweets_serving WHERE created_at >= '2015-01-01' AND is_retweet = 0;
```

M22 was one POST to `https://embed.tweetstack.app/embeddings/search` with
`{"searchTerm": "...", "k": 20, "filter": {"must": [{"key": "created_at", "range": {"gte": "2023-07-20T00:00:00Z", "lte": "2023-08-05T00:00:00Z"}}]}}`.
All 20 results fell inside the range.

Jev release date and alias behaviour come from `https://docs.typesafe.ai/models.md`, fetched
2026-12-08. That page gives no training cutoff.

## Appendix B. Prior work to check before citing

I am recalling these from memory and did not re-fetch them this round. Verify each before it
goes in the paper.

- Gneiting and Raftery 2007, strictly proper scoring rules. Basis for 3.5.
- Murphy 1973, the Brier score partition into reliability, resolution and uncertainty.
- Chong and Hendry 1986, Fair and Shiller 1990, Harvey, Leybourne and Newbold 1998, forecast
  encompassing tests. Basis for T1.
- Diebold and Mariano 1995, comparing predictive accuracy.
- Satopaa et al. 2014 and Baron et al. 2014, logit pooling and extremizing of aggregated
  probability forecasts. Basis for the calibration slope in 7.3.
- Page and Clemen 2013, calibration of prediction markets and the long-horizon bias.
- Asur and Huberman 2010, tweet rates against the Hollywood Stock Exchange. The closest
  ancestor of this study.
- Gayo-Avello 2012, the critique of election prediction from Twitter. Post-hoc analysis,
  missing baselines, unreported failures. Read it as a list of what reviewers will look for.
- Halawi et al. 2024, Karger et al. 2024 (ForecastBench), and Paleka et al. 2025 on pitfalls
  in evaluating LLM forecasters. The current statement of the leakage problem in 4.1.
