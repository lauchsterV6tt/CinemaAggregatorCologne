"""Scraper registry and aggregation entry point."""

from __future__ import annotations

from dataclasses import replace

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


def with_static_detail_url(
    screenings: list[Screening], source: Source
) -> list[Screening]:
    """Apply the source's configured detail_url to every screening (sites
    without usable per-film links)."""
    if not source.detail_url:
        return screenings
    return [replace(s, detail_url=source.detail_url) for s in screenings]


def scrape_source(source: Source, session: requests.Session | None = None) -> list[Screening]:
    scraper = SCRAPERS[source.scraper]
    return with_static_detail_url(scraper(source, session), source)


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
