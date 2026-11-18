"""Tests for the schema.org JSON-LD scraper against real Off-Broadway markup."""

from datetime import datetime, timezone
from importlib import resources

from cinema_aggregator.scrapers import jsonld
from cinema_aggregator.sources import Source

SOURCE = Source(
    key="off-broadway",
    name="Off Broadway",
    scraper="jsonld",
    url="https://www.off-broadway.de/programm",
    timezone="Europe/Berlin",
)


def _fixture_html() -> str:
    return (
        resources.files("cinema_aggregator.demo_data") / "off-broadway.html"
    ).read_text(encoding="utf-8")


def test_extracts_all_screenings():
    found = jsonld.parse_screenings(_fixture_html(), SOURCE.url, SOURCE.name, SOURCE.timezone)
    assert len(found) >= 40
    assert all(s.title for s in found)
    assert all(s.start for s in found)


def test_work_presented_title_is_used():
    found = jsonld.parse_screenings(_fixture_html(), SOURCE.url, SOURCE.name, SOURCE.timezone)
    titles = [s.title for s in found]
    # "La Bola negra 2D|OmU" as event name, "La Bola negra" as work title
    assert "La Bola negra" in titles
    assert "La Bola negra 2D|OmU" not in titles


def test_locations_are_timezoned():
    found = jsonld.parse_screenings(_fixture_html(), SOURCE.url, SOURCE.name, SOURCE.timezone)
    offset = next(s.start.utcoffset() for s in found if "19:40" in s.start.strftime("%H:%M"))
    assert offset.total_seconds() == 3600  # +01:00


def test_unique_days_present():
    found = jsonld.parse_screenings(_fixture_html(), SOURCE.url, SOURCE.name, SOURCE.timezone)
    days = {s.day for s in found}
    assert datetime(2026, 11, 19, tzinfo=timezone.utc).date() in days
    assert len(days) >= 4


# --- Metropolis Köln (top-level ScreeningEvent array, offers carry the URL) ---

def _metropolis_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "metropolis.html").read_text(
        encoding="utf-8"
    )


def test_metropolis_extracts_screenings():
    found = jsonld.parse_screenings(
        _metropolis_html(), "https://metropolis-koeln.de/programm",
        "Metropolis", "Europe/Berlin",
    )
    assert len(found) == 8
    assert all(s.title for s in found)
    assert all(s.start is not None for s in found)


def test_metropolis_offer_url_becomes_detail_link():
    found = jsonld.parse_screenings(
        _metropolis_html(), "https://metropolis-koeln.de/programm",
        "Metropolis", "Europe/Berlin",
    )
    peppa = [s for s in found if "Peppa" in (s.title or "")]
    assert peppa and all(
        (s.detail_url or "").startswith("https://metropolis-koeln.de/programm/film/")
        for s in peppa
    )


# --- Weißhaus Kino (single ld+json script with a ScreeningEvent array) ---

def _weisshaus_html() -> str:
    return (resources.files("cinema_aggregator.demo_data") / "weisshaus.html").read_text(
        encoding="utf-8"
    )


def _weisshaus_screenings():
    return jsonld.parse_screenings(
        _weisshaus_html(), "https://www.weisshaus-kino.de/programm",
        "Weißhaus Kino", "Europe/Berlin",
    )


def test_weisshaus_extracts_screenings():
    found = _weisshaus_screenings()
    assert len(found) == 10
    assert all(s.title for s in found)
    assert all(s.start is not None for s in found)


def test_weisshaus_format_suffixes_are_stripped():
    titles = [s.title for s in _weisshaus_screenings()]
    assert "Wild Horse Nine" in titles
    assert "Wild Horse Nine 2D" not in titles


def test_weisshaus_detail_links():
    links = [s.detail_url for s in _weisshaus_screenings()]
    assert links and all(
        (l or "").startswith("https://www.weisshaus-kino.de/detail/")
        for l in links
    )
