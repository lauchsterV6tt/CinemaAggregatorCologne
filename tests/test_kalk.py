"""Tests for the Lichtspiele Kalk TablePress markup (css scraper extras).

Covers the optional `title_exclude` and `link` selectors and day headers
without a comma after the weekday ("Di 17.11.").
"""

from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import css
from cinema_aggregator.scrapers.dates import parse_date
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="kalk",
    name="Lichtspiele Kalk",
    scraper="css",
    url="https://www.lichtspiele-kalk.de/programm/",
    timezone="Europe/Berlin",
    selectors={
        "group": "table.tablepress",
        "date": "thead th",
        "item": "tbody tr",
        "title": "td.column-3",
        "time": "td.column-1",
        "title_exclude": "em",
        "link": "a[href*='kinoheld']",
    },
    date_formats=("%d.%m.", "%d.%m.%Y"),
    time_formats=("%H:%M Uhr", "%H.%M Uhr", "%H:%M", "%H.%M"),
    yearless_dates=True,
)


def _fixture_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "kalk.html").read_text(
        encoding="utf-8"
    )


def test_parses_weekly_tables():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert len(found) == 35
    assert all(s.start is not None for s in found)
    assert all(s.title for s in found)


def test_dot_time_format_and_yearless_day_header():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    killer = [s for s in found if s.title == "THE KILLER (OmU)"]
    assert len(killer) == 1
    assert killer[0].start.date() == date(2026, 11, 17)
    assert killer[0].start.astimezone(ZoneInfo("Europe/Berlin")).time() == time(16, 0)


def test_title_excludes_em_commentary():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert any("Wiederaufführung" in (s.title or "") for s in found) is False


def test_booking_link_preferred_over_info_link():
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    strange = [s for s in found if "STRANGE HARVEST" in (s.title or "")]
    assert strange
    assert strange[0].detail_url.startswith(
        "https://www.kinoheld.de/kino/koeln/lichtspiele-koeln-kalk/vorstellung/"
    )


def test_preview_tables_without_day_header_are_skipped():
    # The fixture's "IM NOVEMBER..." preview table must not contribute rows.
    found = css.parse_screenings(_fixture_html(), SOURCE, today=date(2026, 11, 17))
    assert all(s.start is not None for s in found)


def test_weekday_prefix_without_comma_is_stripped():
    parsed = parse_date("Di 17.11.", ("%d.%m.", "%d.%m.%Y"), None, True,
                        date(2026, 11, 17))
    assert parsed == date(2026, 11, 17)
