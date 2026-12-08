"""Calendar equivalents of explicit forward durations, calculated as of publication."""

import calendar
import re
from datetime import timedelta

_WORDS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
)
_NUMBER = r"(?:\d{1,4}|" + "|".join(_WORDS) + ")"
_UNIT = r"(?:hours?|days?|weeks?|months?)"
_FORWARD = re.compile(
    rf"\b(?:between (?P<lo>{_NUMBER}) and (?P<hi>{_NUMBER}) (?P<range_unit>{_UNIT}) (?:left )?(?:until|before)"
    rf"|in (?P<single>{_NUMBER}) (?P<unit>{_UNIT})\b)",
    re.IGNORECASE,
)


def _offset(start, amount, unit):
    n = int(amount) if amount.isdigit() else _WORDS.index(amount.lower()) + 1
    if unit.startswith("month"):
        year, month = divmod(start.year * 12 + start.month - 1 + n, 12)
        return start.replace(
            year=year, month=month + 1, day=min(start.day, calendar.monthrange(year, month + 1)[1])
        )
    return start + timedelta(**{unit.rstrip("s") + "s": n})


def forward_dates(text, published):
    notes = []
    for m in _FORWARD.finditer(text):
        # A bare duration may describe the past or time spent on a task. Only
        # expand "in N units" after a prospective event in the same clause.
        if m["single"] and not re.search(
            r"\b(?:we (?:get|will get)|will (?:arrive|launch|ship|drop)|comes out|arrives|launches|drops)"
            r"(?:[ \t]+[\w-]+){0,4}[ \t]+$",
            text[max(0, m.start() - 90) : m.start()],
            re.IGNORECASE,
        ):
            continue
        unit = (m["unit"] or m["range_unit"]).lower()
        dates = [
            _offset(published, n, unit).isoformat(timespec="minutes")
            for n in (m["single"], m["lo"], m["hi"])
            if n
        ]
        notes.append(
            f"{m[0]!r} if counted forward from publication, corresponds to {' to '.join(dates)}"
        )
    return "; ".join(notes)
