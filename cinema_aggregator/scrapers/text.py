"""Scraper for programs published as plain text lines.

Built for Filmpalette Köln's format: bold day headers ("Dienstag, 17.
November"), bold range headers ("Programm vom 17. — 18. November 2026:")
that supply the year, and <br>-separated "HH:MM Title" lines, with
&nbsp;-indented continuation lines wrapping long titles.
"""

from __future__ import annotations

import html as html_module
import re
from dataclasses import replace
from datetime import date, datetime
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup

from ..models import Screening, localize, today_in
from .dates import month_lookup, parse_year_context

if TYPE_CHECKING:
    from ..sources import Source

DEFAULT_DAY_PATTERN = (
    r"^(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag|"
    r"Mo|Di|Mi|Do|Fr|Sa|So)[.,]?\s*(\d{1,2})\.\s*([A-Za-zäöüÄÖÜß]+)\.?$"
)
DEFAULT_ENTRY_PATTERN = r"^(\d{1,2}:\d{2})\s+(.+)$"

GERMAN_MONTHS = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)


def scrape(source: Source, session=None) -> list[Screening]:
    from .http import fetch_html

    html = fetch_html(source.url, session)
    return parse_screenings(html, source)


def parse_screenings(html: str, source: Source, today: date | None = None) -> list[Screening]:
    today = today or today_in(source.timezone)
    soup = BeautifulSoup(html, "html.parser")
    months = month_lookup(source.month_names or GERMAN_MONTHS)
    day_re = re.compile(source.day_pattern or DEFAULT_DAY_PATTERN)
    entry_re = re.compile(source.entry_pattern or DEFAULT_ENTRY_PATTERN)

    year_context = today.year
    current_day: date | None = None
    screenings: list[Screening] = []
    state = False  # inside an open <strong> span

    for line in _lines(soup, source):
        clean, bold_only, state = _classify(line, state)
        stripped = clean.strip()

        if bold_only:
            if not stripped:
                continue
            day = _day_header(stripped, day_re, months, year_context)
            if day is not None:
                current_day = day
                continue
            # Range headers ("Programm vom … November 2026:") set the year.
            year = parse_year_context(stripped)
            if year:
                year_context = year
            continue

        match = entry_re.match(stripped) if stripped else None
        if match and current_day:
            time_only = _time(match.group(1), source)
            if time_only:
                screenings.append(
                    Screening(
                        cinema=source.name,
                        title=match.group(2).strip(),
                        start=localize(
                            datetime.combine(current_day, time_only), source.timezone
                        ),
                    )
                )
        elif stripped and screenings and clean.startswith("\xa0"):
            # &nbsp;-indented lines wrap the previous film title.
            last = screenings[-1]
            screenings[-1] = replace(last, title=f"{last.title} {stripped}".strip())
    return _dedupe(screenings)


def _dedupe(screenings: list[Screening]) -> list[Screening]:
    """Drop repeated program blocks: pages can publish the same schedule twice."""
    seen: set[tuple] = set()
    unique: list[Screening] = []
    for screening in screenings:
        key = (screening.day, screening.start_time, screening.title)
        if key not in seen:
            seen.add(key)
            unique.append(screening)
    return unique


def _classify(line: str, state: bool) -> tuple[str, bool, bool]:
    """Return (plain text, is the visible text purely bold, new state).

    Markers can spill across <br>-introduced line breaks, so the
    inside-a-<strong> state carries over from one line to the next.
    """
    inside = state
    bold_only = True
    clean: list[str] = []
    for token in re.split(r"(\x01|\x02)", line):
        if token == "\x01":
            inside = True
        elif token == "\x02":
            inside = False
        else:
            clean.append(token)
            if token.strip() and not inside:
                bold_only = False
    return "".join(clean), bold_only, inside


def _lines(soup: BeautifulSoup, source: Source) -> list[str]:
    """Flatten matching containers into text lines, marking <strong> with \\x01/\\x02."""
    roots = soup.select(source.container) if source.container else [soup]
    lines: list[str] = []
    for root in roots:
        inner = root.decode_contents()
        inner = re.sub(r"<br\s*/?>", "\n", inner, flags=re.I)
        inner = re.sub(r"</p\s*>", "\n\n", inner, flags=re.I)
        inner = re.sub(r"<strong[^>]*>", "\x01", inner, flags=re.I)
        inner = re.sub(r"</strong>", "\x02", inner, flags=re.I)
        inner = re.sub(r"<[^>]+>", "", inner)
        lines.extend(html_module.unescape(inner).split("\n"))
    return lines


def _day_header(text: str, day_re, months: dict[str, str], year: int) -> date | None:
    match = day_re.match(text)
    if not match:
        return None
    day_number, month_name = match.groups()
    month_number = months.get(month_name.strip().lower())
    if month_number is None:
        return None
    try:
        return date(year, int(month_number), int(day_number))
    except ValueError:
        return None


def _time(raw: str, source: Source):
    for fmt in source.time_formats:
        try:
            return datetime.strptime(raw.strip(), fmt).time()
        except ValueError:
            continue
    return None
