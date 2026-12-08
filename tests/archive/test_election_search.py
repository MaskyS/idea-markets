import json
from datetime import timedelta

from idea_markets.report.explorer import _retrieve_evidence
from idea_markets.retrieval.election_search import add_election_selection, election_search
from idea_markets.retrieval.query import ClaimQuery

from .support import DAY, FileCorpus, claim_checkpoint, snowflake


def plan(title):
    return election_search(ClaimQuery((("unused",),), 1, title))


def test_contest_grammar_does_not_treat_a_deadline_as_the_event():
    nomination = plan("Will Anna River win the Democratic Presidential Nomination?")
    assert nomination.query.concepts[0] == ("anna river", "river")
    assert nomination.family == "presidential nomination"
    assert "step aside" in nomination.query.concepts[1]
    assert (
        "step aside"
        not in plan("Will Anna River win the 2028 US Presidential Election?").query.concepts[1]
    )
    assert plan(
        "Will a representative of the Democratic party win the Chicago Mayor race in 2032?"
    ).query.concepts[0] == ("chicago",)
    for title in (
        "Will Anna River launch a coin before the election?",
        "Will Anna River be convicted before the presidential election?",
        "Will Anna River nominate a new Fed chair?",
    ):
        assert plan(title) is None


def test_election_additions_are_bounded_causal_and_preserve_earlier_rows(tmp_path):
    rule, cp = claim_checkpoint()
    rule = rule.model_copy(
        update={
            "canonical_question": "Will Anna River win the 2028 Democratic Presidential Nomination?",
            "open_ts": cp.t_utc - 50 * DAY,
        }
    )
    checkpoints = [cp.t_utc - 26 * DAY, cp.t_utc]
    raw = []
    for i in range(250):
        when = rule.open_ts + timedelta(hours=4 * i)
        msg = (
            ("River will remain the nominee" if i % 3 else "River primary coverage")
            if i % 8
            else "launch"
        )
        raw.append(
            {
                "tweet_id": snowflake(when),
                "created_at": when.isoformat(),
                "account_id": str(i),
                "full_text": f"{msg}. Source number {i}.",
            }
        )
    path = tmp_path / "posts.jsonl"

    def run(posts):
        path.write_text("".join(json.dumps(x) + "\n" for x in posts))
        corpus = FileCorpus(path)
        baseline, base = _retrieve_evidence(
            rule,
            cp,
            checkpoints,
            corpus,
            None,
            24,
            adaptive_budget=True,
            supplemental_subjects=True,
        )
        plus, diag = add_election_selection(rule, cp, corpus, None, baseline, base)
        overflow, final = add_election_selection(
            rule, cp, corpus, None, plus, diag, directional_overflow=True
        )
        return baseline, plus, diag, overflow, final

    baseline, plus, diag, overflow, final = run(raw)
    old = {r.tweet_id for r in baseline}
    current = {r.tweet_id for r in plus}
    full = {r.tweet_id for r in overflow}
    assert old < current < full
    assert current - old == set(diag["election_ids"])
    assert full - current == set(final["directional_overflow_ids"])
    assert len(full - current) <= 8
    assert all(
        "will remain the nominee" in r.full_text for r in overflow if r.tweet_id in full - current
    )
    limit = checkpoints[0] - timedelta(seconds=cp.embargo_seconds)
    partial = run([r for r in raw if r["created_at"] <= limit.isoformat()])
    assert [(r.tweet_id, r.copy_cluster_id) for r in partial[3]] == [
        (r.tweet_id, r.copy_cluster_id) for r in overflow if r.created_at <= limit
    ]


def test_cli_enables_overflow_only_for_enabled_pinned_election_search(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from idea_markets import cli

    values = {}

    def capture(*args, **kw):
        values.update(kw)
        return {}

    monkeypatch.setattr(cli, "build_live_explorer", capture)
    manifest = tmp_path / "cohort.json"
    manifest.write_text("{}")
    runner = CliRunner()
    for options, pinned, expected in (
        ([], False, (False, False)),
        ([], True, (True, True)),
        (["--no-directional-overflow"], True, (True, False)),
        (["--no-election-candidates"], True, (False, False)),
        (["--election-candidates"], False, (True, False)),
    ):
        argv = ["build-explorer", *options]
        if pinned:
            argv.extend(["--cohort-manifest", str(manifest)])
        result = runner.invoke(cli.app, argv)
        assert result.exit_code == 0, result.output
        assert (values["election_candidates"], values["directional_overflow"]) == expected
