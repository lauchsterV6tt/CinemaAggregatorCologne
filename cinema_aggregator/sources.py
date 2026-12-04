"""Load and validate source definitions from TOML config."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

KNOWN_SCRAPERS = ("jsonld", "css", "text", "kinoheld", "traumathek", "filmclub")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    scraper: str
    url: str
    timezone: str | None = None
    selectors: dict[str, str] = field(default_factory=dict)
    date_formats: tuple[str, ...] = ()
    time_formats: tuple[str, ...] = ()
    # "text" scraper: element holding the program, plus line patterns.
    container: str | None = None
    entry_pattern: str | None = None
    day_pattern: str | None = None
    # Localised month names, January through December, for date parsing.
    month_names: tuple[str, ...] = ()
    # Dates scraped without a year ("17.11.") get the next upcoming year.
    yearless_dates: bool = False
    # Static detail URL for every screening of this source, for sites without
    # usable per-film links (overrides anything a scraper found).
    detail_url: str | None = None
    # The cinema's homepage, linked from the schedule's column headers.
    # Defaults to `url` (which usually points at the program page).
    website: str | None = None
    # "kinoheld" scraper: GraphQL endpoint, cinema id and URL slug for links.
    api_url: str | None = None
    cinema_id: str | None = None
    cinema_path: str | None = None
    days: int | None = None


@dataclass(frozen=True)
class Config:
    sources: tuple[Source, ...]


def load_config(path: Path) -> Config:
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}")
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}")

    sources: list[Source] = []
    for key, raw in (data.get("sources") or {}).items():
        sources.append(_parse_source(key, raw))

    if not sources:
        raise ConfigError(f"no [[sources.*]] entries found in {path}")
    return Config(sources=tuple(sources))


def _parse_source(key: str, raw: dict) -> Source:
    for field_name in ("name", "scraper", "url"):
        if not raw.get(field_name):
            raise ConfigError(f"source '{key}' is missing required field '{field_name}'")

    scraper = raw["scraper"]
    if scraper not in KNOWN_SCRAPERS:
        raise ConfigError(
            f"source '{key}': unknown scraper '{scraper}' (expected one of {KNOWN_SCRAPERS})"
        )

    if scraper == "css":
        selectors = raw.get("selectors") or {}
        for required in ("item", "title"):
            if not selectors.get(required):
                raise ConfigError(
                    f"source '{key}': css scraper requires selectors.{required}"
                )
        if not selectors.get("time") and not selectors.get("when"):
            raise ConfigError(
                f"source '{key}': css scraper requires selectors.time (or selectors.when)"
            )
    elif scraper == "text":
        selectors = {}
        if not raw.get("container"):
            raise ConfigError(f"source '{key}': text scraper requires 'container'")
    elif scraper == "kinoheld":
        selectors = {}
        if not raw.get("cinema_id"):
            raise ConfigError(f"source '{key}': kinoheld scraper requires 'cinema_id'")
    elif scraper == "filmclub":
        selectors = {}
        if not raw.get("container"):
            raise ConfigError(f"source '{key}': filmclub scraper requires 'container'")
    else:
        selectors = {}

    month_names = tuple(raw.get("month_names") or ())
    if month_names and len(month_names) != 12:
        raise ConfigError(f"source '{key}': month_names must list all 12 months")

    detail_url = raw.get("detail_url")
    if detail_url and not str(detail_url).startswith(("http://", "https://")):
        raise ConfigError(f"source '{key}': detail_url must be an absolute http(s) URL")

    website = raw.get("website")
    if website and not str(website).startswith(("http://", "https://")):
        raise ConfigError(f"source '{key}': website must be an absolute http(s) URL")

    return Source(
        key=key,
        name=raw["name"],
        scraper=scraper,
        url=raw["url"],
        timezone=raw.get("timezone"),
        selectors=selectors,
        date_formats=tuple(raw.get("date_formats") or ("%d %B %Y", "%Y-%m-%d")),
        time_formats=tuple(raw.get("time_formats") or ("%H:%M", "%I:%M %p")),
        container=raw.get("container"),
        entry_pattern=raw.get("entry_pattern"),
        day_pattern=raw.get("day_pattern"),
        month_names=month_names,
        yearless_dates=bool(raw.get("yearless_dates")),
        detail_url=raw.get("detail_url"),
        website=raw.get("website"),
        api_url=raw.get("api_url"),
        cinema_id=raw.get("cinema_id"),
        cinema_path=raw.get("cinema_path"),
        days=raw.get("days"),
    )
