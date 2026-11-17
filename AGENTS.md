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
    - `kinoheld` — Kinoheld GraphQL API (ODEON Köln; no scrapeable page).
  - `site.py` — renders the static site: day pages as a calendar grid
    (time rows × cinema columns), 7-day window, today = `index.html`
    ("Heute"), German tab titles like "Mi. 18.11.2026".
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

## Gotchas

- `python` and `.venv/bin/python` outside `uv run` are unavailable in this
  environment — always go through `uv run python`.
- The Filmpalette site publishes its 9-day program **twice**; the text
  scraper dedupes by (day, start, title). Preserve that dedupe when touching
  `scrapers/text.py`.
- Scraper fixtures/tests assume fixture dates around 17–25 Nov 2026; tests
  pass an explicit `today` to `build_site` — the 7-day window means undated
  or far-future screenings are dropped by design.
