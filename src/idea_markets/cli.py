"""CLI entry point for the Idea Markets vs. Community Archive Twitter study."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from idea_markets import ARCHIVE_SNAPSHOT_MAX_UTC, PINNED_JEV_MODEL, SCHEMA_VERSION
from idea_markets.cohorts.replay import replay
from idea_markets.cohorts.selection import REFERENCE
from idea_markets.pipeline import run_live_mini_pilot, run_offline_e2e
from idea_markets.report.explorer import DEFAULT_SCORE_BUDGET, build_live_explorer

app = typer.Typer(
    name="idea-markets",
    help="Empirical study pipeline: Community Archive Twitter vs. Prediction Markets",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Empirical study pipeline: Community Archive Twitter vs. Prediction Markets."""


@app.command()
def info() -> None:
    """Print frozen study schema version, pinned Jev model, and archive snapshot cutoff."""
    typer.echo(
        f"idea-markets schema={SCHEMA_VERSION} "
        f"jev_model={PINNED_JEV_MODEL} "
        f"archive_cutoff={ARCHIVE_SNAPSHOT_MAX_UTC}"
    )


@app.command("verify-offline")
def verify_offline(
    out: Annotated[Path, typer.Option("--out", help="Output directory")] = Path(
        "outputs/offline-e2e"
    ),
) -> None:
    """Run deterministic offline S1-S9 E2E verification and generate interactive HTML/MD report."""
    summary = run_offline_e2e(out)
    typer.echo(json.dumps(summary, indent=2, default=str))


@app.command("run-live-pilot")
def run_live_pilot(
    out: Annotated[Path, typer.Option("--out", help="Output directory")] = Path(
        "outputs/live-mini-pilot"
    ),
    max_per_venue: Annotated[int, typer.Option("--max-per-venue", min=1, max=20)] = 3,
    max_tweets: Annotated[int, typer.Option("--max-tweets", min=1, max=100)] = 12,
    semantic: Annotated[bool, typer.Option("--semantic/--no-semantic")] = False,
) -> None:
    """Run a live end-to-end mini-pilot against Polymarket, Kalshi, Manifold, ClickHouse & Jev."""
    summary = run_live_mini_pilot(
        out,
        max_per_venue=max_per_venue,
        max_tweets_per_checkpoint=max_tweets,
        use_semantic=semantic,
    )
    typer.echo(json.dumps(summary, indent=2, default=str))


@app.command("build-cohort")
def build_cohort(
    manifest: Annotated[Path, typer.Option("--manifest", exists=True)] = REFERENCE,
    out: Annotated[Path, typer.Option("--out")] = Path("outputs"),
    per_domain: Annotated[int | None, typer.Option("--per-domain", min=1)] = None,
    max_total: Annotated[int | None, typer.Option("--max-total", min=1)] = None,
) -> None:
    """Verify the venue-only cohort and write checkpoint-ready expansion bundles."""
    bundles = replay(manifest, out, per_domain=per_domain, max_total=max_total)
    typer.echo(json.dumps({"total": len(bundles),
                           "expansion": sum(b.study_cohort == "expansion" for b in bundles)}))


@app.command("build-explorer")
def build_explorer(
    out: Annotated[Path, typer.Option("--out", help="Output directory")] = Path("outputs"),
    per_domain: Annotated[int | None, typer.Option("--per-domain", min=1)] = None,
    cohort_manifest: Annotated[Path | None, typer.Option("--cohort-manifest", exists=True)] = None,
    max_total: Annotated[int | None, typer.Option("--max-total", min=1)] = None,
    max_tweets: Annotated[int, typer.Option("--max-tweets", min=1, max=1000, help="Fixed scoring budget per claim. Adaptive mode can add posts above this value.")] = DEFAULT_SCORE_BUDGET,
    adaptive_budget: Annotated[
        bool | None, typer.Option("--adaptive-budget/--fixed-budget", help="Adaptive by default for a pinned cohort; fixed for legacy discovery.")
    ] = None,
    directional_overflow: Annotated[
        bool | None, typer.Option("--directional-overflow/--no-directional-overflow", help="Add a second, capped allocation for remaining directional election candidates. On by default for pinned election searches.")
    ] = None,
    election_candidates: Annotated[
        bool | None, typer.Option("--election-candidates/--no-election-candidates", help="Add bounded contest-specific search. On by default for a pinned cohort.")
    ] = None,
    supplemental_subjects: Annotated[
        bool | None, typer.Option("--supplemental-subjects/--no-supplemental-subjects", help="Add bounded named-subject search. On by default for a pinned cohort.")
    ] = None,
    forecast_review: Annotated[
        bool | None, typer.Option("--forecast-review/--no-forecast-review", help="Review additional author forecasts for eligible contracts. Default on with pinned election contest checks.")
    ] = None,
    election_contest: Annotated[
        bool | None, typer.Option("--election-contest/--no-election-contest", help="Verify the electoral contest and speaker. Default with a grounded pinned cohort.")
    ] = None,
    clause_grounding: Annotated[
        bool | None, typer.Option("--clause-grounding/--no-clause-grounding", help="Check numerical referents and attributed expectations. On by default for a pinned cohort.")
    ] = None,
    save_selections: Annotated[
        bool, typer.Option("--save-selections", help="Save the local candidates and search inputs for replay audits.")
    ] = False,
    semantic: Annotated[bool, typer.Option("--semantic/--no-semantic")] = True,
    verify_jev: Annotated[bool, typer.Option("--verify-jev/--no-verify-jev")] = True,
) -> None:
    """Build the stratified 7-domain cross-venue Explorer across Polymarket, Kalshi & Manifold."""
    use_elections = cohort_manifest is not None if election_candidates is None else election_candidates
    use_overflow = cohort_manifest is not None if directional_overflow is None else directional_overflow
    result = build_live_explorer(
        out,
        per_domain=per_domain,
        cohort_manifest=cohort_manifest,
        clause_grounding=clause_grounding,
        election_contest=election_contest,
        forecast_review=forecast_review,
        max_total=max_total,
        max_tweets_per_claim=max_tweets,
        adaptive_budget=cohort_manifest is not None if adaptive_budget is None else adaptive_budget,
        election_candidates=use_elections,
        directional_overflow=use_elections and use_overflow,
        supplemental_subjects=cohort_manifest is not None if supplemental_subjects is None else supplemental_subjects,
        save_selections=save_selections,
        use_semantic=semantic,
        verify_with_jev=verify_jev,
    )
    typer.echo(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    app()
