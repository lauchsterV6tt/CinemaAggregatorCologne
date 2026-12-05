"""Bundled demo data so `--demo` works without network access.

Reads the HTML fixtures kept inside the package as if they were scraped.
"""

from __future__ import annotations

import json
from datetime import date
from importlib import resources

from .models import Screening, today_in  # noqa: F401
from .scrapers import css as css_scraper
from .scrapers import filmclub as filmclub_scraper
from .scrapers import jsonld as jsonld_scraper
from .scrapers import kinoheld as kinoheld_scraper
from .scrapers import text as text_scraper
from .scrapers import traumathek as traumathek_scraper
from .scrapers import with_static_detail_url
from .sources import Config


def _fixture(source_key: str, ext: str = "html") -> str:
    return (
        resources.files("cinema_aggregator.demo_data") / f"{source_key}.{ext}"
    ).read_text(encoding="utf-8")


def demo_screenings(config: Config, today: date | None = None) -> list[Screening]:
    today = today or today_in()
    screenings: list[Screening] = []
    for source in config.sources:
        if source.scraper == "jsonld":
            found = jsonld_scraper.parse_screenings(
                _fixture(source.key), source.url, source.name, source.timezone
            )
        elif source.scraper == "text":
            found = text_scraper.parse_screenings(_fixture(source.key), source, today)
        elif source.scraper == "kinoheld":
            payload = json.loads(_fixture(source.key, ext="json"))
            found = kinoheld_scraper.parse_screenings(payload, source)
        elif source.scraper == "traumathek":
            found = traumathek_scraper.parse_screenings(_fixture(source.key), source, today)
        elif source.scraper == "filmclub":
            found = filmclub_scraper.parse_screenings(_fixture(source.key), source, today)
        else:
            found = css_scraper.parse_screenings(_fixture(source.key), source, today)
        screenings.extend(with_static_detail_url(found, source))
    return screenings
