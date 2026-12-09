# Search coverage for major elections

This report records the election **search** experiment and its original scoring results. The [follow-up audit of all eleven Biden calls](BIDEN_EXCLUSIONS.md) traces the eight exclusions and reports the revised estimate.

The 70-question study includes Joe Biden’s **2024 Democratic presidential nomination** and Donald Trump’s **2024 US general-election victory** as separate contracts. It also includes Kamala Harris winning the national popular vote. Biden winning the general election and Biden withdrawing are outside this roster. A forecast that Biden will withdraw can inform his nomination contract if the author is talking about that candidacy and the deadline. A prediction that he will lose to Trump concerns a different event.

The previous search selected 12 posts for the nomination. The added election search preserved those 12 and selected 53 more, including explicit pre-cutoff predictions. Across all 70 questions, the contest-specific search retained all 5,872 earlier candidates and added 331. The final, directional-only overflow added 82 more, for 6,285 total. Every previous post retained the same source text, rank, context, exposure flag and copy lineage.

## Why the Biden search missed direct forecasts

The generic title parser made **Joe** the required subject. It put “nomination” in a vocabulary group that also contained “Fed chair,” “Fed chairman,” “Federal Reserve chair,” “Powell successor” and “nominate.” The lexical search required both groups. It found only four originals. The search also returned 86 locally available semantic neighbors over all windows. A semantic neighbor without the word “Joe” failed the local subject check. Two genuine calls ranked third and ninth in the semantic search for their window and were still dropped.

The search began January 13, 2024 at 01:31 UTC and ended July 14 at 23:00 UTC. The headline market checkpoint followed an hour later. That timing excludes the public withdrawal later in July. Exact original-post counts for the eligible window were 1,330,774 total, 4,617 with Biden's surname, and 386 containing both the surname and independent nomination, replacement, ticket, step-aside or withdrawal language. Those 386 came from 110 accounts. The original selection overlapped five of those posts, and the election search raised the overlap to 45. This spelling check also catches unrelated references such as judges Biden nominated or the withdrawal from Afghanistan.

The contest-specific query matched 484 originals before limits. There were 475 new ranked candidates after local eligibility, hydration and removal of earlier selections across the windows. Of these, 63 matched the directional wording check. The time-bin allowances admitted 53 posts total, including 20 with that wording. The other 43 directional-looking posts remained outside the sample. A directional phrasing match can describe an attributed quote, a poll, advocacy or a different outcome.

| Previously missed post | V2 semantic rank | V3 lexical rank | V3 rank among 175 new candidates | Directional rank among 27 | Final slot among 8 |
|---|---:|---:|---:|---:|---:|
| July 3. The author expects Biden to remain the nominee and explains the mechanics of replacing him. [Post](https://x.com/i/status/1808539571346681874) | 3 | 73 | 2 | 1 | 1 |
| July 9. The author expects Biden to be the nominee absent another disastrous public moment. [Post](https://x.com/i/status/1810718064050049457) | 9 | 77 | 6 | 2 | 2 |
| July 12. The author says Biden will stay in the race and expects to make money from that view. [Post](https://x.com/i/status/1811570051813671010) | — | 13 | 22 | 6 | 6 |

All three posts are in the July 2–14 search window. The original lexical query had zero matches in that window. Only one of its 24 returned semantic neighbors survived the old gate. The election predicate matched 176 originals and the final blended ranking contained 175 new eligible rows. Eligibility to contribute to the forecast is determined separately by the stance, context and market-exposure checks.

## How the added search works

The rule and allocation were fixed before scoring the new candidates. The opening title must describe a presidential nomination, a national office, a popular-vote winner, legislative control, a party winning the most seats, a mayoral race or a chamber speakership. It extracts the named candidate, surname, party, city or chamber and chooses event vocabulary for that contest. This distinguishes “Biden will be the nominee” from “Biden will beat Trump.” An election appearing as the deadline for a criminal conviction, product launch or policy decision does not trigger the search.

For each already scheduled time bin, search the same local archive and reuse the neutral semantic question. Require both a subject and an event term in the post body. Rank by the existing reciprocal-rank-fusion score and remove every previously selected ID. Reserve three-quarters of each bin's slots, rounded up, for nearby subject and predictive wording, then fill remaining slots from the ranked pool. The additional budget is at most one-third of the registered 192-post budget, with no more than eight posts per bin. Unused slots expire. Neither later posts nor the market outcome enter this allocation.

## Cross-question results

Thirteen of the 70 titles qualified. Ten gained candidates. The remaining 57 were outside the election rule and kept identical candidate arrays. These include Trump’s criminal conviction, a Trump coin launch, a Federal Reserve appointment, TikTok restrictions, Ethereum ETF approval and every annual temperature question. Counts below sum non-overlapping windows for each claim. Semantic IDs can also appear among lexical matches. The new ranked count is measured after removing V2 candidate IDs and applying the local subject/event checks.

| Contract | Previous → current selected | Previous primary lexical matches | Election lexical matches | Returned semantic IDs | New ranked pool |
|---|---:|---:|---:|---:|---:|
| NYC mayoral party | 14 → 68 | 14 | 352 | 67 | 307 |
| Romanian prime minister | 0 → 0 | 0 | 0 | 2 | 0 |
| Jim Jordan for House speaker | 6 → 14 | 3 | 10 | 9 | 8 |
| Lai for president of Taiwan | 8 → 18 | 6 | 16 | 36 | 10 |
| Likud most seats | 10 → 13 | 10 | 10 | 5 | 3 |
| Trump general-election victory | 390 → 454 | 1,579 | 2,821 | 75 | 359 |
| Biden Democratic nomination | 12 → 65 | 4 | 484 | 86 | 475 |
| Harris national popular vote | 109 → 109 | 46 | 6 | 109 | 0 |
| Serbian Student List most seats | 0 → 0 | 0 | 0 | 1 | 0 |
| Poilievre for Canadian prime minister | 7 → 8 | 7 | 1 | 20 | 1 |
| Democratic Senate control | 377 → 441 | 833 | 963 | 44 | 340 |
| Democratic House control | 371 → 435 | 667 | 1,599 | 62 | 501 |
| Bolsonaro general-election victory | 7 → 17 | 6 | 16 | 65 | 10 |

The independent counts below use a separate, broad surname or chamber spelling plus contest vocabulary. They include commentary, historical references and other topics. For example, “House” can refer to the White House. Each comparison uses that claim's own native listing start and final embargo, with a separate 30-day window immediately before and after. The outside windows were examined only for diagnosis and never used for the forecast. They can include already known outcomes.

| Independent probe | Subject mentions in window | Subject and event in window (authors) | Previous 30 days | Following 30 days |
|---|---:|---:|---:|---:|
| Biden plus nomination, ticket, withdrawal or replacement language | 4,617 | 386 (110) | 11 | 205 |
| Trump plus election, winning, losing, presidency or White House language | 11,697 | 3,080 (417) | 137 | 1,126 |
| Senate plus party or control language | 2,697 | 817 (220) | 33 | 449 |
| House plus party or control language | 20,874 | 892 (381) | 37 | 230 |
| Lai or Ching-te plus Taiwan or election language | 52 | 25 (2) | 0 | 4 |
| Poilievre plus Canadian office or election language | 18 | 3 (3) | 0 | 5 |
| Harris or Kamala plus national or popular vote | 4,552 | 15 (14) | 0 | 9 |

### What does a larger allowance buy?

In a separate depth check, we doubled each scheduled election allowance and kept the search predicates, neutral semantic queries and fetched pools unchanged. Biden’s 53 additions became 98, Trump’s 64 became 128, and Taiwan’s 10 stayed at 10. The extra 45 Biden posts included an author expecting Biden and Harris to hold out long enough for his nomination, another dismissing the prospect of replacement, and another expecting Biden to refuse to step aside. They also included judicial nominees, tariff replacement and Afghanistan withdrawal. [Nomination mechanics](https://x.com/i/status/1806714176879947828) · [Replacement forecast](https://x.com/i/status/1807846020002525453) · [Refusal to step aside](https://x.com/i/status/1812142785887420482)

A real miss persists even at ordinary capacity. A June post says the author doubts that Biden will drop out to make way for a stronger candidate, while allowing that he might leave on health grounds. It ranked 96th of 162 new candidates and 25th of 26 directional matches in its window. That distinction illustrates why neither a low final forecast count nor a full sample proves archive silence. [June withdrawal discussion](https://x.com/i/status/1806931793066508697)

The source-level search operates on public original posts in the local snapshot. It does not cover authors absent from the archive, deleted or missing posts, unnamed replies, speculation expressed solely through media, or the full range of non-English wording. “Lai” and “Jordan” can denote other people. Compound race names and prospective phrasing can still be missed. The scorer, manual review and diagnostic numerator each answer a different question.

### Directional-only overflow

We also tested extra capacity only when a bin's directional matches outnumbered its reserved directional slots. This preserves every version 3 row and selects the next highest-ranked directional rows, up to the same bin cap once more. It draws from the same hydrated post pool with the same timestamps. There is no second round of general topical backfill.

Across the 70 questions this admitted 82 further posts and retained every field of all 6,203 previous candidates. Biden nomination gained 17 instead of the unrestricted depth test's 45. Trump general election gained 28 instead of 64. House and Senate control gained 21 and 16. The other 66 candidate arrays stayed identical. With the same contest-specific stance checks, the paired scorer gained three direct headline contributions and nine broader contributions, with no prior contributing IDs lost. Two newly counted direct calls clearly concern their contests, a Trump loss and Democratic control of the US House. The third refers to a Senate majority but leaves the jurisdiction ambiguous. The model counted it, so the final figure of 65 direct headline contributions across 70 questions includes that ambiguity. The broader policy counted 302 headline contributions. Biden gained no further direct contribution from these 17 overflow posts. [Trump general election](https://x.com/i/status/1835858203667829173) · [House control](https://x.com/i/status/2105308290616029581) · [Senate jurisdiction ambiguity](https://x.com/i/status/2084338068606136568)

## Reproduction

The production cohort manifest enables both the contest search and directional-only overflow by default. Use `--no-directional-overflow` to reproduce the version 3 allowance. Use `--no-election-candidates` to rerun the version 2 search, or to preserve an earlier search profile alongside its other switches. The following commands replay the frozen candidate sources, count the independent spelling probes and reproduce the capacity sensitivities.

```sh
python scripts/replay_supplemental.py --version 3 --v2-dir outputs/supplemental-v2 \
  --output-dir outputs/popular-all
python scripts/audit_election_recall.py --input outputs/popular-all
python scripts/replay_supplemental.py --version 3 --double-depth \
  --v2-dir outputs/supplemental-v2 --output-dir outputs/popular-depth-audit \
  --claim polymarket:253697 --claim polymarket:253591 --claim manifold:sVkaxYqTmQOG70ZewGW4
python scripts/replay_supplemental.py --version 4 --v3-dir outputs/popular-all \
  --output-dir outputs/popular-directional
```

Per-claim results record the opening-title query, cutoff, archive snapshot digest, lexical-match counts, semantic-return counts, new ranked count, directional count, actual budget and newly selected post IDs by time bin. The source archive is frozen at digest `6c4e3e662ed947595ce4a47eeff15b94085831f48af7af82477acaaf373df9cf`.

## How much Biden discussion was there?

An independent search including the handle spelling JoeBiden found **34,327 original posts** across the frozen archive and **8,599 during 2024**. Of these, **4,798 by 459 accounts** fell inside the contract's search window. Adding broad terms for nomination, delegates, replacement, withdrawal and the ticket reduced that to **462 posts by 128 accounts**. These are distinct expressions from the surname-only check above. Both counts and their exact expressions are available on the claim page and in the source data. They measure this archive, not total activity on X. [Counts, expressions and date ranges](fixtures/archive/popular_subject_counts.json) · [Rerun the independent check](scripts/audit_subject_denominators.py)

The final contest query found 484 lexical matches by cutoff. Seventy-five of those posts reached scoring, and other search routes brought the total to 82. Three direct forecasts from two authors contributed at the July 15 headline. All three expected Biden to become the nominee. After weighting and the prior, the archive implied **60.23% YES**; the market implied **61.5% YES**. The contract ultimately resolved NO. Recovering these forecasts improves measurement even though the authors were wrong. [Explore the Biden nomination](https://maskys.github.io/idea-markets/?claim=polymarket%3A253697#claim-detail)

The independent reader assessed all 70 new Biden candidates. Among the first 53, six explicitly forecast the nomination and two predicted Biden would stay in the race. Among the last 17, three more expressed a YES position. The estimator used three explicit calls. One additional post quoted a market and was excluded under the default market-echo policy, and an independent search found a July 10 position outside the final selection. The Explorer's **Reviewed forecasts outside estimate** filter exposes the scored misses. Counts for how many tweets were written, retrieved, judged relevant and finally given weight answer different questions. [Primary blind census](fixtures/archive/popular_quality_review.json) · [Overflow census and missed example](fixtures/archive/popular_overflow_review.json)
