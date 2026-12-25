"""Dates that may be incomplete, in the extended ISO 8601 format (EDTF).

2004-10-31, 1140-05, 1140, 1140~ (approximate), 1140? (uncertain), 1140% (both)
and 0449/0451 (some time between the two). -0450 is 451 BC.
"""

import datetime
import re
from dataclasses import dataclass

PART = re.compile(r"(-?\d{4})(?:-(\d\d)(?:-(\d\d))?)?([~?%]?)")


@dataclass(frozen=True)
class Date:
    text: str
    first: tuple  # The earliest year, month and day it can be.
    exact: bool
    approximate: bool
    uncertain: bool

    def __str__(self):
        return self.text

    @property
    def year(self):
        return self.first[0]

    def describe(self, wording):
        """The date in words, for people to read."""
        parts = []
        for part in self.text.split("/"):
            part = part.rstrip("~?%")
            if re.fullmatch(r"-?\d{4}", part):
                year = int(part)
                part = str(year) if year > 0 else wording["bc"].format(1 - year)
            parts.append(part)
        text = wording["between"].format(*parts) if len(parts) == 2 else parts[0]
        if self.approximate:
            text = wording["approximate"].format(text)
        if self.uncertain:
            text = wording["uncertain"].format(text)
        return text


def parse(value):
    """Read a date as YAML gives it. Raises ValueError."""
    text = f"{value:04}" if type(value) is int else str(value)
    matches = [PART.fullmatch(part) for part in text.split("/")]
    if len(matches) > 2 or not all(matches):
        raise ValueError(f"bad date {text}")
    ends = []
    for match in matches:
        year, month, day = int(match[1]), int(match[2] or 1), int(match[3] or 1)
        # Python has no year zero. The calendar repeats every 400 years.
        datetime.date(2000 + year % 400, month, day)
        ends.append((year, month, day))
    if ends != sorted(ends):
        raise ValueError(f"bad date {text}")
    marks = {match[4] for match in matches}
    return Date(
        text=text,
        first=ends[0],
        exact=len(matches) == 1 and bool(matches[0][3]) and marks == {""},
        approximate=bool(marks & {"~", "%"}),
        uncertain=bool(marks & {"?", "%"}),
    )
