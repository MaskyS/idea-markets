"""Add bounded, election-specific candidates to registered and named-subject selections."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from .hybrid import copy_clusters, retrieve
from .query import ClaimQuery, build_query
from .supplement import allocations

NOMINATION = (
    "nominee",
    "nomination",
    "nominate",
    "nominated",
    "primary",
    "primaries",
    "convention",
    "delegates",
    "ticket",
    "drop out",
    "drops out",
    "dropping out",
    "dropped out",
    "dropout",
    "step aside",
    "step down",
    "stepping aside",
    "stepping down",
    "stands down",
    "withdraw",
    "withdraws",
    "withdrawing",
    "withdrawal",
    "bow out",
    "bowing out",
    "stay in",
    "staying in",
    "stays in",
    "remain in the race",
    "leave the race",
    "replace",
    "replaced",
    "replacing",
    "replacement",
    "on the ballot",
)
ELECT = (
    "win",
    "wins",
    "winning",
    "won't win",
    "loses",
    "lose",
    "losing",
    "beat",
    "beats",
    "defeat",
    "elected",
    "election",
    "reelection",
    "re-election",
    "reelected",
    "re-elected",
    "victory",
    "landslide",
    "ballot",
    "candidate",
    "odds-on favorite",
    "polls",
    "race",
    "runoff",
    "run-off",
)
CONTROL = (
    "majority",
    "minority",
    "gop",
    "republicans",
    "democrats",
    "dems",
    "flip",
    "retake",
    "control",
    "control of",
    "hold",
    "sweep",
    "win",
    "lose",
    "seats",
    "take back",
    "keep",
)
OFFICES = (
    "president",
    "presidency",
    "white house",
    "presidential",
    "electoral college",
    "electoral votes",
)
POPULAR = ("popular vote", "popular votes", "national vote", "national popular vote")
NAMED = r"([A-Z][\w'’.-]*(?:[ -][A-Z][\w'’.-]*){0,4})"
MODAL = r"(?:will|won.t|would|can.t|cannot|going to|gonna|likely|unlikely|expect|predict|probably|think|definitely|no chance|doubt|confident|odds.on|favou?rite)"
PICK = r"(?:win(?:s|ning)?|los(?:e|es|ing)|beat(?:s)?|defeat|elect(?:ed)?|retake|regain|flip|hold|sweep|take back|keep|return to|become|be the next)"


@dataclass(frozen=True)
class ElectionSearch:
    family: str
    query: ClaimQuery


def _names(text):
    words = text.strip(' "').split()
    variants = [text.strip(' "'), words[-1]]
    if "-" in words[-1] and len(words) > 1:
        variants.extend([words[0], text.replace("-", " ")])
    return tuple(dict.fromkeys(v.lower() for v in variants))


def election_search(primary):
    """Identify the target contest from its grammar. An election mentioned as a deadline is insufficient."""
    title = primary.semantic_text.strip().replace("’", "'")
    t = title.lower()
    name = re.match(r"Will " + NAMED + r" (?:win|be elected|be the next|become)\b", title)
    city = re.search(
        r"\bwin (?:the )?" + NAMED + r" (?:Mayor race|mayoral (?:race|election))", title
    )
    if name and re.search(r"presidential nomination|(?:party|presidential) nominee", t):
        family = "presidential nomination"
        names = _names(name[1])
        event = NOMINATION
        action = r"(?:nominee|nomination|nominat(?:ed|ion)|on the ticket|drop(?:s|ped|ping)? out|step(?:s|ped|ping)? (?:down|aside)|withdraw(?:s|al|ing)?|bow(?:s|ing)? out|stay(?:s|ing)? in|remain(?:s|ing)? in|replac(?:e|ed|ing|ement))"
    elif "popular vote" in t and (name or re.search(r"\bwin(?:s)? (?:the )?popular vote", t)):
        candidate = re.search(NAMED + r" (?:win|wins) (?:the )?popular vote", title)
        if not (name or candidate):
            return None
        family = "popular vote"
        who = _names((name or candidate)[1])
        names = who
        event = POPULAR
        action = r"(?:(?:win|lose|take|carry|losing|winning)(?:s)? (?:the )?(?:national )?popular vote|popular vote (?:goes|will go))"
    elif (
        ("midterm" in t or "election" in t)
        and "control" in t
        and re.search(r"\b(house|senate)\b", t)
    ):
        family = "legislative control"
        chamber = re.search(r"\b(house|senate)\b", t)[1]
        names = (chamber,)
        event = CONTROL
        action = r"(?:flip|retake|regain|take back|win back|hold|retain|keep|lose|win|majority|control|sweep)"
    elif "win the most seats" in t:
        party = re.match(r"Will (.+?) win the most seats", title, re.IGNORECASE)
        if not party:
            return None
        names = tuple(x.strip().lower() for x in re.split(r"\s+[–—-]\s+", party[1]))
        family = "legislative seat winner"
        event = (*ELECT, "most seats", "majority", "plurality", "parliament", "largest party")
        action = PICK
    elif city:
        family = "mayoral party winner"
        city_name = city[1].lower()
        names = (
            ("nyc", "new york city", "new york")
            if city_name in ("nyc", "new york city")
            else (city_name,)
        )
        event = ("mayor", "mayoral", "mayor's race")
        action = PICK
    elif name and "speaker" in t:
        family = "legislative speaker"
        names = _names(name[1])
        event = ("speaker", "speakership", "speaker vote", "speaker race")
        action = PICK
    elif name and (
        "presidential election" in t or "elected president" in t or "prime minister" in t
    ):
        family = "national office"
        names = _names(name[1])
        event = (
            (*ELECT, *OFFICES)
            if "prime minister" not in t
            else (*ELECT, "prime minister", "next pm", "premiership")
        )
        action = PICK
    else:
        return None
    # Distinguish authorship evidence downstream; these cues only allocate review slots.
    name_pat = r"(?:^|[^\w])(?:" + "|".join(re.escape(x) for x in names) + r")(?:$|[^\w])"
    if family == "presidential nomination":
        pred = rf"(?:{MODAL}.{{0,28}}{action}|(?:is|isn.t|is not|won.t be|remains) (?:the |our |their )?(?:nominee|candidate)|(?:not |never )?(?:going (?:anywhere|nowhere)|dropping out|stepping aside))"
    else:
        pred = rf"(?:{MODAL}.{{0,30}}{action}|{action}.{{0,18}}(?:in november|the election|the presidency|the majority|the race|the popular vote))"
    priority = rf"(?is)(?:{name_pat}.{{0,50}}{pred}|{pred}.{{0,50}}{name_pat})"
    # The independent local event check is required even for the priority or semantic lane.
    cues = tuple(g for g in primary.concepts if g != names and g != event)
    return ElectionSearch(
        family, ClaimQuery((names, event, *cues), 2, title, priority_pattern=priority)
    )


def add_election_selection(
    rule,
    checkpoint,
    store,
    semantic,
    rows,
    primary,
    *,
    directional_overflow=False,
    depth_multiplier=1,
):
    """Select from each closed window after the v2 pool is immutable."""
    if depth_multiplier not in (1, 2) or directional_overflow and depth_multiplier != 1:
        raise ValueError("Unexpected election depth")
    plan = election_search(build_query(rule))
    result = {
        **primary,
        "selection_version": 3,
        "v2_scored": len(rows),
        "election_family": None,
        "election_query": None,
        "election_added": 0,
        "election_ids": [],
    }
    if directional_overflow:
        if primary.get("selection_version") != 3:
            raise ValueError("Directional overflow requires the complete version 3 input")
        result = {
            **primary,
            "selection_version": 4,
            "v3_scored": len(rows),
            "directional_overflow_added": 0,
            "directional_overflow_ids": [],
        }
    if depth_multiplier != 1:
        result["election_depth_multiplier"] = depth_multiplier
    if plan is None:
        return list(rows), result
    query = plan.query
    budget = primary["score_budget"]
    bins = [dict(b) for b in primary["bins"]]
    seen = {r.tweet_id for r in rows}
    out = list(rows)
    extras = []
    burst = budget // 3
    is_anchor = re.compile(query.patterns[0]).search
    is_event = re.compile(query.patterns[1]).search
    is_directional = re.compile(query.priority_pattern).search
    for b, cap in zip(bins, allocations(bins, budget), strict=True):
        cap *= depth_multiplier
        if b.get("skipped"):
            continue
        quota = b["available_slots"] - b["burst_slots"]
        pool_limit = min(1000, max(40, quota * 3, quota + burst))
        burst -= b["burst_slots"]
        b["election_limit"] = cap
        if not cap:
            continue
        if directional_overflow and b.get("election_directional_ranked", 0) <= math.ceil(
            0.75 * cap
        ):
            continue
        start, end = (datetime.fromisoformat(b[k]) for k in ("start", "end"))
        diag = {}
        pool = retrieve(
            rule.model_copy(update={"open_ts": start}),
            checkpoint.model_copy(
                update={"t_utc": end + timedelta(seconds=checkpoint.embargo_seconds)}
            ),
            store,
            semantic,
            bin_width=end - start + timedelta(microseconds=1),
            limit=pool_limit,
            diagnostics=diag,
            query=query,
        )
        rank = sorted(
            (
                r
                for r in pool
                if r.channel != "graph"
                and r.tweet_id not in seen
                and is_anchor(r.full_text)
                and is_event(r.full_text)
            ),
            key=lambda r: (-r.rrf_score, r.created_at, r.tweet_id),
        )
        directional = [r for r in rank if is_directional(r.full_text)]
        if directional_overflow:
            added = directional[:cap]
        else:
            added = directional[: math.ceil(cap * 0.75)]
            taken = {r.tweet_id for r in added}
            added.extend([r for r in rank if r.tweet_id not in taken][: cap - len(added)])
        ids = [r.tweet_id for r in added]
        seen.update(ids)
        extras.extend(ids)
        out.extend(added)
        if directional_overflow:
            b.update(
                v3_scored=b["scored"],
                scored=b["scored"] + len(ids),
                directional_overflow_ids=ids,
                directional_overflow_added=len(ids),
            )
            continue
        lane = diag["bins"][0]
        b.update(
            v2_scored=b["scored"],
            scored=b["scored"] + len(ids),
            election_added=len(ids),
            election_ids=ids,
            election_lexical_matches=lane["lexical_matches"],
            election_semantic_returned=lane["semantic_returned"],
            election_ranked_new=len(rank),
            election_directional_ranked=len(directional),
        )
    out.sort(key=lambda r: (r.created_at, r.tweet_id))
    if extras:
        clusters = copy_clusters(out)
        out = [r.model_copy(update={"copy_cluster_id": clusters[r.tweet_id]}) for r in out]
        if "subject_coverage" in primary and hasattr(store, "subject_coverage"):
            result["subject_coverage"] = store.subject_coverage(
                build_query(rule),
                rule.open_ts,
                datetime.fromisoformat(bins[-1]["end"]),
                [r.tweet_id for r in out],
            )
        if hasattr(store, "assert_snapshot"):
            store.assert_snapshot()
    result.update(bins=bins, channels_scored=dict(Counter(r.channel for r in out)))
    if directional_overflow:
        result.update(directional_overflow_added=len(extras), directional_overflow_ids=extras)
        return out, result
    result.update(
        bins=bins,
        election_family=plan.family,
        election_query=query.describe(),
        election_added=len(extras),
        election_ids=extras,
        channels_scored=dict(Counter(r.channel for r in out)),
    )
    return out, result
