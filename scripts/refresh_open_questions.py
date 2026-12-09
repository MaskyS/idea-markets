"""Refresh both sides of the open comparison and replace the public snapshot atomically."""

import argparse
import fcntl
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Open comparison timestamps must include a UTC offset")
    return dt


def combine(markets_raw, evidence):
    markets = json.loads(markets_raw)
    digest = hashlib.sha256(markets_raw).hexdigest()
    if markets["schema_version"] != 1 or evidence["schema_version"] != 1:
        raise ValueError("Unsupported open comparison schema")
    if evidence["market_snapshot_sha256"] != digest:
        raise ValueError("Archive estimates belong to another market snapshot")
    as_of = instant(markets["as_of"])
    if instant(evidence["as_of"]) != as_of:
        raise ValueError("Archive scoring requested for a different market timestamp")
    archive_end = instant(evidence["archive_as_of"])
    signals = evidence["by_id"]
    exact = markets["claims"]
    near = markets.get("near_matches", [])
    if any(not c.get("rule_difference") for c in near):
        raise ValueError("Each near match must document its settlement difference")
    all_claims = [*exact, *near]
    ids = [str(c["id"]) for c in all_claims]
    if len(set(ids)) != len(ids) or set(ids) != set(signals):
        raise ValueError("Each open question must have one archive result")
    claims = []
    for claim, key in zip(all_claims, ids, strict=True):
        if len({v["platform"] for v in claim["venues"]}) < 2:
            raise ValueError(f"Expected two distinct venues for {key}")
        signal = signals[key]
        at = instant(signal["as_of"])
        if at > min(archive_end, as_of):
            raise ValueError(f"Archive timestamp exceeds the source cutoff for {key}")
        if signal.get("latest_post_at") and instant(signal["latest_post_at"]) > at:
            raise ValueError(f"Archive evidence is later than the estimate for {key}")
        p = signal["p_yes"]
        if signal["status"] == "historical_estimate":
            if (
                type(p) not in (float, int)
                or not math.isfinite(p)
                or not 0 <= p <= 1
                or signal["n_authors"] < 1
            ):
                raise ValueError(f"Invalid archive estimate for {key}")
        elif (
            signal["status"] not in {"embargoed", "opened_after_archive", "no_qualifying_evidence"}
            or p is not None
        ):
            raise ValueError(f"Unverified archive result for {key}")
        claims.append({**claim, "archive": signal})
    return {
        **markets,
        "claims": claims[: len(exact)],
        "near_matches": claims[len(exact) :],
        "archive_as_of": evidence["archive_as_of"],
        "archive_run": {k: v for k, v in evidence.items() if k != "by_id"},
    }


def publish(snapshot, output):
    if output.exists():
        previous = json.loads(output.read_bytes())
        if any(instant(snapshot[k]) < instant(previous[k]) for k in ("as_of", "archive_as_of")):
            raise ValueError("An older run cannot replace a newer published comparison")
    text = json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "snapshot.json"
        with path.open("w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        path.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "site/open-questions.json")
    parser.add_argument("--cache", type=Path, default=ROOT / "outputs/open-archive")
    parser.add_argument(
        "--release-dir", type=Path, help="Reuse a downloaded copy of the current public release"
    )
    parser.add_argument(
        "--registry", type=Path, help="Reviewed market pairs (defaults to the checked-in registry)"
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    # The directory lock also covers callers that use different cache locations.
    directory = os.open(output.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix="open-comparison-") as tmp:
            markets = Path(tmp) / "markets.json"
            evidence = Path(tmp) / "archive.json"
            market_cmd = [sys.executable, ROOT / "scripts/open_markets.py", "--output", markets]
            if args.registry:
                market_cmd.extend(["--registry", args.registry.resolve()])
            subprocess.run(market_cmd, check=True, cwd=ROOT)
            score_cmd = [
                sys.executable,
                ROOT / "scripts/score_open_archive.py",
                "--markets",
                markets,
                "--out",
                evidence,
                "--cache",
                args.cache.resolve(),
            ]
            if args.release_dir:
                score_cmd.extend(["--release-dir", args.release_dir.resolve()])
            subprocess.run(score_cmd, check=True, cwd=ROOT)
            snapshot = combine(markets.read_bytes(), json.loads(evidence.read_bytes()))
            publish(snapshot, output)
            print(
                f"Saved {len(snapshot['claims'])} exact and {len(snapshot['near_matches'])} near matches to {output}"
            )
    finally:
        os.close(directory)


if __name__ == "__main__":
    main()
