"""Outcome firewall, Snowflake timestamp verification, and canonical hashing."""

from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TWITTER_EPOCH_MS = 1288834974657

OUTCOME_FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "y",
        "y_binary",
        "y_option_index",
        "y_numeric",
        "outcome",
        "resolution",
        "resolution_ts",
        "t_star_ts",
        "actual_close_ts",
        "settlement_ts",
        "winner",
        "outcome_prices",
        "favorite_count",
        "retweet_count",
        "num_followers",
    }
)

OUTCOME_FORBIDDEN_IMPORTS: frozenset[str] = frozenset(
    {
        "OutcomeRecord",
        "idea_markets.frame.outcomes",
        "idea_markets.evaluate",
    }
)


def sha256_canonical(obj: Any) -> str:
    """Deterministic SHA-256 hex digest of any JSON-serializable object."""
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def decode_snowflake_utc(tweet_id: str) -> datetime | None:
    """Decode Twitter Snowflake ID (>= 2011) to UTC datetime. Returns None for pre-snowflake IDs."""
    try:
        tid = int(tweet_id)
    except (ValueError, TypeError):
        return None
    if tid < (1 << 22):
        return None
    ms = (tid >> 22) + TWITTER_EPOCH_MS
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)


def verify_snowflake_timestamp(
    tweet_id: str, created_at: datetime, max_drift_seconds: float = 5.0
) -> bool:
    """Verify created_at agrees with Twitter Snowflake ID timestamp (for tweets since 2015)."""
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    if created_at.year < 2015:
        return True
    decoded = decode_snowflake_utc(tweet_id)
    if decoded is None:
        return False
    return abs((created_at - decoded).total_seconds()) <= max_drift_seconds


def assert_no_outcome_fields(columns_or_keys: Iterable[str], context: str = "") -> None:
    """Hard runtime firewall: fail if any forbidden outcome/future field reaches S4/S5/S6."""
    present = sorted(set(columns_or_keys) & OUTCOME_FORBIDDEN_FIELDS)
    if present:
        raise AssertionError(
            f"Outcome firewall violation in {context or 'stage'}: forbidden fields {present}"
        )


def assert_as_of_causal(
    item_ts: datetime,
    checkpoint_ts: datetime,
    embargo_seconds: int = 0,
    context: str = "",
) -> None:
    """Hard temporal invariant: item_ts <= checkpoint_ts - embargo_seconds."""
    i_utc = item_ts.replace(tzinfo=UTC) if item_ts.tzinfo is None else item_ts.astimezone(UTC)
    c_utc = checkpoint_ts.replace(tzinfo=UTC) if checkpoint_ts.tzinfo is None else checkpoint_ts.astimezone(UTC)
    delta = (c_utc - i_utc).total_seconds()
    if delta < embargo_seconds:
        raise AssertionError(
            f"Causal clock violation in {context or 'stage'}: "
            f"item_ts={i_utc.isoformat()} violates checkpoint={c_utc.isoformat()} - {embargo_seconds}s"
        )


def scan_package_for_outcome_imports(package_dir: Path) -> list[str]:
    """Static AST firewall: ensure retrieval/stance/signal never import OutcomeRecord/evaluate."""
    violations: list[str] = []
    if not package_dir.exists():
        return violations
    for py_file in sorted(package_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name.startswith(bad) for bad in OUTCOME_FORBIDDEN_IMPORTS):
                        violations.append(f"{py_file}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if any(mod.startswith(bad) for bad in OUTCOME_FORBIDDEN_IMPORTS):
                    violations.append(f"{py_file}: from {mod} import ...")
                for alias in node.names:
                    if alias.name in OUTCOME_FORBIDDEN_IMPORTS:
                        violations.append(f"{py_file}: from {mod} import {alias.name}")
    return violations
