"""Build the static Explorer using tweet text from the current Community Archive release."""

import gzip
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

import duckdb
from shared_snapshot import hydrate_shared

from idea_markets.report.explorer import render_explorer_html
from idea_markets.report.search_matches import audit_filename, render_matches
from idea_markets.report.shared_explorer import render_explorer_html as render_shared_explorer
from idea_markets.report.study_results import with_study_results

ROOT = Path(__file__).resolve().parents[1]
LATEST = "https://fabxmporizzqflnftavs.supabase.co/storage/v1/object/public/community-archive-public-export/latest.json"


def read_json(url):
    with urlopen(url, timeout=60) as response:
        return json.load(response)


def download(manifest, name, directory):
    entry = manifest["files"][name]
    path = directory / entry["path"]
    subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--retry",
            "3",
            manifest["publication"]["urls"][name] + "?download=" + path.name,
            "-o",
            str(path),
        ],
        check=True,
    )
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if path.stat().st_size != entry["bytes"] or digest != entry["sha256"]:
        raise ValueError(f"{name}: file differs from the release manifest")
    return path


def build(tweets, profiles, eligible):
    data = json.loads((ROOT / "site/snapshot.json").read_text())
    rows = [tw for claim in data["claims"] for tw in claim["tweets"]]
    ids = {tw["tweet_id"] for tw in rows}
    shared = json.loads(gzip.decompress((ROOT / "site/shared-110-scores.json.gz").read_bytes()))
    ids.update(row["tweet_id"] for c in shared["claims"] for row in c["scored_post_views"])
    subject_experiments = json.loads((ROOT / "fixtures/archive/experimental_subject_scores.json").read_text())
    ids.update(
        post["tweet_id"] for experiment in subject_experiments.values()
        for post in experiment["added_direct"]
    )
    for claim in data["claims"]:
        audit = claim.get("search_audit", {})
        for window in (audit, audit.get("supplemental", {}), audit.get("election", {})):
            for phase in ("before", "after"):
                ids.update(record["tweet_id"] for record in window.get(phase, {}).get("sample", []))
    with duckdb.connect() as db:
        db.execute("SET threads=2")
        db.execute("SET memory_limit='2GB'")
        db.execute("CREATE TEMP TABLE wanted AS SELECT unnest(?) AS id", [sorted(ids)])
        # Fetch only the referenced public posts and their immediate public parents.
        db.execute(
            """
            CREATE TEMP TABLE selected AS
            SELECT tweet_id, account_id, full_text, reply_to_tweet_id, quoted_tweet_id
            FROM read_parquet(?) SEMI JOIN wanted ON tweet_id = wanted.id
        """,
            [str(tweets)],
        )
        posts = {
            str(tid): (str(aid), body, str(parent), str(quote))
            for tid, aid, body, parent, quote in db.execute("SELECT * FROM selected").fetchall()
        }
        parents = {
            str(tid): (str(aid), body)
            for tid, aid, body in db.execute(
                """
            SELECT tweet_id, account_id, full_text FROM read_parquet(?)
            WHERE tweet_id IN (SELECT reply_to_tweet_id FROM selected UNION ALL SELECT quoted_tweet_id FROM selected)
        """,
                [str(tweets)],
            ).fetchall()
        }
        names = dict(
            db.execute(
                "SELECT CAST(account_id AS VARCHAR), username FROM read_parquet(?)", [str(profiles)]
            ).fetchall()
        )
    reviews = {
        (r["claim_id"], r["tweet_id"], r["request_sha256"]): r
        for r in json.loads((ROOT / "fixtures/archive/headline_review.json").read_text())
    }
    probes = json.loads((ROOT / "fixtures/archive/subject_probes.json").read_text())
    denominators = {
        m["claim_id"]: m for m in json.loads((ROOT / "fixtures/archive/popular_subject_counts.json").read_text())
    }
    candidate_reviews = {
        (r["claim_id"], r["tweet_id"], r["stance_request_sha256"], r["text_sha256"]): r
        for audit_name in ("supplemental_quality_review.json", "popular_quality_review.json", "popular_overflow_review.json")
        for r in json.loads((ROOT / "fixtures/archive" / audit_name).read_text())["cases"]
        if r.get("stance_request_sha256") and r.get("label")
    }
    exclusion_reviews = {
        (r["claim_id"], r["tweet_id"], r["stance_request_sha256"], r["text_sha256"]): r
        for r in json.loads((ROOT / "fixtures/archive/biden_exclusions.json").read_text())["cases"]
    }
    withheld = 0
    for claim in data["claims"]:
        probe = probes.get(claim["id"])
        retrieval = claim.get("retrieval", {})
        bins = retrieval.get("bins", [])
        selection_hash = text_hash("\n".join(sorted(t["tweet_id"] for t in claim["tweets"])))
        measure = denominators.get(claim["id"])
        if (measure and bins and measure["snapshot"] == retrieval.get("archive_snapshot")
                and (measure["start"], measure["end"]) == (bins[0]["start"], bins[-1]["end"])):
            claim["archive_denominators"] = measure
        experiment = subject_experiments.get(claim["id"])
        if (
            experiment and experiment["archive_snapshot"] == retrieval.get("archive_snapshot")
            and experiment["baseline_ids_sha256"] == selection_hash
        ):
            claim["subject_experiment"] = {
                "scored": experiment["experimental_scored"],
                "headline": len(experiment["headline_ids"]),
                "added": [
                    post for post in experiment["added_direct"]
                    if (record := posts.get(post["tweet_id"])) and record[0] in eligible
                    and post["scored_text_sha256"] == text_hash(record[1])
                ],
            }
        if (
            probe and bins and probe["archive_snapshot"] == retrieval.get("archive_snapshot")
            and (probe["start"], probe["end"]) == (bins[0]["start"], bins[-1]["end"])
        ):
            pattern = re.compile(probe["independent_pattern"])
            matched = sum(
                1 for t in claim["tweets"]
                if (post := posts.get(t["tweet_id"])) and post[0] == t["account_id"]
                and post[0] in eligible and text_hash(post[1]) == t["scored_text_sha256"]
                and pattern.search(post[1])
            )
            claim["audited_subject"] = {**probe, "named_selected": matched}
        visible = []
        for tw in claim["tweets"]:
            post = posts.get(tw["tweet_id"])
            if not post or post[0] not in eligible or post[0] != tw["account_id"]:
                withheld += 1
                continue
            author, body, parent_id, quote_id = post
            parent = parents.get(parent_id)
            expected_parent = tw.pop("scored_parent_sha256", None)
            tw["parent_text"] = None
            if parent and parent[0] in eligible and expected_parent == text_hash(parent[1]):
                tw["parent_text"] = parent[1]
            quoted = parents.get(quote_id)
            expected_quote = tw.pop("scored_quote_sha256", None)
            tw["quoted_text"] = (
                quoted[1]
                if quoted and quoted[0] in eligible and expected_quote == text_hash(quoted[1])
                else None
            )
            tw["text"] = (
                body
                if tw.pop("scored_text_sha256") == text_hash(body)
                else ("The public text has changed since this post was scored.")
            )
            tw["context_withheld"] = bool(
                (expected_parent and not tw["parent_text"])
                or (expected_quote and not tw["quoted_text"])
            )
            review_key = (claim["id"], tw["tweet_id"], tw.get("request_sha256"), text_hash(body))
            exclusion_review = exclusion_reviews.get(review_key)
            if exclusion_review:
                tw["exclusion_review"] = {k: exclusion_review[k] for k in ("expected_default", "rationale")}
            reviewed_candidate = candidate_reviews.get(review_key)
            if reviewed_candidate:
                tw["candidate_review"] = {k: reviewed_candidate[k] for k in ("label", "rationale")}
            review = reviews.get((claim["id"], tw["tweet_id"], tw.get("request_sha256")))
            if review:
                tw["headline_review"] = {k: review[k] for k in ("label", "rationale")}
            tw["username"] = names.get(author)
            visible.append(tw)
        claim["tweets"] = visible
    output = ROOT / "_site"
    output.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "site/fonts", output / "fonts", dirs_exist_ok=True)
    shutil.copytree(ROOT / "site/vendor", output / "vendor", dirs_exist_ok=True)
    shutil.copyfile(ROOT / "site/social-preview.png", output / "social-preview.png")
    for claim in data["claims"]:
        audit = claim.get("search_audit")
        if audit:
            primary = publish_window(claim, audit, output, posts, names, eligible)
            for channel in ("supplemental", "election"):
                if window := audit.get(channel):
                    primary[channel] = publish_window(claim, window, output, posts, names, eligible, channel=channel)
            claim["search_audit"] = primary
    (output / "previous-study.html").write_text(render_explorer_html(data), encoding="utf-8")
    public = with_study_results(hydrate_shared(shared, posts, parents, names, eligible))
    (output / "explorer_data.json").write_text(
        json.dumps(public, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )
    open_file = ROOT / "site/open-questions.json"
    open_snapshot = json.loads(open_file.read_bytes())
    (output / "index.html").write_text(
        render_shared_explorer(public, open_snapshot=open_snapshot), encoding="utf-8",
    )
    shutil.copyfile(open_file, output / "open-questions.json")
    print(f"Published evidence rows: {len(rows) - withheld}/{len(rows)}")


def publish_window(claim, window, output, posts, names, eligible, *, channel="primary"):
    page = audit_filename(claim["id"], channel=channel)
    (output / page).write_text(render_matches(claim, posts, names, eligible, channel=channel))
    return {
        "page": page, "matches": window["before"]["matches"],
        "scored": window["before"]["scored"], "later": window["after"]["matches"],
    }


def text_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


if __name__ == "__main__":
    release = read_json(LATEST)
    manifest = read_json(release["manifest_url"])
    if (
        manifest["export_id"] != release["export_id"]
        or manifest["publication"]["status"] != "published"
    ):
        raise ValueError("The public release manifest is unavailable or has changed")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        tweets = download(manifest, "tweets", directory)
        profiles = download(manifest, "profiles", directory)
        if read_json(LATEST)["export_id"] != release["export_id"]:
            raise ValueError("The public release changed while downloading")
        build(tweets, profiles, set(release["eligible_account_ids"]))
