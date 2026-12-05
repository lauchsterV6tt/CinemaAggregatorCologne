"""Scraper for Filmclub 813 (filmclub-813.de) bulletin-style program.

Plain text lines under "DEMNÄCHST": each event paragraph starts with a
"When, 19.11.2026 – 20 Uhr c.t." header (weekday, full date, time, optional
academic quarter marker), followed by italic series names and the film
title in bold — with the bold frequently split across <br>-wrapped lines
("DJANGO – DIE GEIER STEHEN / SCHLANGE") and even re-opened per word.

A double feature continues in a following paragraph without its own date;
those screenings inherit the last seen date/time. Bold+italic-only lines
("Double Feature: 10 Euro / 8,13 Euro") are price notes, not films.
"""

from __future__ import annotations

import html as html_module
import re
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup

from ..models import Screening, localize, today_in

if TYPE_CHECKING:
    from ..sources import Source

WHEN_RE = re.compile(
    r"^(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag),?\s*"
    r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*[–—-]\s*(\d{1,2})(?::(\d{2}))?\s*Uhr"
    r"(?P<ct>\s*c\.t\.)?",
    re.IGNORECASE,
)

_BOLD = ("\x01", "\x02")
_ITALIC = ("\x03", "\x04")


def scrape(source: Source, session=None) -> list[Screening]:
    from .http import fetch_html

    html = fetch_html(source.url, session)
    return parse_screenings(html, source)


def parse_screenings(
    html: str, source: Source, today: date | None = None
) -> list[Screening]:
    """Paragraph-wise parse; a screening per paragraph with a bold title.

    The paragraphs of a double feature run between "*****" separators; all
    but the first repeat the showtime without repeating the date, so the
    previous paragraph's start is inherited.
    """
    today = today or today_in(source.timezone)
    soup = BeautifulSoup(html, "html.parser")
    roots = soup.select(source.container) if source.container else [soup]
    screenings: list[Screening] = []
    seen: set[tuple] = set()
    last_start: datetime | None = None
    for root in roots:
        for paragraph in root.find_all("p"):
            lines = _lines(paragraph)
            when = WHEN_RE.match(lines[0]["text"]) if lines else None
            title_lines = lines[1:] if when else lines
            title = " ".join(
                chunk
                for line in title_lines
                for chunk in line["bold"]
            ).strip()
            if not title:
                continue
            if when:
                last_start = _start(when, source)
            if title and last_start is not None:
                screenings.append(Screening(source.name, title, last_start))
    return _dedupe(screenings)


def _start(match: re.Match, source: Source) -> datetime | None:
    try:
        start = datetime(
            int(match.group(3)), int(match.group(2)), int(match.group(1)),
            int(match.group(4)), int(match.group(5) or 0),
        )
    except ValueError:
        return None
    if match.group("ct"):
        # "c.t." (cum tempore): the screening starts a quarter past the hour.
        start += timedelta(minutes=15)
    return localize(start, source.timezone)


def _dedupe(screenings: list[Screening]) -> list[Screening]:
    """Programs can be re-published; drop repeated (day, time, title) rows."""
    seen: set[tuple] = set()
    unique: list[Screening] = []
    for screening in screenings:
        key = (screening.day, screening.start_time, screening.title)
        if key not in seen:
            seen.add(key)
            unique.append(screening)
    return unique


def _lines(paragraph) -> list[dict]:
    """Split a paragraph into br-separated lines; track bold/italic state.

    Returns dicts {"text": plain line, "bold": [bold-only chunks]} where
    chunks inside both bold and italic markup (price notes) are skipped.
    """
    inner = paragraph.decode_contents()
    inner = re.sub(r"<br\s*/?>", "\n", inner, flags=re.I)
    inner = re.sub(r"</p\s*>", "\n", inner, flags=re.I)
    inner = re.sub(r"<(?:b|strong)\b[^>]*>", "\x01", inner, flags=re.I)
    inner = re.sub(r"</(?:b|strong)>", "\x02", inner, flags=re.I)
    inner = re.sub(r"<(?:i|em)\b[^>]*>", "\x03", inner, flags=re.I)
    inner = re.sub(r"</(?:i|em)>", "\x04", inner, flags=re.I)
    inner = re.sub(r"<[^>]+>", "", inner)
    inner = html_module.unescape(inner)

    inside_bold = inside_italic = False
    result = []
    for raw_line in inner.split("\n"):
        text_chunks: list[str] = []
        bold_chunks: list[str] = []
        for token in re.split(r"([\x01\x02\x03\x04])", raw_line):
            if token == "\x01":
                inside_bold = True
            elif token == "\x02":
                inside_bold = False
            elif token == "\x03":
                inside_italic = True
            elif token == "\x04":
                inside_italic = False
            elif token.strip():
                text_chunks.append(token)
                if inside_bold and not inside_italic:
                    bold_chunks.append(token.strip())
        text = " ".join(" ".join(text_chunks).split())
        result.append({"text": text, "bold": bold_chunks})
    return result
