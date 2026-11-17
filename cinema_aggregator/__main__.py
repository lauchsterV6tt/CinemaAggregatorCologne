"""Enable `python -m cinema_aggregator` next to `-m cinema_aggregator.cli`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
