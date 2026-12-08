# Does the search generalize to new questions?

Thirty-five questions from seven domains were registered before searching the archive. The locked search selected 1,759 claim/post pairs with the fixed budget and 2,421 with the adaptive budget. Nine questions gained posts. The other 26 kept their original count, including six with no candidates. Selected posts came from lexical search alone in 1,998 pairs, semantic search alone in 386, and both in 37. The unrestricted lexical predicates matched 5,344 claim/post pairs before ranking and sampling.

**A larger sample helps when suitable posts already rank for the question. It cannot recover a subject the query fails to recognize.** For the WHO emergency question, the entire search returned only six posts. It required “declare” and “public” but did not require a mention of H5N1 or WHO. All five time-spread posts inspected were about other topics, including school policy and the BBC. For the Llama leaderboard question, the adaptive sample grew from 192 to 442, but the lexical gate required “open” and “source.” Only 18 of the 442 selected posts named the model family or model size in the independent spelling check below.

## Independent subject counts

These read-only counts use original posts in each contract’s registered search window, through the same one-hour embargo. The first two quantitative columns count all originals matching the independent spelling check and the original production lexical predicate. Their intersection shows whether the predicate admitted named posts before the ranking or sampling limits took effect. An independently named post may discuss another sense of a name, another model version or another event. None of these counts measure forecast recall.

| Question | Independent spelling check | Named posts (accounts) | All lexical matches | Named among lexical | Named among all adaptive selections |
|---|---|---:|---:|---:|---:|
| Sora public availability | Sora | 284 (123) | 107 | 5 | 13 / 125 |
| Llama 3 on the LMSYS leaderboard | Llama 3 or the 400B / 405B designation | 513 (134) | 1,750 | 23 | 18 / 442 |
| Starship Flight 7 booster catch | Starship, Super Heavy or chopsticks | 66 (45) | 0 | 0 | 0 / 0 |
| WHO emergency for avian influenza | H5N1, bird flu, avian influenza or avian flu | 39 (24) | 6 | 0 | 0 / 6 |
| US mpox case | mpox, m-pox, monkeypox or spaced forms | 21 (13) | 0 | 0 | 0 / 0 |
| Bank of Japan negative rates | Bank of Japan or BOJ | 65 (22) | 84 | 2 | 2 / 84 |
| Gemini 3 launch | Gemini, any version | 1,572 (355) | 134 | 17 | 21 / 127 |

Starship’s lexical search required “chopsticks” and “catch.” Three locally hydrated semantic neighbors came back across the windows, but none passed the local subject check. Omitted source posts included discussion of a possible shutdown delaying **Flight 7** and footage of a previous booster catch. The first concerns the flight schedule and the second concerns an earlier flight. Neither predicts a catch on Flight 7. [Flight 7 discussion](https://x.com/i/status/1869626962492432591) · [Previous booster catch](https://x.com/i/status/1860464004185153797)

The Sora search required OpenAI plus language associated with service availability. An omitted post discusses the commercial implications *if* OpenAI publicly releases Sora in 2025. The US mpox search missed a post explicitly discussing a CDC reporting trend for a US strain. Both are candidates for reading, and their conditional or retrospective language matters when judging forecasts. [Conditional Sora discussion](https://x.com/i/status/1798833787805265969) · [US mpox reporting](https://x.com/i/status/1828153023761113591)

The other zero-selection questions covered Sorin Grindeanu, the Chandrayaan-3 lander, US measles and the Port of Baltimore. Independent searches found zero originals using the surname Grindeanu, one using Chandrayaan, Chandrayan, Vikram lander or ISRO, ten using measles, and eight using Baltimore or Key Bridge. This puts complete local scarcity of the tested surname alongside examples where the original search clearly missed subject mentions.

## Rank and time spot-check

The volume bands were declared before seeing search results. Within each band, sort questions by adaptive candidate count and question ID. Inspect the minimum, first quartile, median, third quartile and maximum, taking the nearest index with ties rounded to even. For each question divide its candidates chronologically into up to five similarly sized groups. Read the highest reciprocal-rank-fusion post in each group, breaking ties by post ID, with its available attributed parent or quote.

The four labels distinguish discussion of the question's event or measure, related discussion of the person or subject, off-topic text, and unresolved context. Discussing an event need not express a forecast. The sampling favors high-ranked posts, so the fractions describe these examples only.

| Adaptive selections per question | Questions in band | Questions checked | Posts read | Event or measure | Related | Off-topic | Unresolved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 6 | 5 | 0 | — | — | — | — |
| 1–24 | 14 | 5 | 22 | 5 | 8 | 8 | 1 |
| 25–96 | 7 | 5 | 25 | 8 | 13 | 4 | 0 |
| 97 or more | 8 | 5 | 25 | 4 | 20 | 1 | 0 |

| Volume | Question | Lexical matches | Fixed → adaptive | Sample event/measure, adjacent, off, unresolved | Examples |
|---|---|---:|---:|---|---|
|0|Will Sorin Grindeanu be the next Prime Minister of Romania?|0|0 → 0|—|No post selected.|
|0|Will the Chandrayaan-3 lunar lander successfully land on the moon?|0|0 → 0|—|No post selected.|
|0|Will there be at least 1,000 measles cases in the U.S. by February 28, 2026?|0|0 → 0|—|No post selected.|
|0|Confirmed case of monkeypox in US by Aug 31?|0|0 → 0|—|No post selected.|
|0|Chopsticks catch SpaceX's 7th Starship Super Heavy?|0|0 → 0|—|No post selected.|
|1-24|Will the "Nintendo Switch 2" be revealed in January?|1|2 → 2|0 / 1 / 1 / 0|One discusses a rumor about a product called Nintendo 2. The other asks about a Switch username, with no launch timing.|
|1-24|Will the WHO declare a Public Health Emergency of International Concern for H5N1 influenza before 2024?|6|6 → 6|0 / 0 / 5 / 0|All five use words such as declare/public without addressing H5N1 or a WHO emergency.|
|1-24|Will Joe Biden win the 2024 Democratic Presidential Nomination?|4|12 → 12|2 / 3 / 0 / 0|A primary-counterfactual post and a delegate count concern the nomination. Other posts concern campaign promotion, historical failures or the general election.|
|1-24|Will Satoshi move any Bitcoin in 2025?|10|17 → 17|0 / 3 / 2 / 0|Satoshi's wallet is mentioned, but no sampled row identifies a forthcoming move by Satoshi. One 'satoshi' is the Bitcoin denomination.|
|1-24|Will Sweden join NATO before 2024?|5|19 → 19|3 / 1 / 0 / 1|Three discuss Sweden’s application or desire to join. One unexplained reply and one historical comparison concern Sweden more broadly.|
|25-96|Will there be a recession by the end of 2024? (Starts)|5|28 → 28|3 / 2 / 0 / 0|Several discuss a prospective recession or argue it will not happen. Others revisit 2022 or assert the current economy is already in recession.|
|25-96|Ethereum ETF approved by May 31?|30|36 → 36|2 / 3 / 0 / 0|Two address prospects of an ETH ETF or its approval. Other posts discuss the ETF narrative, imagined shares or effects on inflows.|
|25-96|SBF convicted of a felony before 2026|1|48 → 52|1 / 4 / 0 / 0|One discusses evidence adequate to convict SBF. The others concern the person, jail, or bail.|
|25-96|Will the Bank of Japan have a negative interest rate again before the end of 2025?|84|84 → 84|0 / 1 / 4 / 0|Posts concern US corporate financing, Swiss rates, a personal loan, Japanese housing and general monetary economics. The required terms permit other countries and ordinary banks.|
|25-96|Will Bluesky have 50 million users by September 2025? (~triple what it is mid-November)|7|94 → 95|2 / 3 / 0 / 0|Two discuss Bluesky user counts, including a reported 35 million. Others discuss a dataset of posts, starter packs or inviting a user.|
|97+|Will the EU AI Act enter into force by end of 2024?|104|105 → 105|1 / 4 / 0 / 0|The final draft approval is legislative progress. Other items concern lobbying, the broader EU AI environment, a conformity clause, or a copy of the text.|
|97+|Will Google release Gemini 3.0 before Jan 2026? (Before Jan 1, 2026)|134|114 → 127|2 / 2 / 1 / 0|Two name Gemini 3 and its prospective release or successor schedule. One discusses current Gemini performance and one the Google Gemini app clock. Jules is another product.|
|97+|Will Trump launch a coin before the election?|253|185 → 226|0 / 5 / 0 / 0|All concern Trump, campaign/election dynamics or 9/11. None discusses coin issuance.|
|97+|Will Donald Trump be convicted of a felony before the 2024 presidential election? [ACX 2024]|386|192 → 268|1 / 4 / 0 / 0|One reports on the specific Manhattan criminal trial. Others cover elections, campaign allegations or civil suits.|
|97+|Will the 400B+ open source Llama 3 model rank higher than GPT-4-Turbo-2024-04-09 on the lmsys leaderboard?|1750|192 → 442|0 / 5 / 0 / 0|One compares 405B Llama against another GPT version on unspecified metrics. The other posts discuss smaller models, open-source evaluation or frontier-model parity. Even the closest does not identify the specified LMSYS comparison.|

## Sample membership

- manifold:5PEOQNELLQ  ·  [1877275021367710165](https://x.com/i/status/1877275021367710165), [1877945733879312491](https://x.com/i/status/1877945733879312491)
- manifold:RCAEDNsfXnFaez4lTu2K  ·  [1625106309778489345](https://x.com/i/status/1625106309778489345), [1659563690511962112](https://x.com/i/status/1659563690511962112), [1660741804008919071](https://x.com/i/status/1660741804008919071), [1693064529280705005](https://x.com/i/status/1693064529280705005), [1708938715131678801](https://x.com/i/status/1708938715131678801)
- polymarket:253697  ·  [1749281594811261072](https://x.com/i/status/1749281594811261072), [1765853511584022778](https://x.com/i/status/1765853511584022778), [1767692685366972683](https://x.com/i/status/1767692685366972683), [1806515488144646282](https://x.com/i/status/1806515488144646282), [1806518526234022062](https://x.com/i/status/1806518526234022062)
- polymarket:563368  ·  [1949228881057124365](https://x.com/i/status/1949228881057124365), [1958809637496787311](https://x.com/i/status/1958809637496787311), [1968322429153120277](https://x.com/i/status/1968322429153120277), [1975149696713891848](https://x.com/i/status/1975149696713891848), [1977799391101555071](https://x.com/i/status/1977799391101555071)
- manifold:QKFpHGWpxEpnIo87Nr94  ·  [1503458596528525314](https://x.com/i/status/1503458596528525314), [1514564809680986116](https://x.com/i/status/1514564809680986116), [1528722323347587072](https://x.com/i/status/1528722323347587072), [1597745733352198144](https://x.com/i/status/1597745733352198144), [1666904670286012429](https://x.com/i/status/1666904670286012429)
- kalshi:RECSSNBER-24  ·  [1687128234234646529](https://x.com/i/status/1687128234234646529), [1733173866816815558](https://x.com/i/status/1733173866816815558), [1778234568341922036](https://x.com/i/status/1778234568341922036), [1797803002335826306](https://x.com/i/status/1797803002335826306), [1831914021974634520](https://x.com/i/status/1831914021974634520)
- polymarket:253750  ·  [1745200072365637830](https://x.com/i/status/1745200072365637830), [1758273265313747028](https://x.com/i/status/1758273265313747028), [1760392860258460086](https://x.com/i/status/1760392860258460086), [1769840962161819704](https://x.com/i/status/1769840962161819704), [1783446484366622875](https://x.com/i/status/1783446484366622875)
- manifold:dRdXZtj8UXiXxkoF2rXE  ·  [1584216055546683392](https://x.com/i/status/1584216055546683392), [1591755752896880641](https://x.com/i/status/1591755752896880641), [1602528373145849856](https://x.com/i/status/1602528373145849856), [1602816703183855618](https://x.com/i/status/1602816703183855618), [1615767114182459393](https://x.com/i/status/1615767114182459393)
- manifold:1zZAY0ULZNnlsz8518qF  ·  [1778454369618248004](https://x.com/i/status/1778454369618248004), [1821317791779266871](https://x.com/i/status/1821317791779266871), [1893229242479005753](https://x.com/i/status/1893229242479005753), [1946584176893067610](https://x.com/i/status/1946584176893067610), [1988366956232405193](https://x.com/i/status/1988366956232405193)
- manifold:ls8qqQsN2l  ·  [1860905014627283263](https://x.com/i/status/1860905014627283263), [1861819574259192082](https://x.com/i/status/1861819574259192082), [1882954110590505277](https://x.com/i/status/1882954110590505277), [1895699687564615895](https://x.com/i/status/1895699687564615895), [1924660066902540438](https://x.com/i/status/1924660066902540438)
- manifold:y3zpTJtHyntUiLVpYcOv  ·  [1669012303281356800](https://x.com/i/status/1669012303281356800), [1671351743110877185](https://x.com/i/status/1671351743110877185), [1725495658608472233](https://x.com/i/status/1725495658608472233), [1740407892296212876](https://x.com/i/status/1740407892296212876), [1770059112715289002](https://x.com/i/status/1770059112715289002)
- kalshi:KXGEMINI3-26  ·  [1937531071975031265](https://x.com/i/status/1937531071975031265), [1953855920661839949](https://x.com/i/status/1953855920661839949), [1970948725842551266](https://x.com/i/status/1970948725842551266), [1978690627710714067](https://x.com/i/status/1978690627710714067), [1983205082045771888](https://x.com/i/status/1983205082045771888)
- polymarket:502571  ·  [1806550557336781195](https://x.com/i/status/1806550557336781195), [1814314832092385538](https://x.com/i/status/1814314832092385538), [1817648757649133743](https://x.com/i/status/1817648757649133743), [1833695672685506785](https://x.com/i/status/1833695672685506785), [1836912650900361374](https://x.com/i/status/1836912650900361374)
- manifold:1uOFS8AhZxCHKdmZrwD9  ·  [1743458524108058836](https://x.com/i/status/1743458524108058836), [1752854274391031977](https://x.com/i/status/1752854274391031977), [1762849311807652197](https://x.com/i/status/1762849311807652197), [1779852332169404636](https://x.com/i/status/1779852332169404636), [1790778111828558090](https://x.com/i/status/1790778111828558090)
- manifold:JqmSQBKrTJJ7LkGhIugl  ·  [1696233012202205371](https://x.com/i/status/1696233012202205371), [1741001568416301063](https://x.com/i/status/1741001568416301063), [1752051008736550917](https://x.com/i/status/1752051008736550917), [1787547555229766049](https://x.com/i/status/1787547555229766049), [1815443354735571232](https://x.com/i/status/1815443354735571232)

## Exploratory title-derived subject test

After inspecting the locked results, we tested a separate heuristic to see whether a venue's question could supply a better required subject. The rule uses product names following a type noun such as “model,” versioned proper names, vehicle names following an ordinal, or a mixed letter-and-digit designation following “for.” It normalizes spaces and hyphens in numbered names and accepts a trailing “.0” or its integer form. The earlier lexical concepts still affect rank. The neutral semantic question, checkpoint windows, embargo, adaptive allocation and archive snapshot remain the same. Per-window retrieval limits can differ downstream because previously unused slots carry forward. This is a retrospective test with a separate candidate set.

An independent replay found a substantive benefit for Gemini. A dated reply says Gemini 3 is about six weeks away. Its author expresses a release expectation that the registered search missed. The separate direct-evidence scorer accepted it, moving the last-checkpoint archive probability from 50.0% to 51.4%. For H5N1, two newly located posts discuss the WHO emergency explicitly but quote odds from Metaculus or Polymarket. Their relevance to the question and their eligibility as independent forecasts are distinct judgments. [Gemini timing](https://x.com/i/status/1964132803345600582) · [Metaculus odds](https://x.com/i/status/1622991187287191552) · [Polymarket odds](https://x.com/i/status/1631107778168377347)

Replacing the original gate also discards relevant wording. One Llama post gives a view on LMSYS rankings using “405b” without naming Llama 3. A previously admitted Sora-related post refers to “the big one.” Posts on the Artemis crew’s return use the usual Roman numeral “II.” Spelling normalization in this test covers Arabic digits and punctuation only. [Llama size shorthand](https://x.com/i/status/1815364716417425732) · [Sora context](https://x.com/i/status/1783751819253924231) · [Artemis II reentry concern](https://x.com/i/status/2039747553118622190)

The same rank/time review on the new candidates found one Sora post explicitly asking about release timing, already present in the locked search. Among five Llama posts, one compares the 405B model against GPT‑4o on unspecified benchmarks. None names the specified pair on the LMSYS leaderboard. One of five Starship posts discusses the Flight 7 launch schedule. None addresses whether its booster would be caught. The increase in product-name coverage is larger than the observed increase in direct forecast evidence.

The heuristic applies to nine expansion questions and two original pilot questions. Here “named” means the literal designation extracted by the heuristic, which is narrower than independent checks such as “Llama 3 or 405B.” Each selection denominator includes all rows submitted for scoring. Retained IDs count the intersection of both selections. The final column compares the variant with previously contributing broader-evidence posts at any registered checkpoint, counting each post once.

| Question | Lexical matches, locked → variant | Named / selected, locked → variant | All selected IDs retained | Previous broader IDs retained |
|---|---:|---:|---:|---:|
| Gemini 3 release | 134 → 88 | 8/127 → 88/88 | 8 / 127 | 0 / 0 |
| Nintendo Switch 2 reveal | 1 → 0 | 0/2 → 0/0 | 0 / 2 | 0 / 0 |
| Llama leaderboard | 1,750 → 395 | 16/442 → 254/254 | 16 / 442 | 0 / 1 |
| Artemis 2 crew return | 5 → 24 | 2/19 → 24/24 | 2 / 19 | 0 / 2 |
| Vision Pro sales | 11 → 379 | 50/85 → 197/197 | 50 / 85 | 0 / 0 |
| Sora public availability | 107 → 284 | 13/125 → 165/165 | 13 / 125 | 1 / 2 |
| WHO emergency for H5N1 | 6 → 16 | 0/6 → 14/14 | 0 / 6 | 0 / 0 |
| Chandrayaan-3 landing | 0 → 0 | 0/0 → 0/0 | 0 / 0 | 0 / 0 |
| Starship Flight 7 catch | 0 → 53 | 0/0 → 53/53 | 0 / 0 | 0 / 0 |
| LK-99 replication (pilot) | 307 → 307 | 140/140 → 140/140 | 140 / 140 | 3 / 3 |
| Claude Fable 5 restoration (pilot) | 67 → 116 | 11/73 → 96/96 | 11 / 73 | 1 / 2 |

Across the nine changed expansion questions, the independent scorer evaluated 806 locked and 795 experimental candidates. Direct headline contributors rose from zero to one (Gemini). Broader headline contributors rose from five to twelve, with eleven newly admitted IDs, four previously admitted IDs lost and one retained. Sora grew from two to five broader contributors and Gemini from zero to seven. Llama went from one to zero and Artemis from two to zero. The other five questions had zero in both broader runs.

The three full unchanged-query controls reproduced every selected ID for Ethereum ETF approval (36/36), Pierre Poilievre (7/7) and SWE-Bench Verified (3/3). The two pilot questions triggered by the rule illustrate the limits of a replacement. LK‑99 preserved all 140 candidate IDs and all three previously contributing broader-evidence posts. The Claude Fable 5 selection lost one of its two broader contributions. [Fable restoration discussion](https://x.com/i/status/2066651836824551558)

These replacement results informed the additive follow-up below. The locked results above remain the comparator.

## Additive search across all 70 questions

The named-subject replacement above exposed a tradeoff. We tested a second design that keeps every registered adaptive candidate, then searches for additional posts by name. This is the default for a pinned cohort. The registered adaptive search and the historical fixed-budget search remain available for comparison.

The added search extracts product, model and vehicle designations, disease names in case-count questions, and institutions of the form “Bank of [name].” It generates alternative spacing and hyphenation, Roman numerals II through X for integer versions, a mechanical institution initialism, and declared mpox and H5N1 spellings. It skips a designation already covered by a one-group registered gate. Core selection uses the original semantic question and the registered archive, checkpoint schedule and one-hour embargo.

The extra allowance is one third of the fixed budget, rounded down. With the production base of 192 this permits at most 64 additional posts per question. We allocate the allowance proportionally to scheduled windows, with double weight for each checkpoint’s existing recent window, resolving rounding ties in favor of later windows. Each window can add at most eight posts. Unused slots expire. Only newly ranked primary posts may enter, and parents and quoted posts supply context. Future posts cannot change an earlier selection.

| Search | Reference cohort | Expansion cohort | Combined | Registered selections retained |
|---|---:|---:|---:|---:|
| Registered adaptive | 3,119 | 2,421 | 5,540 | 5,540 |
| Add names, first version | 3,158 | 2,738 | 5,896 | 5,540 |
| Add names, revised institution matching | 3,158 | 2,714 | 5,872 | 5,540 |

The first additive version selected 356 additional claim/post pairs. The revised version selected 332, about 6.0% above the registered sample. Thirteen titles triggered a named query and eleven gained candidates. Every registered post retained its original text, context, rank, channel, exposure flag and copy-cluster assignment. The revised and first additive versions produced identical candidate arrays on 69 of 70 questions.

| Question | Registered rows | Additional rows, first version | Additional rows, revised |
|---|---:|---:|---:|
| Gemini 3 release | 127 | 48 | 48 |
| Llama leaderboard | 442 | 48 | 48 |
| Vision Pro sales | 85 | 48 | 48 |
| Sora public availability | 125 | 39 | 39 |
| Claude Fable 5 restoration | 73 | 39 | 39 |
| Bank of Japan negative rates | 84 | 36 | 12 |
| Starship Flight 7 catch | 0 | 30 | 30 |
| WHO emergency for avian influenza | 6 | 21 | 21 |
| US mpox case | 0 | 19 | 19 |
| Artemis 2 crew return | 19 | 18 | 18 |
| US measles cases | 0 | 10 | 10 |
| Nintendo Switch 2 reveal | 2 | 0 | 0 |
| Chandrayaan-3 landing | 0 | 0 | 0 |

### Why the institution rule changed

Reading all 36 additional Bank of Japan posts revealed 11 genuine mentions and 25 unrelated uses. A case-insensitive lexical expression admitted Albanian or Czech “boj,” Polish words beginning with “boję,” and a skincare abbreviation. The new test runs after the local archive text is hydrated. The complete institution name passes as written with case ignored. A standalone uppercase initialism passes. For other case patterns, the initialism must be a complete Unicode word and the body must supply independent financial context such as interest rates, bonds, inflation or a central bank.

The first attempt dropped one genuine post because the mixed-case “BoJ” was accompanied by “25 bps.” We added basis-point terminology after reading it, then reran the sample. All 11 genuine additions survived and all 25 unrelated additions dropped out. One additional post discussing BOJ, Fed and ECB quantitative easing rose into the bounded sample. All 84 registered candidates stayed. This is retrospective disambiguation on one institution, and names can occur in many more languages. The lexical-match count reported before hydration still includes ambiguous expressions. [Mixed-case BoJ and basis points](https://x.com/i/status/1824184903162089764) · [Central-bank bond purchases](https://x.com/i/status/1867034869659996415)

## Reproducing the checks

The scripts require the locally frozen claim bundles and archive projection. The live replay also uses the same dated semantic range and local ID intersection as the registered search. Per-claim diagnostics include query expressions, window bounds, selected post IDs, retrieval channels and archive snapshot hash.

```sh
idea-markets build-cohort --manifest src/idea_markets/cohorts/reference.json --out outputs
idea-markets build-explorer --cohort-manifest src/idea_markets/cohorts/reference.json \
  --adaptive-budget --no-election-candidates --no-election-contest --no-supplemental-subjects --no-clause-grounding --save-selections --out outputs

python scripts/replay_supplemental.py --version 1 --output-dir outputs/supplemental-v1
python scripts/replay_supplemental.py --version 2 --output-dir outputs/supplemental-v2

python scripts/audit_query_coverage.py outputs/selections/expansion \
  --probe 'manifold:PWtNmDh02vzpdLcrEOne' '(?i)\bsora\b' \
  --probe 'manifold:RCAEDNsfXnFaez4lTu2K' '(?i)\b(h5n1|bird flu|avian influenza|avian flu)\b'

python scripts/audit_title_subjects.py --bundles outputs/expanded-bundles.pkl \
  --baseline-dir outputs/selections/expansion --output-dir outputs/experimental-expanded-subjects \
  --control 'polymarket:253750' --control 'polymarket:516767' --control 'manifold:kiunt04jes'

python scripts/audit_title_subjects.py --reference-manifest src/idea_markets/cohorts/reference.json \
  --baseline-dir outputs/selections/reference --output-dir outputs/experimental-pilot-subjects
```

The archive snapshot digest is `6c4e3e662ed947595ce4a47eeff15b94085831f48af7af82477acaaf373df9cf`. The original nomination payload, before adding links to the reference, counterpart, pair-response and audit artifacts, has digest `a24480aaf16609b773183f745c889a485102597c22d446733643c398e05b2a90`. The finalized local expansion bundle, including six venue counterparts with identical anchor histories, has digest `b28fcab9f1eb4c6a167312bdb93b09ab605524e66045175fc22a087039cebe3e`.
