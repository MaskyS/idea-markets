"""Portable venue-only baseline and configurable expansion replay."""

import gzip
import hashlib
import json
import pickle
from itertools import zip_longest
from pathlib import Path

from idea_markets.contracts import Domain, MarketListing, PricePoint
from idea_markets.matching.cross_venue import CanonicalClaimBundle, VenueLeg
from idea_markets.venues.base import HttpClient, RawCache, VenueResolution, parse_ts

from .pairs import attach_pairs
from .selection import atomic_write, build_anchors, read_manifest


def original_bundles(manifest_path, manifest):
    if not manifest.get("reference"):
        return []
    spec = manifest["reference_artifact"]
    raw = (Path(manifest_path).parent / spec["filename"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("Frozen reference artifact has changed")
    records = json.loads(gzip.decompress(raw))

    def leg(data):
        resolution = data["resolution"]
        for field in ("resolution_ts", "settlement_ts"):
            resolution[field] = parse_ts(resolution.get(field))
        return VenueLeg(
            **{
                **data,
                "listing": MarketListing.model_validate(data["listing"]),
                "points": [PricePoint.model_validate(p) for p in data["points"]],
                "resolution": VenueResolution(**resolution),
            }
        )

    result = []
    for item, expected in zip(records, manifest["reference"], strict=True):
        bundle = CanonicalClaimBundle(
            **{
                **item,
                "domain": Domain(item["domain"]),
                "anchor": leg(item["anchor"]),
                "counterparts": [leg(x) for x in item["counterparts"]],
                "study_cohort": "reference",
            }
        )
        legs = [
            {"id": l.listing.listing_key, "grade": l.match_grade, "polarity": l.polarity}
            for l in bundle.all_legs
        ]
        if bundle.canonical_id != expected["id"] or legs != expected["legs"]:
            raise ValueError("Reference manifest and venue records disagree")
        result.append(bundle)
    return result


def replay(manifest_path, output, *, per_domain=None, max_total=None, verify_with_jev=True):
    manifest = read_manifest(manifest_path)
    output = Path(output)
    references = original_bundles(manifest_path, manifest)
    if max_total is not None and max_total < len(references):
        raise ValueError("max_total is smaller than the frozen reference set")
    expanded = build_anchors(manifest_path, output, per_domain)
    if audit_file := manifest.get("audit_file"):
        frozen = json.loads((Path(manifest_path).parent / audit_file).read_text())["anchors"]
        expected = {r["id"]: r for r in frozen if r["status"] == "selected"}
        if (per_domain is None or per_domain == manifest["default_per_domain"]) and {
            b.canonical_id for b in expanded
        } != set(expected):
            raise ValueError("Venue eligibility has changed since the cohort was frozen")
        for b in expanded:
            row = expected.get(b.canonical_id)
            if row and b.anchor.listing.rules_sha256 != row["rules_sha256"]:
                raise ValueError(f"Native rules have changed since review for {b.canonical_id}")
    if max_total is not None:
        by_domain = [[b for b in expanded if b.domain.value == d] for d in manifest["domains"]]
        expanded = [b for batch in zip_longest(*by_domain) for b in batch if b is not None][
            : max_total - len(references)
        ]
        retained = {b.canonical_id for b in expanded}
        audit_path = output / "expanded-anchor-audit.json"
        selection = json.loads(audit_path.read_text())
        for row in selection:
            if row["status"] == "selected" and row["id"] not in retained:
                row["status"] = "eligible; outside round-robin total cap"
        atomic_write(audit_path, json.dumps(selection, indent=2).encode())
    audit = []
    if match_file := manifest.get("counterpart_file"):
        rows = json.loads((Path(manifest_path).parent / match_file).read_text())
        with HttpClient(cache=RawCache(output / "http_cache")) as client:
            recorded = None
            if responses_file := manifest.get("pair_responses_file"):
                recorded = json.loads((Path(manifest_path).parent / responses_file).read_text())
            elif not verify_with_jev and rows:
                raise ValueError("A new counterpart requires verification or a recorded response")
            audit = attach_pairs(
                expanded, rows, client, output / "jev_cache", recorded_responses=recorded
            )
    atomic_write(output / "expanded-counterpart-audit.json", json.dumps(audit, indent=2).encode())
    atomic_write(output / "expanded-bundles.pkl", pickle.dumps(expanded))
    return references + expanded
