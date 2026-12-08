"""S2 cross-venue claim matching: claim tuples, blocking, grading, and event clusters.

Inputs are pre-event rules only (title, rules text, scheduled deadline). Grades:

- ``A_exact``: same subject, predicate, comparator, threshold; deadlines within 48h.
- ``A_invertible``: identical claim up to a YES/NO flip (explicit negation, or a strict
  complement comparator on the same threshold, e.g. ``> 50`` vs ``<= 50``).
- ``B_shifted``: same event family but the resolving set differs: ``>=`` vs ``>`` at the
  same threshold (they disagree exactly at equality), different thresholds, a thresholded vs
  unthresholded claim, or deadlines more than 48h apart.
- ``C_cluster``: same entities/time block but a different predicate or subject (another
  candidate, cut vs hike). Useful for clustering, never for paired scoring.
- ``REJECTED``: no shared block or low similarity.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from idea_markets.contracts import (
    ClaimMarketLink,
    MarketListing,
    MatchGrade,
    Platform,
    sha256_canonical,
)

MATCHER_VERSION = "matcher-v1"
DEADLINE_TOLERANCE = timedelta(hours=48)
REJECT_SIMILARITY = 0.30
EXACT_SIMILARITY = 0.55

ALIASES: tuple[tuple[str, str], ...] = (
    (r"\bfederal reserve\b", "fed"),
    (r"\bthe fed\b", "fed"),
    (r"\bfomc\b", "fomc"),
    (r"\binterest rates?\b", "rate"),
    (r"\bbasis points?\b", "bps"),
    (r"\bbp\b", "bps"),
    (r"\bpercentage points?\b", "pp"),
    (r"\bper ?cent\b", "%"),
    (r"\bu\.s\.a?\.?\b", "us"),
    (r"\bunited states\b", "us"),
    (r"\bbtc\b", "bitcoin"),
    (r"\beth\b", "ethereum"),
    (r"\bdonald j\.? trump\b", "trump"),
    (r"\bdonald trump\b", "trump"),
    (r"\bopenai's\b", "openai"),
    (r"\bdecrease\b", "cut"),
    (r"\blower\b", "cut"),
    (r"\bcuts\b", "cut"),
    (r"\braise\b", "hike"),
    (r"\bincrease\b", "hike"),
    (r"\bhikes\b", "hike"),
    (r"\bwins\b", "win"),
    (r"\bwon\b", "win"),
)

STOPWORDS = frozenset(
    ["will", "the", "a", "an", "at", "its", "it", "by", "in", "of", "on", "to", "be", "is", "are", "was", "for", "from", "with", "as", "this", "that", "and", "or", "any", "there", "their", "before", "after", "during", "than", "market", "resolve", "resolves", "yes", "no", "what", "who", "which", "when", "does", "do", "did", "has", "have"]
)
MONTHS = frozenset(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "q1", "q2", "q3", "q4"]
)
NEGATION_PATTERNS = (
    r"\bnot\b", r"\bfail(?:s)? to\b", r"\bwon't\b", r"\bwill not\b", r"\bno longer\b",
    r"\bnever\b", r"\bwithout\b",
)

_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"\s*(bps|%|pp|k|m|b|bn|million|billion|usd|dollars|points)?"
# (pattern, comparator). Order matters: inclusive/strict phrases before bare numbers.
COMPARATOR_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\$?" + _NUM + r"\s*\+" + _UNIT, ">="),
    (r"(?:at least|no less than|minimum of|>=|≥)\s*\$?" + _NUM + _UNIT, ">="),
    (r"\$?" + _NUM + _UNIT + r"\s*or (?:more|higher|above|greater)", ">="),
    (r"(?:at most|no more than|maximum of|<=|≤)\s*\$?" + _NUM + _UNIT, "<="),
    (r"\$?" + _NUM + _UNIT + r"\s*or (?:less|fewer|lower|below)", "<="),
    (
        r"(?:more than|greater than|higher than|above|over|exceeds?|exceeding|>)\s*\$?"
        + _NUM + _UNIT,
        ">",
    ),
    (r"(?:less than|fewer than|lower than|below|under|<)\s*\$?" + _NUM + _UNIT, "<"),
    (r"(?:exactly|equal to)\s*\$?" + _NUM + _UNIT, "=="),
)
COMPLEMENT = {">=": "<", "<": ">=", ">": "<=", "<=": ">"}
SAME_DIRECTION = {">=": ">", ">": ">=", "<=": "<", "<": "<="}


@dataclass(frozen=True)
class ClaimTuple:
    raw_text: str
    tokens: frozenset[str]
    core_tokens: frozenset[str]  # tokens minus dates, numbers, negation
    temporal_tokens: frozenset[str]
    entities: frozenset[str]
    comparator: str | None
    threshold: float | None
    unit: str | None
    negated: bool
    deadline: datetime | None
    normalized: str


@dataclass(frozen=True)
class MatchInput:
    key: str
    platform: Platform | str
    title: str
    rules_text: str = ""
    deadline: datetime | None = None

    @classmethod
    def from_listing(cls, listing: MarketListing) -> MatchInput:
        return cls(
            key=listing.listing_key,
            platform=listing.platform,
            title=listing.title,
            rules_text="",  # titles carry the claim; rules are hashed, not matched on
            deadline=listing.scheduled_close_ts,
        )


@dataclass(frozen=True)
class MatchResult:
    key_a: str
    key_b: str
    grade: MatchGrade
    polarity: int
    similarity: float
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def to_link(self, claim_id: str, platform: Platform) -> ClaimMarketLink:
        """Link listing ``key_b`` to the claim that ``key_a`` anchors."""
        return ClaimMarketLink(
            claim_id=claim_id,
            listing_key=self.key_b,
            platform=platform,
            match_grade=self.grade,
            polarity=self.polarity,
            reason="; ".join(self.reasons),
            reviewer_id=f"auto:{MATCHER_VERSION}",
        )


def _normalize(text: str) -> str:
    s = text.lower().replace("’", "'")
    for pat, rep in ALIASES:
        s = re.sub(pat, rep, s)
    return s


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss") and tok != "bps":
        return tok[:-1]
    return tok


def _tokenize(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9%$]+(?:\.[0-9]+)?", text) if t not in STOPWORDS]


def _extract_comparator(text: str) -> tuple[str | None, float | None, str | None, str]:
    for pat, comp in COMPARATOR_PATTERNS:
        m = re.search(pat, text)
        if m:
            value = float(m.group(1))
            unit = (m.group(2) or "").strip() or None
            stripped = text[: m.start()] + " " + text[m.end():]
            return comp, value, unit, stripped
    return None, None, None, text


def _entities(original: str) -> frozenset[str]:
    """Capitalized words / acronyms in the original casing, normalized through aliases."""
    words = re.findall(r"\b[A-Z][A-Za-z0-9&.'-]*\b", original)
    ents: set[str] = set()
    for i, w in enumerate(words):
        lw = w.lower().strip(".'")
        if i == 0 and lw in STOPWORDS:
            continue
        if lw in STOPWORDS or lw in MONTHS:
            continue
        ents.update(_tokenize(_normalize(lw)))
    return frozenset(ents)


def extract_claim_tuple(title: str, rules_text: str = "", deadline: datetime | None = None
                        ) -> ClaimTuple:
    del rules_text  # reserved: rules are pre-event but too long for token matching
    norm = _normalize(title)
    negated = any(re.search(p, norm) for p in NEGATION_PATTERNS)
    comp, value, unit, stripped = _extract_comparator(norm)
    for p in NEGATION_PATTERNS:
        stripped = re.sub(p, " ", stripped)
    tokens = _tokenize(stripped)
    temporal = {t for t in tokens if t in MONTHS or re.fullmatch(r"(19|20)\d\d", t)}
    numbers = {t for t in tokens if re.fullmatch(r"[\d.%$]+", t)}
    core = set(tokens) - temporal - numbers
    if unit:
        core.discard(unit)
    return ClaimTuple(
        raw_text=title,
        tokens=frozenset(tokens),
        core_tokens=frozenset(core),
        temporal_tokens=frozenset(temporal),
        entities=_entities(title) - temporal,
        comparator=comp,
        threshold=value,
        unit=unit,
        negated=negated,
        deadline=deadline,
        normalized=" ".join(tokens),
    )


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def _trigrams(s: str) -> set[str]:
    s = f"  {s} "
    return {s[i: i + 3] for i in range(len(s) - 2)}


def similarity(a: ClaimTuple, b: ClaimTuple) -> float:
    """Mean of core-token Jaccard and character-trigram Jaccard (comparators stripped)."""
    tok = _jaccard(a.core_tokens | a.temporal_tokens, b.core_tokens | b.temporal_tokens)
    tri = _jaccard(_trigrams(a.normalized), _trigrams(b.normalized))
    return 0.5 * tok + 0.5 * tri


def block_keys(t: ClaimTuple) -> set[str]:
    """Blocking keys: entities, plus core tokens of length >= 4 as a fallback."""
    keys = {f"e:{e}" for e in t.entities}
    keys |= {f"t:{tok}" for tok in t.core_tokens if len(tok) >= 4}
    return keys


def classify(
    a: ClaimTuple, b: ClaimTuple, key_a: str = "a", key_b: str = "b"
) -> MatchResult:
    sim = similarity(a, b)
    reasons: list[str] = [f"sim={sim:.3f}"]
    shared_block = block_keys(a) & block_keys(b)
    if not shared_block or sim < REJECT_SIMILARITY:
        reasons.append("no shared block" if not shared_block else "similarity below reject")
        return MatchResult(key_a, key_b, MatchGrade.REJECTED, 1, sim, tuple(reasons))

    # Temporal tokens that both sides state must agree (e.g. "October 2026" vs "December").
    ta_months = a.temporal_tokens & MONTHS
    tb_months = b.temporal_tokens & MONTHS
    ta_years = a.temporal_tokens - MONTHS
    tb_years = b.temporal_tokens - MONTHS
    temporal_conflict = bool(
        (ta_months and tb_months and not ta_months & tb_months)
        or (ta_years and tb_years and not ta_years & tb_years)
    )

    core_diff = a.core_tokens ^ b.core_tokens
    ent_diff = a.entities ^ b.entities
    # Entities on one side only are fine when the other side mentions them as plain tokens.
    ent_conflict = {e for e in ent_diff if e not in (a.core_tokens & b.core_tokens)}
    core_overlap = _jaccard(a.core_tokens, b.core_tokens)
    if ent_conflict and (a.entities and b.entities) and not (a.entities & b.entities):
        reasons.append(f"disjoint entities {sorted(ent_conflict)}")
        return MatchResult(key_a, key_b, MatchGrade.C_CLUSTER, 1, sim, tuple(reasons))
    if core_overlap < 0.75 or sim < EXACT_SIMILARITY or (ent_conflict and core_diff):
        reasons.append(f"predicate/subject differs {sorted(core_diff)[:6]}")
        return MatchResult(key_a, key_b, MatchGrade.C_CLUSTER, 1, sim, tuple(reasons))

    shifted: list[str] = []
    polarity = 1
    if core_diff:
        shifted.append(f"minor wording differs {sorted(core_diff)[:4]}")
    if temporal_conflict:
        shifted.append(f"temporal tokens differ {sorted(a.temporal_tokens ^ b.temporal_tokens)}")

    # Threshold / comparator logic.
    if a.comparator is None and b.comparator is None:
        pass
    elif (a.comparator is None) != (b.comparator is None):
        shifted.append("thresholded vs unthresholded claim")
    elif a.unit != b.unit and a.unit and b.unit:
        shifted.append(f"threshold units differ {a.unit} vs {b.unit}")
    elif a.threshold != b.threshold:
        shifted.append(f"threshold differs {a.threshold} vs {b.threshold}")
    elif a.comparator == b.comparator:
        pass
    elif COMPLEMENT.get(a.comparator or "") == b.comparator:
        polarity = -polarity
        reasons.append(f"complement comparator {a.comparator} vs {b.comparator}")
    elif SAME_DIRECTION.get(a.comparator or "") == b.comparator:
        shifted.append(
            f"inclusive/strict mismatch {a.comparator} vs {b.comparator} at {a.threshold}"
        )
    else:
        shifted.append(f"comparators overlap only at equality {a.comparator} vs {b.comparator}")

    if a.negated != b.negated:
        polarity = -polarity
        reasons.append("explicit negation on one side")

    if a.deadline is not None and b.deadline is not None:
        gap = abs(a.deadline - b.deadline)
        if gap > DEADLINE_TOLERANCE:
            shifted.append(f"deadline gap {gap} > 48h")

    if shifted:
        reasons.extend(shifted)
        return MatchResult(key_a, key_b, MatchGrade.B_SHIFTED, polarity, sim, tuple(reasons))
    grade = MatchGrade.A_EXACT if polarity == 1 else MatchGrade.A_INVERTIBLE
    return MatchResult(key_a, key_b, grade, polarity, sim, tuple(reasons))


def match_pair(a: MatchInput, b: MatchInput) -> MatchResult:
    ta = extract_claim_tuple(a.title, a.rules_text, a.deadline)
    tb = extract_claim_tuple(b.title, b.rules_text, b.deadline)
    return classify(ta, tb, a.key, b.key)


def generate_candidates(
    left: Sequence[MatchInput],
    right: Sequence[MatchInput] | None = None,
    *,
    min_similarity: float = REJECT_SIMILARITY,
    max_deadline_gap: timedelta | None = timedelta(days=90),
    cross_platform_only: bool = True,
) -> list[MatchResult]:
    """Block on entity/token keys, then grade every blocked pair above ``min_similarity``.

    With ``right=None`` the left list is matched against itself (each unordered pair once).
    Output is sorted by (key_a, key_b) for determinism.
    """
    same = right is None
    right_items = list(left) if same else list(right or [])
    tuples_l = [extract_claim_tuple(x.title, x.rules_text, x.deadline) for x in left]
    tuples_r = (
        tuples_l if same
        else [extract_claim_tuple(x.title, x.rules_text, x.deadline) for x in right_items]
    )
    index: dict[str, list[int]] = {}
    for j, t in enumerate(tuples_r):
        for k in block_keys(t):
            index.setdefault(k, []).append(j)
    results: list[MatchResult] = []
    for i, ta in enumerate(tuples_l):
        seen: set[int] = set()
        for k in block_keys(ta):
            for j in index.get(k, ()):
                if j in seen or (same and j <= i):
                    continue
                seen.add(j)
                a, b = left[i], right_items[j]
                if cross_platform_only and str(a.platform) == str(b.platform):
                    continue
                tb = tuples_r[j]
                if (
                    max_deadline_gap is not None
                    and ta.deadline is not None
                    and tb.deadline is not None
                    and abs(ta.deadline - tb.deadline) > max_deadline_gap
                ):
                    continue
                if similarity(ta, tb) < min_similarity:
                    continue
                res = classify(ta, tb, a.key, b.key)
                if res.grade != MatchGrade.REJECTED:
                    results.append(res)
    return sorted(results, key=lambda r: (r.key_a, r.key_b))


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = sorted((ra, rb))
            self.parent[hi] = lo


def cluster_events(
    keys: Iterable[str],
    matches: Iterable[MatchResult],
    *,
    min_grade: MatchGrade = MatchGrade.C_CLUSTER,
) -> dict[str, str]:
    """Connected components over non-rejected match edges. Returns key -> cluster_id.

    ``cluster_id`` is ``"ev_" + sha256(sorted member keys)[:16]``, so it is stable across
    runs and input order.
    """
    order = [MatchGrade.A_EXACT, MatchGrade.A_INVERTIBLE, MatchGrade.B_SHIFTED,
             MatchGrade.C_CLUSTER]
    allowed = set(order[: order.index(min_grade) + 1])
    uf = _UnionFind()
    for k in keys:
        uf.find(k)
    for m in matches:
        if m.grade in allowed:
            uf.union(m.key_a, m.key_b)
    members: dict[str, list[str]] = {}
    for k in list(uf.parent):
        members.setdefault(uf.find(k), []).append(k)
    out: dict[str, str] = {}
    for group in members.values():
        cid = "ev_" + sha256_canonical(sorted(group))[:16]
        for k in group:
            out[k] = cid
    return dict(sorted(out.items()))
