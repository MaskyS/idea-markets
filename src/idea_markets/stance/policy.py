"""Interpret contracts whose measured event is a prohibition becoming operative."""

import re

_PASSAGE = re.compile(
    r"\b(?:pass(?:es)?|approv(?:e|es)|sign(?:s)?|introduc(?:e|es)|enact(?:s)?|"
    r"uphold(?:s)?|veto(?:es)?|repeal(?:s)?|lift(?:s)?|overturn(?:s)?|block(?:s)?|rescind(?:s)?)\b.{0,45}\b(?:ban|prohibition|bill|law|act)\b|"
    r"\b(?:ban|prohibition|bill|law|act)\b.{0,25}\b(?:passed|signed|enacted|upheld|approved|lifted|overturned|repealed|rescinded|blocked)\b",
    re.IGNORECASE,
)
_PROHIBITION = re.compile(
    r"\b(?:banned|prohibited|outlawed|illegal)\b|\b(?:ban|prohibition)\b.{0,50}"
    r"\b(?:effect|force|effective|enforced|before|by)\b|"
    r"\bwill\b.{1,65}\b(?:ban|prohibit|outlaw)\b",
    re.IGNORECASE,
)
READING = (
    "The event measured here is an operative prohibition in the contract jurisdiction. "
    "Track the specific scope, including any qualifying distribution or transactions ban. "
    "A proposal, one chamber voting, passage, signature or a divestiture clock starting "
    "is not an operative ban. Mark already done only if the post reports that the "
    "qualifying prohibition is in force now. A completed preliminary step can be followed "
    "by the author's own forecast about the next step: classify the forward assertion. "
    "A mandatory sale that preserves lawful service is distinct from a ban; distinguish "
    "a conditional prohibition if no sale occurs from a prediction the condition will hold. "
    "Read ordinary predictive language: rejecting a literal ban as unlikely or expecting "
    "a sale instead is an author forecast against prohibition in the episode discussed. "
    "A prediction of imminent prohibition can support YES; expected uninterrupted lawful "
    "distribution through the cutoff can support NO. Require timing from the post or its "
    "context, never import the contract deadline into an unspecified eventual change. "
    "Do not infer legal distribution just from an installed app remaining usable. "
    "Advocacy, other countries' restrictions, a device-only rule outside contract scope, "
    "or repeating a bill's terms alone does not predict the contract side."
)


def implementation_reading(question, condition=""):
    if _PASSAGE.search(question):
        return None
    return READING if _PROHIBITION.search(question) or _PROHIBITION.search(condition) else None


def clause_reading(text):
    """Flag the scope of explicit probability and timing language, without assigning a side."""
    notes = []
    if re.search(r"\b(?:in the (?:un)?likely event|(?:un)?likely (?:that|to))\b", text, re.IGNORECASE):
        notes.append(
            "There are two distinct assertions in a probability-qualified conditional. The "
            "author's likely/unlikely assessment of its premise is an actual belief; what "
            "would happen in that scenario is hypothetical. Identify which one describes "
            "the contract event. A bare 'if' without a likelihood assessment is different."
        )
    if re.search(
        r"\b(?:gonna|going to|will|about to)\b[^.!?\n]{0,75}"
        r"\b(?:banned|prohibited|outlawed|ban|prohibit|outlaw)\b[^.!?\n]{0,45}"
        r"\b(?:now|soon|imminently|shortly)\b|"
        r"\b(?:soon|shortly|imminently|about to)\b[^.!?\n]{0,55}"
        r"\b(?:banned|prohibited|outlawed|ban|prohibit|outlaw)\b",
        text,
        re.IGNORECASE,
    ):
        notes.append(
            "A forward-looking prohibition clause contains a near-term time expression. "
            "Read its scope as of the post date. A hedged expectation ('guess', 'probably') "
            "can express the author's prediction. Distinguish an expectation of imminent "
            "prohibition from a report that its probability has changed now, or any quoted "
            "claim. If it means imminent operation, compare that horizon to the deadline."
        )
    if re.search(
        r"\b(?:restrictions?|ban|prohibition|law|it)\s+(?:(?:will|would|shall)\s+)?"
        r"(?:starts?|takes? effect|comes? into force|becomes? effective)\b",
        text,
        re.IGNORECASE,
    ):
        notes.append(
            "Identify when the post says the restriction itself starts. Compare its stated "
            "start to the contract deadline as of the post date. An explicitly later start "
            "is evidence against becoming operative by the deadline, even if the law has "
            "already been signed; an earlier start is evidence for it. Check jurisdiction "
            "and whether this is reported statutory timing or the author's own prediction."
        )
    return " ".join(notes)


def questions_for(questions):
    """Clarify the referent of each existing measure without changing its response scale."""
    readings = {
        "done": (
            "Does the author report an actual prohibition already IN FORCE on the specified "
            "activity, in the contract jurisdiction, as of the post date? Treat a signed law "
            "whose restrictions start later, a chamber vote, an announcement, and a future "
            "divestiture deadline as not yet in force. A prediction of a future ban is not "
            "a report of an operative prohibition."
        ),
        "act": (
            "Read past stage-setting news in the post to identify the author's own speech act. "
            "A forward assertion that lawful supply will continue through a date, or that a "
            "prohibition will start soon, is a forecast. Quoting an adopted law's future "
            "effective date without an independent call is reporting evidence."
        ),
        "position": (
            "Assess the author's practical expectation of the qualifying prohibition during "
            "the market window. Ordinary near-term predictions have a horizon even without "
            "a calendar date: tie expressions such as 'soon' or 'now' to the dated post and "
            "the action they actually modify. An indefinite eventual ban, a hope and timing "
            "of an earlier legislative step cannot supply that horizon."
        ),
        "context": (
            "Evaluate whether the prohibition-related assertion in the body identifies its own "
            "subject and predicate. A pronoun whose antecedent is named in the same clause or "
            "sentence is resolved; separate subjects discussed elsewhere need not be resolved. "
            "Never use the market to supply a missing subject or relevant contract horizon."
        ),
    }
    return {
        key: {
            **spec,
            "instructions": (
                readings[key] if key == "done" else spec["instructions"] + " " + readings[key]
            ),
        }
        if key in readings
        else spec
        for key, spec in questions.items()
    }
