# Search and scoring changes after the first 70-question run

This comparison measures the named-subject search and contract wording checks. The [next experiment on popular election questions](POPULAR_SEARCH.md) uses its 5,872 scored pairs as the baseline.

On 70 resolved questions, a second search found a Gemini 3 release forecast the original query missed. Checking which outcome and which speaker a post actually predicts removed two previously accepted posts. At the default headline checkpoints, the number of independently verified forecasts went from **41 to 42** and the number of false positives went from **eight to six**. All three recovered election calls and the previously accepted ETH price call remained in the sample. These counts describe this archive and these questions. They do not measure how many forecasts exist on Twitter.

| Same 70 questions and checkpoint times | Pairs scored | Direct headline contributors | Reviewed as author forecasts | Other accepted posts |
| --- | ---: | ---: | ---: | ---: |
| Previous adaptive run | 5,540 | 49 | 41 | 8 |
| Add the subject-name search | 5,872 | 50 | 42 | 8 |
| Also check what the author personally predicted | 5,872 | 48 | 42 | 6 |

## Finding posts the first query missed

The new search supplements the original time-window rankings. For questions with a distinctive product, disease or institution, it searches names and aliases in the same archive and time window. It keeps every original candidate and caps additions at eight per window and one third of the claim's base budget in total. Eleven questions gained posts; the other 59 kept their previous candidate sets.

For the Gemini contract, Google had to release Gemini 3.0 publicly before January 1, 2026. On September 6, an author put the release roughly six weeks away. The post moved the archive estimate from the prior of 50.0% to 51.4% at the headline. The post is a reply with an unavailable parent. Its wording supplies a model and a time, though it leaves the release channel implicit. [Post](https://x.com/i/status/1964132803345600582) · [Inspect the Gemini question](https://maskys.github.io/idea-markets/?claim=kalshi%3AKXGEMINI3-26#claim-detail)

A first version added 356 posts. In a locked blind sample, one of 42 added posts was read as a forecast, nine discussed the contracted issue, 28 shared only a broad subject or name, and four were unrelated. Of 37 matched original posts, four discussed the issue, 22 shared only a broad subject or name, and 11 were unrelated. Five planned controls had no same-claim baseline candidate. The sample measures the first version. Its counts cannot be transferred directly to the final version. [Review protocol](fixtures/archive/supplemental_review_protocol.json) · [Text hashes and individual assessments](fixtures/archive/supplemental_quality_review.json)

The main correction concerned the Bank of Japan. Short-name matching admitted unrelated non-English words and skincare posts. A check on capitalization, word boundaries and financial context retained all 11 correctly identified bank posts from the first search, removed 25 irrelevant ones and surfaced another about quantitative easing. None of those 12 posts predicts whether the bank's **policy rate** goes below zero again. The final version added 332 posts in total. The question pages separately link the original and subject-name lexical search results, including matches outside the scoring sample. [Search rules, counts and worked examples](SEARCH_EXPANSION.md)

The mpox question went from zero scored posts to 19. The independent reviewer read all 19. Several discuss the outbreak or US cases, but none predicts confirmation of the specified clade in the US by August 31. The archive estimate therefore remains at its prior despite the improved subject coverage. [Inspect the mpox question](https://maskys.github.io/idea-markets/?claim=polymarket%3A505142#claim-detail)

## Checking what a post predicts

The model had treated a prediction about Bluesky taking on a role as a forecast of **50 million users**. The reply and its available parent supplied no user count or equivalent measure. A second error came from an ETH post. The author expected price appreciation and separately reported a consensus about **ETF denial**. Isolating the attributed clause and rereading the rest of the author's text exposed the difference. The public evidence inspector preserves the posts, their checks and their exclusion reasons. Both examples motivated the change, so correcting them measures a repair on known failures. [Bluesky post](https://x.com/i/status/1926969681857900970) · [ETH post](https://x.com/i/status/1778421830421790981)

A generic two-question model check initially caught neither error. We also tried a separate two-reading check for release timing. Across 33 posts with a launch subject and relative timing language, none passed both 80% thresholds. It correctly recognized a July tweet about Gemini arriving “remarkably soon” as a personal expectation, but abstained on which side of January 1 the date fell. The independent reviewer considered it a plausible missed YES. Even the six-week Gemini call fell just below the new test's side threshold. A further test isolated explicit-date sentences in seven posts. It accepted one already-admitted GPT-5 deadline forecast and recovered neither October Gemini call. The production policy keeps the original timing checks. [Reproducible timing experiment](scripts/audit_release_timing.py)

The reviewer also read all 48 added Gemini posts and identified five own forecasts. One contributed. Four remained outside the primary estimate: two used “soon,” one inferred an October 9 launch from related updates, and one asserted a launch in a week before asking a different question about a private pilot. The **Reviewed forecasts outside estimate** filter shows these judgments, the scored post and the model’s reason. Reading all 48 provides a stronger recall check for this sample than the random draw alone. [Gemini inspection](https://maskys.github.io/idea-markets/?claim=kalshi%3AKXGEMINI3-26#claim-detail)

The physical-truncation control produced identical results after removing a future post. The negation control still failed: on three posts, the maximum discrepancy when flipping the claim was 0.16 against a prespecified tolerance of 0.05. The estimates remain sensitive to question wording.

## Reproduce the comparison

The market selection and venue histories are unchanged. Use the same local archive export, semantic cache and pinned scorer for each run. Preserve the earlier outputs before running the next command.

```sh
manifest=src/idea_markets/cohorts/reference.json
uv run --locked idea-markets build-explorer --cohort-manifest "$manifest" --out outputs/registered --no-election-candidates --no-election-contest --no-supplemental-subjects --no-clause-grounding
uv run --locked idea-markets build-explorer --cohort-manifest "$manifest" --out outputs/search-only --no-election-candidates --no-election-contest --supplemental-subjects --no-clause-grounding
uv run --locked idea-markets build-explorer --cohort-manifest "$manifest" --out outputs/current --no-election-candidates --no-election-contest --save-selections
git show be25aa6:site/snapshot.json > outputs/registered-snapshot.json
uv run --locked python scripts/freeze_snapshot.py outputs/current/explorer_data.json outputs/current-snapshot.json
python3 scripts/compare_budgets.py outputs/registered-snapshot.json outputs/current-snapshot.json
```

To repeat the separate release-timing experiment, run `uv run --locked python scripts/audit_release_timing.py outputs/current/selections outputs/timing-review.json --cache outputs/current/jev_cache`.

The comparison command reads the two scored artifacts without a live API call. It verifies the original query, market prices, cutoff times and score-request hashes before reporting added and removed contributors. The [market selection manifest](src/idea_markets/cohorts/reference.json) can be extended independently of these search and scoring changes.
