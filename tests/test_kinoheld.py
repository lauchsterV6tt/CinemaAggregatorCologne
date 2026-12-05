"""Tests for the Kinoheld GraphQL scraper against a recorded Odeon response."""

import json
from datetime import date, time
from importlib import resources
from zoneinfo import ZoneInfo

from cinema_aggregator.scrapers import kinoheld
from cinema_aggregator.sources import ConfigError, Source, load_config

SOURCE = Source(
    key="odeon",
    name="ODEON Lichtspieltheater Köln",
    scraper="kinoheld",
    url="https://www.odeon-koeln.de",
    timezone="Europe/Berlin",
    cinema_id="1018",
    cinema_path="kino-koeln/odeon-lichtspieltheater-koeln",
)

BERLIN = ZoneInfo("Europe/Berlin")


def _payload() -> dict:
    return json.loads(
        (resources.files("cinema_aggregator.demo_data") / "odeon.json").read_text(
            encoding="utf-8"
        )
    )


def _screenings() -> list:
    return kinoheld.parse_screenings(_payload(), SOURCE)


def test_parses_recorded_response():
    found = _screenings()
    assert len(found) == 29
    assert all(s.title for s in found)
    assert all(s.cinema == "ODEON Lichtspieltheater Köln" for s in found)


def test_starts_are_timezone_aware():
    found = {s.start for s in _screenings()}
    assert all(s is not None for s in found)
    assert all(s.tzinfo is not None for s in found)


def test_known_screening():
    found = _screenings()
    biermann = [s for s in found if s.title == "Biermann" and s.start.day == 17]
    assert len(biermann) == 1
    assert biermann[0].start.date() == date(2026, 11, 17)
    assert biermann[0].start.astimezone(BERLIN).time() == time(15, 15)


def test_detail_links():
    for s in _screenings():
        assert s.detail_url and s.detail_url.startswith(
            "https://www.kinoheld.de/kino-koeln/odeon-lichtspieltheater-koeln/vorstellung/"
        )


def test_movie_slug_links_to_film_page():
    payload = {
        "data": {
            "programByDay": {
                "data": [
                    {
                        "date": "2026-11-17",
                        "showGroups": [
                            {
                                "name": "Some Film",
                                "movie": {"title": "Some Film"},
                                "shows": {
                                    "data": [
                                        {
                                            "name": "17.11. 15:15",
                                            "beginning": "2026-11-17T15:15:00+01:00",
                                            "urlSlug": "3739398546",
                                            "movie": {
                                                "title": "Some Film",
                                                "urlSlug": "some-film",
                                            },
                                        }
                                    ]
                                },
                            }
                        ],
                    }
                ]
            }
        }
    }
    found = kinoheld.parse_screenings(payload, SOURCE)
    assert len(found) == 1
    assert found[0].detail_url == (
        "https://www.kinoheld.de/kino-koeln/odeon-lichtspieltheater-koeln/film/some-film"
    )


def test_show_movie_title_wins_over_group():
    payload = {
        "data": {
            "programByDay": {
                "data": [
                    {
                        "date": "2026-11-17",
                        "showGroups": [
                            {
                                "name": "Group Name",
                                "movie": {"title": "Group Movie"},
                                "shows": {
                                    "data": [
                                        {
                                            "name": "SHOW NAME",
                                            "beginning": "2026-11-17T20:00:00+01:00",
                                            "urlSlug": "123",
                                            "movie": {"title": "Show Movie"},
                                        },
                                        {
                                            "name": " groupe movie only ",
                                            "beginning": "2026-11-17T22:00:00+01:00",
                                            "urlSlug": "124",
                                            "movie": None,
                                        },
                                    ]
                                },
                            }
                        ],
                    }
                ]
            }
        }
    }
    found = kinoheld.parse_screenings(payload, SOURCE)
    assert [(s.title, s.start.hour) for s in found] == [
        ("Show Movie", 20),
        ("Group Movie", 22),
    ]


def test_query_targets_cinema_and_window():
    events: dict = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return _payload()

    class FakeSession:
        def post(self, url, json=None, headers=None, timeout=None):
            events["url"] = url
            events["body"] = json
            return FakeResponse()

    kinoheld.scrape(SOURCE, FakeSession())
    query = events["body"]["query"]
    assert events["url"] == "https://next-live.kinoheld.de/graphql"
    assert '"1018"' in query
    assert len({day.split("T")[0] for day in _day_args(query)}) == kinoheld.DEFAULT_DAYS


def _day_args(query: str) -> list[str]:
    start = query.index("dates: [") + len("dates: [")
    end = query.index("]", start)
    return [part.strip('"') for part in query[start:end].split(",")]


def test_config_requires_cinema_id(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text(
        '[sources.x]\nname = "X"\nscraper = "kinoheld"\nurl = "https://x"\n'
    )
    import pytest

    with pytest.raises(ConfigError, match="cinema_id"):
        load_config(bad)


def test_real_config_has_odeon():
    from pathlib import Path

    config = load_config(Path(__file__).parent.parent / "sources.toml")
    odeon = [s for s in config.sources if s.key == "odeon"][0]
    assert odeon.cinema_id == "1018"
    assert odeon.cinema_path == "kino-koeln/odeon-lichtspieltheater-koeln"


# --- Cinenova (same eframe widget, cinema id 255) ---

def _cinenova_payload() -> dict:
    return json.loads(
        (resources.files("cinema_aggregator.demo_data") / "cinenova.json").read_text(
            encoding="utf-8"
        )
    )


def _cinenova_source() -> Source:
    return Source(
        key="cinenova",
        name="Cinenova",
        scraper="kinoheld",
        url="https://www.cinenova.de/",
        timezone="Europe/Berlin",
        cinema_id="255",
        cinema_path="kino-koeln/cinenova-kino-koeln",
    )


def test_cinenova_parses_recorded_response():
    found = kinoheld.parse_screenings(_cinenova_payload(), _cinenova_source())
    assert len(found) == 35
    assert all(s.cinema == "Cinenova" for s in found)
    assert all(s.start is not None and s.detail_url for s in found)


def test_cinenova_detail_links():
    for s in kinoheld.parse_screenings(_cinenova_payload(), _cinenova_source()):
        assert s.detail_url.startswith(
            "https://www.kinoheld.de/kino-koeln/cinenova-kino-koeln/vorstellung/"
        )


def test_real_config_has_cinenova():
    from pathlib import Path

    config = load_config(Path(__file__).parent.parent / "sources.toml")
    cinenova = [s for s in config.sources if s.key == "cinenova"][0]
    assert cinenova.cinema_id == "255"
    assert cinenova.cinema_path == "kino-koeln/cinenova-kino-koeln"
