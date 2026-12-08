"""Independent, election-only checks on the contest a speaker forecasts."""

import json
import re

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import sha256_canonical
from idea_markets.retrieval.election_search import election_search
from idea_markets.retrieval.query import build_query
from idea_markets.stance.grounded_clauses import model_state
from idea_markets.stance.jev import validate, write_cached_response

VERSION = "jev-election-contest-v1"
CONTEST = {
    "presidential nomination": r"nomina(?:tion|ted|te)|nominee|party.s candidate|on the ticket|drop(?:s|ping)? out|withdraw(?:s|al)?|step(?:s|ping)? aside",
    "national office": r"president|presidency|prime minister|premiership|the white house|electoral college|another term",
    "popular vote": r"popular vote|nationwide vote|national vote|more (?:total )?votes",
    "legislative control": r"(?:house|senate|chamber|congress)|majority|control",
    "legislative seat winner": r"most seats|largest party|plurality|majority of seats",
    "legislative speaker": r"speaker|speakership",
    "mayoral party winner": r"mayor|mayoral",
}
REPORTING = re.compile(
    r"\b(?:says?|said|reports?|reported|according to|told|wrote|writes|quotes?|retweeted|polls? (?:show|say)|predicts? that)\b",
    re.IGNORECASE,
)
QUOTED = re.compile(r'["“”]|(?:^|\n)\s*>')
GUARD = re.compile(
    r"\b(?:if|unless|would|might have|could have|wish|hope|should|ought|imagine|suppose|want|wanted|joke|haha|parody|allegedly|rumou?r|reportedly|seems to think|argues?|believes? that|they think|he thinks|she thinks|he expects|she expects|market odds|betting odds|on polymarket|on kalshi|bookmakers?|he predicts|she predicts)\b",
    re.IGNORECASE,
)
FUTURE = re.compile(
    r"\b(?:will|won.t|cannot|can.t|going to|unlikely|likely|odds.on|favou?rite|expect|predict|i (?:still )?(?:think|doubt|believe)|no chance|definitely|probably)\b",
    re.IGNORECASE,
)
RIVALS = {
    "presidential nomination": r"general election|another term|electoral votes?|presidency|white house|reelection|re-election|win(?:s)? (?:the|in) november|if .{0,35} wins?\b",
    "national office": r"nomination|nominee|primary|popular vote|more votes|seat gains?",
    "popular vote": r"electoral (?:college|votes?)|presidency|white house|win(?:s)? (?:the )?election",
    "legislative control": r"gain(?:s|ing)? (?:\w+ )?seats|pick(?:s|ing)? up (?:\w+ )?seats|more seats|hold(?:s|ing)? (?:a|the) seat|senat(?:e|or)|house",
    "legislative seat winner": r"pick(?:s|ing)? up|more seats|gain(?:s|ing)?|vote share",
    "legislative speaker": r"nomination|nominee|conference vote|caucus vote|nominated",
    "mayoral party winner": r"primary|nomination|nominee|endorsement",
}
READ = {
    "assessment": {
        "type": "choice",
        "instructions": (
            "Identify the exact election contest and speaker in these archived words. Can the writer's own prediction be used for the supplied contract? A person winning an ultimate office, winning a party nomination, collecting delegates, winning a popular vote, winning a speaker caucus ballot, and securing a chamber majority are DIFFERENT events. Do not infer a nomination from a prediction about the general election, even if nomination normally comes first. More seats is not necessarily a majority. The whole post may contain multiple clauses. Credit an independently asserted or adopted prediction for the specified contest in any clause. Simply introducing, quoting, linking or summarizing another person's opinion does not adopt it. Ordinary first-person probabilities count. Do not infer the subject from the contract alone."
        ),
        "criteria": {
            "own_target": "The writer expresses or adopts a prediction for this exact contest.",
            "different_contest": "The author's forecast concerns a different contest or measure; there is no personal prediction for the target contest.",
            "reported_only": "The contract-relevant stance belongs only to another speaker; the author neither endorses it nor makes a separate contract prediction.",
            "unclear": "Neither a clear independent target forecast nor a demonstrable different contest or borrowed voice.",
        },
    }
}
SIDE = {
    "side": {
        "type": "choice",
        "instructions": (
            "Read the single unquoted sentence independently. For the exact contract which way does this author personally lean? A probable winner, an odds-on pick, or a stated expectation counts even without certainty. Require the person, party or chamber, exact contest, and forecast to be identifiable in the author's own sentence. Merely remaining a candidate does not imply securing a nomination. Dropping out pre-nomination can predict losing it. Forecasts about a different race, speculation about someone else's view, quoted/reporting, hypotheticals and wishes are insufficient. The market question is not part of the tweet."
        ),
        "criteria": {
            "yes": "The named authorial forecast supports a YES result in the specified contest.",
            "no": "The named authorial forecast supports a NO result in the specified contest.",
            "insufficient": "The subject, contest, side or own forecast cannot be grounded in the provided sentence.",
        },
    }
}
VOICE = {
    "voice": {
        "type": "choice",
        "instructions": (
            "In isolation is the supplied sentence a standalone personal prediction for the precise named electoral contest? Does it contain an explicit subject and a forward-looking assertion, independent of links and absent parent? A writer saying a candidate is odds-on explicitly leans toward that candidate if the words identify the office or nomination. Preserve predictions in ordinary language; reject reporting, outside odds, sharing someone else's opinion, speculation about a different race, completed events, or dependencies on missing context."
        ),
        "criteria": {
            "self_contained_forecast": "The sentence itself identifies this contest and a named actor and conveys its author's own forecast.",
            "other": "At least one of the subject, contest, speaker, intention or timing depends on missing information or the wrong event.",
        },
    }
}


def family_for(claim):
    plan = election_search(build_query(claim))
    return plan.family if plan and plan.family in CONTEST else None


def subject_names(title, family):
    if family == "legislative control":
        return re.findall(r"\b(?:house|senate)\b", title, re.IGNORECASE)
    if family == "mayoral party winner":
        return re.findall(r"\b(?:NYC|New York City)\b", title, re.IGNORECASE)
    m = re.search(
        r"(?:^Will\s+|^)(.+?)\s+(?:wins?\b|be elected\b|become\b|be the next\b)",
        title,
        re.IGNORECASE,
    )
    if not m:
        return []
    full = m[1].strip()
    return [full, full.split()[-1]]


def witness(title, family, text):
    if (
        not text
        or REPORTING.search(text)
        or QUOTED.search(text)
        or GUARD.search(text)
        or conflicting_scope(title, text)
    ):
        return None
    names = subject_names(title, family)
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        clean = re.sub(r"(?:\[HANDLE\]|@\w+|https?://\S+)", " ", sentence).strip()
        if (
            "?" in clean
            or not FUTURE.search(clean)
            or not re.search(CONTEST[family], clean, re.IGNORECASE)
        ):
            continue
        if any(
            re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", clean, re.IGNORECASE) for n in names
        ):
            return clean
    return None


def decision(scorer, claim, row, family, mode):
    state = model_state(claim, row)
    title = state["market_question"]
    body = state["author_text"]
    marked = bool(REPORTING.search(body) or re.search(RIVALS[family], body, re.IGNORECASE))
    w = witness(title, family, body) if mode == "witness" else None
    if (mode == "review" and not marked) or (mode == "witness" and not w):
        return None
    common = {
        k: state[k] for k in ("market_question", "contract_condition", "posted_utc", "instructions")
    }
    common["contest"] = family
    observation = {
        **common,
        **(
            {"author_text": body, "parent": state["parent"], "quote": state["quote"]}
            if mode == "review"
            else {"author_sentence": w}
        ),
    }
    out = {
        "version": VERSION,
        "mode": mode,
        "contest": family,
        "input_sha256": sha256_canonical(observation),
        "checks": {},
        "input_tokens": 0,
        "output_tokens": 0,
        "veto": None,
        "side": None,
    }
    if scorer.offline:
        return {**out, "veto": "unobserved"} if mode == "review" else None
    for q in [READ] if mode == "review" else [SIDE, VOICE]:
        key = sha256_canonical([PINNED_JEV_MODEL, VERSION, q, observation])
        path = scorer.cache / "election_contest" / (key + ".json")
        if path.exists():
            res = json.loads(path.read_text())
        else:
            res = scorer._request(observation, q)
            validate(res, q)
            write_cached_response(path, res)
        answers = validate(res, q)
        name = next(iter(q))
        a = answers[name]
        out["checks"][name] = {
            "request_sha256": key,
            "choice": a["choice"],
            "probabilities": a["probabilities"],
        }
        for k in ["input_tokens", "output_tokens"]:
            out[k] += res["usage"][k]
    if mode == "review":
        a = out["checks"]["assessment"]
        if (
            a["choice"] in {"different_contest", "reported_only"}
            and a["probabilities"][a["choice"]] >= 0.80
        ):
            out["veto"] = a["choice"]
    else:
        a, b = [out["checks"][k] for k in ("side", "voice")]
        if (
            a["choice"] != "insufficient"
            and a["probabilities"][a["choice"]] >= 0.80
            and b["choice"] == "self_contained_forecast"
            and b["probabilities"][b["choice"]] >= 0.80
        ):
            out["side"] = a["choice"]
    return out


# Unlike the model-only question above, a literal witness binds the grammatical
# subject to one electoral predicate. It does not turn a general election win,
# campaigning, or a party's polling lead into a nomination forecast.
LITERAL_VERSION = "election-contest-literal-v2"
_FIRST_PERSON = r"i\s+(?:(?:still|really|personally|honestly)\s+)?(?:think|believe|expect|predict)\s+(?:that\s+)?"
_PARTY = r"(?:(?:the|our|their|party.s|democratic|republican|presidential|party)\s+){0,4}"
_PREDICATES = {
    "presidential nomination": rf"(?:be(?:come)? {_PARTY}nominee|be (?:re)?nominated|win {_PARTY}nomination|(?:withdraw|drop out)(?: from the race)? before (?:the party (?:chooses|selects|names) (?:its|the) nominee|the nomination (?:vote|ballot)))",
    "national office": r"(?:be(?:come)? (?:the )?(?:next )?(?:president|prime minister)|win (?:the )?presidency|be elected president)",
    "popular vote": r"(?:win|take|lose) (?:the )?(?:national )?popular vote",
    "legislative speaker": r"(?:be(?:come)? (?:the )?(?:next )?speaker|win (?:the )?(?:speakership|speaker vote))",
    "legislative seat winner": r"(?:win (?:the )?most seats|be (?:the )?largest party)",
}
_OUTSIDE_TIME = re.compile(
    r"\b(?:some day|someday|one day|next time|another time|after this election|eventually|used to|never said|thought|used to think)\b",
    re.IGNORECASE,
)
_RIVAL_NOMINEE = re.compile(
    r"\b([A-Z][\w'-]*(?: [A-Z][\w'-]*){0,2}) (?:wins?|won|secures?|clinche[sd]) (?:the |their |his |her )?(?:(?:party|Democratic|Republican|presidential) )?nomination\b"
)
_REPORT_FRAME = re.compile(
    r"""^([^\n]{0,250}\b(?:says?|said|wrote|writes|reports?|reported)\b[^\n]{0,250}):\s*\n+\s*(?=["“])""",
    re.IGNORECASE,
)
_QUOTE_BLOCK = re.compile(r'["“][^"”]+["”]', re.DOTALL)
_ADOPTION = re.compile(
    r"\b(?:i|we) (?:agree|disagree|endorse|believe|predict|think|expect)|\b(?:rightly|wrongly|correctly|spot.on|my (?:view|prediction))\b",
    re.IGNORECASE,
)


def only_quoted_forecast(body):
    m = _REPORT_FRAME.match(body.strip())
    if not m or _ADOPTION.search(m[1]):
        return False
    residual = _QUOTE_BLOCK.sub(" ", body.strip()[m.end() :])
    return not re.search(r"\w", re.sub(r"https?://\S+", "", residual))


def other_named_nomination(title, body, parent="", quote=""):
    """An explicitly named rival is the subject of every nomination mention."""
    names = subject_names(title, "presidential nomination")

    def has_subject(s):
        return any(
            re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", s, re.IGNORECASE) for n in names
        )

    if (
        not names
        or not has_subject(body)
        or re.search(r"nomina(?:t|ee)", f"{parent} {quote}", re.IGNORECASE)
    ):
        return False
    chunks = re.split(r"(?<=[.!?])\s+|\n+", body)
    mentioned = [s for s in chunks if re.search(r"nomina(?:t|ee)", s, re.IGNORECASE)]
    return bool(mentioned) and all(
        not has_subject(s) and _RIVAL_NOMINEE.search(s) for s in mentioned
    )


def conflicting_scope(title, body):
    years = set(re.findall(r"\b20\d{2}\b", title))
    post_years = set(re.findall(r"\b20\d{2}\b", body))
    if post_years and (not years or post_years - years):
        return True
    return any(
        party in title.casefold() and re.search(rival, body, re.IGNORECASE)
        for party, rival in (
            ("democratic", r"\b(?:republican|gop)\b"),
            ("republican", r"\bdemocratic\b"),
        )
    )


def literal_witness(title, family, body):
    if (
        family not in _PREDICATES
        or REPORTING.search(body)
        or GUARD.search(body)
        or QUOTED.search(body)
        or _OUTSIDE_TIME.search(body)
    ):
        return None
    if conflicting_scope(title, body):
        return None
    names = subject_names(title, family)
    if not names:
        return None
    actor = "(?:" + "|".join(re.escape(n) for n in names) + ")"
    verb = r"(?P<modal>will not|won't|will|is unlikely to|is likely to|is (?:the )?odds[ -]on (?:favou?rite )?to|is (?:the )?favou?rite to)"
    pattern = re.compile(
        _FIRST_PERSON
        + actor
        + r"\s+"
        + verb
        + r"\s+(?P<predicate>"
        + _PREDICATES[family]
        + r")(?:\s+(?:this year|in (?:20\d{2}|november)))?[.!]?",
        re.IGNORECASE,
    )
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
        clean = re.sub(r"(?:\[HANDLE\]|@\w+)\s*", "", sentence).strip()
        if m := pattern.fullmatch(clean):
            negative = m["modal"].lower() in {"will not", "won't", "is unlikely to"}
            exit_before_vote = m["predicate"].lower().startswith(("withdraw", "drop out"))
            if exit_before_vote and negative:
                # Staying in the race does not predict winning the nomination.
                return None
            lose = exit_before_vote or m["predicate"].lower().startswith("lose ")
            return {
                "side": "no" if negative != lose else "yes",
                "sentence_sha256": sha256_canonical(clean),
            }
    return None


def literal_decision(claim, row, family, mode, raw_direction):
    state = model_state(claim, row)
    title = state["market_question"]
    body = state["author_text"]
    out = {
        "version": LITERAL_VERSION,
        "mode": mode,
        "contest": family,
        "input_sha256": sha256_canonical([LITERAL_VERSION, state]),
        "veto": None,
        "side": None,
    }
    if mode == "review":
        if only_quoted_forecast(body):
            return {
                **out,
                "veto": "reported_only",
                "basis": "attribution frame followed exclusively by direct quotation",
            }
        if family == "presidential nomination" and other_named_nomination(
            title, body, state["parent"], state["quote"]
        ):
            return {
                **out,
                "veto": "different_contest",
                "basis": "nomination predicate names another candidate",
            }
    else:
        hit = literal_witness(title, family, body)
        if hit and hit["side"] == ("yes" if raw_direction > 0 else "no"):
            return {
                **out,
                **hit,
                "basis": "first-person sentence binds the named subject to the exact contest",
            }
    return None


def review_batch(scorer, claim, rows, judgments):
    from concurrent.futures import ThreadPoolExecutor

    from idea_markets.contracts.schemas import ElectionContestReceipt
    from idea_markets.signal.aggregator import ELECTION_CONTEST_VERSION, direct_exclusion

    family = family_for(claim)

    def review(j):
        reason = direct_exclusion(j, require_clause_grounding=True)
        has_context = j.context_tier == 1 or j.standalone_context
        row = rows[j.tweet_id]
        mode = None
        if family and not reason and has_context:
            mode = "review"
        elif family and (
            reason
            in {
                None,
                "contract position unclear",
                "author forecast unconfirmed",
                "low relevance",
                "confirmation missing",
            }
            and (reason or not has_context)
            and j.act == "own_forecast"
            and j.already_done < 0.5
            and j.direction != 0
            and j.echo_tier == "none"
            and not (row.quoted_tweet_id and not row.quoted_text)
            and not (j.confirmation and j.confirmation.textual_limitation)
        ):
            mode = "witness"
        receipt = None
        if mode:
            receipt = literal_decision(claim, row, family, mode, j.direction) or decision(
                scorer, claim, row, family, mode
            )
            if (
                receipt
                and receipt.get("side")
                and receipt["side"] != ("yes" if j.direction > 0 else "no")
            ):
                receipt["side"] = None
        if receipt is None:
            if reason:
                return None
            receipt = {
                "version": VERSION,
                "mode": "not_applicable",
                "contest": family,
                "input_sha256": sha256_canonical(
                    [ELECTION_CONTEST_VERSION, family, j.request_sha256]
                ),
            }
        return ElectionContestReceipt.model_validate(
            {**receipt, "method_version": receipt["version"], "version": ELECTION_CONTEST_VERSION}
        )

    with ThreadPoolExecutor(max_workers=scorer.workers) as pool:
        for j, receipt in zip(judgments, pool.map(review, judgments), strict=True):
            j.election_contest = receipt
