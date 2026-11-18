"""Tests for the Traumathek event scraper against real markup (page 806)."""

from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import traumathek
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="traumathek",
    name="Traumathek",
    scraper="traumathek",
    url="https://www.traumathek.de/ic/page/806/veranstaltungen-aktuell.html",
    timezone="Europe/Berlin",
)

BERLIN = ZoneInfo("Europe/Berlin")


def _fixture_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "traumathek.html").read_text(
        encoding="utf-8"
    )


def _screenings(today: date = date(2026, 11, 18)) -> list:
    return traumathek.parse_screenings(_fixture_html(), SOURCE, today)


def test_parses_all_events():
    found = _screenings()
    assert len(found) == 3
    assert all(s.start is not None for s in found)


def test_titles_skip_presenter_and_series_lines():
    titles = [s.title for s in _screenings()]
    assert titles[0] == "VENA"
    assert titles[1] == "DIE BESTEN HORRORFILME 2026"
    assert not any(t for t in titles if "präsentiert" in t.lower())
    assert not any(t for t in titles if t.startswith("Reihe "))


def test_multi_line_title_is_joined():
    found = _screenings()
    heiliger_berg = [s for s in found if "HEILIGE BERG" in s.title]
    assert heiliger_berg[0].title == "DER HEILIGE BERG (THE HOLY MOUNTAIN)"


def test_schedule_line_times_and_yearless_dates():
    found = _screenings(today=date(2026, 11, 18))
    by_day = {s.start.date(): s for s in found}
    vena = by_day[date(2026, 11, 19)]
    assert vena.start.astimezone(BERLIN).time() == time(20, 30)
    talk = by_day[date(2026, 12, 3)]
    assert "20 Uhr"  # bare hour without minutes
    assert talk.start.astimezone(BERLIN).time() == time(20, 0)


def test_yearless_dates_roll_to_next_year():
    # an event "3.12." queried after 3 December must land in the next year
    found = _screenings(today=date(2026, 12, 20))
    dates = sorted(s.start.date() for s in found)
    assert dates[0].year == 2027
