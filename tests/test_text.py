"""Tests for the text scraper against real Filmpalette Köln markup."""

from datetime import date, datetime, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import text
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="filmpalette",
    name="Filmpalette Köln",
    scraper="text",
    url="http://www.filmpalette-koeln.de/spielplan.html",
    timezone="Europe/Berlin",
    container="p",
    time_formats=("%H:%M",),
)

BERLIN = ZoneInfo("Europe/Berlin")


def _fixture_html() -> str:
    return (
        resources.files("cinema_aggregator.demo_data") / "filmpalette.html"
    ).read_text(encoding="utf-8")


def test_parses_schedule_lines():
    found = text.parse_screenings(
        _fixture_html(), SOURCE, today=date(2026, 11, 17)
    )
    assert len(found) >= 60
    assert all(s.title for s in found)


def test_wrapped_titles_are_joined():
    found = text.parse_screenings(
        _fixture_html(), SOURCE, today=date(2026, 11, 17)
    )
    joined = [s.title for s in found if "Mad Dog" in s.title]
    assert joined
    assert all(t == "The Mad Dog of Europe (OmU)" for t in joined)


def test_day_headers_set_dates():
    found = text.parse_screenings(
        _fixture_html(), SOURCE, today=date(2026, 11, 17)
    )
    first = [s for s in found if s.day == date(2026, 11, 17)]
    assert first and all(s.title == "Liebhaberinnen" for s in first if s.start.time() == time(15, 30))


def test_year_from_range_header():
    found = text.parse_screenings(
        _fixture_html(), SOURCE, today=date(2027, 3, 1)
    )
    # Headers carry no year; the "Programm vom … 2026:" line supplies 2026.
    days = {s.day for s in found if s.day}
    assert max(days).year == 2026


def test_times_get_berlin_tz():
    found = text.parse_screenings(
        _fixture_html(), SOURCE, today=date(2026, 11, 17)
    )
    assert all(s.start.tzinfo is BERLIN for s in found)


def test_duplicate_program_blocks_are_deduplicated():
    # The live page publishes the same schedule in two identical <p> blocks.
    from bs4 import BeautifulSoup

    program = "".join(
        str(p) for p in BeautifulSoup(_fixture_html(), "html.parser").select("p")
    )
    baseline = text.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    found = text.parse_screenings(
        f"<html><body>{program}{program}</body></html>", SOURCE, today=date(2026, 11, 17)
    )
    assert len(found) == len(baseline)
    assert len({(s.day, s.start_time, s.title) for s in found}) == len(found)
