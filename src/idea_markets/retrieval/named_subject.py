"""Open-time title designations used by the separate supplemental retrieval lane."""

import re
from dataclasses import replace

from .query import ClaimQuery

WORD = r"[A-Z][A-Za-z]+(?:-[A-Z][a-z]+)*"
PROPER = rf"{WORD}(?: {WORD}){{0,2}}"
VERSION = re.compile(rf"\b({WORD})[- ](\d{{1,2}}(?:\.\d+)?)(?=\b)(?![-\d])")
CALENDAR = {
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Sept",
    "Oct",
    "Nov",
    "Dec",
}


def title_designation(query: ClaimQuery) -> tuple[str, tuple[str, ...]] | None:
    if query.priority_pattern or query.alternative or query.named_model_mentions:
        return None
    title = re.split(r"(?i)\b(?:than|versus|before|after|by)\b|\?", query.semantic_text)[0]
    product = re.search(rf"\b(?:[Mm]odel|[Dd]evice|[Ss]ystem|units of) [“\"]?({PROPER})", title)
    if product:
        return "typed product", (product[1].lower(),)
    version = next((m for m in VERSION.finditer(title) if m[1] not in CALENDAR), None)
    if version:
        name, number = version.groups()
        versions = [number]
        if number.endswith(".0"):
            versions.append(number[:-2])
        aliases = tuple(f"{name.lower()}{sep}{n}" for n in versions for sep in (" ", "-", ""))
        return "versioned name", aliases
    vehicle = re.search(rf"\b\d+(?:st|nd|rd|th) ({PROPER})", title)
    if vehicle:
        words = vehicle[1].lower().split()
        return "ordinal designation", tuple(dict.fromkeys((" ".join(words), words[0])))
    acronym = re.search(r"\bfor ([A-Z][A-Z0-9-]{2,})\b", title)
    if acronym and any(char.isdigit() for char in acronym[1]):
        return "mixed designation", (acronym[1].lower(),)
    return None


ROMAN = {2: "ii", 3: "iii", 4: "iv", 5: "v", 6: "vi", 7: "vii", 8: "viii", 9: "ix", 10: "x"}
DISEASE_NAMES = {
    "monkeypox": ("mpox", "monkeypox", "monkey pox", "monkey-pox", "m-pox"),
    "mpox": ("mpox", "monkeypox", "monkey pox", "monkey-pox", "m-pox"),
    "h5n1": ("h5n1", "bird flu", "avian flu", "avian influenza"),
}
IGNORE_CASE_WORD = {"any", "confirmed", "new", "reported", "total", "more", "fewer", "suspected"}


def supplemental_query(baseline):
    """Return an additive exact-name gate or None when the registered gate already covers it."""
    if baseline.priority_pattern or baseline.alternative or baseline.named_model_mentions:
        return None
    extracted = title_designation(baseline)
    title = baseline.semantic_text
    if not extracted:
        institution = re.search(rf"\b(?:[Tt]he )?(Bank of ({PROPER}))\b", title)
        disease = re.search(r"(?i)\bcases? of ([a-z][a-z-]{3,})\b", title)
        if not disease:
            disease = re.search(
                r"(?i)\b(?:[0-9][0-9,]*|more|fewer|confirmed|additional|suspected|reported|new)\s+([a-z][a-z-]{3,}) cases\b",
                title,
            )
        if institution:
            name = institution[1].lower()
            extracted = ("named institution", (name, "".join(w[0] for w in name.split())))
        elif disease and disease[1].lower() not in IGNORE_CASE_WORD:
            extracted = ("case-count subject", (disease[1].lower(),))
    if not extracted:
        return None
    reason, aliases = extracted
    aliases = list(aliases)
    if aliases[0] in DISEASE_NAMES:
        aliases.extend(DISEASE_NAMES[aliases[0]])
    if reason == "versioned name":
        version = re.fullmatch(r"(.+) (\d+)", aliases[0])
        if version and int(version[2]) in ROMAN:
            aliases.append(f"{version[1]} {ROMAN[int(version[2])]}")
    group = tuple(dict.fromkeys(aliases))
    if baseline.required_count == 1 and set(group) <= set(baseline.concepts[0]):
        return None
    cues = tuple(g for g in baseline.concepts if g != group)
    return reason, replace(baseline, concepts=(group, *cues), required_count=1)


FINANCE_CONTEXT = re.compile(
    r"(?i)\b(?:bonds?|yields?|rates?|central bank|monetary|inflation|deflation|"
    r"currency|currencies|fed|interest|markets?|pivot|bps|basis points?|easing|"
    r"tightening|yen|nikkei)\b"
)


def institution_mention(text, aliases):
    """Use Unicode word boundaries locally for acronyms that double as ordinary words."""
    full_name, *initialisms = aliases
    if re.search(r"(?i)\b" + re.escape(full_name) + r"\b", text):
        return True
    for alias in initialisms:
        token = r"\b" + re.escape(alias) + r"\b"
        if re.search(r"\b" + re.escape(alias.upper()) + r"\b", text):
            return True
        if re.search(token, text, re.IGNORECASE) and FINANCE_CONTEXT.search(text):
            return True
    return False
