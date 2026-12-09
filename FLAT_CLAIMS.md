# Why 55 archive estimates stayed at 50%

In the December 9 reference run, 55 of the 70 questions had zero contributing posts at their headline checkpoint. For 50 of those 55, the archive had retrieved and scored at least one timely post. Five had none. Across the 55, the search selected **3,717 claim–post pairs** by its final cutoff. **3,603** were available before the embargo at the published headline checkpoint. Twenty questions had contributors under the broader evidence policy, a total of 75 claim–post pairs. The other 35 had none under either policy. A 50% probability here is the model's prior in the absence of qualifying directional evidence. [55-question census and review sample](fixtures/archive/prior_only_review.json)

| Domain | Prior-only questions | Scored by headline | Questions with broader contributors | Broader contributors |
|---|---:|---:|---:|---:|
| AI and machine learning | 8 | 1,254 | 6 | 38 |
| Crypto | 7 | 363 | 2 | 9 |
| Geopolitics | 8 | 124 | 3 | 13 |
| Macroeconomics and finance | 10 | 826 | 3 | 3 |
| Science and health | 10 | 289 | 2 | 6 |
| Technology and startups | 9 | 449 | 2 | 3 |
| US politics | 3 | 298 | 2 | 3 |

## What the reviewers read

Before reading the posts, we fixed a hash-based sample. It selected up to one broader contributor, one near miss and one remaining post with forecast wording per question, then two otherwise unselected posts per domain. The 82 sampled pairs comprised 20 broader contributors, 10 near misses, 38 cases with forecast wording and 14 other cases. The ballot contained the question, venue condition, posting date, text and available parent or quote. It concealed the market outcome, prices and model judgments. The reader found no unequivocal missed independent call in those 82.

A targeted follow-up read the other 57 timely pairs with a broader contribution or one of the specified near-miss reasons, excluding posts already in the first ballot. The 139 readings covered 138 distinct posts across 40 questions. A single post can address more than one question. This sample favors plausible omissions and leaves many low-scoring posts unread. It provides examples of missed forecasts and cannot establish a corpus-wide recall rate. A separate AI reader checked five of the most plausible follow-up cases without seeing their model dispositions. [Reproducible sampling code](scripts/audit_prior_only.py) · [Second reader's decisions](fixtures/archive/biden_exclusions.json)

## Three headlines changed

| Market | Timely post and interpretation | Before → after |
|---|---|---:|
| Trump felony conviction before the election | On May 20 the author personally expected a guilty jury verdict. The available parent discusses Cohen and the prosecution, and the author names Trump and New York City. The original model recognized the author's voice but assigned YES only 0.53. The new readings assigned 0.99 to personal commitment and 0.89 to the exact YES side. [Post](https://x.com/i/status/1792679185627918558) | 50.00% → 55.91% |
| US spot Ethereum ETF approval by May 31 | On April 28 the author predicted what ETH ETF denial in May **will** do to sellers. Denial was the premise of the price forecast. The earlier model primarily read the price prediction. The review assigned 0.86 to an asserted premise and 0.95 to the body providing adequate context without the reply parent. [Post](https://x.com/i/status/1784598710346821771) | 50.00% → 48.03% |
| Lai Ching-te elected president of Taiwan | The author called Lai the “odds-on favorite to win” and gave original reasoning about a split opposition field. A previous independent review had labeled this YES. The candidate and contest are recoverable from the archived exchange. The early post has little weight by the headline. [Post](https://x.com/i/status/1668469540278407170) | 50.00% → 50.06% |

The first two recoveries come from a check on future jury verdicts and spot ETF decisions. It operates only on a timely first-pass own forecast with a signed direction, relevance at least 0.5, no odds echo, no media, and no missing quote. It requires independent model agreement of at least 0.80 on endorsement and the exact contract side. For an ETF decision used as the grammatical subject of a future consequence, a stricter rule checks the asset, disposition, exact month and affirmative month-end SEC contract for **any** spot ETF on that asset. The model must then independently confirm the author asserts that premise. A missing reply parent requires a separate body-only context reading. Original direction magnitudes and weights are preserved.

These two examples motivated the change. Eleven deliberately difficult negative controls admitted zero posts, including a different defendant, a civil trial, a past conviction, a conditional denial, a futures ETF and a different decision month. Regression tests also cover dates, issuer-specific language, inverted or negated market conditions, and withdrawal of an earlier assertion. Performance on two diagnosed cases cannot establish general model accuracy. [Implementation](src/idea_markets/stance/prospective_event.py) · [Regression tests](tests/archive/test_prospective_event.py)

## What remains outside the estimate

- A December 10 post predicted a new OpenAI frontier model “tomorrow.” Its attached image shows the exact release-date market and a 77% quote for December 11. The text alone looks like an independent forecast. This attachment provided direct evidence of market exposure. [Post and attachment](https://x.com/i/status/1998739093321297934)
- An author placed unsupervised service in **Austin** around year-end. The market also allows generally accessible service, vehicle sale or software release elsewhere. An Austin delay cannot establish NO across that broader scope. [Austin prediction](https://x.com/i/status/2006877933403820300)
- An ETH investor imagined a March ETF and recommended trading ahead of it. Two other authors anticipated war in Venezuela by Christmas and imminent Iran strikes. The second reader found all three plausible. The ETF requires a US spot approval, the Venezuela contract requires qualifying US–Venezuelan engagement, and the Iran contract specifies US action, qualifying targets and a date. Those missing or implied details keep the readings outside the estimate. [ETF](https://x.com/i/status/1762891490139717798) · [Venezuela](https://x.com/i/status/2003224920915128388) · [Iran](https://x.com/i/status/2017289499168899111)
- Gemini 3 already had a six-week launch prediction in its headline. All five release forecasts previously identified by an independent reader were retrieved, yet only one contributed. Two omissions specified October 9 or “in a week,” and two July posts said “soon.” The October posts give more timing evidence. Earlier tests that isolated the dated clause still missed both. Their omission remains visible rather than being converted into a successful recovery. [October 9 prediction](https://x.com/i/status/1973795201337733223) · [One-week prediction](https://x.com/i/status/1973909057414312192) · [Timing experiment](SUPPLEMENTAL_SEARCH.md)

## Reproduce the sample

Use the saved per-claim selections from the 70-question directional-overflow run and its reference snapshot. The output contains census counts and public post IDs only. It reproduces the 82 sampled pairs and the 57 follow-up pairs.

```sh
git show f1bb525:site/snapshot.json > /tmp/pre-review-snapshot.json
uv run --locked python scripts/audit_prior_only.py /tmp/pre-review-snapshot.json outputs/popular-directional /tmp/prior-only-review.json
cmp /tmp/prior-only-review.json fixtures/archive/prior_only_review.json
uv run --locked pytest -q tests/archive/test_prospective_event.py
```
