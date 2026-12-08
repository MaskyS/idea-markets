"""Attach reviewed venue provenance and enforce historical term eligibility on exports."""

import json
from pathlib import Path

CONDITIONS = json.loads(Path(__file__).with_name("conditions.json").read_text())


def apply_cohort_metadata(claim, cohort):
    claim["study_cohort"] = cohort
    record = CONDITIONS.get(claim["id"])
    if record is None:
        return claim
    claim["native_contract_source"] = record["url"]
    claim["native_rules_sha256"] = record["rules_sha256"]
    if note := record.get("note"):
        claim["contract_history_note"] = note
    if record.get("accuracy_eligible", True):
        return claim
    claim["accuracy_eligible"] = False
    for checkpoint in [claim["headline"], *claim["checkpoints"]]:
        for metric in ("brier_market", "brier_tw", "brier_diff", "logloss_diff"):
            checkpoint[metric] = None
        checkpoint["venue_brier"] = dict.fromkeys(checkpoint.get("venue_brier", {}))
    return claim
