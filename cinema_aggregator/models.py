"""Shared data models for scraped cinema listings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo
from urllib.parse import urljoin


@dataclass(frozen=True)
class Screening:
    """One film shown once at one cinema. `start` is timezone-aware if possible."""

    cinema: str
    title: str
    start: datetime | None
    detail_url: str | None = None
    # Optional TMDb lookups, filled by films.enrich_screenings after scraping.
    release_year: str | None = None
    original_title: str | None = None

    @property
    def day(self) -> date | None:
        return self.start.date() if self.start else None

    @property
    def start_time(self) -> time | None:
        return self.start.time() if self.start else None


def absolutize(url: str | None, base_url: str) -> str | None:
    """Turn a possibly relative link into an absolute one."""
    if not url:
        return None
    return urljoin(base_url, url)


def localize(value: datetime, tz_name: str | None) -> datetime:
    """Attach the cinema's timezone when the scraped value is naive."""
    if value.tzinfo is not None or not tz_name:
        return value
    return value.replace(tzinfo=ZoneInfo(tz_name))
