"""Compare matched headlines and draw age-stratified evidence for blind review."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median


def read_claims(path):
    if path.is_dir():
        rows = [json.loads(file.read_text())["claim"] for file in sorted(path.glob("*.json"))]
    else:
        rows = json.loads(path.read_text())["claims"]
    return {c["id"]: c for c in rows}


def age(claim, tweet):
    at = datetime.fromisoformat(claim["headline"]["t"])
    return (at - datetime.fromisoformat(tweet["created_at"])).total_seconds() / 86400


def buckets(claim):
    group = {"recent": [], "older": []}
    for tweet in claim["tweets"]:
        days = age(claim, tweet)
        if days >= 1 / 24:
            group["recent" if days <= 14 else "older"].append(tweet)
    return group


def contributors(claim):
    recorded = claim["headline"].get("contributing_ids")
    if recorded is not None:
        ids = set(recorded)
        posts = [post for post in claim["tweets"] if post["tweet_id"] in ids]
        if len(posts) != len(ids) or len(posts) != claim["headline"]["n_tweets"]:
            raise ValueError(f"Invalid recorded headline membership for {claim['id']}")
        return posts
    exclusion_key = (
        "direct_exclusion"
        if claim.get("evidence_policy", "").startswith("explorer-direct-forecasts-")
        else "evidence_exclusion"
    )
    selected, seen = [], set()
    for t in sorted(claim["tweets"], key=lambda post: (post["created_at"], post["tweet_id"])):
        cluster = t["copy_cluster_id"] or t["tweet_id"]
        if (
            age(claim, t) < 1 / 24
            or t["context_tier"] != 1
            or t["is_echo"]
            or t.get(exclusion_key)
            or t["rel"] * t["act_weight"] <= 0
            or cluster in seen
        ):
            continue
        selected.append(t)
        seen.add(cluster)
    if len(selected) != claim["headline"]["n_tweets"]:
        raise ValueError(f"Headline contribution count disagrees for {claim['id']}")
    return selected


def sample_order(claim_id, tweet_id):
    return hashlib.sha256(f"{claim_id}|{tweet_id}".encode()).hexdigest()


def summary(claims):
    ages, offsets, full_offsets, recent_counts, authors, scores = [], [], [], [], [], []
    channels = Counter()
    for c in claims.values():
        end = max(datetime.fromisoformat(cp["t"]) for cp in c["checkpoints"]) - timedelta(hours=1)
        bins = {b["start"]: b["end"] for b in c.get("retrieval", {}).get("bins", [])}
        for t in c["tweets"]:
            start = datetime.fromisoformat(t["time_bin"])
            offset = (datetime.fromisoformat(t["created_at"]) - start).total_seconds() / 86400
            offsets.append(offset)
            bin_end = datetime.fromisoformat(bins[t["time_bin"]]) if t["time_bin"] in bins else end
            if (bin_end - start).total_seconds() >= 30 * 86400 - 0.001:
                full_offsets.append(offset)
            channels[t["channel"]] += 1
        groups = buckets(c)
        recent_counts.append(len(groups["recent"]))
        ages.extend(age(c, t) for tweets in groups.values() for t in tweets)
        authors.append(c["headline"]["n_authors"])
        scores.append(abs(c["headline"]["p_tw_noecho"] - 0.5))
    return {
        "claims": len(claims),
        "selected": len(offsets),
        "channels": channels,
        "headline_in_window": len(ages),
        "median_age_days": median(ages) if ages else None,
        "recent_14d": sum(recent_counts),
        "claims_without_recent": recent_counts.count(0),
        "median_per_claim_recent": median(recent_counts),
        "median_day_in_bin": median(offsets) if offsets else None,
        "full_30d_bin_posts": len(full_offsets),
        "first_day_in_full_bins": sum(v < 1 for v in full_offsets),
        "full_30d_bin_median_day": median(full_offsets) if full_offsets else None,
        "headline_no_authors": authors.count(0),
        "headline_at_least_one_author": sum(a > 0 for a in authors),
        "headline_at_least_5_authors": sum(a >= 5 for a in authors),
        "headline_move_at_least_5pp": sum(a >= 0.05 - 0.0000001 for a in scores),
    }


def ballot_row(token, question, row):
    return {
        "token": token,
        "question": question,
        "date": row["created_at"],
        "text": row.get("text"),
        "parent_text": row.get("parent_text"),
        "quote_text": row.get("quoted_text"),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pilot", type=Path)
    p.add_argument("refresh", type=Path)
    p.add_argument("--ballot", type=Path, help="Local output with tweets and no method or outcome")
    p.add_argument("--key", type=Path, help="Local output that restores study and stratum labels")
    p.add_argument("--labels", type=Path, help="Reviewed claim/post ID labels to tabulate")
    p.add_argument(
        "--broader",
        action="store_true",
        help="Compare the broader view in a dual-policy refresh snapshot",
    )
    a = p.parse_args()
    pilot, new = read_claims(a.pilot), read_claims(a.refresh)
    if a.broader:
        for c in new.values():
            h = c["headline"]
            if "broader_n_tweets" not in h:
                p.error("--broader requires a dual-policy refresh snapshot")
            for field in ("n_tweets", "n_authors", "p_tw_noecho"):
                h[field] = h[f"broader_{field}"]
            if "broader_contributing_ids" in h:
                h["contributing_ids"] = h["broader_contributing_ids"]
            c["evidence_policy"] = "explorer-evidence"
    if set(pilot) != set(new):
        p.error("The two snapshots must contain the same claim IDs")
    ballots, key = {}, []
    missing = Counter()
    for cid, old in sorted(pilot.items()):
        refresh = new[cid]
        if old["headline"]["t"] != refresh["headline"]["t"]:
            p.error(f"Headline clock changed for {cid}")
        groups = [{**buckets(c), "contributors": contributors(c)} for c in (old, refresh)]
        for stratum in ("recent", "older", "contributors"):
            if not all(g[stratum] for g in groups):
                missing[stratum] += 1
                continue
            for label, g in zip(("pilot", "refresh"), groups, strict=True):
                row = min(g[stratum], key=lambda t: sample_order(cid, t["tweet_id"]))
                token = sample_order(cid, row["tweet_id"])
                key.append((token, cid, row["tweet_id"], label, stratum))
                ballots[token] = ballot_row(token, old["title"], row)
        if refresh.get("evidence_policy", "").startswith("explorer-direct-forecasts-"):
            for row in contributors(refresh):
                token = sample_order(cid, row["tweet_id"])
                key.append((token, cid, row["tweet_id"], "refresh", "direct_census"))
                ballots[token] = ballot_row(token, old["title"], row)
    counts = {}
    if a.labels:
        review = json.loads(a.labels.read_text())
        if not set(ballots) <= set(review):
            p.error("Some sampled posts lack review labels")
        for token, _, _, method, stratum in key:
            bucket = stratum if stratum in ("contributors", "direct_census") else "retrieved"
            counts.setdefault(f"{method}_{bucket}", Counter())[review[token]] += 1
    print(
        json.dumps(
            {
                "pilot": summary(pilot),
                "refresh": summary(new),
                "paired_claim_time_groups": sum(k[-1] in ("recent", "older") for k in key) // 2,
                "paired_contributor_claims": sum(k[-1] == "contributors" for k in key) // 2,
                "missing_pairs": missing,
                "distinct_posts_to_label": len(ballots),
                "reviewed": counts,
            },
            indent=2,
        )
    )
    if a.ballot:
        if any(b["text"] is None for b in ballots.values()):
            p.error("Ballot generation requires the local hydrated inputs")
        a.ballot.write_text(json.dumps([ballots[k] for k in sorted(ballots)], indent=2))
    if a.key:
        a.key.write_text(json.dumps(key, indent=2))


if __name__ == "__main__":
    main()
