"""Replay approved counterpart nominations using prospective contract clauses and price overlap."""

from pathlib import Path

from idea_markets.contracts import MatchGrade
from idea_markets.frame.outcomes import compute_t_star
from idea_markets.matching import cross_venue as cv

from .metadata import CONDITIONS
from .selection import curve, native_market

PAIRS = Path(__file__).with_name("reviewed-pairs.json")


def attach_pairs(bundles, rows, client, cache, *, recorded_responses=None):
    anchors = {b.canonical_id: b for b in bundles}
    verifier = cv.JevEquivalenceVerifier(cache, recorded_responses=recorded_responses)
    audits = []
    try:
        for spec in rows:
            if spec["anchor"] not in anchors:
                continue
            b = anchors[spec["anchor"]]
            a = b.anchor.listing
            c, raw, res, url = native_market(client, spec["id"], b.domain)
            if spec.get("candidate_rules_sha256", c.rules_sha256) != c.rules_sha256:
                raise ValueError(f"Counterpart rules changed; review required for {c.listing_key}")
            if c.platform == a.platform or c.listing_key in anchors:
                raise ValueError(f"Invalid cross-venue counterpart: {c.listing_key}")

            # Trading-close metadata may have moved forward on an early decision. Contractual
            # windows in the independent reviewed summaries provide each side's date evidence.
            def checked(listing, scope):
                return listing.model_copy(
                    update={"rules_text": scope, "description": "", "scheduled_close_ts": None}
                )

            reading = verifier.verify_one(
                checked(a, CONDITIONS.get(a.listing_key, {}).get("native_yes_condition", a.title)),
                checked(c, spec["scope"]),
            )
            report = {
                "anchor": a.listing_key,
                "candidate": c.listing_key,
                "title": c.title,
                "source": url,
                "rules_sha256": c.rules_sha256,
                "reason": spec["reason"],
                "verifier_grade": reading.grade.value,
                "same_event_prob": reading.same_event_prob,
            }
            audits.append(report)
            if reading.grade == MatchGrade.REJECTED:
                report["status"] = reading.reason
                continue
            grade = spec["max_grade"] if spec["max_grade"] == "B_shifted" else reading.grade.value
            if any(l.listing.platform == c.platform for l in b.counterparts):
                raise ValueError(
                    f"More than one accepted comparison on {c.platform} for {a.listing_key}"
                )
            points = curve(client, c, raw, res)
            start = max(a.open_ts, b.anchor.points[0].effective_at)
            end = compute_t_star(b.anchor.points, b.anchor.resolution.resolution_ts)
            if not res.is_decisive or not cv._has_comparable_curve(points, start, end):
                report["status"] = (
                    "no decisive settlement or insufficient overlapping price observations"
                )
                continue
            if reading.polarity < 0:
                points = [p.model_copy(update={"prob": 1 - p.prob}) for p in points]
            b.counterparts.append(
                cv.VenueLeg(
                    c, points, res, grade, reading.polarity, spec["reason"], reading.same_event_prob
                )
            )
            report["status"] = grade
    finally:
        verifier.close()
    return audits
