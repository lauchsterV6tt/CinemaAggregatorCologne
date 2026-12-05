"""Scraper for cinema listings served through the Kinoheld GraphQL API.

Odeon Köln (odeon-koeln.de) embeds the Kinoheld ticketing widget and has
no scrapeable program page; its screenings come from Kinoheld's public
GraphQL endpoint keyed by a numeric cinema id. The config fields are:

    api_url     = GraphQL endpoint (default https://next-live.kinoheld.de/graphql)
    cinema_id   = numeric Kinoheld cinema id (required)
    cinema_path = "{city}/{cinema}" URL slug, used to build booking links
    days        = how many days of program to request (default 14)
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from ..models import Screening, localize, today_in
from .http import post_json

if TYPE_CHECKING:
    from ..sources import Source

DEFAULT_API_URL = "https://next-live.kinoheld.de/graphql"
DEFAULT_DAYS = 14

QUERY = """\
query {{
  programByDay(cinemaIds: ["{cinema_id}"], first: {first}, page: 1, dates: [{dates}]) {{
    data {{
      date
      showGroups {{
        name
        movie {{ title }}
        shows {{
          data {{ name beginning urlSlug movie {{ title urlSlug }} }}
        }}
      }}
    }}
  }}
}}"""


def scrape(source: Source, session=None) -> list[Screening]:
    payload = fetch_program(source, session)
    return parse_screenings(payload, source)


def fetch_program(source: Source, session=None) -> dict:
    """POST the programByDay query for the next `source.days` dates."""
    today = _today(source.timezone)
    dates = ", ".join(
        f'"{(today + timedelta(days=offset)).isoformat()}"'
        for offset in range(source.days or DEFAULT_DAYS)
    )
    query = QUERY.format(
        cinema_id=int(source.cinema_id),
        first=source.days or DEFAULT_DAYS,
        dates=dates,
    )
    return post_json(source.api_url or DEFAULT_API_URL, {"query": query}, session)


def parse_screenings(payload: dict, source: Source) -> list[Screening]:
    program = ((payload.get("data") or {}).get("programByDay") or {}).get("data") or []
    screenings: list[Screening] = []
    for day in program:
        for group in day.get("showGroups") or []:
            group_title = (
                (group.get("movie") or {}).get("title")
                or group.get("name")
                or ""
            ).strip()
            shows = ((group.get("shows") or {}).get("data")) or []
            for show in shows:
                title = ((show.get("movie") or {}).get("title") or group_title).strip()
                start = _parse_start(show.get("beginning"), source)
                screenings.append(
                    Screening(
                        cinema=source.name,
                        title=title,
                        start=start,
                        detail_url=_detail_url(source, show),
                    )
                )
    return screenings


def _today(timezone_name: str | None) -> date:
    return today_in(timezone_name)


def _parse_start(value: str | None, source: Source) -> datetime | None:
    if not value:
        return None
    start = datetime.fromisoformat(value)
    return localize(start, source.timezone)


def _detail_url(source: Source, show: dict) -> str | None:
    if not source.cinema_path:
        return None
    # The movie's own page (/film/{slug}) is the info page; /vorstellung/{slug}
    # is the booking widget, so prefer the movie slug when the API has one.
    movie_slug = (show.get("movie") or {}).get("urlSlug")
    if movie_slug:
        return f"https://www.kinoheld.de/{source.cinema_path}/film/{movie_slug}"
    slug = show.get("urlSlug")
    if not slug:
        return None
    return f"https://www.kinoheld.de/{source.cinema_path}/vorstellung/{slug}"
