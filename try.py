"""Compatibility wrapper for :mod:`orderbook_snapshot`.

Use ``python orderbook_snapshot.py`` for the descriptive public entry point.
"""

from orderbook_snapshot import main


if __name__ == "__main__":
    raise SystemExit(main())
