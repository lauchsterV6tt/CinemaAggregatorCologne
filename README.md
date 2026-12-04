# CinemaAggregator

Scrapes a configurable set of cinema websites and builds a static website
showing what's playing each day.

## Rules of engagement

- UV is the only project manager and Python runner. Nothing is installed with
  pip, Homebrew, or the system Python.
- Scrape targets are configured in `sources.toml`, never hardcoded.

## Commands

```sh
uv sync                                        # create .venv and install dependencies
uv run python -m cinema_aggregator build       # scrape live sites, build site/
uv run python -m cinema_aggregator build --demo # build from bundled fixtures, no network
uv run pytest                                  # run tests
```

The start page (`site/index.html`) is a welcome page with notes about the
project and serves as the site's entry point. The current day's schedule lives
on `heute.html` under the title "Heute"; the tab bar covers the following days
in a compact German format (e.g. "Mi. 18.11.2026") up to 7 days total. Each
day renders as a calendar grid with screening times as rows and cinemas as
columns. Screenings without a parseable date are skipped. Deploy the `site/`
directory anywhere static (GitHub Pages, Netlify, plain nginx).

## Film metadata (release year, original title)

After scraping, the build enriches each screening with the film's release year
and original title (shown when it differs from the scraped title) next to the
name in the schedule. Data comes from the TMDb search API.

- Set `TMDB_API_KEY` (a free v3 key from themoviedb.org) in the environment to
  enable lookups. Without it, the site builds from the cache alone.
- Lookups are cached forever in `film_meta.json` (committed), keyed by
  normalized title (`STRANGE HARVEST (OmU)` -> `strange harvest`), one entry per
  unique film no matter how many cinemas or days show it. A `null` value marks
  a title TMDb does not know — it is never queried again (delete the entry to
  re-query).
- 429 avoidance comes from the cache, not from speed: only titles never seen
  before are queried (a handful per rebuild). Lookups are throttled to ~2.5/s,
  and on 429 the client honors `Retry-After` or backs off exponentially, giving
  up after three attempts. Failed lookups degrade gracefully: the film renders
  without metadata and is retried on the next build.
- Demo builds (`--demo`) never touch the network; they apply only cached data.

## Adding a cinema

Add a table to `sources.toml`:

```toml
# Sites that embed schema.org JSON-LD (most modern cinema platforms):
[sources.my-cinema]
name = "My Cinema"
scraper = "jsonld"
url = "https://mycinema.example.com/listings"
timezone = "Europe/London"

# Sites with plain HTML listings (CSS selectors):
[sources.my-other-cinema]
name = "My Other Cinema"
scraper = "css"
url = "https://other.example.com/whatson"
timezone = "Europe/London"

[sources.my-other-cinema.selectors]
item = "article.showing"
title = "h3.film-title"
time = "time.showtime"
date = ".showing-date"
# Optional: date on a surrounding day block, inherited by its items
# group = "div.day"
# date  = "h2.day-date"
# Optional: drop noise elements (e.g. italic commentary) from the title
# title_exclude = "em"
# Optional: prefer a specific anchor (e.g. booking) linked within the item
# link = "a[href*='kinoheld']"
# Optional: two-column layouts — the title lives in the item's following
# sibling(s) matching this selector
# next = "div.col-md-8"
# Optional: join all title matches in the scope instead of taking the first
# title_all = true
# Optional: combined date+time strings ("Mi., 18.11. 19:00 Uhr"); the regex
# needs two capture groups (date, time)
# when = "p.datum1"
# when_pattern = '(\d{1,2}\.\d{1,2}\.)\s*(\d{1,2}:\d{2})\s*Uhr'# Optional for any scraper: links every film title of this source to one
# static URL (sites without usable per-film detail pages); overrides any
# link a scraper found
# detail_url = "https://mycinema.example.com/whatson"
# Optional for any scraper: the cinema's homepage, linked from the
# schedule's column headers (default: the `url` above)
# website = "https://mycinema.example.com/"

# Sites publishing the program as bold day headers plus "HH:MM Title"
# lines (Filmpalette-style), with German month names by default:
[sources.text-cinema]
name = "Text Cinema"
scraper = "text"
url = "https://text.example.com/spielplan.html"
timezone = "Europe/Berlin"
container = "p"

# Cinemas whose program comes from the Kinoheld ticketing platform
# (e.g. ODEON Köln, whose own site only embeds the Kinoheld widget):
[sources.kinoheld-cinema]
name = "Kinoheld Cinema"
scraper = "kinoheld"
url = "https://thecinema.example.com"
timezone = "Europe/Berlin"
cinema_id = "1018"                                  # required
cinema_path = "kino-koeln/odeon-lichtspieltheater-koeln"  # for booking links
# api_url = "https://next-live.kinoheld.de/graphql"  # default endpoint
# days = 14                                         # days of program requested

# Bulletin-style text widgets (filmclub-813.de's "DEMNÄCHST"): paragraphs
# starting with "Samstag, 21.11.2026 – 19:15 Uhr c.t.", italics for series
# names, bold lines for the film title. Double features continue without a
# date and inherit it; "c.t." (cum tempore) shifts the start by +15 min.
[sources.bulletin-cinema]
name = "Bulletin Cinema"
scraper = "filmclub"
url = "https://bulletin.example.com/der-filmclub/"
timezone = "Europe/Berlin"
container = "div.textwidget"                        # required
```

Showtimes are read from `datetime`/`data-start`/`data-date` attributes when
present, otherwise from element text parsed with the configured formats.
Dates without a year ("17.11.") resolve to the next upcoming occurrence when
`yearless_dates = true`. Screenings without a parseable date are skipped, and one broken source never
aborts a build.

Currently configured: [Off Broadway](https://www.off-broadway.de/programm),
[Filmhaus Köln](https://filmhaus-koeln.de/kalender),
[Filmpalette Köln](http://www.filmpalette-koeln.de/spielplan.html),
[ODEON Lichtspieltheater Köln](https://www.odeon-koeln.de) (via the Kinoheld
GraphQL API), [Lichtspiele Kalk](https://www.lichtspiele-kalk.de/programm/),
[Metropolis](https://metropolis-koeln.de/programm),
[Traumathek](https://www.traumathek.de/ic/page/806/veranstaltungen-aktuell.html),
[Filmforum NRW](https://filmforumnrw.de/Programm),
[Filmclub 813](https://filmclub-813.de/der-filmclub/),
[Weißhaus Kino](https://www.weisshaus-kino.de/programm) and
[Cinenova](https://www.cinenova.de/#kinoprogramm) (via the Kinoheld GraphQL
API, like ODEON).
