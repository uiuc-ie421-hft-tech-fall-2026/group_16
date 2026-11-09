# Contributing

## Development setup

Use Python 3.11 or newer and the repository dependency file:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export MPLCONFIGDIR=/tmp/hft-matplotlib-cache XDG_CACHE_HOME=/tmp/hft-cache
mkdir -p "$MPLCONFIGDIR" "$XDG_CACHE_HOME"
python -m unittest discover -s tests -v
```

## Project conventions

- Keep public-data collection read-only. Trading and wallet credentials are
  outside this repository's current scope.
- Put reusable research utilities in `tools/` and offline tests in `tests/`.
- Put narrative findings and small reviewable evidence in `reports/`.
- Put raw downloads, captures, model batches, and generated runs in
  `data/local/` or another ignored output directory.
- Preserve exact timestamps, identifiers, fee assumptions, and data provenance
  in empirical reports. State the limits of bounded samples.
- Treat LLM relation output as an untrusted proposal until independent audits
  and programmatic evidence checks pass.

## Before committing

```bash
python -m unittest discover -s tests -v
git diff --check
git status --short
```

Documentation links are checked by the offline test suite. Commands in a report
should run from the repository root unless the report says otherwise. Avoid links
to ignored local results because they will be broken in a fresh clone.
