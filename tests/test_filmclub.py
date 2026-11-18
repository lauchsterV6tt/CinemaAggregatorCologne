"""Tests for the Filmclub 813 bulletin scraper against real markup."""

from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import filmclub
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="filmclub",
    name="Filmclub 813",
    scraper="filmclub",
    url="https://filmclub-813.de/der-filmclub/",
    timezone="Europe/Berlin",
    container="div.textwidget",
)

BERLIN = ZoneInfo("Europe/Berlin")


def _fixture_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "filmclub.html").read_text(
        encoding="utf-8"
    )


def _screenings(today: date = date(2026, 11, 18)) -> list:
    return filmclub.parse_screenings(_fixture_html(), SOURCE, today)


def test_parses_all_screenings():
    found = _screenings()
    assert len(found) == 11
    assert all(s.start is not None for s in found)


def test_title_bold_chunks_are_joined():
    titles = [s.title for s in _screenings()]
    assert "GEFAHR AUS DEM WELTALL" in titles  # one <b> tag per word
    assert "STRANGER THAN PARADISE" in titles
    assert "DER HAUPTMANN VON KÖLN" in titles


def test_bold_title_spanning_line_breaks():
    found = _screenings()
    django = [s.title for s in found if s.title.startswith("DJANGO")]
    assert "DJANGO – DIE GEIER STEHEN SCHLANGE" in django  # wrapped after "STEHEN"
    assert "DJANGO – DER BASTARD" in django


def test_double_feature_inherits_date_and_is_split():
    found = _screenings()
    frankensteins = [s for s in found if "FRANKENSTEIN" in s.title]
    assert [s.title for s in frankensteins] == [
        "FRANKENSTEIN",
        "BRIDE OF FRANKENSTEIN",
    ]
    for s in frankensteins:
        assert s.start.date() == date(2026, 11, 27)
        assert s.start.astimezone(BERLIN).time() == time(20, 15)


def test_series_and_price_notes_are_not_titles():
    titles = [s.title for s in _screenings()]
    assert not any("Rocky Horror" in t for t in titles)
    assert not any("Familienkino" in t for t in titles)
    assert not any("Euro" in t for t in titles)
    assert not any(t.startswith("In Kooperation") for t in titles)
    assert not any(t.startswith("USA 1953") for t in titles)


def test_cum_tempore_adds_quarter_hour():
    found = _screenings()
    stranger = [s for s in found if s.title == "STRANGER THAN PARADISE"][0]
    # "19:15 Uhr c.t." starts at 19:30
    assert stranger.start.astimezone(BERLIN).time() == time(19, 30)
    gefahr = [s for s in found if s.title == "GEFAHR AUS DEM WELTALL"][0]
    # "20 Uhr c.t." starts at 20:15
    assert gefahr.start.astimezone(BERLIN).time() == time(20, 15)


def test_strong_em_markup_variants():
    found = _screenings()
    franks = [s for s in found if s.title == "FRANKENSTEIN"]
    # date/time live in <strong>/<em> on the Frankenstein entry
    assert franks[0].start.date() == date(2026, 11, 27)
