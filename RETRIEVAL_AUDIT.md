# What the pilot retrieved

On December 8, 2026, the 35-claim Explorer had exactly 28 selected posts per claim. All 980 selection records identified their channel as lexical. A single AI-assisted review found **zero explicit author forecasts of the specified event within its time horizon in a stratified sample of 70**. The sample comprises the two lowest SHA-256 hashes of `claim_id|tweet_id` for each claim. This measures the precision of the selected pool under a strict forecast definition. It leaves the precision of the other 910 records and corpus-wide recall unmeasured.

The reviewer compared each post and available parent with the claim. A post qualified if the author took an interpretable position on the target event and its time horizon before the checkpoint. A threshold that logically implies the target also qualified. A poll, a question, a conditional promise, a news report, a retrospective, or a joke alone supplied no independent directional forecast. Some excluded records carry useful information. For example, a forecast of the House popular vote can inform seat control, and a reported launch rumor can inform a launch date. Treating either one as the author's probability for the exact market would require another inference.

The subsequent [forecast-quality audit](FORECAST_QUALITY.md) holds retrieval fixed and changes which posts contribute to the signal.

## Coverage across 35 resolved questions

We measured the number of original archive posts matching each question’s subject vocabulary over its full search window. The public Explorer shows all 35 denominators, distinct authors for the selected question, how many of those subject matches were scored, and the total scored by every route. A match for “house” can mean someone's home. These counts measure search coverage; they cannot establish how many posts forecast the contract. The comparison below is against the [preceding GPT-5 refresh](https://github.com/MaskyS/idea-markets/tree/cd641d0). It uses the same archive, claims, checkpoint times and 192-post ceiling per question.

| Question | Original subject matches | Scored before → after | Direct / broader posts at headline |
| --- | ---: | ---: | ---: |
| 2025 hottest year | 2,146 | 15 → 33 | 0 / 0 |
| August 2024 hottest August | 186 | 1 → 2 | 0 / 0 |
| 2024 global warming in 1.22–1.24°C band | 379 | 4 → 11 | 0 / 0 |
| US House control | 20,919 | 186 → 186 | 10 / 26 |
| US Senate control | 3,215 | 192 → 192 | 5 / 26 |
| Trump wins the 2024 presidential election | 11,697 | 191 → 191 | 6 / 14 |
| Harris wins the popular vote | 4,552 | 58 → 71 | 2 / 5 |
| Ethereum sets a 2024 price record | 1,674 | 39 → 47 | 0 / 3 |
| Bitcoin reaches $200K | 1,621 | 105 → 111 | 1 / 1 |
| Tesla robotaxi launch | 28 | 6 → 28 | 0 / 0 |
| Tesla unsupervised FSD launch | 125 | 30 → 125 | 0 / 1 |
| LK-99 replication | 307 | 30 → 129 | 0 / 4 |
| Aramco ranks second by market capitalization | 1 | 0 → 0 | 0 / 0 |

**Climate.** The 2025 question resolves on NASA’s first annual global land-ocean temperature anomaly. In the listing-to-headline window, the frozen archive contained 2,536,483 original posts. A broader diagnostic returned 301 candidate posts from 187 authors, including noisy matches. We examined candidate text and available replies and quotes. Recovered posts discussed Berkeley Earth’s attribution of 2024 warming and a projection of crossing 1.5°C several years later. A separate April reply asked a climate scientist whether the year’s data suggested a return to trend, but its parent was missing. None of the material reviewed supplied an author forecast of the specified annual record. For the August ranking, the comparable probe yielded 23 posts from 15 authors. For the 2024 anomaly band it yielded 49 from 37. The production selector added 26 posts across these three claims and kept every prior selection. Its search now includes named temperature series, climate data providers, ocean measurements and El Niño or La Niña paired with temperature language. [Climate reproduction script](scripts/audit_climate_coverage.py) · [Retrospective temperature attribution](https://x.com/i/status/1887558273081221529) · [Threshold forecast](https://x.com/i/status/1933310895691649078) · [Question missing its parent](https://x.com/i/status/1910774913797152892)

**Elections.** An author can predict which party will “take,” “flip,” or “hold” the Senate without using “election.” We now interleave explicit electoral-position language with the ordinary lexical results, leaving semantic retrieval in place. Across four US questions the old selection recovered 103 of 624 independently identified probe matches. The new selection recovered 168. Of 12 deliberately chosen previously missed forecasts, six reached scoring, three contributed, two lacked reply context and one failed the position check. This is recovery of a specific probe set. It includes incidental mentions and supplies no estimate of archive-wide recall. Review of the 13 newly contributing election posts found eight author forecasts, two related items and three insufficient items. One earlier Trump forecast dropped out of the bounded sample. [Probe and fixed-budget replay](scripts/audit_major_claims.py) · [Newly counted Trump forecast](https://x.com/i/status/1821651984400998753) · [Previously counted forecast displaced](https://x.com/i/status/1813096808677319004)

**Asset prices.** Searching for per-coin targets beyond the exact traded strike recovered a January 27 Bitcoin forecast with a $220,000 midpoint and a range extending down to $190,000. The model counted it toward YES for $200,000 by the end of 2025. By the headline its age left the estimate within 0.001 percentage points of 50%. An Ethereum author expected $8,000 in 2024, above the $4,868 strike. With the earlier quote present and per-coin guidance supplied, both forecast checks accepted YES. The odds-attribution model then excluded it. The post’s 50–50 figure describes a suggested ETH/DOGE portfolio allocation. The Explorer shows this disagreement and can include possible market echoes. Review of the Fed and oil probes also found discussions of an October hold and $150 oil that lacked the required commitment, horizon or settlement series. A single Aramco mention in its short window named the company without predicting its rank. [Threshold audit](scripts/audit_market_thresholds.py) · [Bitcoin range](https://x.com/i/status/1883703351218725097) · [Ethereum target](https://x.com/i/status/1762477774864797798)

**Technology and science.** For distinctive subjects such as LK-99, robotaxis and FSD, search now accepts the subject alone and ranks event language first. It reserves one third of the budget at the start for bursts of activity and carries unused past slots forward. Among the recovered posts were an author’s stated doubt about LK-99 superconductivity and a comparison of Tesla’s disengagement rates with Waymo’s. These posts address underlying evidence. Neither establishes the dated contract outcome. [LK-99 skepticism](https://x.com/i/status/1692204538978292206) · [Robotaxi performance](https://x.com/i/status/1937547993978491021)

The retrieval refresh at commit `53673d6` contained **2,222 scored claim–post pairs**. **Nine** questions have direct contributors at their headline, up from eight. The broader policy covers **21**, up from 19. Independent AI reviews of all 30 direct contributors found 17 author forecasts, nine related or attributed items and four insufficient items. All 171 checkpoint comparisons were replayed against the public page. The remaining 26 direct estimates have no contributing posts. The model's wording-inversion diagnostic still exceeds tolerance. [Post-level review notes](fixtures/archive/headline_review.json) · [Stance audit](STANCE_AUDIT.md)

## Why the GPT-5 release question showed one post

The previous Explorer opened the post list on **Active**, meaning posts used to calculate the score at the selected time. On GPT-5 that showed one post out of 42 scored. The revised list opens on **All scored by cutoff**. The retrieval also missed forecasts before they could reach the scorer.

We compared the versioned model name alone with the previous search, which usually required both a model name and a launch or timing term. From the listing on April 16, 2025 at 21:16 UTC through the last evidence cutoff on July 24 at 23:00 UTC, **161 original posts from 53 accounts** matched the current model-name aliases. All 42 previous results were in those 161. The current ClickHouse query also counts 1,028 earlier mentions outside the listing window. The July 25 comparison uses a one-hour publication embargo. These counts apply to this archive and these spellings. Reproduce the ID comparison with `uv run python scripts/audit_retrieval.py --model-mentions` against the frozen ClickHouse projection.

The lexical search now accepts the versioned model name on its own and prioritizes launch terms. Unused scoring slots roll forward across this search’s windows, allowing all 161 to be scored within the existing 192-post budget. No future window can displace an earlier selection. Of the 161 scored posts, 153 were found only by lexical search and eight by both channels. On the default direct policy 20 cleared the first relevance threshold, three passed the forecast checks and two had eligible context. Broad evidence used ten posts from eight authors. The archive estimates were 44.21% direct and 41.04% broad.

An independent AI reviewer read all 119 additional posts and their available earlier context before seeing their rerun scores. One standalone author gave a release window of 137–857 hours on June 25, placing it entirely before July 31. Even with the calculated UTC dates supplied to Jev, the second pass chose “insufficient.” An April 27 reply expected release in weeks but lacked its parent. A July 7 reply expected launch right after Grok 4, without dating that event. Among the two posts counted by the default score, the July 9 two-month forecast implied September and the July 24 early-August post relayed reporting. The site shows the independent readings alongside the model decisions. The search can still miss posts without a model name and replies whose subject appears only in missing context. [119 post-level judgments](fixtures/archive/gpt5_expanded_review.json) · [June 25 countdown](https://x.com/i/status/1937664868456312871) · [July 9 forecast](https://x.com/i/status/1942772309074542743)

The GPT-5 update raised the then-current full study from 1,828 to **1,947 scored claim–post pairs**. Direct contributors rose from 16 to 17 and broad contributors from 111 to 113. The same eight claims have direct contributors and the same 19 have broad contributors. The following tables and matched-budget experiments describe the preceding 1,828-pair run. [Reproducible earlier revision](https://github.com/MaskyS/idea-markets/tree/71b3dc4)

## Earlier refresh across all 35 claims

The revised search selected 1,828 posts, including 1,289 found only by lexical search, 436 only by semantic search, and 103 by both. One AI reviewer examined **all 16 posts contributing to the default Direct forecasts view at the headlines**. Eight expressed the author’s own forecast on the contract, seven supplied related information or had uncertain authorship, and one described a counterfactual without predicting the actual outcome. Those 16 posts came from eight claims. The remaining 27 headlines had no contributing direct forecast. The two policies use the same retrieval results. [Individual posts and review reasons](fixtures/archive/headline_review.json)

| Metric across the same 35 claims | Original pilot | Refreshed direct forecasts | Refreshed forecasts + related evidence |
| --- | ---: | ---: | ---: |
| Selected posts satisfying the headline embargo | 933 | 1,787 | 1,787 |
| Within 14 days of the headline | 206 | 315 | 315 |
| Median age of selected headline posts | 63.84 days | 84.88 days | 84.88 days |
| Claims with no selected post in the previous 14 days | 7 | 7 | 7 |
| Contributing posts under default context and echo rules | 588 | 16 | 111 |
| Claims with at least one contributing author | 35 | 8 | 19 |
| Claims with at least five contributing authors | 35 | 1 | 9 |
| Archive estimates at least five percentage points from 50% | 0 | 1 | 4 |

Among selections from complete 30-day bins, the median position moved from day 2.62 to day 16.09. First-day selections fell from 249 of 626 to 15 of 558. The number of recent posts rose, but their share of the admissible pool fell from 22.1% to 17.6% as the search recovered older material. A deeper timeline and a strong recent signal are separate outcomes.

The age-matched review covered 51 of 70 possible claim-by-age pairs. Twelve recent and seven older strata lacked candidates on one or both sides. The reviewer used three labels. An **author forecast** takes a direction on the contract within the relevant time and includes logically sufficient stronger thresholds. **Related evidence** includes reports, probabilities with uncertain attribution, and forecasts of closely related outcomes that leave the target unresolved. **Other or insufficient** includes unrelated material, jokes, counterfactuals and text too incomplete to identify a view.

| Reviewed posts | Author forecast | Related evidence | Other or insufficient |
| --- | ---: | ---: | ---: |
| Pilot selections, one per shared claim/age group | 0/51 | 2/51 | 49/51 |
| Refreshed selections, same groups | 3/51 | 9/51 | 39/51 |
| Pilot contributors, one per claim with a broader-view contributor | 0/19 | 0/19 | 19/19 |
| Broader-view contributors, same claims | 5/19 | 12/19 | 2/19 |
| Pilot contributors, one per claim with a direct-view contributor | 0/8 | 0/8 | 8/8 |
| Direct-view contributors, same claims | 3/8 | 5/8 | 0/8 |
| Every direct headline contributor | 8/16 | 7/16 | 1/16 |

The table compares the same questions and checkpoints. The wide uncertainty of the small samples and the reviewer's prior exposure to development cases limit generalization. Some rows reuse the same posts. [Recorded review decisions](fixtures/archive/retrieval_review.json) · [Sampling and tabulation code](scripts/compare_retrieval.py)

### From search to the public page

- **Bitcoin at $100,000.** The refreshed search returned 167 lexical matches and 30 local semantic returns across 17 bins before overlap, subject checks and the per-bin limits. It scored 128 posts. A February author expectation and a June forecast above the target passed both stance checks, the context requirement and the no-echo rule. The public-release build showed the February forecaster's parent. The two posts were 289 and 175 days old at the headline. Their 14-day half-life left the direct estimate at 0.5000 to four decimal places despite both authors predicting YES. [February forecast](https://x.com/i/status/1757172939600834760) · [June forecast](https://x.com/i/status/1798506620458020975)
- **GPT-5 by July 31.** Across nine bins the search returned 37 lexical matches and nine local semantic returns. It scored 42 posts. The July 9 September forecast was recognized as the author's NO prediction but lacked its parent. The locally built page showed the reason and included the post after enabling missing context. The default allowed one other post, the early-August summary whose author linked the Verge headline seconds later. The direct estimate was 45.87% from one author; the broader view yielded 41.46% from seven authors and eight posts. Source attribution remains fallible even when date, entity, and polarity are correct. [July 9 forecast](https://x.com/i/status/1943019146461220896) · [July 24 summary](https://x.com/i/status/1948473077555495248) · [Author's follow-up](https://x.com/i/status/1948473148539871373)
- **Annual global temperature.** The final widened query returned 15 lexical matches and nine local semantic returns across 17 bins. Fifteen posts were scored. None contributed under either policy. At the headline the public interface displayed zero active posts and explicitly attributed the full 50% estimate to the prior. The original headline counted 13 posts.
- **Public evidence and arithmetic.** An independent reconstruction of all 171 named checkpoints matched their default post counts, author counts and four-decimal probabilities, with no retrospective copy-group changes observed. On the then-current public Parquet release, all 1,828 selected post texts matched. Of 260 locally available parent texts, 259 were shown after hash and consent checks, along with all 52 available quotes. The omitted parent belonged to a low-relevance Bitcoin post that contributed under neither policy. A browser check confirmed that a Harris quote and a Bitcoin reply were displayed as distinct context types. The cursor between named checkpoints filters the available snapshot posts by time; it does not re-run the search at that instant. [Page build](scripts/build_pages.py) · [Evidence aggregation](src/idea_markets/signal/aggregator.py)

To reproduce the numerical comparisons, use the original snapshot from the command below and the refreshed score-only snapshot. Run the comparison once for each view.

```sh
uv run --locked python scripts/compare_retrieval.py /tmp/idea-markets-pilot.json site/snapshot.json --labels fixtures/archive/retrieval_review.json
uv run --locked python scripts/compare_retrieval.py /tmp/idea-markets-pilot.json site/snapshot.json --labels fixtures/archive/retrieval_review.json --broader
```

## Will 2025 be the hottest year on record?

The headline was November 8, 2025 at 00:00:16 UTC, seven days before the pilot's effective endpoint on November 15. The market resolved on January 15, 2026. The one-hour embargo placed the last admissible post at November 7, 23:00:16 UTC. The window began January 1, 2025 at 00:00:04 UTC.

| Read from the local archive in that window | Count |
| --- | ---: |
| Posts, including reposts | 2,974,856 |
| Serving-table non-retweets | 2,533,127 |
| Non-retweets containing either pilot substring, `hottest` or `record` | 6,144 |
| Non-retweets containing both substrings | 4 |
| Posts selected by the pilot | 28 |
| Original forecasts of the full-year global record in those 28 | 0 |
| Non-retweets in a broader climate-plus-time expression search | 138 |
| Original full-year global record forecasts identified in those 138 | 0 |

The four double matches were an influencer recording an ad, two near-identical posts about buying air conditioning in hot summers, and a reply about hot days in the UK. Both air-conditioning posts came from the same account. The remaining 24 selected posts concerned other subjects, including recording music and keeping records. The pilot's headline nevertheless reports 13 contributing posts from 13 authors and a rounded archive probability of 0.5000, against a market price of 0.021. This case supplies no observed independent archive forecast for a head-to-head score. [Influencer post](https://x.com/i/status/1900576576993157607) · [Air-conditioning post](https://x.com/i/status/1936489250452558111) · [UK temperatures reply](https://x.com/i/status/1943834274714857505)

The broader expression search required a temperature, warming, climate, or agency term plus a time, ranking, or global-average expression. Its 138 candidates overlapped the pilot in three posts. The review did find real discussion of global average temperatures and climate risk. A wider calendar check found a December 31 repost estimating a top-three global rank and January 2026 reposts reporting a UK record. Each was outside the forecast window. Uninspected text, paraphrases, missing threads and image-only forecasts remain possible. [Global temperature discussion](https://x.com/i/status/1884999406685942233) · [December 31 repost](https://x.com/i/status/2006183383819321654)

### Checking the climate retrieval boundary

A second lexical condition admits a global-temperature or measurement-series term together with a temperature metric. For example, it retrieves discussion of changes in global average temperatures and a comparison of observed global warming with an earlier release. At the same 192-slot budget, the 2025 annual question went from one selected post to 15, the 2024 warming-range question went from zero to four, and August 2024 stayed at one. The added posts contain measurement methods, historical comparisons and general trends. Reading them yielded no explicit forecast of the requested annual rank or narrow temperature band. [Global-average discussion](https://x.com/i/status/1884999406685942233) · [Historical comparison](https://x.com/i/status/1841680809667002709)

We also tested an extra semantic query in every production window, omitting year digits and asking about global annual ranks, August-to-August comparisons, or warming against a preindustrial baseline. At a cosine threshold of 0.48, the annual, August and warming-range queries returned 71, 17 and nine eligible local posts across 17, five and five windows, respectively. Fusing these ranks with the regular semantic search produced identical selected IDs after the local subject check. Neighbours included a month-ranking joke, a question about long-term temperature trends and an observation about August humidity. None of the inspected text explicitly forecast the contract measurement. The refresh uses the wider lexical condition and one semantic request per window. Image contents and unavailable parent posts remain boundaries of this review.

<details>
<summary>Year-free semantic queries used in the sensitivity check</summary>

| Contract | Query text |
| --- | --- |
| Annual rank | Annual global mean surface temperature rankings. Observations and forecasts of the planet's average temperature: record warmth, a cooler year, or close to earlier years. |
| August rank | Worldwide August temperature ranking. Global monthly mean surface temperature records, observations and anomalies compared with earlier Augusts; relative warmth or cooling. |
| Warming range | Change in global mean surface temperature against the preindustrial baseline. Measured global annual air and ocean temperature anomalies and uncertainty in degrees Celsius. |

The comparison used the production bin bounds and candidate limits for each claim. Within each bin, reciprocal rank fusion first combined the original and alternate semantic lists, then combined that semantic ranking with the lexical ranking. All membership, subject and evidence-budget checks were the same as in the one-query run.

</details>

## Contrasting cases

| Claim and local search | Hits | Also in original 28 | Evidence found |
| --- | ---: | ---: | --- |
| Bitcoin over $100,000 in 2024. Search the asset and threshold together through November 28, 01:38 UTC. | 39 | 3 | On February 12 an author expected BTC to clear $100k by year-end. On March 1 another expected Bitcoin above $100k in a month or two. The pilot missed both. [February forecast](https://x.com/i/status/1757172939600834760) · [March forecast](https://x.com/i/status/1763655589211631926) |
| GPT-5 released by July 31, 2025. Search GPT variants and month or relative-time language through July 24, 23:00 UTC. | 7 | 1 | On July 9 an author explicitly predicted September using the spelling `GPT5`. The pilot missed it. Other hits included a question, a rumor, and a Verge headline. [September prediction](https://x.com/i/status/1943019146461220896) · [Headline](https://x.com/i/status/1948473148539871373) |

A pilot hit that *did* express a view was the June 6 forecast that Bitcoin would hit $350,000 in 2024. That target implies crossing $100,000 during the same year. A counterexample to trusting the model's relevance score came from the OpenAI/Anthropic IPO claim. The model assigned 0.90 relevance and classified “Anthropic first” as the author's forecast. Its parent asks which company's software is best for cloud agents. [Bitcoin forecast](https://x.com/i/status/1798506620458020975) · [Reply](https://x.com/i/status/2104891647628636588) · [Pilot data and stance scores](site/snapshot.json)

## What semantic search added

On the audit date the public index reported 23,217,258 vectors at 1,024 dimensions. Three calls submitted synthetic search phrases, requested IDs only with threshold 0.4, and constrained results to the same event-specific UTC window. All returned IDs matched local, in-window non-retweets. These were retrospective diagnostic probes. A confirmatory comparison should fix both positive and negative query formulations before opening outcomes. [Archive search API](https://www.community-archive.org/docs) · [Live index statistics](https://embed.tweetstack.app/embeddings/stats)

| Probe | Requested / returned | What was in the results |
| --- | ---: | --- |
| Climate question naming 2025 and 2024 | 30 / 30 | Generic year mentions dominated. No text expressed an annual global record forecast. |
| Annual surface temperature and planetary warmth, omitting year numbers | 20 / 20 | The text was more often about climate. One apparently promising “Daily data directly from Coopernicus” reply had a parent about construction imagery. No text expressed the target forecast. [Reply](https://x.com/i/status/1923394333312483429) · [Parent](https://x.com/i/status/1923388759015403586) |
| GPT-5 release timing and possible delay | 20 / 16 | The first result linked to reporting. Others discussed launch expectations. The July 9 September prediction remained absent, although the targeted lexical query found it. [Approximate timing](https://x.com/i/status/1928251859036234155) |

The legacy lexical ranker counted matched substrings, then ordered equal scores by oldest timestamp and tweet ID within each 30-day bin. The sample includes `Fed` in “staffed,” `IPO` in “multipolar,” and the fragment `vio` of Flávio in “behavior.” Round-robin bin selection preserved time coverage while filling the 28 slots with weak matches. Requiring meaningful entity and event terms together recovered demonstrable misses. For sparse claims, the appropriate result after that check can still be an abstention.

## Reproduce the review

The script uses the published pilot's checkpoint and a local read-only Community Archive ClickHouse projection. The frozen scored snapshot has SHA-256 `53a6e86af12f330f918b8307aa011920359ecd9111d72f47cca9c514fcd576ef`. The local projection's physical parts digest was `6c4e3e662ed947595ce4a47eeff15b94085831f48af7af82477acaaf373df9cf`. The counts use `tweets_serving.is_retweet = 0`. Some repost text in the underlying export has a null retweeted-post pointer, so filtering by that pointer alone includes reposts.

```sh
git show 6067d9c:site/snapshot.json > /tmp/idea-markets-pilot.json
uv run --locked python scripts/audit_retrieval.py --snapshot /tmp/idea-markets-pilot.json
```

Use `--rows` to read the underlying posts, sampled IDs and available earlier context locally. Use `--semantic` to repeat the three live searches against the current index. The script reports candidate counts and IDs for inspection. Forecast labels in this report are AI-assisted reviewer judgments. They have not been independently double-coded.

## Timing and the matched refresh review

The original ranker preferentially kept early posts. Within *complete* 30-day bins, 249 of 626 selected posts came from the first 24 hours, and the median selection fell on day 2.62. Across all bins, including short final bins, the median fell on day 1.57. At the 35 headline checkpoints, 933 posts satisfied the one-hour embargo. Their median age was 63.84 days. Only 206 were at most 14 days old, and seven claims had no selected post from that period. The median claim had three recent posts. Twelve claims' headlines preceded the last retrieval checkpoint, so all headline comparisons below apply the embargo again.

Recency was only one source of missed evidence. Across the open-to-headline lifespan of the LK-99 contract, 311 original posts contained a case-insensitive `LK[- ]?99` match. The pilot's one-year retrieval ceiling dropped the first 241, from 114 authors, including the July–August 2023 replication rush. The author's probability in one August post is behind a link. The public post supports the existence of a contemporary forecasting discussion, while a directional label would need the actual forecast. [Author discussing their estimate](https://x.com/i/status/1687157333615632384)

The matched review uses the same claim and headline in each snapshot. For each claim, the two strata are the last 14 days before the headline (with the one-hour embargo) and all earlier admissible dates. In each stratum represented in both studies, select the lowest hash of `claim_id|tweet_id` from each method. A reviewer reads the shuffled selections with the question, post date, text and available context. Method, stance score and resolved outcome are hidden in the review view. Identical selections receive one judgment applied to both methods. The reviewer had already seen some original examples, so this is a partially blinded descriptive check. Empty strata are counted separately. A second paired sample applies the same ID selection to one contributing post per method and claim, wherever both headline estimates had a contributor. The second sample measures what went into the estimate, while the first measures the retrieval pool. [Comparison script](scripts/compare_retrieval.py)

### Holding search budget constant

For GPT-5 and Bitcoin, repeat each retriever at 28 and 192 maximum scoring slots. The denominators are the seven and 39 posts found by the independent lexical probes above, including questions and reporting. They measure recovery of those specific candidate sets. They do not estimate corpus-wide forecast recall.

| Method | GPT-5 at 28 / 192 slots (out of 7) | Bitcoin at 28 / 192 slots (out of 39) | Three independently identified missed forecasts at 28 / 192 slots |
| --- | --- | --- | --- |
| Pilot lexical | 1 / 1 | 3 / 11 | 0 / 1 |
| Revised lexical | 5 / 7 | 11 / 37 | 0 / 3 |
| Revised lexical and semantic | 5 / 7 | 10 / 35 | 0 / 3 |

At 192 slots, GPT-5 supplied 42 posts for scoring. Lexical search alone found 34 of those, semantic search alone found five, and both found three. Bitcoin supplied 128 posts, split 104, 19 and five in the same order. At 28 slots, those splits were 15/2/3 for GPT-5 and 19/4/5 for Bitcoin. A semantic-only post passed both frozen export membership and the local subject check.

With the embedding cache populated, hybrid retrieval at 192 slots took 0.53 seconds for GPT-5 and 1.64 seconds for Bitcoin on this machine, excluding stance scoring. The corresponding lexical-only runs took 0.44 and 1.36 seconds. A live run also pays for embedding requests, network delays and rate limiting. The English alias lists cover subjects in this pilot. Unseen names, paraphrases without an anchor, other languages and image-only evidence can escape both channels. The three explicit forecasts were known during development.

To reproduce the table, configure local read-only ClickHouse credentials as described in the README. The commands extract the original implementation from Git into a temporary directory. The final command also queries the public semantic index and caches permitted IDs locally. A later index can produce different neighbours on a fresh cache. Each output row records its selected channel counts, elapsed seconds and local snapshot digest. [Budget replay script](scripts/compare_retrieval_budgets.py)

```sh
pilot_dir=$(mktemp -d)
git archive 6067d9c src | tar -x -C "$pilot_dir"
git show 6067d9c:site/snapshot.json > "$pilot_dir/pilot.json"
PYTHONPATH="$pilot_dir/src" uv run --locked python scripts/compare_retrieval_budgets.py --snapshot "$pilot_dir/pilot.json" --pilot
uv run --locked python scripts/compare_retrieval_budgets.py --snapshot "$pilot_dir/pilot.json" --semantic-cache outputs/semantic_cache
```


The revised lexical conditions improved recovery at a fixed budget. Expanding from 28 to 192 slots was necessary to recover all three specific forecasts under the revised method. Adding semantic candidates did not improve those three results; it displaced two Bitcoin candidates from the literal-probe set at 192 slots. Either method can retrieve useful posts that the narrow probe misses, including the $350,000 Bitcoin prediction. The September GPT-5 forecaster is correctly coded as an own forecast of NO but has a missing parent and therefore does not contribute under the default standalone/context-complete setting. The broader view included a Verge headline and an unfinished sentence. The direct view excluded those two posts but admitted a separate post summarizing the Verge report. [September prediction](https://x.com/i/status/1943019146461220896) · [Unfinished sentence](https://x.com/i/status/1927315671857180831) · [Stance audit](STANCE_AUDIT.md)

## What transferred from Archive Ask

The Archive's Ask tool advises searching for language people would use to answer the question, using semantic search for paraphrases, and examining replies and quote posts around promising seeds. Its `expand` command takes up to 15 seeds by default with a relevance score of at least 0.7. Ask supports multiple classification backends. The research Explorer pins one Jev version, logs its inputs by hash, and constrains each search to a historical window. [Ask design](https://github.com/TheExGenesis/community-archive/blob/main/docs/agent-search.md) · [Expansion implementation](https://github.com/TheExGenesis/community-archive/blob/main/src/lib/agentSearch/workspace/commands.ts) · [Classifier implementations](https://github.com/TheExGenesis/community-archive/blob/main/src/lib/agentSearch/classifier.ts)

We tested a one-hop adaptation on the annual climate, GPT-5, Bitcoin $100K and Senate-majority headlines. We took up to 15 already-scored posts per claim with first-pass relevance of at least 0.70, followed inbound reply and quote edges through the headline embargo, removed already-scored posts, and intersected the result with local original posts. This differs from Ask's full thread traversal. Run `uv run python scripts/audit_retrieval.py --thread-expansion` against the published snapshot and the matching archive.

The GPT-5 seeds yielded zero additional posts. Bitcoin yielded five and the Senate yielded four. No additional post in either set passed both forecast checks. One new Bitcoin post called $99,500 a likely local top and doubted the highs would be retaken. Its broader NO score was −0.56, while the confirmation pass found the year-end contract position unclear. The replies also included two links or brief reactions, and one Senate post relaying market odds. These results support keeping earlier thread context and reporting diminishing returns. They do not establish a general benefit from giving every descendant a vote. [Bitcoin example](https://x.com/i/status/1861389879013208102) · [Senate market relay](https://x.com/i/status/2032536639872848289)

## What the default view rejected

A second diagnostic sampled **21 rejected posts from 13 claims**, excluding the three benchmark claims (Bitcoin $100K, July GPT-5 and the 2025 annual temperature record). We used the headline embargo, excluded posts marked as market echoes, and selected one post per nonempty domain and exclusion stratum by the lowest SHA-256 of `blind-review-2026-12-08|claim_id|tweet_id`. The strata were a direct forecast missing context, broader evidence rejected by the direct gate, a first-pass relevance score from 0.20 to below 0.50, and a different speech act at relevance 0.50 or above. The reviewer saw the date, post, contract and available parent or quote, with model scores, exclusions and outcomes hidden. No parent or quote text was available for these 21 sampled posts.

The AI reviewer found three plausible directional forecasts, 13 related items and five insufficient items. One Democratic House-majority forecast described the majority arriving in about three months. Both passes selected YES but the confirmation probability fell below the cutoff. A separate House forecast and a Bitcoin $600K year-end reply both passed the model checks but lacked parents. The $600K target implies crossing $200K, though the missing exchange leaves irony unresolved. Only the first case was unambiguous to the reviewer. A near miss on crude oil predicted it would remain below $88, without identifying the settlement series or duration. These selected rejects cannot estimate corpus-wide recall. The Explorer’s **Missing context** filter shows qualifying posts excluded on context grounds, and the scoring control shows their effect when included. [House forecast](https://x.com/i/status/2102884354942734342) · [House reply](https://x.com/i/status/2070634005209223407) · [Bitcoin reply](https://x.com/i/status/1972733714628321281) · [Oil reply](https://x.com/i/status/2031158085255889074)
