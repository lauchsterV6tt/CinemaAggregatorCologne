"""Scraper for pages embedding schema.org JSON-LD (ScreeningEvent, Movie)."""

from __future__ import annotations

import json
import re
from datetime import datetime

from bs4 import BeautifulSoup

from ..models import Screening, absolutize, localize
from .http import fetch_html

SHOWING_TYPES = {"screeningevent", "event"}
FILM_TYPES = {"movie", "creativework"}  # nested workPresented falls back to item name


def parse_screenings(html: str, base_url: str, name: str, tz_name: str | None) -> list[Screening]:
    """Extract ScreeningEvents from every application/ld+json block on the page."""
    soup = BeautifulSoup(html, "html.parser")
    screenings: list[Screening] = []
    nodes: list[dict] = []
    id_map: dict[str, dict] = {}
    for tag in soup.find_all("script", type="application/ld+json"):
        for node in _decode_block(tag.string or tag.get_text()):
            nodes.append(node)
    _collect_ids(nodes, id_map)
    for node in nodes:
        for event in _walk_events(node):
            screening = _to_screening(event, name, tz_name, base_url, id_map)
            if screening:
                screenings.append(screening)
    return screenings


def _collect_ids(nodes: list, id_map: dict[str, dict]) -> None:
    """Index every @id-labelled dict so node references can be resolved."""
    if isinstance(nodes, list):
        for child in nodes:
            _collect_ids(child, id_map)
        return
    if not isinstance(nodes, dict):
        return
    node_id = nodes.get("@id")
    if isinstance(node_id, str) and node_id not in id_map:
        id_map[node_id] = nodes
    for value in nodes.values():
        if isinstance(value, (list, dict)):
            _collect_ids(value, id_map)


def _resolve(value, id_map: dict[str, dict] | None):
    """Replace bare @id node references with the node they point to."""
    if isinstance(value, dict) and id_map and set(value) <= {"@id", "@type"}:
        return id_map.get(value["@id"], value)
    return value


def scrape(source, session=None) -> list[Screening]:
    html = fetch_html(source.url, session)
    return parse_screenings(html, source.url, source.name, source.timezone)


def _decode_block(block: str) -> list[dict]:
    block = block.strip().rstrip(";")
    if not block:
        return []
    try:
        data = json.loads(re.sub(r"[\r\n\t]+", " ", block))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else [data]


def _walk_events(node) -> list[dict]:
    """Yield ScreeningEvent-shaped dicts wherever they sit in the JSON-LD tree."""
    found: list[dict] = []
    if isinstance(node, list):
        for child in node:
            found.extend(_walk_events(child))
        return found
    if not isinstance(node, dict):
        return found

    types = node.get("@type")
    types = {types.lower()} if isinstance(types, str) else (
        {t.lower() for t in types} if isinstance(types, list) else set()
    )
    if types & SHOWING_TYPES:
        found.append(node)

    for key in ("@graph", "itemListElement", "subEvent", "workPresented", "location", "potentialAction"):
        found.extend(_walk_events(node.get(key)))
    return found


def _first(value) -> dict | None:
    if isinstance(value, list) and value:
        return value[0] if isinstance(value[0], dict) else None
    return value if isinstance(value, dict) else None


def _to_screening(event: dict, name: str, tz_name: str | None, base_url: str, id_map=None) -> Screening | None:
    title, start = _event_title_and_start(event, id_map)
    if not title:
        return None

    # The configured source name is authoritative for column labels; embedded
    # location names vary in spelling ("OFF Broadway", ascii-only variants).
    offers = _resolve(_first(event.get("offers")), id_map) or {}

    return Screening(
        cinema=str(name),
        title=title,
        start=localize(start, tz_name) if start else None,
        detail_url=absolutize(event.get("url") or offers.get("url"), base_url),
    )


def _event_title_and_start(event: dict, id_map=None) -> tuple[str | None, datetime | None]:
    start = _parse_iso(event.get("startDate"))
    work = _resolve(_first(event.get("workPresented")), id_map)
    if work:
        work_start = _parse_iso(work.get("startDate"))
        return _plain_name(work.get("name")) or _plain_name(event.get("name")), start or work_start
    return _plain_name(event.get("name")), start


def _plain_name(value) -> str | None:
    if isinstance(value, dict):
        value = value.get("name")
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _parse_iso(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    # Truncate sub-microsecond digits + normalise Z, then let fromisoformat parse.
    iso = re.sub(r"(\.\d{6})\d+", r"\1", value.strip())
    if iso.endswith(("Z", "z")):
        iso = iso[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(iso)
    except ValueError:
        return None
