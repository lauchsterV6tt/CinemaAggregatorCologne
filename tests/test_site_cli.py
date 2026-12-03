"""Tests for config loading, site building and the CLI."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from cinema_aggregator.cli import main as cli_main
from cinema_aggregator.models import Screening
from cinema_aggregator.site import build_site
from cinema_aggregator.sources import ConfigError, load_config

PROJECT = Path(__file__).parent.parent


def _tz(hour: int, day_offset: int = 0) -> datetime:
    return datetime(2026, 11, 20, hour, tzinfo=timezone.utc) + timedelta(days=day_offset)


def _screenings() -> list[Screening]:
    return [
        Screening("A Cinema", "Late Film", _tz(23)),
        Screening("A Cinema", "Early Film", _tz(10)),
        Screening("B Cinema", "Other Film", _tz(12), detail_url="https://b.example/f"),
        Screening("A Cinema", "Undated Film", None),
        Screening(
            "A Cinema",
            "Early Film",
            _tz(10, day_offset=1),
            detail_url="https://a.example/e",
        ),
    ]


def test_load_real_config():
    config = load_config(PROJECT / "sources.toml")
    assert [s.key for s in config.sources] == [
        "off-broadway", "filmhaus", "filmpalette", "odeon", "kalk", "metropolis",
        "traumathek", "filmforum", "filmclub", "weisshaus", "cinenova",
    ]
    filmhaus = config.sources[1]
    assert filmhaus.yearless_dates is True
    assert filmhaus.selectors["group"].startswith('[class*=')
    assert config.sources[2].container == "p"
    # sources without per-film detail pages link every title to one static URL
    assert config.sources[2].detail_url == "http://www.filmpalette-koeln.de/spielplan.html"
    assert config.sources[7].detail_url == "https://filmforumnrw.de/Programm"
    assert config.sources[0].detail_url is None


def test_static_detail_url_applied_to_all_screenings(monkeypatch):
    from cinema_aggregator import scrapers

    monkeypatch.setitem(
        scrapers.SCRAPERS,
        "text",
        lambda source, session=None: [
            Screening("Filmpalette Köln", "Film A", _tz(10)),
            Screening("Filmpalette Köln", "Film B", _tz(20),
                      detail_url="https://scraped.example/some-page"),
        ],
    )
    source = load_config(PROJECT / "sources.toml").sources[2]
    found = scrapers.scrape_source(source)
    assert {s.detail_url for s in found} == \
        {"http://www.filmpalette-koeln.de/spielplan.html"}


def test_config_rejects_relative_detail_url(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text(
        '[sources.x]\nname = "X"\nscraper = "text"\nurl = "https://x"\n'
        'container = "p"\ndetail_url = "/programm"\n'
    )
    with pytest.raises(ConfigError, match="detail_url"):
        load_config(bad)


def test_config_missing_required_field(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('[sources.x]\nname = "X"\n')
    with pytest.raises(ConfigError):
        load_config(bad)


def test_config_unknown_scraper(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('[sources.x]\nname = "X"\nscraper = "regex"\nurl = "https://x"\n')
    with pytest.raises(ConfigError, match="unknown scraper"):
        load_config(bad)


def test_config_filmclub_requires_container(tmp_path):
    bad = tmp_path / "bad.toml"
    write_bad = '[sources.x]\nname = "X"\nscraper = "filmclub"\nurl = "https://x"\n'
    bad.write_text(write_bad)
    with pytest.raises(ConfigError, match="container"):
        load_config(bad)


def test_config_bad_month_names(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text(
        '[sources.x]\nname = "X"\nscraper = "jsonld"\nurl = "https://x"\n'
        'month_names = ["Januar", "Februar"]\n'
    )
    with pytest.raises(ConfigError, match="month_names"):
        load_config(bad)


def test_screenings_sort_within_day(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 19))
    page = (out / "2026-11-20.html").read_text(encoding="utf-8")
    assert page.index("Early Film") < page.index("Late Film")


def test_day_grid_time_rows_by_cinema_columns(tmp_path):
    from bs4 import BeautifulSoup

    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 19))
    soup = BeautifulSoup((out / "2026-11-20.html").read_text(encoding="utf-8"), "html.parser")
    headers = [th.get_text(strip=True) for th in soup.select("table.grid thead th")]
    assert headers == ["Uhrzeit", "A Cinema", "B Cinema"]
    first_row = soup.select_one("table.grid tbody tr")
    assert first_row.th.get_text(strip=True) == "10:00"
    cells = first_row.find_all("td")
    assert cells[0].get_text(strip=True) == "Early Film"
    assert cells[1].get_text(strip=True) == "" and "empty" in cells[1].get("class", [])


def test_grouped_by_cinema(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 19))
    page = (out / "2026-11-20.html").read_text(encoding="utf-8")
    assert page.index("A Cinema") < page.index("B Cinema")


def test_undated_screenings_are_skipped(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 20))
    assert not (tmp_path / "out" / "unscheduled.html").exists()
    heute = (out / "heute.html").read_text(encoding="utf-8")
    assert "Undated Film" not in heute


def test_index_is_welcome_page_and_today_lives_on_heute(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 20))
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "<h1>Willkommen</h1>" in index
    assert "Wichtige Hinweise" in index
    heute = (out / "heute.html").read_text(encoding="utf-8")
    assert "<h1>Heute</h1>" in heute
    assert "Early Film" in heute
    assert "A Cinema" in heute
    # no separate dated page for today
    assert not (tmp_path / "out" / "2026-11-20.html").exists()


def test_german_compact_day_titles(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 20))
    page = (out / "2026-11-21.html").read_text(encoding="utf-8")
    assert "<h1>Sa. 21.11.2026</h1>" in page


def test_today_page_empty_when_nothing_plays_today(tmp_path):
    # Screenings exist on 20. and 21.11. only — 19.11. stays empty on the heute page.
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 19))
    heute = (out / "heute.html").read_text(encoding="utf-8")
    assert "Heute keine Vorstellungen" in heute
    assert "Fr. 20.11.2026" in heute
    assert "Sa. 21.11.2026" in heute
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "<h1>Willkommen</h1>" in index


def test_window_covers_seven_days(tmp_path):
    screenings = [
        Screening(
            "A Cinema",
            f"Film {offset}",
            _tz(10, day_offset=offset),
        )
        for offset in range(10)
    ]
    out = build_site(screenings, tmp_path / "out", today=date(2026, 11, 20))
    day_pages = sorted((tmp_path / "out").glob("2026-*.html"))
    # today lives on heute.html; tabs/pages cover 7 days total
    assert [p.name for p in day_pages] == [
        "2026-11-21.html",
        "2026-11-22.html",
        "2026-11-23.html",
        "2026-11-24.html",
        "2026-11-25.html",
        "2026-11-26.html",
    ]
    assert (tmp_path / "out" / "heute.html").exists()
    heute = (out / "heute.html").read_text(encoding="utf-8")
    assert "Film 0" in heute
    assert "Film 7" not in heute  # day 8 dropped with the page


def test_past_days_are_not_built(tmp_path):
    out = build_site(_screenings(), tmp_path / "out", today=date(2026, 11, 22))
    assert not (tmp_path / "out" / "2026-11-20.html").exists()


def test_older_films_filter_is_rendered(tmp_path):
    from bs4 import BeautifulSoup

    out = build_site(
        [
            Screening("A Cinema", "Old Film", _tz(10),
                      release_year="1984", original_title="Parallel Film"),
            Screening("A Cinema", "New Film", _tz(12), release_year="2024"),
            Screening("B Cinema", "Unknown Year Film", _tz(14)),
        ],
        tmp_path / "out",
        today=date(2026, 11, 20),
    )
    heute = (tmp_path / "out" / "heute.html").read_text(encoding="utf-8")
    filter_group = BeautifulSoup(heute, "html.parser").select_one(".film-filter")

    buttons = filter_group.find_all("button", class_="filter-btn")
    assert [b.get_text(strip=True) for b in buttons] == \
        ["Show All Films", "Show only older Films"]
    assert buttons[0]["aria-pressed"] == "true"  # default
    assert buttons[1]["aria-pressed"] == "false"

    films = BeautifulSoup(heute, "html.parser").select("table.grid .film")
    def classes_of(fragment):
        return next(div.get("class", []) for div in films if fragment in div.get_text())
    # only 2010+ films are tagged; unknown release years stay visible in the
    # "older films" mode
    assert "film-new" in classes_of("New Film")
    assert "film-new" not in classes_of("Old Film")
    assert "film-new" not in classes_of("Unknown Year Film")

    assert (tmp_path / "out" / "filter.js").exists()
    assert '<script src="filter.js" defer></script>' in heute


def test_scrape_all_records_per_source_stats(monkeypatch, tmp_path):
    from cinema_aggregator import scrapers

    monkeypatch.setitem(
        scrapers.SCRAPERS,
        "text",
        lambda source, session=None: [
            Screening(source.name, "Film", _tz(10)),
            Screening(source.name, "Other Film", _tz(20)),
        ],
    )
    config_path = tmp_path / "stats-test.toml"
    config_path.write_text(
        '[sources.one]\nname = "One"\nscraper = "text"\nurl = "https://one"\ncontainer = "p"\n'
        '[sources.two]\nname = "Two"\nscraper = "text"\nurl = "https://two"\ncontainer = "p"\n'
    )
    config = load_config(config_path)

    stats: dict = {}
    found = scrapers.scrape_all(config, stats=stats)
    assert len(found) == 4
    assert stats == {
        "one": {"screenings": 2},
        "two": {"screenings": 2},
    }

    def boom(source, session=None):
        raise RuntimeError("site down")

    monkeypatch.setitem(scrapers.SCRAPERS, "text", boom)
    stats = {}
    scrapers.scrape_all(config, stats=stats)
    assert stats["one"] == {"error": "site down"}


def test_cli_demo_report_written(tmp_path):
    report_path = tmp_path / "build_report.json"
    code = cli_main(
        ["build", "--demo", "-c", str(PROJECT / "sources.toml"),
         "-o", str(tmp_path / "site"), "--report", str(report_path)]
    )
    assert code == 0
    assert report_path.exists()
    assert '"total"' in report_path.read_text(encoding="utf-8")


def test_cli_demo_build(tmp_path):
    import re

    code = cli_main(
        ["build", "--demo", "-c", str(PROJECT / "sources.toml"), "-o", str(tmp_path / "site")]
    )
    assert code == 0
    index = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert "<h1>Willkommen</h1>" in index
    heute = (tmp_path / "site" / "heute.html").read_text(encoding="utf-8")
    assert "<h1>Heute</h1>" in heute
    # every date tab that is rendered must exist on disk (the fixture window
    # must cover at least one future day)
    tabs = re.findall(r'<a href="([^"]+)" class="tab', index)
    assert len(tabs) > 1
    for target in tabs:
        assert (tmp_path / "site" / target).exists()
