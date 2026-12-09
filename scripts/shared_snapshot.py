"""Freeze score-only evidence and hydrate the 110-question study from the public release."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

from idea_markets.report.shared_explorer import _compact_claim_for_html


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def freeze_shared(data):
    for i, source in enumerate(data["claims"]):
        claim = _compact_claim_for_html(source)
        if not isinstance(claim["headline"], int):
            raise TypeError("The headline must match a scored checkpoint")
        for row in claim["scored_post_views"]:
            row["scored_text_sha256"] = text_hash(row.pop("text"))
            parent = row.pop("parent_text", None)
            if parent:
                row["scored_parent_sha256"] = text_hash(parent)
            # The scorer did not record a verifiable source ID for the conversation root.
            row.pop("conversation_root_text", None)
        data["claims"][i] = claim
    return data


def hydrate_shared(data, posts, parents, names, eligible):
    for claim in data["claims"]:
        views = claim.pop("scored_post_views")
        visible = {}
        for index, row in enumerate(views):
            post = posts.get(row["tweet_id"])
            if post is None or post[0] != row["account_id"] or post[0] not in eligible:
                continue
            author, body, parent_id, _ = post
            row["text"] = (body if text_hash(body) == row.pop("scored_text_sha256")
                           else "The public text has changed since this post was scored.")
            parent = parents.get(parent_id)
            parent_hash = row.pop("scored_parent_sha256", None)
            row["parent_text"] = (parent[1] if parent and parent[0] in eligible and
                                  text_hash(parent[1]) == parent_hash else None)
            row["username"] = names.get(author)
            visible[index] = row
        # Keep thread grouping for the replay without exporting unrelated thread IDs.
        ids = {r["tweet_id"] for r in visible.values()}
        threads = {}
        for row in visible.values():
            thread = row.get("conversation_id")
            if thread and thread not in ids:
                row["conversation_id"] = threads.setdefault(thread, f"thread-{len(threads)}")

        claim["tweets"] = [visible[i] for i in claim["tweets"] if i in visible]
        for cp in claim["checkpoints"]:
            expected = len(cp["tweets"])
            cp["tweets"] = [visible[i] for i in cp["tweets"] if i in visible]
            cp["withheld_posts"] = expected - len(cp["tweets"])
        claim["headline"] = claim["checkpoints"][claim["headline"]]
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = freeze_shared(json.loads(args.input.read_bytes()))
    args.output.write_bytes(gzip.compress(
        json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0,
    ))
