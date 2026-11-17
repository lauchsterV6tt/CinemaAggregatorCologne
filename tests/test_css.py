"""Tests for the CSS scraper against real Filmhaus Köln markup."""

from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import css
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="filmhaus",
    name="Filmhaus Köln",
    scraper="css",
    url="https://filmhaus-koeln.de/kalender",
    timezone="Europe/Berlin",
    selectors={
        "group": '[class*="calendar-table_day__"]',
        "date": '[class*="calendar-table_date__"]',
        "item": '[class*="calendar-table_timeDescription__"]',
        "title": '[class*="calendar-table_description__"]',
        "time": '[class*="calendar-table_time__"]',
    },
    date_formats=("%d.%m.", "%d.%m.%Y"),
    time_formats=("%H:%M",),
    yearless_dates=True,
)

BERLIN = ZoneInfo("Europe/Berlin")


def _fixture_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "filmhaus.html").read_text(
        encoding="utf-8"
    )


def test_parses_all_entries():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert len(found) >= 80
    assert all(s.title for s in found)


def test_dates_inherit_from_day_group():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    pigeon = [s for s in found if "If Pigeons" in (s.title or "")]
    assert pigeon and all(s.day == date(2026, 11, 17) for s in pigeon)


def test_first_timings():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    pigeon = min(
        (s for s in found if "If Pigeons" in (s.title or "")),
        key=lambda s: s.start,
    )
    assert pigeon.start.time() == time(17, 30)
    assert pigeon.start.tzinfo is BERLIN


def test_titles_are_stripped():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert all("  " not in (s.title or "") and s.title == s.title.strip() for s in found)


def test_ticket_links_resolved():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert any(
        (s.detail_url or "").startswith("https://filmhaus-koeln.de/film/") for s in found
    )


def test_yearless_dates_before_new_year_stay_upcoming():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2027, 6, 1))
    days = {s.day for s in found if s.day}
    # "17.11." scraped in June must land in November 2027, i.e. the future.
    assert any(d.year == 2027 and d.month == 11 for d in days)
