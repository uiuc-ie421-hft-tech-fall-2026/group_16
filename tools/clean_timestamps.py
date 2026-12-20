#!/usr/bin/env python3
"""Entry point for tools/timebase: fit the clock-and-delay model and write cleaned cross-venue timestamps.

Runs under `python -I`, which keeps the data folders off the import path, by adding only the repository root.
See tools/timebase/cli.py for the subcommands.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.timebase.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
