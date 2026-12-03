"""Tests for film metadata enrichment (films.py): cache, TMDb client, render."""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import requests

from cinema_aggregator.films import (
    FilmInfo,
    FilmMetaStore,
    TmdbClient,
    comparable_title,
    enrich_screenings,
    normalize_title,
)
from cinema_aggregator.models import Screening
from cinema_aggregator.site import build_site


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeSession:
    """Returns queued responses in order (last one repeats); records calls."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params})
        if len(self.responses) > 1:
            response = self.responses.pop(0)
        else:
            response = self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response


def _hit(original_title, release_date):
    return FakeResponse(payload={
        "results": [{
            "title": original_title,
            "original_title": original_title,
            "release_date": release_date,
        }]
    })


@pytest.fixture(autouse=True)
def _no_throttle(monkeypatch):
    import cinema_aggregator.films as films

    monkeypatch.setattr(films, "REQUEST_SPACING", 0)


def _screening(title, detail_url=None):
    return Screening(
        "Kino", title, datetime(2026, 11, 20, 20, tzinfo=timezone.utc),
        detail_url=detail_url,
    )


def test_normalize_title_strips_tags_case_and_punctuation():
    assert normalize_title("STRANGE HARVEST (OmU)") == "strange harvest"
    assert normalize_title("Bonnie & Clyde (1967, Arthur Penn, OV)") == \
        "bonnie clyde 1967 arthur penn ov"
    assert normalize_title("  Kein   Titel!  ") == "kein titel"
    assert normalize_title("") is None


def test_enrich_applies_cache_without_network(tmp_path):
    cache = tmp_path / "film_meta.json"
    store = FilmMetaStore(cache)
    store.put("m eine stadt sucht einen mörder", FilmInfo("M", "1931-05-11"))
    store.put("strange harvest", FilmInfo("Strange Harvest", "2025-02-11"))
    store.save()

    found = enrich_screenings(
        [
            _screening("M – Eine Stadt sucht einen Mörder (OV)"),
            _screening("STRANGE HARVEST (OmU)",
                       detail_url="https://www.lichtspiele-kalk.de/filme/strange-harvest-2025/"),
        ],
        cache_path=cache,
        api_key="test-key",
        session=FakeSession([FakeResponse(status_code=500)]),
    )
    # original differs from the scraped German title -> shown
    assert found[0].original_title == "M"
    assert found[0].release_year == "1931"
    # identical apart from the language tag -> hidden
    assert found[1].original_title is None
    assert found[1].release_year == "2025"


def test_comparable_title_folds_qualifiers_connectors_punctuation_accents():
    assert comparable_title("Bonnie & Clyde") == comparable_title("Bonnie and Clyde")
    assert comparable_title("Bonnie und Clyde") == comparable_title("Bonnie & Clyde")
    # qualifier parentheticals with a year are not part of the title
    assert comparable_title("Die Feuerzangenbowle (1944, Helmut Weiss)") == \
        comparable_title("Die Feuerzangenbowle")
    assert comparable_title("M (1931)") == comparable_title("M")
    # punctuation, whitespace and accents fold away
    assert comparable_title("Re-Animator!") == comparable_title("re animator")
    assert comparable_title("Rückkehr") == comparable_title("Rueckkehr")
    assert comparable_title("Amélie") == comparable_title("Amelie")
    # genuinely different titles still compare unequal
    assert comparable_title("Killers of the Flower Moon") != \
        comparable_title("Killers of the Kosher Nostra")


def test_original_title_hidden_when_only_qualifiers_differ(tmp_path):
    cache = tmp_path / "film_meta.json"
    store = FilmMetaStore(cache)
    store.put("bonnie clyde", FilmInfo("Bonnie and Clyde", "1967-10-05"))
    store.put("die feuerzangenbowle 1944 helmut weiss",
              FilmInfo("Die Feuerzangenbowle", "1944-05-11"))
    store.save()

    found = enrich_screenings(
        [
            _screening("Bonnie & Clyde (OV)"),
            _screening("Die Feuerzangenbowle (1944, Helmut Weiss)"),
        ],
        cache_path=cache,
        api_key="test-key",
        session=FakeSession([FakeResponse(status_code=500)]),
    )
    # dropped: & vs "and", the year/director qualifier
    assert found[0].original_title is None
    assert found[0].release_year == "1967"
    assert found[1].original_title is None
    assert found[1].release_year == "1944"


def test_unknown_titles_looked_up_once_then_cached(tmp_path):
    cache = tmp_path / "film_meta.json"
    session = FakeSession([_hit("Queens of the Dead", "2025-04-25")])
    screenings = [_screening("Queens of the Dead (OV)"), _screening("Wiedergänger")]

    found = enrich_screenings(
        screenings, cache_path=cache, api_key="test-key", session=session
    )
    # two unique titles, two lookups; year hint from the title's date
    assert [call["params"]["query"] for call in session.calls] == \
        ["Queens of the Dead", "Wiedergänger"]
    assert found[0].release_year == "2025"
    cached = json.loads(cache.read_text(encoding="utf-8"))
    assert cached["queens of the dead"]["release_date"] == "2025-04-25"

    # second build: served purely from cache, no HTTP
    session2 = FakeSession([])
    found2 = enrich_screenings(
        screenings, cache_path=cache, api_key="test-key", session=session2
    )
    assert session2.calls == []
    assert found2[0].release_year == "2025"


def test_unknown_title_does_not_shadow_its_lookups_without_key(tmp_path):
    # Without TMDB_API_KEY nothing breaks and nothing is looked up.
    session = FakeSession([FakeResponse(status_code=500)])
    found = enrich_screenings(
        [_screening("Some Film")], cache_path=tmp_path / "film_meta.json",
        api_key=None, session=session,
    )
    assert session.calls == []
    assert found[0].release_year is None


def test_year_hint_from_detail_url_is_passed(tmp_path):
    session = FakeSession([_hit("Sleepaway Camp", "1983-11-18")])
    enrich_screenings(
        [_screening("SLEEPAWAY CAMP (OV)",
                    detail_url="../filme/sleepaway-camp-1983/")],
        cache_path=tmp_path / "film_meta.json",
        api_key="test-key",
        session=session,
    )
    assert session.calls[0]["params"]["year"] == "1983"


def test_not_found_is_cached_negatively(tmp_path):
    cache = tmp_path / "film_meta.json"
    session = FakeSession([FakeResponse(payload={"results": []})])
    enrich_screenings(
        [_screening("Obscure Nocturne")],
        cache_path=cache, api_key="test-key", session=session,
    )
    cached = json.loads(cache.read_text(encoding="utf-8"))
    assert cached["obscure nocturne"] is None

    # the negative result prevents any further lookups
    session2 = FakeSession([FakeResponse(status_code=500)])
    enrich_screenings(
        [_screening("Obscure Nocturne")],
        cache_path=cache, api_key="test-key", session=session2,
    )
    assert session2.calls == []


def test_transient_errors_are_not_cached_and_not_fatal(tmp_path):
    cache = tmp_path / "film_meta.json"
    session = FakeSession([requests.ConnectionError("boom")])
    found = enrich_screenings(
        [_screening("Some Film")],
        cache_path=cache, api_key="test-key", session=session,
    )
    assert found[0].release_year is None
    assert not cache.exists()

    # next build retries the failed title
    enrich_screenings(
        [_screening("Some Film")],
        cache_path=cache, api_key="test-key", session=session,
    )
    assert len(session.calls) == 2


def test_429_retries_then_gives_up(tmp_path):
    cache = tmp_path / "film_meta.json"
    rate_limited = FakeResponse(status_code=429, headers={"Retry-After": "0"})
    session = FakeSession([rate_limited] * 3)
    found = enrich_screenings(
        [_screening("Some Film")],
        cache_path=cache, api_key="test-key", session=session,
    )
    # MAX_RETRIES attempts, no negative caching for a rate-limit stall
    assert len(session.calls) == 3
    assert found[0].release_year is None
    assert not cache.exists()


def test_matching_result_preferred_over_first_hit(tmp_path):
    session = FakeSession([FakeResponse(payload={"results": [
        {"title": "Ein Film", "original_title": "Ein Film", "release_date": "1999-01-01"},
        {"title": "Some Film", "original_title": "Some Film", "release_date": "2020-06-01"},
    ]})])
    found = enrich_screenings(
        [_screening("Some Film (OV)")],
        cache_path=tmp_path / "film_meta.json",
        api_key="test-key", session=session,
    )
    assert found[0].release_year == "2020"


def test_meta_is_rendered_next_to_the_title(tmp_path):
    out = build_site(
        [
            Screening("Kino", "Bonnie & Clyde",
                      datetime(2026, 11, 20, 20, tzinfo=timezone.utc),
                      release_year="1967", original_title="Bonnie and Clyde"),
        ],
        tmp_path / "out",
        today=date(2026, 11, 20),
    )
    page = (tmp_path / "out" / "heute.html").read_text(encoding="utf-8")
    assert 'class="film-meta"' in page
    assert "1967" in page and "OT: Bonnie and Clyde" in page
