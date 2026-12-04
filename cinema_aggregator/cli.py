"""Command line interface: `cinema-aggregator build`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .films import enrich_screenings
from .sources import ConfigError, load_config
from .scrapers import scrape_all
from .site import build_site

DEFAULT_CONFIG = Path("sources.toml")
DEFAULT_OUT = Path("site")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cinema-aggregator",
        description="Scrape cinema websites and build a static what's-on site.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="scrape all sources and render the static site")
    build.add_argument(
        "-c", "--config", type=Path, default=DEFAULT_CONFIG, help="TOML config file"
    )
    build.add_argument(
        "-o", "--out", type=Path, default=DEFAULT_OUT, help="output directory"
    )
    build.add_argument(
        "--demo",
        action="store_true",
        help="build from bundled fixture HTML instead of scraping live sites",
    )
    build.add_argument(
        "--report",
        type=Path,
        default=None,
        help="write a JSON report with per-source scrape results to this path",
    )
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # cinema column headers link to each source's homepage (website field),
    # falling back to the scrape URL
    cinema_urls = {
        source.name: (source.website or source.url) for source in config.sources
    }

    if args.demo:
        from .demo import demo_screenings

        screenings = demo_screenings(config)
        # demo builds are offline by contract: cache-only, never a TMDb lookup
        screenings = enrich_screenings(screenings, allow_network=False)
        print(f"demo mode: rendering {len(screenings)} fixture screenings")
        stats: dict = {}
    else:
        stats = {}
        screenings = scrape_all(config, stats=stats)
        print(f"scraped {len(screenings)} screenings from {len(config.sources)} source(s)")
        screenings = enrich_screenings(screenings)

    if args.report:
        import json

        report = {"sources": stats, "total": len(screenings)}
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"report written to {args.report}")

    out = build_site(screenings, args.out, cinema_urls=cinema_urls)
    print(f"site written to {out}/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
