"""Scraper registry and aggregation entry point."""

from __future__ import annotations

import requests

from ..models import Screening
from ..sources import Config, Source
from . import css, filmclub, jsonld, kinoheld, text, traumathek

SCRAPERS = {
    "jsonld": jsonld.scrape,
    "css": css.scrape,
    "text": text.scrape,
    "kinoheld": kinoheld.scrape,
    "traumathek": traumathek.scrape,
    "filmclub": filmclub.scrape,
}


def scrape_source(source: Source, session: requests.Session | None = None) -> list[Screening]:
    scraper = SCRAPERS[source.scraper]
    return scraper(source, session)


def scrape_all(config: Config, session: requests.Session | None = None) -> list[Screening]:
    """Scrape every configured source; a failing source skips with a warning
    rather than aborting the whole build."""
    screenings: list[Screening] = []
    http = session or requests.Session()
    for source in config.sources:
        try:
            found = scrape_source(source, http)
        except Exception as exc:  # noqa: BLE001 - one bad site must not kill the build
            print(f"warning: {source.name} ({source.url}): {exc}")
            found = []
        screenings.extend(found)
    return screenings
