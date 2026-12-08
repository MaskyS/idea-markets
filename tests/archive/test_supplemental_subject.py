import json
from datetime import timedelta

from idea_markets.report.explorer import _retrieve_evidence
from idea_markets.retrieval.named_subject import supplemental_query
from idea_markets.retrieval.query import ClaimQuery
from idea_markets.retrieval.supplement import allocations

from .support import DAY, FileCorpus, claim_checkpoint, snowflake


def test_named_gate_from_title_with_variants_and_unrelated_controls():
    def gate(title):
        return supplemental_query(ClaimQuery((("unrelated",),), 1, title))

    assert gate("Will the Bank of Canada lower rates?")[1].concepts[0] == ("bank of canada", "boc")
    assert "mpox" in gate("Confirmed case of monkeypox in Canada?")[1].concepts[0]
    assert "rubella" in gate("Will there be 40 rubella cases this year?")[1].concepts[0]
    assert "artemis ii" in gate("Will Artemis 2 fly this week?")[1].concepts[0]
    assert gate("Will this legal case be decided unanimously?") is None
    assert gate("Will Jones win the election?") is None
    assert (
        supplemental_query(ClaimQuery((("lk-99", "lk99", "lk 99"),), 1, "Will LK-99 replicate?"))
        is None
    )


def test_per_window_caps_expire_and_never_depend_on_hits():
    bins = [{"recent_checkpoint_bin": i % 6 == 0} for i in range(16)]
    for budget in (1, 2, 3, 20, 192, 1000):
        caps = allocations(bins, budget)
        assert sum(caps) <= budget // 3 and max(caps) <= 8
        assert caps == allocations([{**b, "scored": 1000} for b in bins], budget)
    assert allocations(bins, 192)[0] > allocations(bins, 192)[1]


def test_normal_entry_preserves_registered_rows_and_excludes_future_context(tmp_path):
    rule, cp = claim_checkpoint()
    rule = rule.model_copy(
        update={
            "canonical_question": "Will Acme release model Zephyr?",
            "open_ts": cp.t_utc - 65 * DAY,
        }
    )
    times = [cp.t_utc - 40 * DAY, cp.t_utc - 15 * DAY, cp.t_utc]
    raw = []
    for i in range(65):
        when = rule.open_ts + i * DAY
        raw.append(
            {
                "tweet_id": snowflake(when),
                "created_at": when.isoformat(),
                "account_id": str(i),
                "full_text": f"Opinion {i} about " + ("launch" if i % 4 == 0 else "Zephyr"),
            }
        )
    path = tmp_path / "candidate.jsonl"

    def read(posts, supplement):
        path.write_text("".join(json.dumps(x) + "\n" for x in posts))
        return _retrieve_evidence(
            rule,
            cp,
            times,
            FileCorpus(path),
            None,
            32,
            adaptive_budget=True,
            supplemental_subjects=supplement,
        )

    registered, _ = read(raw, False)
    combined, diag = read(raw, True)
    old = {r.tweet_id for r in registered}
    merged = {r.tweet_id for r in combined}
    assert old < merged and merged - old == set(diag["supplemental_ids"])
    assert diag["supplemental_added"] <= 32 // 3
    assert all("Zephyr" in r.full_text for r in combined if r.tweet_id not in old)
    for t in times:
        end = t - timedelta(seconds=cp.embargo_seconds)
        prefix, _ = read([r for r in raw if r["created_at"] <= end.isoformat()], True)
        assert [(r.tweet_id, r.copy_cluster_id) for r in prefix] == [
            (r.tweet_id, r.copy_cluster_id) for r in combined if r.created_at <= end
        ]


def test_short_institution_alias_needs_unicode_boundary_and_finance_context():
    from idea_markets.retrieval.named_subject import institution_mention

    aliases = ("bank of canada", "boc")
    for post in (
        "the bank of canada",
        "BoC cut rates",
        "a 25 bps move by the BoC",
        "Waiting for the BOC",
    ):
        assert institution_mention(post, aliases)
    for post in ("boc", "BOCé", "BoC face cream", "bocé yields rose"):
        assert not institution_mention(post, aliases)
    assert not institution_mention("boję się", ("bank of japan", "boj"))


def test_manifest_default_and_explicit_comparators(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from idea_markets import cli

    params = {}

    def capture(*args, **kwargs):
        params.update(kwargs)
        return {}

    monkeypatch.setattr(cli, "build_live_explorer", capture)
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    runner = CliRunner()
    for flags, expected in [
        ([], (False, False)),
        (["--cohort-manifest", str(manifest)], (True, True)),
        (["--cohort-manifest", str(manifest), "--no-supplemental-subjects"], (True, False)),
        (
            ["--cohort-manifest", str(manifest), "--fixed-budget", "--no-supplemental-subjects"],
            (False, False),
        ),
    ]:
        result = runner.invoke(cli.app, ["build-explorer", *flags])
        assert result.exit_code == 0, result.output
        assert (params["adaptive_budget"], params["supplemental_subjects"]) == expected
