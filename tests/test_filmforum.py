"""Tests for the Filmforum NRW layout (css scraper `next`/`when` extensions)."""

from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import css
from cinema_aggregator.scrapers.dates import parse_date
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="filmforum",
    name="Filmforum NRW",
    scraper="css",
    url="https://filmforumnrw.de/Programm",
    timezone="Europe/Berlin",
    selectors={
        "item": "div.row.programm div.col-md-4:has(p.datum1)",
        "next": "div.col-md-8",
        "title": "h3.titelfilm",
        "title_all": True,
        "when": "p.datum1",
        "when_pattern": r"(\d{1,2}\.\d{1,2}\.)\s*(\d{1,2}:\d{2})\s*Uhr",
        "time": "p.datum1 small",
        # no real detail links exist (whatsapp share only) — selector never matches
        "link": "a[href^='https://filmforumnrw.de/termin.aspx']",
    },
    date_formats=("%d.%m.", "%d.%m.%Y"),
    time_formats=("%H:%M Uhr", "%H:%M"),
    yearless_dates=True,
)


def _fixture_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "filmforum.html").read_text(
        encoding="utf-8"
    )


def _screenings(today: date = date(2026, 11, 18)) -> list:
    return css.parse_screenings(_fixture_html(), SOURCE, today)


def test_parses_all_program_rows():
    found = _screenings()
    assert len(found) == 17
    assert all(s.start is not None for s in found)
    assert all(s.title for s in found)


def test_combined_datum_line_is_parsed():
    found = _screenings()
    first = found[0]
    assert first.start.date() == date(2026, 11, 18)
    assert first.start.astimezone(ZoneInfo("Europe/Berlin")).time() == time(19, 0)
    assert first.detail_url is None  # only whatsapp share links exist


def test_title_columns_are_sibling_of_date():
    found = _screenings()
    titles = {s.title for s in found}
    assert "15:00" not in str(titles)  # times must not leak into titles
    assert any("DAS HOCHZEITSBANKETT" in t for t in titles)
    assert any("LA BOLA NEGRA" in t.upper() or "SIRĀT" in t for t in titles)


def test_multiple_title_headings_are_joined():
    found = _screenings()
    grenzgang = [s for s in found if "GRENZGANG" in s.title]
    assert grenzgang[0].title == (
        "GRENZGANG Live-Show: – "
        "NOMADE AUF ZEIT – MIT VERTRAUEN ALS KOMPASS DURCH DIE WELT"
    )


def test_weekday_prefix_with_period_comma_is_stripped():
    parsed = parse_date("Mi., 18.11.", ("%d.%m.", "%d.%m.%Y"), None, True,
                        date(2026, 11, 18))
    assert parsed == date(2026, 11, 18)
