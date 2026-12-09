"""Read a prospective verdict or ETF disposition used as the premise of another forecast."""

import calendar
import json
import re
from datetime import date

from idea_markets import PINNED_JEV_MODEL
from idea_markets.contracts import sha256_canonical
from idea_markets.stance.grounded_clauses import model_state
from idea_markets.stance.jev import validate, write_cached_response

VERSION = "prospective-disposition-v1"
FLAGS = re.IGNORECASE
JURY = re.compile(r"\b(?:jury|jurors?|verdict|court)\b", FLAGS)
GUILT = re.compile(r"\b(?:guilty|convict(?:s|ed|ion)?|acquit(?:s|ted|tal)?)\b", FLAGS)
FUND = re.compile(r"\b(?:etfs?|exchange.traded funds?)\b", FLAGS)
DECISION = re.compile(
    r"\b(?:approv(?:e[ds]?|al)|den(?:y|ies|ied|ial)|reject(?:ed|s|ion)?)\b", FLAGS
)
FUTURE = re.compile(r"\b(?:will|won.t|expect|predict|going to|likely|unlikely)\b", FLAGS)
CONDITIONAL = re.compile(
    r"""\b(?:if|unless|assuming|suppose|would|could|might|hope|wish|reportedly|"""
    r"""according to|says?|said|polymarket|kalshi|betting odds|market odds)\b|[“”"?>]""",
    FLAGS,
)
MONTH = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b"
    r"|\b(?:before|by|this|next) (?:the deadline|week|month|year|quarter)\b",
    FLAGS,
)
ASSETS = ({"eth", "ether", "ethereum"}, {"btc", "bitcoin"}, {"sol", "solana"}, {"xrp", "ripple"})


def family(question, condition, text):
    if (
        not FUTURE.search(text)
        or CONDITIONAL.search(text)
        or "https://" in text
        or "http://" in text
    ):
        return None
    if (
        re.search(r"\b(?:convicted|conviction|acquitted|acquittal)\b", question, FLAGS)
        and GUILT.search(text)
        and JURY.search(text)
    ):
        return "criminal verdict"
    if (
        (
            FUND.search(question)
            and DECISION.search(question)
            and FUND.search(text)
            and DECISION.search(text)
        )
        and MONTH.search(text)
        and re.search(r"\bspot\b", condition, FLAGS)
    ):
        target = set(re.findall(r"\w+", f"{question} {condition}".lower()))
        source = set(re.findall(r"\w+", text.lower()))
        if any(target & aliases and source & aliases for aliases in ASSETS):
            return "spot ETF decision"
    return None


_PREMISE = re.compile(
    r"^(?:@\w+\s+)*(?P<subject>(?P<asset>[A-Za-z]+) (?:spot )?ETF "
    r"(?P<disposition>denial|rejection|approval) in (?P<month>[A-Za-z]+)) "
    r"will (?!not necessarily|only if)(?P<effect>[^.!?]+)[.!]?(?:\s.*)?$",
    FLAGS | re.DOTALL,
)


_APPROVAL_CONDITION = re.compile(
    r"(?:the )?(?:US |U\.S\. )?(?:SEC|Securities and Exchange Commission) approves "
    r"any spot (?P<asset>[A-Za-z]+) ETF by (?P<month>[A-Za-z]+) (?P<day>\d{1,2}),? "
    r"(?P<year>20\d{2})(?: at \d{1,2}:\d{2}(?::\d{2})? (?:AM|PM) (?:ET|EST|EDT|UTC))?\.?",
    FLAGS,
)
_RETRACTION = re.compile(
    r"\b(?:possibly|hypothetical|scenario|not investment advice|but|although|unless|"
    r"doubt|never|unlikely|uncertain|not|won.t|don.t|doesn.t|isn.t|wouldn.t|"
    r"avoid(?:ed)?|rule[ds]? out|improbable|only a possibility|just kidding)\b",
    FLAGS,
)


def dated_premise(condition, body, posted):
    """A class-wide fund decision as the categorical subject of a future consequence."""
    m = _PREMISE.fullmatch(body.strip())
    if not m or CONDITIONAL.search(body) or _RETRACTION.search(body):
        return None
    deadline = _APPROVAL_CONDITION.fullmatch(condition.strip())
    if not deadline:
        return None
    months = {name.casefold(): i for i, name in enumerate(calendar.month_name) if i}
    month = months.get(m["month"].casefold())
    if not month or month != months.get(deadline["month"].casefold()):
        return None
    year, day = int(deadline["year"]), int(deadline["day"])
    if day != calendar.monthrange(year, month)[1] or not (
        posted.year == year and posted < date(year, month, day)
    ):
        return None
    if not any(
        m["asset"].casefold() in aliases and deadline["asset"].casefold() in aliases
        for aliases in ASSETS
    ):
        return None
    return {
        "subject_of_will": m["subject"],
        "predicted_consequence": m["effect"],
        "disposition_side": "yes" if m["disposition"].lower() == "approval" else "no",
    }


def question(name, instructions, choices):
    return {name: {"type": "choice", "instructions": instructions, "criteria": choices}}


def read(scorer, observation, questions):
    key = sha256_canonical([PINNED_JEV_MODEL, VERSION, questions, observation])
    path = scorer.cache / "prospective_event" / (key + ".json")
    if path.exists():
        result = json.loads(path.read_text())
    else:
        result = scorer._request(observation, questions)
        validate(result, questions)
        write_cached_response(path, result)
    a = validate(result, questions)[next(iter(questions))]
    return {
        "request_sha256": key,
        "choice": a["choice"],
        "probabilities": a["probabilities"],
    }, result["usage"]


ATTRIBUTION = question(
    "commitment",
    "Does the author personally predict the disposition in the stated event class? "
    "An unconditional assertion of a future consequence of a specifically dated decision can "
    "presuppose that decision. Distinguish an assumed future fact ('A will cause B') from a "
    "hypothetical ('if A then B'), a hope, past news, quotation or reporting another forecast.",
    {
        "endorsed": "The author presents this future disposition as their own expectation.",
        "other": "An assertion of the author's expectation for this prospective event is absent.",
    },
)
TARGET = question(
    "side",
    "Identify the subject, kind of event, direction and date from the post and any supplied contemporaneous "
    "context. Is the author's predicted disposition on the YES or NO side of this specific contract? "
    "For a jury predicting a guilty verdict, an identified trial already underway may ground the deadline "
    "if the election deadline lies months ahead. The named defendant and criminal case must be supported; "
    "a civil jury, pending charge, other defendant or unspecified possible future trial is insufficient. "
    "For ETF approval, a categorical prediction about the named asset's ETF decision in the applicable month "
    "can identify the generally discussed spot approval decision even with the conventional short name. A "
    "futures product, single issuer decision that leaves others open, market price, different month, "
    "different asset or wish is insufficient. Do not supply the subject or outcome from the market alone.",
    {
        "yes": "The author's specified future disposition supports the affirmative contract.",
        "no": "The author's specified future disposition supports the negative contract.",
        "unclear": "Wrong or uncertain subject, date, disposition or contract scope.",
    },
)
STANDALONE = question(
    "context",
    "Can a reader identify the author’s predicted event using just the author's words? "
    "For an ETF call, explicitly naming the underlying asset, its ETF, regulatory disposition and "
    "decision month suffices. A missing antecedent, ungrounded date, an unspecified product, naming "
    "only a trading consequence, or depending on a parent or quoted post does not suffice.",
    {
        "self_contained": "The author text independently identifies the asset or defendant, event and timing.",
        "dependent": "A required referent or forecast depends on missing context.",
    },
)


PREMISE = question(
    "premise",
    "The grammatical subject and predicate were transcribed from the original post. "
    "Does the writer describe a future consequence of the identified disposition as something that "
    "will happen, or merely consider what would follow if it happened? An unqualified 'X will do Y' "
    "ordinarily commits to X occurring. Wording such as 'if X', 'X could', or borrowed speech does not.",
    {
        "asserted": "The author treats occurrence of this exact premise as an expected future fact.",
        "conditional_or_other": "Hypothetical, attributed, already past, or otherwise not the author's premise.",
    },
)


def assess(scorer, claim, row, judgment):
    if (
        scorer.offline
        or judgment.echo_tier != "none"
        or judgment.act != "own_forecast"
        or judgment.already_done >= 0.5
        or judgment.rel < 0.5
        or not judgment.direction
        or row.has_media
        or (row.quoted_tweet_id and not row.quoted_text)
    ):
        return None
    state = model_state(claim, row)
    kind = family(state["market_question"], state["contract_condition"], row.full_text)
    if not kind:
        return None
    state["event_class"] = kind
    premise = (
        dated_premise(state["contract_condition"], row.full_text, row.created_at.date())
        if kind == "spot ETF decision"
        else None
    )
    if kind == "spot ETF decision" and _PREMISE.fullmatch(row.full_text.strip()) and not premise:
        return None
    if premise:
        state["parsed_premise"] = {k: v for k, v in premise.items() if k != "disposition_side"}
    checks = {}
    tokens = {"input_tokens": 0, "output_tokens": 0}
    axes = [PREMISE] if premise else [ATTRIBUTION, TARGET]
    if row.context_tier == 2:
        axes.append(STANDALONE)
    for questions in axes:
        axis = next(iter(questions))
        observation = (
            state
            if axis != "context"
            else {
                "author_text": state["author_text"],
                "event_class": kind,
                "posted_utc": state["posted_utc"],
            }
        )
        checks[axis], usage = read(scorer, observation, questions)
        for key in tokens:
            tokens[key] += usage[key]

    def supports(axis, value):
        result = checks[axis]
        return result["choice"] == value and result["probabilities"][value] >= 0.80

    direction = "yes" if judgment.direction > 0 else "no"
    standalone = row.context_tier == 2 and supports("context", "self_contained")
    endorsed = (
        supports("premise", "asserted") and premise["disposition_side"] == direction
        if premise
        else supports("commitment", "endorsed") and supports("side", direction)
    )
    admitted = endorsed and (row.context_tier == 1 or standalone)
    return {
        "version": VERSION,
        "input_sha256": sha256_canonical([VERSION, state]),
        "side": direction if admitted else None,
        "basis": (kind + " in a prospective assertion") if admitted else None,
        "checks": checks,
        "standalone": standalone and admitted,
        "direct_direction": judgment.direction if admitted else None,
        "direct_relevance": judgment.rel if admitted else None,
        "direct_act_weight": judgment.act_probs["own_forecast"] if admitted else None,
        **tokens,
    }
