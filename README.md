# Idea Markets

[Open the prediction market Explorer](https://maskys.github.io/idea-markets/)

Explore 35 resolved questions across seven domains. Compare Polymarket, Kalshi, and Manifold price histories with forecasts derived from public Community Archive posts. Select a claim and scrub its timeline to see which prices and posts contribute at each checkpoint.

The December 8, 2026 pilot includes 22 claims listed on multiple venues. Eight have at least one exact or polarity-reversed counterpart. The Explorer labels related contracts with different deadlines or thresholds separately. Nine headline checkpoints fall after the stance model’s release. The wording-negation control failed in this run, so treat the scores as exploratory.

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

A new live research run also requires a compatible local Community Archive ClickHouse projection and a TypeSafe key. Set `CLICKHOUSE_URL`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`, and `TYPESAFE_API_KEY` in the environment. See `uv run idea-markets build-explorer --help` for sampling and scoring options.

## Attribution

Research code extracted from [Community Archive](https://github.com/TheExGenesis/community-archive) at commit `7251f582`. Code license: [MIT](LICENSE). Data source: Carvalho, F. (2024), [Community Archive](https://www.community-archive.org/), accessed December 8, 2026. Posts belong to their authors. Venue records come from Polymarket, Kalshi, and Manifold. Font licenses are included in [site/fonts](site/fonts/).
