# Order-book Parquet analysis

This tool audits flattened L2 order-book captures, reconstructs one exact-decimal
book per token, compares ordering and size semantics, measures cadence and data
quality, and writes a compact JSON summary, Markdown audit, and charts.

From the repository root:

```bash
source .venv/bin/activate
export MPLCONFIGDIR=/tmp/hft-matplotlib-cache XDG_CACHE_HOME=/tmp/hft-cache
mkdir -p "$MPLCONFIGDIR" "$XDG_CACHE_HOME"
python tools/orderbook-analysis/analyze.py \
  --input data/local/book_events.parquet \
  --output reports/orderbook-analysis
python -m unittest tests.test_orderbook_analysis -v
```

Repeat `--input` or use a quoted glob to analyze more than one Parquet file. Raw
files are read only. The primary reconstruction preserves file order; the JSON
report also compares per-token sequence, source timestamp, and local timestamp
ordering. State becomes uncertain at `gap_start` and becomes trusted only after a
subsequent full snapshot.
