"""Convert a local Explorer result to the score-only snapshot for a Pages build."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def freeze(data):
    for claim in data["claims"]:
        for tweet in claim["tweets"]:
            if (
                not tweet.get("request_sha256")
                and claim.get("evidence_policy", "").startswith("explorer-direct-forecasts-")
            ):
                raise ValueError("Missing stance request hash for scored post")
            for source, dest in (
                ("text", "scored_text_sha256"),
                ("parent_text", "scored_parent_sha256"),
                ("quoted_text", "scored_quote_sha256"),
            ):
                value = tweet.pop(source) if source == "text" else tweet.pop(source, None)
                if value is not None:
                    tweet[dest] = hashlib.sha256(value.encode()).hexdigest()
            tweet.pop("username", None)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = freeze(json.loads(args.input.read_text()))
    with NamedTemporaryFile("w", dir=args.output.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(args.output)
