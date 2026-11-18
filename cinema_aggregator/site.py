"""Render scraped screenings into a static website."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import Screening

TEMPLATES_DIR = Path(__file__).parent / "templates"
ASSETS_DIR = TEMPLATES_DIR / "assets"

# Day pages are built for today..today+WINDOW_DAYS-1 only.
WINDOW_DAYS = 7

# Abbreviated German weekday names, Monday first.
GERMAN_WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

TODAY_TITLE = "Heute"
SITE_TITLE = "Lichtspielhaus Programm Köln"


def _day_title(day: date) -> str:
    """German-style compact date, e.g. "Mi. 18.11.2026"."""
    return f"{GERMAN_WEEKDAYS[day.weekday()]}. {day:%d.%m.%Y}"


@dataclass
class GridRow:
    """One time slot of the day grid: a row of cells, one per cinema."""

    label: str
    cells: list[list[Screening]]


@dataclass
class DayPage:
    day: date | None
    title: str
    cinemas: list[str]
    rows: list[GridRow]
    filename: str


def build_site(
    screenings: list[Screening],
    out_dir: Path,
    today: date | None = None,
) -> Path:
    """Group screenings by day, write day pages + index + assets. Returns out_dir."""
    today = today or date.today()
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
            cinemas=cinemas,
            rows=rows,
            filename=f"{day.isoformat()}.html",
        )

    # index.html serves today; its own dated page would duplicate it.
    upcoming = [
        day
        for day in sorted(by_day)
        if today < day < today + timedelta(days=WINDOW_DAYS)
    ]
    pages = [_page(d) for d in upcoming]

    out_dir.mkdir(parents=True, exist_ok=True)
    keep = {page.filename for page in pages} | {"index.html"}
    for stale in out_dir.glob("*.html"):
        if stale.name not in keep:
            stale.unlink()
    for page in pages:
        rendered = env.get_template("day.html").render(
            ui=SITE_TITLE, title=page.title, page=page, pages=pages, current=page.filename
        )
        (out_dir / page.filename).write_text(rendered, encoding="utf-8")

    # The start page is the current day's schedule, titled "Heute".
    cinemas, rows = _build_grid(by_day.get(today, []))
    today_page = DayPage(
        day=today,
        title=TODAY_TITLE,
        cinemas=cinemas,
        rows=rows,
        filename="index.html",
    )
    index = env.get_template("day.html").render(
        ui=SITE_TITLE,
        title=TODAY_TITLE,
        page=today_page,
        pages=pages,
        current="index.html",
        generated_at=datetime.now(),
    )
    (out_dir / "index.html").write_text(index, encoding="utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ASSETS_DIR / "style.css", out_dir / "style.css")
    shutil.copy2(ASSETS_DIR / "filter.js", out_dir / "filter.js")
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
        rows.append(GridRow(label=start_time.strftime("%H:%M"), cells=cells))
    return cinemas, rows
