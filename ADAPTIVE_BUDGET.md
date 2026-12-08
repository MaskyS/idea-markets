# Does a larger scoring budget recover forecasts?

The original Explorer limited each claim to 192 scored posts to bound model work and compare retrieval methods at equal cost. The limit applied to posts sent for classification. It was never an estimate of how many forecasts the archive contains.

On the original 35 claims, adaptive search recovered **all three previously displaced election forecasts** and preserved every fixed-budget candidate. It admitted **17 additional direct headline contributors**. A reviewer reading their text and contemporaneous context without seeing their scores identified **13 author forecasts and four false positives**. The reviewed forecast yield increased from **28 to 41**, while the fraction of accepted posts that were genuine forecasts fell from **28/30 (93%) to 41/47 (87%)**. This was the first 70-question release. The [subsequent search and scoring comparison](SUPPLEMENTAL_SEARCH.md) keeps this run as its baseline.

## What changed

Both methods start with the same lexical and semantic searches, in the same time windows, on the same archive snapshot. After the fixed allocator chooses its usual prefix of each ranked window, adaptive mode scores half of the remaining candidates, rounding up. The extra allocation is capped at twice that window's proportional share of the base budget (rounded down first). It cannot use a post from another window or debit a later window. There is still a bound on spending, but a busy claim can exceed 192 while a sparse claim takes only the hits it has. The experiment did not change the scorer, confidence cutoffs, missing-context treatment, embargo, market observations or checkpoints.

| Original questions | Fixed | Adaptive |
| --- | ---: | ---: |
| Claim–post pairs scored | 2,376 | 3,119 |
| Direct headline contributors | 30 | 47 |
| Distinct direct pairs used at any named checkpoint | 31 | 48 |
| Broader headline contributors | 163 | 218 |

Thirteen questions grew; 22 retained the same sample. The median addition was zero. Three election questions accounted for 562 of the 743 added pairs. The House sample grew from 192 to 371, the Senate sample from 192 to 377, and the presidential-election sample from 192 to 390. Every original post retained its original first-pass request digest. Three retained posts changed duplicate-cluster identifiers when the expanded pool supplied an earlier post. No previously counted direct headline contributor dropped out. The reported model work increased by 1,285,688 input and output tokens, including confirmation checks. That measures work represented by the snapshot, not a bill for new calls.

## Where the three calls sat

| Claim and post | Rank in its own window | Fixed slots in that window | Result |
| --- | ---: | ---: | --- |
| [Trump wins the 2024 election](https://x.com/i/status/1851460109479600202) | 17 | 12 | YES, direct headline contributor |
| [Republicans lose the House in fall 2026](https://x.com/i/status/2015484224913264997) | 7 | 5 | YES on Democratic House control |
| [Republican House win judged virtually impossible](https://x.com/i/status/2112206386410979399) | 13 | 11 | YES on Democratic House control |

The allocation rule was specified before checking these ranks. None of the three post IDs enters retrieval or scoring. The independently recorded review agreed with their earlier labels.

## How much irrelevant material came in?

The reviewer received the question, contract terms, post time, body and available earlier context. The budget arm, scorer verdicts, outcome, and which posts contributed were hidden. A deterministic sample drew 60 additions across domain and baseline search-volume strata and matched them with 60 baseline posts on the same claims. Each pair counted once. Separately, the reviewer classified every added direct contributor across all checkpoints. [Locked sampling protocol](fixtures/archive/adaptive_review_protocol.json) · [Labels, hashes and rationales](fixtures/archive/adaptive_quality_review.json)

| Independent reading | Additional sample | Matched fixed-budget sample |
| --- | ---: | ---: |
| Author forecast of the contracted result | 3 | 2 |
| On the issue, without an independent forecast | 31 | 28 |
| Same name or broad subject only | 23 | 27 |
| Off topic | 3 | 3 |

The extra input was usually not a forecast. It was on the actual issue in 34/60 cases, compared with 30/60 controls. This sample is too small to establish a change in the general relevance rate. Two genuine forecasts in the extra sample still failed to contribute. Among newly accepted direct contributors, the four false positives included an imagined filibuster scenario and a prediction that Democrats could not exceed 52 Senate seats, which leaves a majority possible. Reading more posts improves retrieval recall without curing errors in interpreting a contract.

## Adding new questions

We froze the original cohort, then nominated distinct market questions from venue records before searching for any new posts. The expansion used ordered nominations and reserves, with five additions in each of the seven original domains. A question needed a decisive binary settlement and sufficient non-extreme price history for the seven-day checkpoint. All 35 first-choice anchors passed. Eighteen came from Manifold, 13 from Polymarket, and four from Kalshi. This is a deliberately varied set of resolved contracts, not a random sample of all prediction markets. [Selection manifest and venue sources](src/idea_markets/cohorts/reference.json)

The new questions include a public Sora release, passage of the EU AI Act, an Ethereum ETF, a Starship booster catch, the reopening of Baltimore's port, the NYC mayoral election and Sweden joining NATO. Anchor selection did not require a second venue or an archived forecast. Six new anchors also have reviewed counterparts; only the Taiwan presidential election has an exact match. The others retain their differences in wording or deadlines. The SWE-bench contract documents a change of benchmark without a verifiable effective date, so it is excluded from forecast-error comparisons. [Native conditions and caveats](src/idea_markets/cohorts/conditions.json) · [Counterpart reviews](src/idea_markets/cohorts/reviewed-pairs.json)

The page's **Question set** filter separates original and new questions. Within a question, **Added by adaptive search** shows the extra posts available at the selected cutoff, including their scores, exclusion reasons and whether they contributed. The broader evidence view can include observations and news, so its post count has a different interpretation from the direct-author-forecast count.

### What happened on the new questions?

| 35 new questions | Fixed | Adaptive |
| --- | ---: | ---: |
| Claim–post pairs scored | 1,759 | 2,421 |
| Questions with direct headline contributors | 2 | 2 |
| Direct headline contributors | 2 | 2 |
| Independently verified author forecasts among them | 0 | 0 |
| Broader headline contributors | 23 | 24 |

Nine of the new questions gained candidates. Across all 35, the extra 662 posts produced no new direct contributor at any named checkpoint. In both arms, the [ETH post](https://x.com/i/status/1778421830421790981) forecasts price appreciation and attributes an ETF denial to consensus. The [Bluesky reply](https://x.com/i/status/1926969681857900970) predicts the platform will take on a role without addressing the market's 50-million-user threshold. Both classifier decisions and the independent review remain visible on the site. [Expansion census](fixtures/archive/expanded_headline_review.json)

Six new claims returned no candidates. A separate count found 66 posts mentioning Starship, Super Heavy or chopsticks in the relevant window and 21 mentioning mpox or monkeypox. Neither primary search selected a single one. Of 284 posts naming Sora, only 13 reached scoring. These counts measure subject mentions, including incidental matches. The fixed and adaptive searches used the same query, so a larger budget could only help after the query found candidates. [Cross-claim search examples and separate subject experiment](SEARCH_EXPANSION.md) · [Measured subject counts and search windows](fixtures/archive/subject_probes.json)

In a separate nine-question experiment, searching for the subject name found a [Gemini 3 release forecast](https://x.com/i/status/1964132803345600582) missed by both registered searches. The other eight questions gained no direct forecast. This change also dropped broader evidence phrased without the selected name. The affected question pages show the experimental results alongside the registered selection. [Experiment scores and review](fixtures/archive/experimental_subject_scores.json)

## Reproduction

The manifest-driven command replays the registered markets and defaults to adaptive allocation. The comparator uses exactly the same manifest with `--fixed-budget`. Listing nomination precedes archive retrieval. Additional independently registered markets can be supplied in a new manifest.

```sh
uv run --locked idea-markets build-explorer --out outputs --cohort-manifest src/idea_markets/cohorts/reference.json --adaptive-budget --no-election-candidates --no-election-contest --no-supplemental-subjects --no-clause-grounding
uv run --locked python scripts/freeze_snapshot.py outputs/explorer_data.json outputs/adaptive.json
uv run --locked idea-markets build-explorer --out outputs --cohort-manifest src/idea_markets/cohorts/reference.json --fixed-budget --no-election-candidates --no-election-contest --no-supplemental-subjects --no-clause-grounding
uv run --locked python scripts/freeze_snapshot.py outputs/explorer_data.json outputs/fixed.json
python3 scripts/compare_budgets.py outputs/fixed.json outputs/adaptive.json
```

For the original 35, the previous public snapshot is also a fixed-budget comparator. The script verifies the archive snapshot, exact query, checkpoint prices, and first-pass request hashes for every retained pair before counting what changed.

```sh
git show 1bd8758:site/snapshot.json > /tmp/idea-markets-fixed.json
git show be25aa6:site/snapshot.json > /tmp/idea-markets-adaptive.json
python3 scripts/compare_budgets.py /tmp/idea-markets-fixed.json /tmp/idea-markets-adaptive.json
```
