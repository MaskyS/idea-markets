# Which archive posts count as forecasts?

A **direct contributor** is one post that actually received weight in the archive estimate for a particular market at a particular checkpoint. Direct contributors should express the author's own expectation about the event that settles that market. An election landslide can settle an election-winner contract without settling a popular-vote contract. An independently predicted $8,000 ETH price in 2024 implies a crossing of $4,868 in 2024, even though the post never mentions the market.

The Explorer also offers a broader evidence view. In both views, it shows the posts available at the selected date, their inclusion or exclusion reasons, the number of contributing authors and the contribution of the 50% prior. Repeated posts by one author share a weight cap. The classifier receives material available when the post was written. The aggregator imposes a further one-hour embargo before each checkpoint.

## What changed

The old classifier could agree twice on YES or NO while attributing the position to the wrong person or applying it to the wrong contract. The revised check asks whose forecast it is, which side it supports, and whether the text commits the speaker to that side in the expected world. It checks linked or quoted estimates, hypothetical premises and the settlement measure. A dated countdown can be compared to the deadline using calendar arithmetic. These are two readings by the same pinned model. Their agreement is evidence of consistency, not independent human verification.

Previously, an initial odds-attribution score could eliminate a post even when its forecast and direction passed both checks. The revised scorer distinguishes a sourced probability from a price, return or allocation. It reviews the attribution before propagating exposure to replies and quoted posts. An ambiguous source still receives the conservative treatment. [Scorer](src/idea_markets/stance/jev.py) · [Confirmation questions](src/idea_markets/stance/confirmation.py) · [Pooling and exclusions](src/idea_markets/signal/aggregator.py)

The fixed-candidate experiment below is frozen at [commit 6025bb7](https://github.com/MaskyS/idea-markets/tree/6025bb7). The [subsequent retrieval audit](TIKTOK_AUDIT.md) changes the candidate pool and reports the current website counts.

## Comparable runs

Both runs use the same 35 resolved contracts, 2,222 claim–post pairs and 171 checkpoints. The candidate IDs, first-pass request digests, scored text and context digests, venues, prices and checkpoint dates matched. This isolates changes after retrieval. It leaves open how many genuine forecasts keyword and semantic retrieval missed outside this candidate set. The held-out reviews use contract wording, post time and available context, with market outcomes and model decisions hidden. Review labels come from an AI reviewer. [Earlier snapshot](https://github.com/MaskyS/idea-markets/tree/53673d6) · [Search coverage for all 35 questions](RETRIEVAL_AUDIT.md)

An independent AI review of every direct headline contributor found **29 author forecasts in 31 posts (94%)**, up from **17 in 30 (57%)**. All 17 previously accepted author forecasts survived. All 13 previously identified mistakes fell out. Of the 14 additions, 12 were author forecasts. Ten of 35 claims have direct headline contributors and 21 have broader evidence. The broader view uses 158 posts. Some of the 25 direct headlines with no posts may still have unrecognized forecasts in the archive.

Two new headline contributors are related evidence. One author says that a repeat of a D+7 election environment would leave Democrats short of a Senate majority, without predicting that environment. Another expects coalition negotiations involving Likud and gives bloc seat totals, leaving the largest individual party unspecified. Their cards show the review and its reasoning. [Senate post](https://x.com/i/status/1986126117326254315) · [Likud post](https://x.com/i/status/2111958672242868640) · [All headline reviews](fixtures/archive/headline_review.json)

## The 13 disputed contributors

| Earlier contributor | What the author actually said | Revised headline |
| --- | --- | --- |
| [Anthropic IPO](https://x.com/i/status/2061568991949381850) | The offering valuation can differ from the market cap at the first-day close. | Excluded · first-day closing measurement unspecified |
| [Trump election](https://x.com/i/status/1797351113387094237) | The author describes how Trump would fare under a different political history. | Excluded · prediction conditional on a different past |
| [Harris popular vote](https://x.com/i/status/1815616561467785405) | A landslide in the election does not specify the national popular vote. | Excluded · nationwide vote measure unspecified |
| [GPT-5 by July](https://x.com/i/status/1948473077555495248) | The launch date reads like a report. A later self-reply credits The Verge. That reply was unavailable when the author posted. | Excluded · linked announcement with reaction but no independent forecast |
| [Democratic Senate](https://x.com/i/status/2099882752023605653) | Winning the Senate is a premise in a discussion of a possible AI bill. | Excluded · contract basis scenario |
| [Democratic House](https://x.com/i/status/1993699221162090804) | The odds went up. The author gives no personal forecast. | Excluded · linked estimate with unidentified source |
| [Democratic House](https://x.com/i/status/2032833626359177469) | An exact percentage and a link leave the source of the estimate unclear. | Excluded · linked estimate with unidentified source |
| [Democratic House](https://x.com/i/status/2105701774745289032) | The odds appear in a list spoken in a role-play persona. | Excluded · multiple attributed speakers |
| [Trump election](https://x.com/i/status/1846316964693610853) | The quoted speaker predicts a Trump win. The author responds sarcastically. | Excluded · prediction appears only inside a quotation |
| [Trump election](https://x.com/i/status/1846983080294121853) | Trump wins unless Harris wins. Both outcomes remain open. | Excluded · opposing election outcomes restated without preference |
| [Harris popular vote](https://x.com/i/status/1850974582892642541) | “We” identifies no candidate in the available text. | Excluded · forecast side unidentified |
| [Democratic House](https://x.com/i/status/1965068586789241095) | The result depends on a hypothetical redistricting environment. | Excluded · results compared under unresolved scenarios |
| [Democratic House](https://x.com/i/status/2025233007653597440) | The post attributes the forecast to Pavlick. | Excluded · signed source attribution |

## Forecasts recovered and coverage gaps

- **ETH.** The $8,000 call was retrieved, scored in the right direction, then dropped as externally sourced odds. The number triggering the error was a 50–50 ETH/DOGE allocation. Of 55 posts previously tagged for attributed odds, the new check cleared two, the ETH allocation and a mining model's hashrate growth figures. Explicit venue mentions and inherited exposure are handled separately. The February ETH post contributes at the December headline, but at 291 days old, it moves the estimate only to 50.004%. [ETH call](https://x.com/i/status/1762477774864797798)
- **GPT‑5.** On June 25 the author predicted release in 137–857 hours. Both endpoints fall before July 31. A July 9 reply explicitly predicts September. Checking that sentence in isolation confirmed that its interpretation survives the missing parent. These two forecasts point in opposite directions. Together with another prediction of release in two months, they give three direct headline posts from 161 scored. [June countdown](https://x.com/i/status/1937664868456312871) · [September call](https://x.com/i/status/1943019146461220896)
- **House.** The sentence forecasting that the GOP would probably hold the House by a few seats counts as a NO on Democratic control. Other House posts discussed odds, quoted named forecasters or projected hypothetical scenarios. The author census and rationale are available on the post cards. [House forecast](https://x.com/i/status/2006936822010753151)
- **Climate.** The 2025 hottest-year question still has zero direct headline contributors. The retrieval audit counted 2,146 subject mentions in the window and 33 scored posts. A prediction about crossing 1.5°C over several years answers a different question from the NASA annual global temperature record for 2025. The remaining unscored mentions prevent a claim of complete recall. [Climate retrieval audit](RETRIEVAL_AUDIT.md#coverage-across-35-resolved-questions)

## Checks outside the original 30

A separate reviewer locked 44 claim–post pairs across 22 claims, 31 difficult pairs across seven domains, and 16 pairs selected for negative wording. The selection and first-pass input hashes are saved. The reviewer read the contract and contemporaneous post and context before seeing the revised outputs. Six posts across the three panels were labeled exact forecasts, all YES. These panels test identifiable errors and have too few positives to estimate recall across the archive.

| Panel | Author forecasts in panel | Correct / false directional classifications, old → new | Correct / false contributors at any named checkpoint, old → new |
| --- | ---: | --- | --- |
| Stratified (44) | 1 | 0 / 0 → 0 / 1 | 0 / 0 → 0 / 0 |
| Difficult cases (31) | 5 | 2 / 2 → 2 / 2 | 0 / 1 → 1 / 1 |
| Negative wording (16) | 0 | 0 / 0 → 0 / 0 | 0 / 0 → 0 / 0 |

The new classifier still misses a concrete Democratic House-seat projection. The new false NO in the stratified sample referred to an unnamed “it” winning a popular vote. The missing-parent filter kept it out at every checkpoint. The difficult panel’s added correct contributor forecast a Democratic Senate win. A second, undated Bitcoin prediction was temporarily admitted with the wrong direction. It was identified in both the headline census and the difficult panel before the final rule requiring a time horizon in a standalone price forecast. That correction has been evaluated on an inspected case. At the headline alone the difficult panel had zero correct and zero false contributions before, one correct and zero false after. The 94% headline figure describes the corrected study; the independent panels do not establish a general improvement in classification. [44-pair panel](fixtures/archive/forecast_holdout.json) · [31 difficult pairs](fixtures/archive/forecast_stress.json) · [16 negative-wording pairs](fixtures/archive/forecast_negative.json)

A separate development check sent 34 initially rejected posts across six claims through the revised confirmation. None cleared its direct-forecast requirements. This did not justify lowering the first-pass cutoff. Physical truncation passed. The three-post wording-inversion control still exceeds its tolerance (0.085 versus 0.05).

## Time and context

The Explorer now defaults to a **30-day half-life**. A forecast 60 days old keeps 25% of its original weight, compared with about 5% at 14 days and 50% at 60. The median gap between consecutive contributing posts on the same question was 23.6 days (21 intervals). Holding contributors fixed, the median share of the ten covered headline estimates supplied by the prior was 92.4%, 90.8% and 90.0% under those three settings. The choice reflects sparse posting, without fitting against resolved outcomes. The original study specification retains 14 days.

Eight of the 31 contributors are replies with missing parents. The default admits such a reply only when its visible text supports a self-contained reading. An unavailable quote still prevents admission. The one-hour embargo applies to every policy. The controls allow readers to compare complete context only, the default, and unrestricted missing context.

## Reproduce the comparison

From the repository root, print the independent panel matrices and compare with the previous data:

```sh
git show 53673d6:site/snapshot.json > /tmp/idea-markets-before.json
uv run --locked python scripts/audit_forecast_quality.py --compare /tmp/idea-markets-before.json
git show 6025bb7:site/snapshot.json > /tmp/idea-markets-replay.json
uv run --locked python scripts/audit_forecast_quality.py --compare /tmp/idea-markets-replay.json
```

Open a fresh Explorer page with Playwright CLI and compare its calculations with the exported Python results. The check covers 513 probabilities, 342 sets of contributor IDs and their author counts across all 171 checkpoints.

```sh
playwright-cli -s=quality open https://maskys.github.io/idea-markets/
playwright-cli -s=quality eval "$(cat scripts/verify_forecast_checkpoints.js)"
```
