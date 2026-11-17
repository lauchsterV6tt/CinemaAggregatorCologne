"""Config-driven CSS scraper for sites without structured data.

Optional `selectors.group` marks a container (e.g. one day block) whose
`selectors.date` matches the day's date; items inside then inherit it.
Without `group`, each item carries its own date via data attributes or an
in-item `date` selector. Dates without a year ("17.11.") resolve to the
next upcoming occurrence when `yearless_dates = true`; `month_names`
(unused here, see the text scraper) map localised month names.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag

from ..models import Screening, absolutize, localize
from .dates import parse_date

if TYPE_CHECKING:
    from ..sources import Source

DATE_ATTRS = ("datetime", "data-date", "data-start")


def scrape(source: Source, session=None) -> list[Screening]:
    from .http import fetch_html

    html = fetch_html(source.url, session)
    return parse_screenings(html, source)


def parse_screenings(html: str, source: Source, today: date | None = None) -> list[Screening]:
    soup = BeautifulSoup(html, "html.parser")
    base = source.selectors
    groups = soup.select(base["group"]) if base.get("group") else [soup]
    screenings: list[Screening] = []

    for group in groups:
        group_date = _group_date(group, base, source, today)
        if base.get("group") and group_date is None:
            continue
        for item in group.select(base["item"]):
            screenings.extend(_screenings_from_item(item, base, source, group_date, today))
    return screenings


def _group_date(group, base: dict, source: Source, today) -> date | None:
    if not (base.get("group") and base.get("date")):
        return None
    date_node = group.select_one(base["date"])
    if date_node is None:
        return None
    return parse_date(date_node.get_text(), source.date_formats, None,
                      source.yearless_dates, today)


def _screenings_from_item(
    item: Tag, base: dict, source: Source, group_date: date | None, today
) -> list[Screening]:
    title_node = item.select_one(base["title"])
    if not title_node:
        return []
    title = _clean_text(title_node.get_text())
    if not title:
        return []

    item_date = group_date or _item_date(item, base, source, today)
    detail_url = absolutize(_link_target(title_node, item), source.url)

    starts = [
        start
        for time_node in item.select(base["time"])
        if (start := _node_datetime(time_node, item, item_date, source, today))
    ]
    if starts:
        return [
            Screening(source.name, title, start, detail_url) for start in starts
        ]
    return [Screening(source.name, title, None, detail_url)]


def _item_date(item: Tag, base: dict, source: Source, today) -> date | None:
    for attr in DATE_ATTRS:
        if item.has_attr(attr):
            parsed = parse_date(str(item[attr]), source.date_formats,
                                None, source.yearless_dates, today)
            if parsed:
                return parsed
    if base.get("date"):
        date_node = item.select_one(base["date"])
        if date_node:
            raw = date_node.get_text() or next(
                (date_node.get(a) for a in DATE_ATTRS if date_node.has_attr(a)), ""
            )
            return parse_date(str(raw), source.date_formats, None,
                              source.yearless_dates, today)
    return None


def _node_datetime(
    time_node: Tag, item: Tag, item_date: date | None, source: Source, today
) -> datetime | None:
    tz = source.timezone
    time_formats = source.time_formats

    # 1. Full ISO or time-only values on the time element's own attributes.
    for attr in DATE_ATTRS:
        if time_node.has_attr(attr):
            raw = str(time_node[attr])
            parsed = _parse_iso(raw)
            if parsed and parsed.year >= 1970:
                return localize(parsed, tz)
            time_only = _parse_time(raw, time_formats)
            if time_only and item_date:
                return localize(datetime.combine(item_date, time_only), tz)

    # 2. Ancestor data attributes (e.g. <article data-start="19:45">).
    for attr in ("data-start", "data-date"):
        if item.has_attr(attr) and item_date:
            time_only = _parse_time(str(item[attr]), time_formats)
            if time_only:
                return localize(datetime.combine(item_date, time_only), tz)

    # 3. Element text: first as a bare time combined with the item's date.
    raw = _clean_text(time_node.get_text())
    if raw:
        time_only = _parse_time(raw, time_formats)
        if time_only and item_date:
            return localize(datetime.combine(item_date, time_only), tz)
        # 4. Or as a full "date + time" string for one of the date formats.
        parsed = parse_date(raw, (*source.date_formats, *time_formats), None,
                            source.yearless_dates, today)
        if parsed:
            return localize(datetime.combine(parsed, datetime.min.time()), tz)
    return None


def _parse_time(raw: str, formats: tuple[str, ...]):
    for fmt in formats:
        try:
            return datetime.strptime(raw.strip(), fmt).time()
        except ValueError:
            continue
    return None


def _parse_iso(raw: str) -> datetime | None:
    try:
        text = raw.strip()
        # Truncate sub-microsecond digits and normalise a trailing Z.
        text = re.sub(r"(\.\d{6})\d+", r"\1", text)
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _link_target(title_node: Tag, item: Tag) -> str | None:
    if title_node.name == "a":
        return title_node.get("href")
    anchor = title_node.find("a") or item.find("a")
    return anchor.get("href") if anchor else None


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    collapsed = re.sub(r"\s+", " ", value).strip()
    return collapsed or None
