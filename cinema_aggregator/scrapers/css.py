"""Config-driven CSS scraper for sites without structured data.

Optional `selectors.group` marks a container (e.g. one day block) whose
`selectors.date` matches the day's date; items inside then inherit it.
Without `group`, each item carries its own date via data attributes or an
in-item `date` selector. Dates without a year ("17.11.") resolve to the
next upcoming occurrence when `yearless_dates = true`; `month_names`
(unused here, see the text scraper) map localised month names.
Optional `selectors.title_exclude` removes noise elements (e.g. italic
commentary) from the title before reading its text; optional
`selectors.link` picks the detail anchor to follow (e.g. a booking link
next to the title) instead of the item's first anchor.
Optional `selectors.next` widens the search scope to the item's following
siblings matching that selector (for two-column layouts where the item
holds the date and the next sibling the film). With `selectors.title_all`,
all title matches inside the scope are joined; `selectors.when` plus
`selectors.when_pattern` read a combined date+time string (e.g.
"Mi., 18.11.  small 19:00 Uhr") — capture groups (date, time).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import TYPE_CHECKING

import soupsieve
from bs4 import BeautifulSoup, Tag

from ..models import Screening, absolutize, localize, today_in
from .dates import parse_date

if TYPE_CHECKING:
    from ..sources import Source

DATE_ATTRS = ("datetime", "data-date", "data-start")


def scrape(source: Source, session=None) -> list[Screening]:
    from .http import fetch_html

    html = fetch_html(source.url, session)
    return parse_screenings(html, source)


def parse_screenings(html: str, source: Source, today: date | None = None) -> list[Screening]:
    today = today or today_in(source.timezone)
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
    scopes = [item, *_next_scopes(item, base)]
    title = _title_text(scopes, base)
    if not title:
        return []

    item_date = group_date or _item_date(item, base, source, today)
    detail_url = absolutize(_link_target(scopes, base), source.url)

    when = _when_datetime(scopes, base, source, today)
    starts: list[datetime] = []
    if when is not None:
        starts.append(when)
    else:
        nodes = [node for scope in scopes for node in scope.select(base["time"])]
        starts = [
            start
            for node in nodes
            if (start := _node_datetime(node, item, item_date, source, today))
        ]
    if starts:
        return [Screening(source.name, title, start, detail_url) for start in starts]
    return [Screening(source.name, title, None, detail_url)]


def _next_scopes(item: Tag, base: dict) -> list[Tag]:
    """Following siblings matching selectors.next, until the first gap."""
    if not base.get("next"):
        return []
    scopes: list[Tag] = []
    for sibling in item.next_siblings:
        if isinstance(sibling, Tag):
            if soupsieve.match(base["next"], sibling):
                scopes.append(sibling)
            else:
                break
    return scopes


def _title_text(scopes: list[Tag], base: dict) -> str | None:
    nodes = _title_nodes(scopes, base)
    if not nodes:
        return None
    texts = []
    for node in nodes:
        if base.get("title_exclude"):
            for noise in node.select(base["title_exclude"]):
                noise.decompose()
        text = _clean_text(node.get_text())
        if text:
            texts.append(text)
    return " – ".join(texts) or None


def _title_nodes(scopes: list[Tag], base: dict) -> list[Tag]:
    if base.get("title_all"):
        return [node for scope in scopes for node in scope.select(base["title"])]
    for scope in scopes:
        node = scope.select_one(base["title"])
        if node:
            return [node]
    return []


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


def _when_datetime(scopes: list[Tag], base: dict, source: Source, today) -> datetime | None:
    """Optional selectors.when + when_pattern: a combined date+time string.

    The pattern's capture groups are (date, time); the date is parsed with
    the configured date formats (including yearless resolution), the time
    with the time formats.
    """
    if not (base.get("when") and base.get("when_pattern")):
        return None
    for scope in scopes:
        node = scope.select_one(base["when"])
        if node is None:
            continue
        match = re.search(base["when_pattern"], _clean_text(node.get_text()) or "")
        if not match:
            continue
        parsed_date = parse_date(
            match.group(1), source.date_formats, None, source.yearless_dates, today
        )
        parsed_time = _parse_time(match.group(2), source.time_formats)
        if parsed_date and parsed_time:
            return localize(datetime.combine(parsed_date, parsed_time), source.timezone)
    return None


def _link_target(scopes: list[Tag], base: dict) -> str | None:
    # With an explicit link selector (e.g. a booking link), that selector is
    # the only source — no fallback to arbitrary anchors (share links etc.).
    if base.get("link"):
        for scope in scopes:
            anchor = scope.select_one(base["link"])
            if anchor and anchor.get("href"):
                return anchor.get("href")
        return None
    for scope in scopes:
        for anchor in scope.find_all("a"):
            if anchor.get("href"):
                return anchor.get("href")
    return None


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    collapsed = re.sub(r"\s+", " ", value).strip()
    return collapsed or None
