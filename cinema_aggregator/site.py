"""Render scraped screenings into a static website."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import Screening, today_in

TEMPLATES_DIR = Path(__file__).parent / "templates"
ASSETS_DIR = TEMPLATES_DIR / "assets"

# Day pages are built for today..today+WINDOW_DAYS-1 only.
WINDOW_DAYS = 8

# Abbreviated German weekday names, Monday first.
GERMAN_WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

# Full German weekday names, Monday first.
GERMAN_WEEKDAYS_FULL = (
    "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag",
)

TODAY_TITLE = "Heute"
SITE_TITLE = "Kino Cologne"
SITE_SUBTITLE = "Das Indie-Kinoprogramm für Köln"

# index.html is the welcome page; today's schedule lives on its own page.
START_FILENAME = "index.html"
TODAY_FILENAME = "heute.html"


def _day_title(day: date) -> str:
    """German-style compact date, e.g. "Mi. 18.11.2026"."""
    return f"{GERMAN_WEEKDAYS[day.weekday()]}. {day:%d.%m.%Y}"


@dataclass
class GridRow:
    """One time slot of the day grid: a row of cells, one per cinema."""

    label: str
    cells: list[list[Screening]]
    # start of the slot at 18:00 or later, for the "only evening" filter
    evening: bool = False


@dataclass
class DayPage:
    day: date | None
    title: str
    # full weekday name for the page heading; the tab bar uses `title`
    full_title: str
    cinemas: list[str]
    rows: list[GridRow]
    filename: str


def build_site(
    screenings: list[Screening],
    out_dir: Path,
    today: date | None = None,
    cinema_urls: dict[str, str] | None = None,
) -> Path:
    """Group screenings by day, write day pages + index + assets. Returns out_dir.

    `cinema_urls` maps the cinema column label to the cinema's website; when
    given, the grid headers link there."""
    # Cologne date, not the runner's UTC date — around local midnight the two
    # differ, and the CI build must show the right day's program.
    today = today or today_in()
    urls = cinema_urls or {}
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(("html",)),
    )

    by_day: dict[date, list[Screening]] = {}
    for screening in screenings:
        if screening.day is not None:  # undated entries are not displayed
            by_day.setdefault(screening.day, []).append(screening)

    for group in by_day.values():
        group.sort(key=lambda s: s.start)

    def _page(day: date) -> DayPage:
        cinemas, rows = _build_grid(by_day[day])
        return DayPage(
            day=day,
            title=_day_title(day),
            full_title=f"{GERMAN_WEEKDAYS_FULL[day.weekday()]}, {day:%d.%m.%Y}",
            cinemas=cinemas,
            rows=rows,
            filename=f"{day.isoformat()}.html",
        )

    # index.html serves the welcome page; today's schedule is heute.html.
    upcoming = [
        day
        for day in sorted(by_day)
        if today < day < today + timedelta(days=WINDOW_DAYS)
    ]
    pages = [_page(d) for d in upcoming]

    cinemas, rows = _build_grid(by_day.get(today, []))
    today_page = DayPage(
        day=today,
        title=TODAY_TITLE,
        full_title=f"{TODAY_TITLE}, {GERMAN_WEEKDAYS_FULL[today.weekday()]}, {today:%d.%m.%Y}",
        cinemas=cinemas,
        rows=rows,
        filename=TODAY_FILENAME,
    )
    day_pages = [today_page, *pages]

    out_dir.mkdir(parents=True, exist_ok=True)
    keep = {page.filename for page in day_pages} | {START_FILENAME}
    for stale in out_dir.glob("*.html"):
        if stale.name not in keep:
            stale.unlink()
    # Cache-buster for style.css / filter.js: changes every build, so browsers
    # pick up new assets right after a deploy.
    asset_version = datetime.now().strftime("%Y%m%d%H%M")
    for page in day_pages:
        rendered = env.get_template("day.html").render(
            ui=SITE_TITLE, subtitle=SITE_SUBTITLE, title=page.title, page=page, pages=day_pages, current=page.filename,
            urls=urls,
            asset_version=asset_version,
        )
        (out_dir / page.filename).write_text(rendered, encoding="utf-8")

    start = env.get_template("start.html").render(
        ui=SITE_TITLE,
        subtitle=SITE_SUBTITLE,
        pages=day_pages,
        current=START_FILENAME,
        generated_at=datetime.now(),
        asset_version=asset_version,
    )
    (out_dir / START_FILENAME).write_text(start, encoding="utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ASSETS_DIR / "style.css", out_dir / "style.css")
    shutil.copy2(ASSETS_DIR / "filter.js", out_dir / "filter.js")
    shutil.copy2(ASSETS_DIR / "favicon.svg", out_dir / "favicon.svg")
    shutil.copy2(ASSETS_DIR / "favicon.png", out_dir / "favicon.png")
    shutil.copy2(ASSETS_DIR / "apple-touch-icon.png", out_dir / "apple-touch-icon.png")
    return out_dir


def _build_grid(
    screenings: list[Screening],
) -> tuple[list[str], list[GridRow]]:
    """Arrange one day's screenings as a calendar: time rows × cinema columns."""
    by_cinema: dict[str, list[Screening]] = {}
    for screening in screenings:
        if screening.start is None:
            continue
        by_cinema.setdefault(screening.cinema, []).append(screening)

    cinemas = sorted(by_cinema, key=str.lower)
    times = sorted({s.start_time for s in screenings if s.start_time is not None})
    rows = []
    for start_time in times:
        cells = [
            sorted(
                (s for s in by_cinema[cinema] if s.start_time == start_time),
                key=lambda s: (s.title or "").lower(),
            )
            for cinema in cinemas
        ]
        rows.append(
            GridRow(
                label=start_time.strftime("%H:%M"),
                cells=cells,
                evening=start_time.hour >= 18,
            )
        )
    return cinemas, rows
