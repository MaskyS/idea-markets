# How the 70 questions were selected

The Explorer keeps its original 35 questions and adds 35 independently selected questions. Each tranche has five questions in each of the same seven study domains. The new anchors comprise 18 Manifold, 13 Polymarket and four Kalshi contracts. Their seven-day checkpoints fall in 2023 (six), 2024 (16), 2025 (ten) and 2026 (three). All 35 checkpoints predate the pinned stance model's release. This expansion increases event coverage. It cannot establish out-of-sample model performance after release.

## Selection before archive retrieval

The ordered 49 nominations and 14 reserve slots were fixed on December 8, 2026, at 18:38 UTC, before retrieving any archive posts for the new tranche. The venue search pooled 667 eligible Polymarket listings, 55 Kalshi listings and 31 Manifold flagship listings, plus up to twelve resolved binary results for each of 71 topical Manifold searches. Search feeds are bounded and popularity-ranked. Within them we deliberately selected different event families. This is a purposive sample, not an estimate of the distribution of all prediction markets. The manifest records the searched topics, domain assignment, family, stable venue ID and nomination order. [Selection manifest](src/idea_markets/cohorts/reference.json)

We required a decisive binary settlement within the archive horizon, at least four observed prices, early uncertain trading, and more than seven days between the observed start and the registered price endpoint. The direction of settlement, the presence of a comparison venue, the number of archive posts and the relative forecast errors had no role in selection. All 35 first-choice listings passed. The other 14 nominations were reserves. Examples of the family distinction include an ETF approval alongside a stablecoin market-cap crossover, and a lunar landing alongside an international public-health declaration. [Anchor status, timestamps and source hashes](src/idea_markets/cohorts/selection-audit.json)

The original venue records and price curves are preserved in a checksummed, venue-only file. All 35 reconstructed anchors and counterpart legs matched the original local replay. A normal expansion run checks the reference checksum and IDs, and verifies the selected new contracts against their reviewed native rules. The registered calculation of the endpoint and seven-day checkpoint applies to both tranches. [Frozen reference records](src/idea_markets/cohorts/reference-curves.json.gz)

## Rules and comparison venues

The expansion uses reviewed statements of the prospective YES conditions. Each includes a native market API URL and rules hash. Later settlement commentary, the market creator's investment views and undated AI-generated clarifications were not passed to the stance model as contract terms. For example, the US mpox contract specifies clade I, and the Baltimore port contract requires operations to resume. A creator changed a SWE-bench contract to use the Verified benchmark without recording a reliable effective time. Its curve and archive evidence remain available as diagnostics. All of its checkpoints are excluded from forecast-error comparisons, leaving 69 eligible questions across both tranches. [Reviewed terms and limitations](src/idea_markets/cohorts/conditions.json)

The cross-venue search screened 107 candidate pairs from three venue-specific searches. Initial screening used native question titles and approved anchor terms. We then compared full native rules for plausible or ambiguous candidates, transcribed prospective conditions, and verified ten pairs with the pinned matching model. We used the stricter of the human-readable terms check and model grade, and required overlapping observed prices. Six of the 35 new anchors have a displayed counterpart. The other 29 have only their anchor in this bounded comparison. A verified absence of a counterpart on the whole internet is not implied. [Search and refusal log](src/idea_markets/cohorts/selection-audit.json) · [Per-pair scope](src/idea_markets/cohorts/reviewed-pairs.json) · [Recorded matching responses](src/idea_markets/cohorts/pair-responses.json)

| Expansion comparison | Grade | Contractual distinction |
| --- | --- | --- |
| Lai Ching-te in the Taiwan presidential election | Exact | Same candidate and January 13, 2024 election. Polymarket also specifies a neutral payout if the result stays unknown. |
| Sora public release in 2024 | Shifted | Shared New Year boundary. Different wording about renamed or similar models. |
| Democratic NYC mayor | Shifted | Election victory versus a party representative being sworn in. |
| Trump felony conviction | Shifted | Polymarket expressly excludes convictions before its March 22 start. |
| Biden Democratic nomination | Shifted | The venues treat post-nomination withdrawal differently. |
| Supreme Court unanimity in the Trump immunity case | Shifted | Signing the majority opinion versus a unanimous verdict by a fixed date, with a remand resolving NO on Polymarket. |

As an example of a refusal, two recession questions differ on eligible GDP quarters and the estimate vintage. Both fell below the matching probability threshold after review of those terms. The five displayed shifted contracts are separate contextual price lines. Only the exact Taiwan pair adds a venue to the new tranche's same-event price consensus.

## Reproduce or extend

Run these commands from the project root.

```sh
uv run idea-markets build-cohort --out outputs
uv run idea-markets build-explorer --cohort-manifest src/idea_markets/cohorts/reference.json --out outputs/expanded-explorer
```

The first command verifies the frozen reference, hydrates the expansion's official public venue records and prices, replays recorded matching judgments and writes the 35 new checkpoint-ready bundles to `outputs/expanded-bundles.pkl`. It does not query the archive or call the stance model. The second command builds both tranches with adaptive retrieval. Add `--fixed-budget` for the matched fixed-budget run. The historical `build-explorer` command without a manifest retains its original fixed-budget default.

For a separate draw, pass another JSON manifest to `build-cohort --manifest` or `build-explorer --cohort-manifest`. Supply `domains`, `default_per_domain`, and an ordered `nominations` list. Each nomination contains `id` (for example `polymarket:<native-id>`), `domain` and a distinct `family`. Preserve the reference and its artifact to retain the historical baseline, or omit both for an independent set. An independently reviewed list of cross-venue candidates can be supplied in `counterpart_file`; a matching-model API key is needed for new comparisons without recorded responses. Leave the pinned audit and response files out of a new draw, then save the resulting audit alongside its manifest. Increasing `--per-domain` uses the supplied reserves. Adding more distinct nominations extends beyond this one draw without a code change. There is no 70-question CLI ceiling.

Source records come directly from the venue APIs. [Polymarket market endpoint](https://docs.polymarket.com/api-reference/markets/get-market-by-id) · [Kalshi market endpoint](https://docs.kalshi.com/api-reference/market/get-market) · [Manifold API](https://docs.manifold.markets/api)

## Exploratory test of searching for the named subject

The independent search experiment changes only candidate retrieval. It uses the same dated market, archive cutoff, pinned stance requests, secondary forecast confirmation, author weighting, and checkpoints. Its nine triggered expansion questions had 89 exact-name matches among 806 registered candidates and 795 among 795 experimental candidates. Searches for names such as Sora and Vision Pro retrieved substantially more posts mentioning the product. Only Gemini 3 gained a direct forecast. On September 6, 2025 the author expected Gemini 3 in roughly six weeks, inside the January 1 deadline. The model classified YES and an independent, blinded reading agreed. Public launch was implied, not explicit. The headline estimate moved from 50.0% to 51.4%. No direct post was lost at any named checkpoint. [Original Gemini post](https://x.com/i/status/1964132803345600582) · [Per-claim scoring and independent review](fixtures/archive/experimental_subject_scores.json)

Broader headline evidence changed from five to twelve contributors across the nine questions, with eleven added and four removed. Those records include observations. Three unchanged controls reproduced every direct and broader contributor ID and direct-forecast probability at every checkpoint. This experiment was explored after seeing retrieval limitations and is separate from the registered 70-question comparison.

To reproduce the scoring, save the expansion selections during the Explorer build and use the same scoring cache. The scoring command accepts a snapshot containing a `claims` array or a directory of per-claim results.

```sh
uv run idea-markets build-explorer --cohort-manifest src/idea_markets/cohorts/reference.json --no-election-candidates --no-election-contest --no-supplemental-subjects --no-clause-grounding --save-selections --out outputs/expanded-explorer
uv run python scripts/audit_title_subjects.py --bundles outputs/expanded-explorer/expanded-bundles.pkl --baseline-dir outputs/expanded-explorer/selections/expansion --output-dir outputs/subject-experiment --semantic-cache outputs/expanded-explorer/semantic_cache
git show be25aa6:site/snapshot.json > outputs/registered-adaptive.json
uv run python scripts/score_title_subjects.py --selection outputs/subject-experiment --registered-selections outputs/expanded-explorer/selections/expansion --registered-claims outputs/registered-adaptive.json --output outputs/subject-scores --cache outputs/expanded-explorer/jev_cache
```

The SHA-256 of the original filed selection was `a24480aaf16609b773183f745c889a485102597c22d446733643c398e05b2a90`. Four later-added manifest fields point to the frozen reference artifact, reviewed pairs, recorded verifier responses and selection audit. The `nomination_sha256` helper reconstructs the original checksum using only the filed selection fields.
