"""S3x SEALED outcomes partition.

This module is on the outcome-firewall import blocklist: S4 retrieval, S5 stance and S6
signal must never import it (``contracts.firewall.OUTCOME_FORBIDDEN_IMPORTS``). Outcomes
are written to their own directory with a seal manifest; readers must declare a stage, and
only S7 (evaluate) and S8 (controls) may open the partition.

t_star = min(resolution_ts, first ts after which the reference YES price stays >= 0.97 or
<= 0.03 through resolution).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from idea_markets.contracts import (
    OutcomeRecord,
    OutcomeType,
    PricePoint,
    file_sha256,
    read_models_jsonl,
    write_models_jsonl,
)
from idea_markets.venues.base import VenueResolution, first_settled_ts

SEALED_DIRNAME = "sealed_outcomes"
SEALED_FILENAME = "outcomes.jsonl"
SEAL_MANIFEST = "SEAL.json"
ALLOWED_READER_STAGES = frozenset({"S7", "S8"})
T_STAR_HI = 0.97
T_STAR_LO = 0.03


class SealViolation(PermissionError):
    pass


def compute_t_star(
    prices: Sequence[PricePoint] | Sequence[tuple[datetime, float]],
    resolution_ts: datetime,
    *,
    hi: float = T_STAR_HI,
    lo: float = T_STAR_LO,
) -> datetime:
    series: list[tuple[datetime, float]] = [
        (p.effective_at, p.prob) if isinstance(p, PricePoint) else (p[0], float(p[1]))
        for p in prices
    ]
    settled = first_settled_ts(series, resolution_ts, hi, lo)
    return resolution_ts if settled is None else min(resolution_ts, settled)


def build_outcome_record(
    claim_id: str,
    cluster_id: str,
    resolution: VenueResolution,
    prices: Sequence[PricePoint],
    *,
    polarity: int = 1,
    outcome_type: OutcomeType = OutcomeType.BINARY,
    label_version: str = "v1",
) -> OutcomeRecord | None:
    """OutcomeRecord for a decisive resolution; None for void/ambiguous ones.

    ``polarity=-1`` flips the binary label and the reference price series, so the record is
    stated in the canonical claim's YES direction.
    """
    if not resolution.is_decisive or resolution.resolution_ts is None:
        return None
    y = resolution.y_binary
    series = [(p.effective_at, p.prob) for p in prices]
    if polarity == -1:
        y = None if y is None else 1 - y
        series = [(ts, 1.0 - p) for ts, p in series]
    return OutcomeRecord(
        claim_id=claim_id,
        cluster_id=cluster_id,
        label_version=label_version,
        outcome_type=outcome_type,
        y_binary=y,
        y_option_index=resolution.y_option_index,
        y_numeric=resolution.y_numeric,
        resolution_ts=resolution.resolution_ts,
        t_star_ts=compute_t_star(series, resolution.resolution_ts),
        disclosure_source=resolution.source,
        is_disputed=False,
    )


def write_sealed_outcomes(records: Sequence[OutcomeRecord], root: Path) -> Path:
    """Write ``<root>/sealed_outcomes/outcomes.jsonl`` plus a SEAL.json manifest."""
    sealed_dir = Path(root) / SEALED_DIRNAME
    path = sealed_dir / SEALED_FILENAME
    ordered = sorted(records, key=lambda r: (r.claim_id, r.label_version))
    digest = write_models_jsonl(ordered, path)
    (sealed_dir / SEAL_MANIFEST).write_text(
        json.dumps(
            {
                "sealed_at": datetime.now(UTC).isoformat(),
                "file": SEALED_FILENAME,
                "sha256": digest,
                "n_records": len(ordered),
                "allowed_readers": sorted(ALLOWED_READER_STAGES),
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return path


def read_sealed_outcomes(root: Path, *, reader_stage: str) -> list[OutcomeRecord]:
    if reader_stage not in ALLOWED_READER_STAGES:
        raise SealViolation(f"stage {reader_stage!r} may not read sealed outcomes")
    sealed_dir = Path(root) / SEALED_DIRNAME
    manifest = json.loads((sealed_dir / SEAL_MANIFEST).read_text(encoding="utf-8"))
    path = sealed_dir / manifest["file"]
    if file_sha256(path) != manifest["sha256"]:
        raise SealViolation(f"sealed outcomes hash mismatch at {path}")
    return read_models_jsonl(path, OutcomeRecord)
