# AGENTS.md

Guidance for coding agents working in this repository.

## Tooling: uv only

- UV is the **only** project manager and Python runner. Never use `pip`,
  Homebrew, or the system Python. Do not pipe URLs to `sh`.
- `uv` lives at `/Users/marvin/.local/bin/uv` and may not be on PATH; use the
  absolute path in commands.
- The system `python3` is broken for development. Run everything through uv:
  - `uv run pytest`
  - `uv run python -m cinema_aggregator build`
  - `uv run python -m cinema_aggregator build --demo` (offline, uses bundled fixtures)
- No editable installs are needed; `uv run` resolves the package from the
  project root. Run commands from the repository root.

## Project layout

- `cinema_aggregator/` — the Python package (note: lives at the project root,
  not in `src/`, despite `src/`-style conventions elsewhere).
  - `models.py` — `Screening` dataclass (cinema, title, start, detail_url).
  - `sources.py` — loads `sources.toml` and validates scraper-specific fields.
  - `scrapers/` — one module per scraper type, registered in `__init__.py`:
    - `jsonld` — schema.org JSON-LD embedded in the page.
    - `css` — CSS-selector driven HTML listings.
    - `text` — line-based programs (Filmpalette style).
    - `kinoheld` — Kinoheld GraphQL API (ODEON Köln and Cinenova; both sites
      only embed the Kinoheld widget, no scrapeable program page).
    - `traumathek` — traumathek.de plain-text event blocks (bold header
      "Donnerstag 19.11. / 20:30 Uhr / …", presenter/series lines are noise).
    - `filmclub` — filmclub-813.de "DEMNÄCHST" bulletin paragraphs
      ("Samstag, 21.11.2026 – 19:15 Uhr c.t." header, italic series lines,
      bold title lines; double features continue without a date and inherit
      it; "c.t." (cum tempore) means the start is a quarter past the hour).
    - jsonld scraper: the configured source `name` is authoritative for the
      column label; embedded location names vary in spelling (Weißhaus
      publishes ascii "Weisshaus Kino", Off Broadway "OFF Broadway").
  - `site.py` — renders the static site: day pages as a calendar grid
    (time rows × cinema columns), 7-day window, welcome page on `index.html`
    (tab "Start"), today = `heute.html` ("Heute"), German tab titles like
    "Mi. 18.11.2026".
  - `films.py` — post-scrape enrichment: release year + original title per
    film via TMDb, cached forever in `film_meta.json` (keyed by normalized
    title); lookups throttle, honor Retry-After on 429, and fail soft.
    `TMDB_API_KEY` enables lookups; demo builds are cache-only.
  - `templates/` — Jinja2 templates; `templates/assets/style.css` is copied
    to the output directory.
  - `demo_data/` — offline fixtures, one per source (`.html`, or `.json` for
    the kinoheld scraper's recorded API response).
- `sources.toml` — all scrape targets. **Never hardcode cinemas or selectors
  into the scrapers**; a new cinema is a config entry, not code.
- `tests/` — pytest suite; runs entirely offline against `demo_data/`.
- `site/` — build output, generated, not committed.

## Conventions

- Tests must run without network access. A new scraper needs a fixture in
  `demo_data/` (a trimmed real response is ideal) plus tests for its parsing.
- Extend `sources.py` validation when a scraper needs new config fields, and
  document the fields in the comment header of `sources.toml` and in
  `README.md` under "Adding a cinema".
- One broken source must never abort a build: `scrape_all` in
  `scrapers/__init__.py` skips failing sources with a warning — keep it that
  way.
- Anything user-facing on the site is German ("Heute", `Mi. 18.11.2026`,
  `Stand: …` footer); code identifiers stay English.
- Times vary in format per site: some write "21:30", others "21.30 Uhr" —
  that is handled with per-source `time_formats`, not by scraping code.
- Demo fixtures are trimmed real pages/responses in `demo_data/`; keep them
  small (kalk keeps its TablePress tables only, metropolis 8 events).

## Gotchas

- `python` and `.venv/bin/python` outside `uv run` are unavailable in this
  environment — always go through `uv run python`.
- bs4 4.15 removed `Tag.matches()`; match a single tag against a selector
  with `soupsieve.match(selector, tag)` instead (see `scrapers/css.py`).
- The Filmpalette site publishes its 9-day program **twice**; the text
  scraper dedupes by (day, start, title). Preserve that dedupe when touching
  `scrapers/text.py`.
- Scraper fixtures/tests assume fixture dates around 17–25 Nov 2026; tests
  pass an explicit `today` to `build_site` — the 7-day window means undated
  or far-future screenings are dropped by design.
