"""Date parsing helpers shared by scrapers.

Handles configured strptime formats, localised month names (e.g. German
"17. November") and dates without a year ("17.11."), which resolve to the
next upcoming occurrence — past-January listings stay in the future after
New Year.
"""

from __future__ import annotations

import datetime as _dt
import re

_FLOOR_YEAR = 1970
# German weekday as leading prefix, with or without punctuation after it
# ("Freitag, 20.11.", "Di 17.11.", "Mi., 18.11.").
_WEEKDAY_PREFIX = re.compile(
    r"^(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag|"
    r"Mo|Di|Mi|Do|Fr|Sa|So)[.,]{0,2}\s+",
    re.IGNORECASE,
)


def month_lookup(month_names: tuple[str, ...]) -> dict[str, str]:
    """Map localised month names (lowercased) to zero-padded numbers."""
    return {name.lower(): f"{index + 1:02d}" for index, name in enumerate(month_names)}


def parse_date(
    raw: str,
    formats: tuple[str, ...],
    months: dict[str, str] | None = None,
    yearless: bool = False,
    today: _dt.date | None = None,
) -> _dt.date | None:
    today = today or _dt.date.today()
    fmts = [fmt.replace("%B", "%m") for fmt in formats] if months else list(formats)

    candidates = [raw.strip()]
    stripped = _WEEKDAY_PREFIX.sub("", raw.strip())
    if stripped != candidates[0]:
        candidates.insert(0, stripped)

    for attempt in candidates:
        text = attempt
        if months:
            names = "|".join(re.escape(m) for m in months)
            text = re.sub(
                names, lambda m: months.get(m.group(0).lower(), m.group(0)), text,
                flags=re.IGNORECASE,
            )
        for fmt in fmts:
            try:
                candidate = _dt.datetime.strptime(text, fmt)
            except ValueError:
                continue
            if candidate.year >= _FLOOR_YEAR:
                return candidate.date()
            if yearless:
                nxt = candidate.replace(year=today.year)
                if (nxt.month, nxt.day) < (today.month, today.day):
                    nxt = nxt.replace(year=today.year + 1)
                return nxt.date()
    return None


def parse_year_context(text: str) -> int | None:
    """Extract a plausible listing year (20xx) mentioned in a heading."""
    match = re.search(r"\b(20\d{2})\b", text)
    return int(match.group(1)) if match else None
