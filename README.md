# Is Twitter Earlier or More Accurate Than Prediction Markets?

[Open the prediction market Explorer](https://maskys.github.io/idea-markets/)

The homepage answers two questions. How close were archived Twitter forecasts and market prices to the eventual outcome? And where did they stand on popular, unresolved contracts at the most recent observation? The open section lists exact matches first. Similar questions with different settlement rules follow, with the rule difference beside their separate venue prices. The resolved study calculates its headline, error, coverage and timing from the scored checkpoints in each build. Its interactive settings let readers explore individual questions under different assumptions. The overview always uses the published default.

## Refresh the open comparisons

Run both stages from the repository root with `TYPESAFE_API_KEY` in the environment.

```sh
uv run --locked python scripts/refresh_open_questions.py
```

To reuse the current public Archive Parquet download, add `--release-dir /path/to/current-release`. The scorer checks the release identity and checksum. Cache files stay under `outputs/open-archive/`. Each group ranks the reviewed open listings by 24-hour trading volume relative to the other included listings on the same venue. Markets with missing activity data follow those with complete reports. Each run collects fresh market observations, scores the available public posts, and writes `site/open-questions.json` only after both stages agree on the exact market snapshot and each question has an archive result. An older run or failed refresh leaves the previous file in place. Review the snapshot diff, then publish it through the existing Pages workflow. The homepage and the downloadable data use the same file.

Refreshes are manual. A future daily job can call this same command from a clean checkout with the scoring credential, retain the private cache between runs, and publish the completed artifact in one commit. Git history preserves the observations that readers saw before resolution. Adding newly discovered contract families requires checking their resolution rules, dates and YES orientation. The market observation time, archive coverage cutoff and last contributing post can differ.

To find new questions for review, run `uv run --locked python scripts/discover_open_questions.py`. It samples Polymarket and Manifold by 24-hour activity and searches the active binary contracts in the configured Kalshi series. The output gives candidate titles, native links and trading activity per venue. Similar wording is a lead for review. Compare the settlement rules, fallback outcomes and polarity before adding a pair to `src/idea_markets/cohorts/open_pairs.json`. Extend Kalshi coverage with `--kalshi-series`.

## Rebuild the resolved study

The Pages build hydrates the score-only snapshot in `site/shared-110-scores.json.gz` from the current public Archive release. Refreshing the public post text alone does not rescore the study. After running and reviewing the shared-market research pipeline, replace the frozen scores before rebuilding Pages.

```sh
uv run --locked python scripts/shared_snapshot.py path/to/run/explorer_data.json site/shared-110-scores.json.gz
uv run --locked python scripts/build_pages.py
```

[Research code and frozen cohort](https://github.com/MaskyS/community-archive/tree/c1ba69ab2b10c18502e092f757a3f639e8f20b20/research/idea-markets)

## Previous 70-question study

[Open the previous Explorer](https://maskys.github.io/idea-markets/previous-study.html) to explore 70 resolved questions across seven domains. Compare Polymarket, Kalshi, and Manifold price histories with forecasts derived from public Community Archive posts. Select a claim and scrub its timeline to see which prices and posts contribute at each checkpoint.

Twenty-eight questions have multiple venues and nine have an exact or polarity-reversed counterpart. The primary view pools posts that predict the contract outcome in the author's own voice. The broader view uses the original scoring rules for forecasts and observations. A post recovered by an additional direct-forecast check can therefore appear only in the primary view. Both use a 30-day half-life, a per-author cap, and a 50% prior with weight five. A prior-only segment shows where no posts contributed.

The study keeps its original 35 questions and adds 35 selected from venue records before searching the archive. Across the 70 questions, **6,285 claim–post pairs** reached scoring. At the default headline checkpoints, independent AI review identified **65 author forecasts among 72 contributing posts**. Eighteen questions have a contributing post. The other 52 show the 50% prior.

An audit of eleven calls on Biden’s nomination found four forecasts the scorer had missed. The revised estimate counts seven posts from six authors and moves from 60.23% to 66.69% YES. The market was at 61.50%, and the contract ultimately settled NO. The same replay recovered a Taiwan election forecast, a Trump jury-verdict prediction and an Ethereum ETF denial prediction on three questions previously at the prior. [All eleven Biden calls](BIDEN_EXCLUSIONS.md) · [Audit of questions at 50%](FLAT_CLAIMS.md) · [Election search audit](POPULAR_SEARCH.md) · [How to add questions](COHORT_EXPANSION.md)

Each question links to a searchable sample from its production lexical query, including posts that never reached the scorer and a separately labeled window after the study cutoff. On TikTok, the early window had 206 lexical matches. The search browser shows which reached scoring, what contributed, and what only appeared later. The observed headline was November 4 even though trading continued through December. [Inspect TikTok search matches](https://maskys.github.io/idea-markets/search-012d0b6879b24583.html)

Each claim shows the contract wording, retrieval queries, window counts, score budget, and individual exclusion reasons. Select a named checkpoint to see the scored comparison. Between checkpoints the slider replays posts from the selected sample. The dates of the checkpoints depend on the observed price history. These are exploratory comparisons on resolved markets.

- [Biden nomination and other popular election questions](POPULAR_SEARCH.md)
- [EventXBench comparison and local contract-linking test](EVENTXBENCH.md)
- [Retrieval audit and matched-budget experiments](RETRIEVAL_AUDIT.md)
- [Stance audit and model errors](STANCE_AUDIT.md)
- [How X conversations become markets or recorded forecasts](SOCIAL_ORIGINS.md)
- [Study specification](STUDY_SPEC.md)
- [Market matching audit](site/multivenue_audit.md)
- [Source and data audit](AUDIT_AND_BRIEF.md)

## Run locally

With uv and Python 3.12 or newer, run the deterministic fixture study:

```sh
uv run --locked idea-markets verify-offline
python3 -m http.server 8000 --directory outputs/offline-e2e
```

Open [the local fixture report](http://localhost:8000/report.html). To build the published Explorer from the scored snapshot, run:

```sh
uv run --locked python scripts/build_pages.py
python3 -m http.server 8000 --directory _site
```

This build downloads the Archive’s current public Parquet release (about 2.4 GB in December 2026), verifies its checksums, and joins evidence IDs to public posts. The site credits each available author and links to the original post. The scored snapshot in Git contains analysis fields and content hashes. GitHub Pages builds on pushes to main and can be rebuilt manually from the Publish Explorer workflow.

A new live research run also requires a compatible local Community Archive ClickHouse projection and a TypeSafe key. Set `CLICKHOUSE_URL`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`, and `TYPESAFE_API_KEY` in the environment. The live Explorer searches each claim from listing open to the final checkpoint embargo, queries the semantic service for IDs, intersects them with the local export, and retains at most 192 posts per claim for the first scoring pass by default. The manifest-driven run defaults to adaptive search, which retains the entire fixed sample and adds posts from the same ranked windows. Each window adds half its remaining candidates, rounded up, with a cap of twice its proportional share of the fixed budget, rounded down before doubling. For claims with identifiable subjects, a separate search can add posts from the same windows. Election questions also use contest-specific terms and checks on who predicts which outcome. Use `--no-forecast-review` to replay the preceding direct-forecast policy with the same search. Use `--no-supplemental-subjects --no-clause-grounding --no-election-candidates --no-election-contest` to reproduce the first 70-question policy. HTTP, semantic-neighbor, and model caches in the output directory allow reruns to reuse previous calls. To regenerate the score-only snapshot after reviewing a run:

```sh
uv run --locked idea-markets build-explorer --out outputs --cohort-manifest src/idea_markets/cohorts/reference.json
uv run --locked python scripts/freeze_snapshot.py outputs/explorer_data.json site/snapshot.json
```

The first pass uses TypeSafe's Noul, Choice and Score outputs. The confirmation pass uses Choice outputs from the same pinned model to check contract side, authorship, basis, context and odds attribution. It receives the contemporaneous post and contract, with no market price or resolution. A fresh inference or semantic index may produce different results. The published snapshot preserves the scores used in this run. [TypeSafe HTTP API](https://docs.typesafe.ai/api) · [Archive semantic API and model](https://github.com/TheExGenesis/community-archive/blob/main/docs/api-doc.md#semantic-search-api) · [Semantic search implementation](https://github.com/TheExGenesis/CA_embeddings_infra/blob/main/src/api/embeddings.ts)

## Attribution

Research code extracted from [Community Archive](https://github.com/TheExGenesis/community-archive) at commit `7251f582`. Code license: [MIT](LICENSE). Data source: Carvalho, F. (2024), [Community Archive](https://www.community-archive.org/), accessed December 8, 2026. Posts belong to their authors. Venue records come from Polymarket, Kalshi, and Manifold. Font licenses are included in [site/fonts](site/fonts/).

## Reading the charts

The coverage strip gives each resolved question one mark. On a claim timeline, a colored archive line begins when a post contributes. A dotted gray segment marks the 50% prior alone. Select a named checkpoint, enter a date, drag the chart, or focus it and use the arrow keys. The post selection bars show how many scored posts were available by that date, passed the relevance and model checks, and contributed after context, echo and duplicate filters. Select a bar to inspect its posts.

The accuracy plot pairs market and archive Brier errors on the same scale and labels each group's sample size and prior-only count. The platform view includes compatible, consistently resolved contracts with an available headline quote. The headline comparison also reports scores for the subset with contributing posts.

The design draws on Tufte's use of common scales and nearby numbers for compact comparisons, Victor's demonstrations of changing a parameter and seeing its consequences, and date selection in Our World in Data's time-series charts. Reporting forecast coverage alongside error also follows the distinction between coverage and risk in research on selective prediction. [Tufte on sparklines](https://www.edwardtufte.com/notebook/sparkline-theory-and-practice-edward-tufte/) · [Victor on interactive explanations](https://worrydream.com/LadderOfAbstraction/) · [Our World in Data's date control](https://ourworldindata.org/you-can-now-type-to-select-a-specific-year-or-date-in-our-interactive-charts) · [Geifman and El-Yaniv on selective prediction](https://papers.neurips.cc/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html)
