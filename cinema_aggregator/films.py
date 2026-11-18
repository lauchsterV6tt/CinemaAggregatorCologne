"""Film metadata (release year, original title) for the schedule.

Screening titles scraped from the cinema sites are looked up once on TMDb and
cached forever in `film_meta.json`, keyed by normalized title. Every build
only queries titles it has never seen, so lookups stay far below any rate
limit; the client still throttles, honors `Retry-After` on 429 and backs off
exponentially. Without `TMDB_API_KEY` (or offline, in demo mode) the cache is
still applied and unknown titles simply render without metadata.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

import requests

from .models import Screening
from .scrapers.http import TIMEOUT, USER_AGENT

ENV_KEY = "TMDB_API_KEY"
DEFAULT_CACHE = Path("film_meta.json")
TMDB_SEARCH_URL = "https://api.themoviedb.org/3/search/movie"

# Spacing between requests (~2.5/s); TMDb allows far more, but politeness is free.
REQUEST_SPACING = 0.4
MAX_RETRIES = 3
BACKOFF_BASE = 1.0  # seconds, doubled per 429 without Retry-After

# Cached-negative marker: the title was looked up and TMDb has no such film.
NOT_FOUND = None

# Caption tags like (OmU), (OV), (OmU+dB) — noise for cache keys and queries.
_LANG_TAG = re.compile(r"\((?:OmU|OV|OmeU)\b[^)]*\)", re.IGNORECASE)
# Qualifier groups containing a year, e.g. "(1944, Helmut Weiss)" — not part
# of the title for display comparison.
_QUALIFIER_PARENS = re.compile(r"\([^()]*\b(?:19|20)\d{2}\b[^()]*\)")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")

# German umlauts fold onto their postal spelling; ß is handled by casefold.
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})


@dataclass(frozen=True)
class FilmInfo:
    """TMDb data for one film: release date (ISO) and original-language title."""

    original_title: str | None = None
    release_date: str | None = None

    @property
    def release_year(self) -> str | None:
        return self.release_date[:4] if self.release_date else None


def normalize_title(title: str | None) -> str | None:
    """Cache-key form of a title: language tags, punctuation and case removed."""
    if not title:
        return None
    cleaned = _LANG_TAG.sub(" ", title)
    cleaned = re.sub(r"[^\w\s]+", " ", cleaned.casefold())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


def comparable_title(title: str | None) -> str | None:
    """Loose form used only to decide whether the original title equals the
    scraped one: case-, tag-, qualifier-, punctuation- and accent-folded, and
    treating the connectors & / and / und as interchangeable. Both sides go
    through the same function, so any folding is symmetric by construction."""
    if not title:
        return None
    cleaned = _LANG_TAG.sub(" ", title)
    cleaned = _QUALIFIER_PARENS.sub(" ", cleaned)
    cleaned = unicodedata.normalize("NFD", cleaned.casefold().translate(_UMLAUTS))
    cleaned = "".join(ch for ch in cleaned if not unicodedata.combining(ch))
    cleaned = re.sub(r"\s*&\s*", " and ", cleaned)
    cleaned = re.sub(r"\b(?:and|und)\b", " ", cleaned)
    cleaned = re.sub(r"[^0-9a-z]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip() or None


class FilmMetaStore:
    """Persistent title -> FilmInfo cache; a key mapped to None is a known miss."""

    def __init__(self, path: Path):
        self.path = path
        self._entries: dict[str, FilmInfo | None] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                print(f"warning: ignoring unreadable film cache {path}: {exc}")
                raw = {}
            for key, value in raw.items():
                self._entries[key] = (
                    FilmInfo(
                        original_title=value.get("original_title"),
                        release_date=value.get("release_date"),
                    )
                    if value
                    else None
                )

    def known(self, key: str) -> bool:
        return key in self._entries

    def get(self, key: str) -> FilmInfo | None:
        return self._entries.get(key)

    def put(self, key: str, info: FilmInfo | None) -> None:
        self._entries[key] = info

    def save(self) -> None:
        payload = {
            key: (
                None
                if info is None
                else {
                    "original_title": info.original_title,
                    "release_date": info.release_date,
                }
            )
            for key, info in sorted(self._entries.items())
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


class TmdbClient:
    """Search client with throttle + 429 handling. Returns (status, info) where
    status is "found", "not_found" (definitive; cacheable) or "error" (transient,
    not cached)."""

    def __init__(self, api_key: str, session: requests.Session | None = None):
        self.api_key = api_key
        self.session = session or requests.Session()
        self._wait_until = 0.0

    def search(self, title: str, year: int | None = None) -> tuple[str, FilmInfo | None]:
        params = {"query": _LANG_TAG.sub(" ", title).strip(), "language": "de-DE"}
        if year:
            params["year"] = str(year)
        backoff = BACKOFF_BASE
        for _ in range(MAX_RETRIES):
            self._throttle()
            try:
                response = self.session.get(
                    TMDB_SEARCH_URL,
                    params={**params, "api_key": self.api_key},
                    headers={"User-Agent": USER_AGENT},
                    timeout=TIMEOUT,
                )
            except requests.RequestException as exc:
                print(f"warning: TMDb lookup for {title!r}: {exc}")
                return "error", None
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after)
                except (TypeError, ValueError):
                    delay = backoff
                    backoff *= 2
                print(f"warning: TMDb rate limited (429), retrying in {delay:.0f}s")
                time.sleep(delay)
                continue
            if response.status_code != 200:
                print(f"warning: TMDb lookup for {title!r}: HTTP {response.status_code}")
                return "error", None
            best = _best_result(response.json().get("results") or [], title)
            if best is None:
                return "not_found", None
            return "found", FilmInfo(
                original_title=best.get("original_title") or None,
                release_date=best.get("release_date") or None,
            )
        print(f"warning: TMDb rate limited (429), giving up on {title!r}")
        return "error", None

    def _throttle(self) -> None:
        gap = self._wait_until - time.monotonic()
        if gap > 0:
            time.sleep(gap)
        self._wait_until = time.monotonic() + REQUEST_SPACING + random.uniform(
            0, REQUEST_SPACING / 2
        )


def _best_result(results: list[dict], title: str) -> dict | None:
    """First TMDb hit whose normalized title matches ours, else the first hit."""
    if not results:
        return None
    key = normalize_title(title)
    for result in results:
        if key and any(normalize_title(result.get(name)) == key
                       for name in ("original_title", "title")):
            return result
    return results[0]


def _year_hint(screenings: list[Screening]) -> int | None:
    """Cheap disambiguation: a year already present in a detail URL or title."""
    for screening in screenings:
        for text in (screening.detail_url or "", screening.title or ""):
            match = _YEAR.search(text)
            if match:
                return int(match.group(0))
    return None


def enrich_screenings(
    screenings: list[Screening],
    cache_path: Path | None = None,
    api_key: str | None = None,
    session: requests.Session | None = None,
    allow_network: bool = True,
) -> list[Screening]:
    """Attach release_year / original_title from the persistent cache, looking
    up unknown titles once; returns screenings in the original order. Metadata
    is best-effort: failures leave screenings untouched."""
    store = FilmMetaStore(cache_path or DEFAULT_CACHE)
    if api_key is None:
        api_key = os.environ.get(ENV_KEY)

    by_title: dict[str, list[Screening]] = {}
    for screening in screenings:
        key = normalize_title(screening.title)
        if key:
            by_title.setdefault(key, []).append(screening)

    unknown = sorted(k for k in by_title if not store.known(k))
    client = TmdbClient(api_key, session) if unknown and api_key and allow_network else None
    if client is None and unknown and allow_network:
        print(f"film metadata: {len(unknown)} unknown title(s); "
              f"set {ENV_KEY} to fill the cache")
    fetched = 0
    not_found = 0
    if client is not None:
        for key in unknown:
            status, info = client.search(
                by_title[key][0].title, year=_year_hint(by_title[key])
            )
            if status == "error":
                continue  # transient — retried on the next build
            # not_found is cached negatively so it is never queried again
            store.put(key, info)
            if info is None:
                not_found += 1
            else:
                fetched += 1
        if fetched or not_found:
            store.save()
        print(f"film metadata: {fetched} fetched, "
              f"{not_found} not found, "
              f"{len(unknown) - fetched - not_found} failed (retried next build)")

    enriched: list[Screening] = []
    for screening in screenings:
        key = normalize_title(screening.title)
        info = store.get(key) if key else None
        if info is None:
            enriched.append(screening)
            continue
        # Only show the original title when it differs from the scraped one.
        original = info.original_title
        if original and comparable_title(original) == comparable_title(screening.title):
            original = None
        if original or info.release_year:
            screening = replace(
                screening,
                original_title=original,
                release_year=info.release_year,
            )
        enriched.append(screening)
    return enriched
