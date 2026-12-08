# How many archived posts forecast a US TikTok ban?

[Inspect the TikTok claim](https://maskys.github.io/idea-markets/?claim=kalshi%3ATIKTOKBAN-24DEC31#claim-detail) · [Browse its matching posts](https://maskys.github.io/idea-markets/search-012d0b6879b24583.html)

The original pipeline scored 97 posts and counted zero direct forecasts. There was substantially more discussion than that sample showed. Across the frozen Community Archive, 2,232 original posts matched the original TikTok/ByteDance subject vocabulary before the headline cutoff. A wider search for names, aliases and legislation found 2,492. Within that wider set, 282 matched policy or legislative language. Those include advocacy, descriptions of the House vote, conditional scenarios and forecasts. The counts refer to this archive of participating accounts, not to all of X.

## Which date is the question about?

Kalshi's contract required a US ban to **take effect**. A House vote or a law with a future effective date left the question open. Kalshi's primary and secondary wording differ on “before 2025” versus “before December 31, 2024.” We found no disputed forecast depending on that one-day difference. Trading closed January 1 at 04:59 UTC, and the exchange settled NO at 07:28 UTC. [Kalshi market rules and settlement](https://api.elections.kalshi.com/trade-api/v2/historical/markets/TIKTOKBAN-24DEC31)

The frozen study used a price-based endpoint. The retained closing bid–ask midpoint first remained at or below 3% on November 11. Its seven-day headline was November 4 at 05:00 UTC, with posts admissible through 04:00 UTC. The retrieval window opened November 28, 2023 at 16:30 UTC. The first plotted Kalshi price came 12½ hours later. **The November cutoff excluded December's debate.** There were 431 further Kalshi fills totaling 183,060 contracts. Individual trades reached 25¢. Using daily trade closes instead of the registered midpoint would put the endpoint on December 19. The Explorer keeps the original clock and lets readers inspect later search matches separately. [Historical trades](https://api.elections.kalshi.com/trade-api/v2/historical/trades?ticker=TIKTOKBAN-24DEC31&min_ts=1727740800&max_ts=1735776000&limit=1000) · [Historical candles](https://api.elections.kalshi.com/trade-api/v2/historical/markets/TIKTOKBAN-24DEC31/candlesticks?start_ts=1727740800&end_ts=1735776000&period_interval=1440)

## Where the search lost posts

The old lexical query matched 116 posts. Only 54 of these reached scoring. The March surge put 55 matches in a bin with nine scoring slots, while other bins left slots unused. Semantic search also returned posts that mentioned a popular app without discussing its restriction. The revised search recognizes platform restriction, sale and divestiture language. The generic allocator carries unused capacity forward and can release a reserve into a busy window. Its only evidence of demand is the material available in that window. Post IDs, review labels and resolved outcomes have no role in allocation.

| Fixed November cutoff and 192-post ceiling | Earlier pipeline | Revised pipeline |
| --- | ---: | ---: |
| Lexical matches | 116 | 206 |
| Distinct posts scored across both search routes | 97 | 161 |
| Authors scored | 75 | 102 |
| Scored posts matching the wider policy vocabulary | 58 | 158 |
| Scored posts matching both policy and timing/forecast vocabulary | 22 | 81 |
| Independently identified directional examples retrieved | 0 of 4 | 4 of 4 |
| Direct / broader headline contributors | 0 / 4 | 1 / 15 |

The new set includes 49 of the original posts and 112 additions. Forty-eight previous selections left the sample, including nine with broader debate language. All four original broader contributors remained. The revised retrieval returned 145 lexical-only, three semantic-only and 13 overlapping selections. The lexical-match browser shows the pre-cutoff pool regardless of whether a post reached the scorer. The production scorer still processes only the selected candidates.

## What the authors predicted

| Post | Independent reading | Final use at the November headline |
| --- | --- | --- |
| [March 13, House passage](https://x.com/i/status/1767944478726492330) | The author guesses TikTok will be banned “now.” That gives a plausible near-term YES, but “now” can describe when the author changed their mind. | Broader evidence. The revised scorer recognizes the House milestone and leaves the effective date unresolved. |
| [March 14, literal ban versus divestiture](https://x.com/i/status/1768092980521373884) | The author calls a literal ban unlikely relative to divestiture. This supports NO during the threatened episode. | The position and authorship checks pass. The default context check still rejects the reply with its parent missing. |
| [March 15, sale and continued operation](https://x.com/i/status/1768435660770468095) | The author expects TikTok to continue under a new owner. A sale that keeps the app operating is an implicit NO. | Direct NO. The previous first pass found the position but the verifier scored it below threshold. |
| [April 24, nine months](https://x.com/i/status/1782981455024673093) | The author projects nine months of continued use under the existing management, reaching January 2025. That supports NO by year-end under the author's assumptions. | Broader primary evidence. The scorer distinguishes the enacted sale window from the still-future ban. |

The review screened 388 distinct posts from the old scoring sample and two wider searches. It also read a fixed-hash sample of 100 among 2,104 remaining alias matches, and 98 further replies or quotes that lacked the names. These additional checks yielded no further clear pre-headline author forecasts of the effective ban. The post-cutoff legal-language probe returned 48 posts. A November 27 author [predicts no ban](https://x.com/i/status/1861897888067994015). A December 16 post [quotes the January date](https://x.com/i/status/1868756853058158704). Neither can contribute to November 4. These searches support hundreds of discussion candidates, but do not establish hundreds of forecasts of the contracted event. [Case-level assessments and sampling rules](fixtures/archive/tiktok_review.json) · [Independent vocabulary audit](scripts/audit_tiktok_coverage.py)

## Did this transfer to other claims?

With the original 192-post ceiling, carrying unused slots forward alone selected 2,407 claim–post pairs and recovered two of the four independently identified TikTok examples. Carrying slots forward and reserving capacity for busy windows selected 2,376 pairs and recovered all four. Compared with the original 2,222 pairs, 471 entered and 317 left. Fourteen questions changed and 21 kept the same candidates. Of the 1,905 common pairs, none changed context tier. Twenty changed retrieval-channel labels and four changed duplicate-cluster IDs when earlier posts entered the sample.

The wider run has 30 direct headline contributors across 11 claims. Independent review found 28 author forecasts and two related posts. It newly counts a TikTok forecast and a [Trump election call](https://x.com/i/status/1746906689050390924). Three genuine forecasts in the preceding replay lost scoring slots, one on the presidential election and two on House control. This is the cost of the fixed per-claim budget. The broader view has 163 posts across 21 claims. The 2025 climate headline still has no contributors. All 171 checkpoint clocks and market comparisons remained fixed.

Seven of the 91 previously locked review pairs left the retrieval sample. Three others had changed first-pass inputs and were kept out of the paired comparison. Among the five genuine forecasts in the difficult panel, one contributed at a named checkpoint; one unrelated panel post also contributed. The fixed-input panel results and their limitations are in the [forecast-quality audit](FORECAST_QUALITY.md). To inspect selection changes, use `python scripts/audit_forecast_quality.py --compare site/snapshot.json --allow-selection-change`.

## Pipeline checks

The scorer now distinguishes legislative progress, legal approval and a prohibition operating in the relevant jurisdiction. Its input describes these stages for policy-effect questions. It can recognize an expectation of continued access as a NO. The same first-pass and confirmation thresholds apply. [Twelve synthetic control cases](fixtures/archive/policy_stance_audit.json) exercise imminent prohibition, continued access through the deadline, delayed enforcement, advocacy, foreign bans and other scenarios. All three clear positions passed and none of the nine inappropriate cases contributed directly.

For each claim, the report runs the production lexical predicate on the frozen archive after all forecasts and controls are computed. It records exact match and scoring counts for both time windows and a deterministic post-ID-hash sample of up to 384 per window. The Pages build verifies the sample against the public archive release and links the resulting text to the original posts. Later discussion is kept outside the model and the historical estimates.
