# Checking a post against the market's YES side

The [forecast-quality audit](FORECAST_QUALITY.md) replays the subsequent classifier on all 35 claims. The experiments below used its predecessor.

On December 8, 2026, the pinned TypeSafe model agreed with the Codex reviewer's YES, NO or exclude decision on eight of nine deliberately chosen public posts. It correctly read a September GPT-5 forecast as NO for a July deadline. It also inferred a NO forecast from an unfinished sentence saying GPT-5 had not yet been released. The cases exercise known failure modes and cannot measure population precision or recall. [Recorded model answers](fixtures/archive/stance_audit.json) · [Reproduction script](scripts/audit_stance.py)

## What Jev saw

The scorer used `jev-1.14.0` with the `jev-stance-v2` questions. Each request contained two opposing propositions, the public post and posting date, and available earlier reply and quote text. For a named Kalshi side it identified which answer the traded YES contract represents. For 33 of the 35 pilot contracts it also supplied a reviewed summary of prospective conditions from the native venue's rules. The two Manifold contracts used their titles. No market price, resolution, settlement date, author identity or engagement count was supplied as a field. Mentions in the text were masked. [Scoring code](src/idea_markets/stance/jev.py) · [Reviewed native terms and source fields](src/idea_markets/stance/contract_terms.py)

A resolved venue's closing timestamp can differ from the contractual event deadline. For instance, the GPT-5 listing returned June 30 as its end date while its release rule explicitly specified July 31, 2025. The final prompt obtains event dates from the title and reviewed terms. The definitions were transcribed retrospectively from prospective clauses. Historical revisions of those clauses were unavailable. [GPT-5 native listing](https://gamma-api.polymarket.com/markets/537692)

For each proposition, five probability levels encode a stance from −1 to +1. The reported direction is half the difference between the two expected scores. The broader Explorer policy, **Forecasts + related evidence**, requires relevance of at least .50, an author forecast or primary evidence as the most likely speech act, an already-decided score below .50 and a nonzero direction. Eligible posts still pass through time, context, market-exposure and copy filters before contributing. Conditionality, forecast/evidence probability, age, author caps and the prior govern the final weight. A direction of +.86 describes stance strength. The market probability comes from pooling and applying the prior. [Eligibility and pooling](src/idea_markets/signal/aggregator.py)

## Relative release dates in the expanded GPT-5 sample

The scorer now supplies calendar equivalents for explicit forward time ranges and prospective event phrases. The calculation uses the original UTC posting time and calendar months. It sends no market prices or event outcomes. In the 1,947-pair GPT-5 revision, two posts matched these rules. The July 9 post predicting GPT-5 “in two months” now receives a confirmed NO for July 31. The June 25 author gave a range entirely before the deadline. Even with June 30 and July 30 supplied, the confirmation still chose insufficient (0.77). Both decisions and the independent readings can be inspected in the Explorer. [Expanded retrieval audit](RETRIEVAL_AUDIT.md#why-the-gpt-5-release-question-showed-one-post) · [Calendar arithmetic](src/idea_markets/stance/calendar.py)

## Nine public posts

The table evaluates the broader stance gate before the context-tier and echo filters. A single Codex reviewer read each post against the claim without consulting the market result. The two short Bitcoin and GPT-5 replies lacking earlier context can still be excluded from the default Tier 1 timeline. The first BTC reply's earlier context was available.

| Contract and post | Review | Jev direction | Relevance | Stance gate |
| --- | --- | ---: | ---: | --- |
| BTC reaches $100K in 2024. [Year-end forecast](https://x.com/i/status/1757172939600834760) | YES | +.860 | .87 | Included |
| Same contract. [One-to-two-month forecast](https://x.com/i/status/1763655589211631926) | YES | +.545 | .78 | Included |
| Same contract. [Author expects $350K within 2024](https://x.com/i/status/1798506620458020975) | YES | +.8925 | .78 | Included |
| GPT-5 public by July 31, 2025. [July 9 post predicts September](https://x.com/i/status/1943019146461220896) | NO | −.920 | .81 | Included |
| Same contract. [Unfinished explanation for its absence in May](https://x.com/i/status/1927315671857180831) | Exclude | −.2675 | .52 | Included as primary evidence |
| 2025 global annual temperature record. [Satellite data reply about construction imagery](https://x.com/i/status/1923394333312483429) | Exclude | +.0075 | .09 | Excluded |
| BTC reaches $200K by December 31, 2025. [Hypothetical group purchase](https://x.com/i/status/1957833661069377597) | Exclude | +.4675 | .28 | Excluded |
| OpenAI confirms an IPO before Anthropic. [General praise and criticism](https://x.com/i/status/1996390041158025302) | Exclude | −.400 | .32 | Excluded |
| Same contract. [Ranking in a discussion about cloud-agent software](https://x.com/i/status/2104891647628636588) | Exclude | −.185 | .04 | Excluded |

For the cloud-agent ranking, the original pilot assigned .90 relevance. The parent explicitly asked which system to use to build cloud agents. The signed score from either version can still lean in one direction on an unrelated post, which is why the actual inclusion decision matters. [Original pilot snapshot](https://github.com/maskys/idea-markets/blob/6067d9c/site/snapshot.json)

## Repetition and polarity checks

Two independent, uncached requests for the same incomplete May post produced relevance .47 and .52, crossing the .50 threshold. The request SHA-256 in both cases was `904f3d10d9073a98d83d31e7b1fde6b1e69fdb576f762409302a4ffe5c57e50d`. The saved response for the public table gives .52. A pinned model identifier and identical text do not guarantee identical fresh inference. The recorded probabilities and local caches allow the arithmetic to be reproduced exactly.

A separate synthetic check used the same OpenAI-first IPO contract. An explicit OpenAI-first forecast scored +.875 (`.93` relevance) and an explicit Anthropic-first forecast scored −.7975 (`.93`). A product ranking and a generic comparison of the two companies fell below the relevance floor at .49 and .35. A fabricated report of an already completed IPO had an already-decided score of .93 and was excluded. These checks exercise polarity and abstention separately from choosing posts.

## Independent confirmation for direct forecasts

The default **Direct forecasts** view first applies the broader gate and then requires an author forecast. A second request to the same pinned model receives the native question, YES condition, posting date, post and earlier context. It receives neither the first answers nor the market outcome. Two choices ask whether the author endorses a forecast and whether that forecast gives a defensible YES or NO answer to this contract. Both winning probabilities must reach .70, and the independently selected side must agree with the first direction. A missing confirmation excludes the post. This additional inference is opt-in for the Explorer. [Exact question strings](src/idea_markets/stance/confirmation.py)

The nine contracts/post pairs below were chosen to challenge this distinction. The table reports the independent request before combining the gates. “Forecast” is the probability assigned to the author's own forecast. The full distributions are saved with the diagnostic post IDs. [Recorded responses](fixtures/archive/stance_audit.json)

| Post and tested interpretation | Second-pass position (probability) | Forecast | Combined decision |
| --- | --- | ---: | --- |
| [Democrats pick up Senate seats](https://x.com/i/status/1968416514991693892), tested against a Senate majority | Insufficient (.69) | .98 | Exclude |
| Same post explicitly predicts a Democratic House win | Insufficient (.58) | .98 | Exclude, a missed forecast |
| [An amusing Harris popular-vote scenario](https://x.com/i/status/1822712209480266145) | NO (.70) | .31 | Exclude |
| [Rumor that tomorrow's GPT-5 launch was cancelled](https://x.com/i/status/1945657515863093454), tested against July 31 | Insufficient (.67) | .00 | Exclude |
| [Author expects BTC over $100K by year-end](https://x.com/i/status/1757172939600834760) | YES (.85) | 1.00 | YES |
| [Author expects GPT-5 in September](https://x.com/i/status/1943019146461220896), tested against July | NO (.96) | .95 | NO at the stance gate |
| [Author expects BTC at $350K in 2024](https://x.com/i/status/1798506620458020975), tested against $100K | YES (.91) | .97 | YES |
| [Cloud-agent software ranking](https://x.com/i/status/2104891647628636588), tested against IPO order | NO (.84) | .98 | Exclude at first gate |
| [Unfinished explanation for the absence of GPT-5](https://x.com/i/status/1927315671857180831) | Insufficient (.90) | .06 | Exclude at first gate as primary evidence |

The second request alone agreed on seven of nine cases. Requiring both gates agreed on eight. These challenge posts informed the decision to offer the direct-forecast view. Fresh inference can vary and these counts do not estimate held-out accuracy.

A remaining attribution problem appears in a July 24 post about an early August GPT-5 launch. Its root text reads like a statement and ends with a short link. Seventeen seconds later the author attached a self-reply naming *The Verge*. Both records had empty expanded-URL and media arrays in the local export. A classifier limited to the root and earlier context could not see that later source attribution. The default can therefore include a news relay as an independent forecast. [Root post](https://x.com/i/status/1948473077555495248) · [Later source attribution](https://x.com/i/status/1948473148539871373)

## Price records and attributed odds

For a record-price contract with an explicit per-coin strike in the venue rules, first-pass guidance now explains that a higher price target over the same period can imply crossing the lower strike. A seven-post development probe compared per-coin targets with vault holdings, collateral, and token supply. The three controls stayed below 0.07 relevance under the changed guidance. The live Explorer reran all 47 Ethereum candidates with normal context hydration. A February 2024 post forecast $8,000 in 2024. The final row scored 0.71 relevance, 0.75 for YES and 0.97 for the author's forecast. The separate odds-attribution classifier flagged it despite the 50–50 figure referring to a portfolio allocation. It can be inspected under possible market echoes. Of the other Ethereum posts, three contributed in the broader view. This example demonstrates that scoring and downstream eligibility can each obscure a usable forecast. [Ethereum post](https://x.com/i/status/1762477774864797798) · [Cross-claim audit](RETRIEVAL_AUDIT.md#coverage-across-35-resolved-questions)

## Final Explorer replay

Across the 35 claims, 2,222 post/claim pairs have first-pass scores, and 206 of them have second-pass confirmations. The final public-facing arithmetic was compared with the Python checkpoints for both direct and broader evidence using the JS aggregation function embedded in the generated HTML. All 171 checkpoints matched on the stored probabilities and post/author counts at the displayed precision. The headline direct view uses 30 contributing pairs across nine claims. The other 26 fall back to .50. The broader view has 14 silent headlines. The preceding 1,947-pair revision was verified against all 1,947 saved first-pass responses and 171 confirmations. The expanded build was checked against all 171 checkpoints, the 2,222 public post-body hashes and all 30 direct headline review records.

The truncation diagnostic removed one synthetic future row and reproduced the same serialized signal. On the three wording-inversion cases, maximum absolute direction sum was .085, above the .05 tolerance. A second case warrants caution along with the GPT-5 source attribution: Jev accepted a Trump-election post whose statement about winning decisively explicitly depended on past behavior having been different. [Counterfactual post](https://x.com/i/status/1797351113387094237)

## Reproduce

Read and validate the nine original response distributions and recalculate their directions and inclusion decisions locally:

```sh
uv run --locked python scripts/audit_stance.py
uv run --locked python scripts/audit_stance.py --confirmations
```

For new inference, set the documented ClickHouse connection and `TYPESAFE_API_KEY` in the environment. The live path reads the nine IDs from the local export, resolves earlier parent and quote text, and checks that the physical export stayed fixed during the audit. This command uses an explicitly named local cache and sends one request per uncached pair:

```sh
uv run --locked python scripts/audit_stance.py --live --cache outputs/independent-stance-check
```

The reference responses are from the local export with parts digest `6c4e3e662ed947595ce4a47eeff15b94085831f48af7af82477acaaf373df9cf`. The recorded response file's SHA-256 is `5d2e131412f3082d83d5c4929afdbe56fe6ebe55702f08714544a48f95276b84`. Source posts remain in the public archive, and each table row links to the underlying post. [Original retrieval audit](RETRIEVAL_AUDIT.md)

## How the TypeSafe guidance applies here

TypeSafe describes Jev as a decision model. The application supplies the evidence and the options. Each question sees the same state and is evaluated independently. We therefore supply the post date, earlier context, the named YES side and the reviewed contract condition when available. The arithmetic, source cutoff, quote alignment and duplicate handling run in code. A second request asks separately about the speaker and whether their statement implies the contract side. Both requests use the same model, so they can share a mistake. [Building with System One](https://docs.typesafe.ai/concepts/how-to-build-with-system-one) · [Request state](https://docs.typesafe.ai/concepts/state) · [Jev 1.14 release notes](https://typesafe.ai/blog/jev-1-14)

A Choice option probability describes the model's interpretation of the supplied text. It does not estimate the chance of the market settling YES. Choice confidence is itself derived from the option distribution. The affirmative and negative stance questions use ordered Score distributions, and the relevance question uses a Noul. The Explorer uses the selected **option probabilities** for its 0.70 speaker and position cutoffs. TypeSafe advises validating thresholds on the application's own data. [Confidence](https://docs.typesafe.ai/confidence) · [Routing by confidence](https://docs.typesafe.ai/patterns/confidence-routing) · [Structured rubrics](https://docs.typesafe.ai/primitives/advanced)

In the earlier 1,828-pair run, I tested a higher cutoff on all 16 posts that contributed to the default headline estimates. A separate AI reviewer identified eight as author forecasts under the exact-contract definition. Requiring 0.80 on both confirmation questions would retain three reviewed forecasts among eight posts. At 0.90 it would retain three among five. This is a sensitivity check on the accepted posts. It leaves recall and calibration across the larger corpus unmeasured. The published comparison keeps its original 0.70 rule and shows the case-level review alongside the score. [All 16 review decisions](fixtures/archive/headline_review.json)
