"""Scraper for Traumathek (traumathek.de) event pages.

The program is plain text: each event is a block whose bold header line
reads "Donnerstag 19.11. / 20:30 Uhr / Studio Argento" (weekday, yearless
date, time, venue). Following bold lines name the presenter ("… präsentiert:")
and the series ("Reihe …"); the film title is the run of consecutive bold
lines after those — one or more ("DER HEILIGE BERG" + "(THE HOLY MOUNTAIN)").
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, NavigableString, Tag

from ..models import Screening, localize, today_in

if TYPE_CHECKING:
    from ..sources import Source

HEADER_RE = re.compile(
    r"^(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)\s*"
    r"(\d{1,2})\.(\d{1,2})\.\s*/\s*(\d{1,2})(?::(\d{2}))?\s*Uhr",
    re.IGNORECASE,
)
_NOISE_RE = re.compile(r"präsentiert", re.IGNORECASE)
_SERIES_RE = re.compile(r"^reihe\b", re.IGNORECASE)


def scrape(source: Source, session=None) -> list[Screening]:
    from .http import fetch_html

    html = fetch_html(source.url, session)
    return parse_screenings(html, source)


def parse_screenings(
    html: str, source: Source, today: date | None = None
) -> list[Screening]:
    soup = BeautifulSoup(html, "html.parser")
    screenings: list[Screening] = []
    seen: set[tuple] = set()
    for strong in soup.find_all("strong"):
        match = HEADER_RE.match(strong.get_text(" ", strip=True))
        if not match:
            continue
        block = strong.find_parent("p") or strong.parent
        title = _title(block, strong)
        if not title:
            continue
        screening = Screening(
            cinema=source.name,
            title=title,
            start=_start(match, source, today),
        )
        key = (screening.day, screening.start_time, screening.title)
        if key not in seen:
            seen.add(key)
            screenings.append(screening)
    return screenings


def _title(block: Tag | None, header_node: Tag) -> str | None:
    """Bold lines following the header, skipping presenter/series lines."""
    if block is None:
        return None
    parts: list[str] = []
    seen_header = False
    for node in block.children:
        if node is header_node:
            seen_header = True
            continue
        if not seen_header:
            continue
        if isinstance(node, NavigableString):
            if str(node).strip():
                break  # plain description text ends the title run
            continue
        if not isinstance(node, Tag):
            continue
        if node.name == "br":
            continue
        if node.name == "strong":
            text = " ".join(node.get_text(" ", strip=True).split())
            if (
                text
                and not text.endswith(":")  # presenter/series headings
                and not _NOISE_RE.search(text)
                and not _SERIES_RE.match(text)
            ):
                parts.append(text)
            continue
        break  # any other element (image, link block) ends the title run
    return " ".join(parts) or None


def _start(match: re.Match, source: Source, today: date | None) -> datetime | None:
    day, month = int(match.group(1)), int(match.group(2))
    hour, minute = int(match.group(3)), int(match.group(4) or 0)
    today = today or today_in(source.timezone)
    year = today.year
    if (month, day) < (today.month, today.day):
        year += 1
    try:
        return localize(datetime(year, month, day, hour, minute), source.timezone)
    except ValueError:
        return None
