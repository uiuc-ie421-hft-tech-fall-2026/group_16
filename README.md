# Signal & Delay

IE 421 final project · December 20, 2026

**What survives clock uncertainty? Measuring the limits of high-frequency price discovery across asynchronous markets.**

Bitcoin price shocks exhibit a reproducible association with prediction-market repricing across 37 observed days. We quantify how that association, the measured response and event ordering depend on clock uncertainty, the semantics of timestamped messages and missing quotes.

## Final edition

- [Download the complete offline edition](reports/timing-review/edition/Signal-and-Delay.zip). Extract the entire archive and open `Signal and Delay/index.html` in a browser with JavaScript enabled.
- [Research paper (20 pages)](reports/timing-review/edition/signal-and-delay.pdf) · [Markdown](reports/timing-review/edition/signal-and-delay.md)
- [Interactive reader](reports/timing-review/edition/index.html) · [Sensitivity experiments](reports/timing-review/edition/sensitivity.html)
- [Presentation guide](reports/timing-review/edition/defense.md)
- [Scientific supplement (4 pages)](reports/timing-review/edition/timing-review.pdf) · [Technical methods and audit](reports/timing-review/README.md)

## Reproducibility

The [rebuild instructions](tools/signal_lab/README.md) describe the pinned August 8–21 and October 17–November 8 data sources and the analysis commands. The [clock model](tools/timebase/README.md), [research evidence](reports/btc-lead-lag/evidence/provenance.json), [specification grid](reports/btc-lead-lag/evidence/specifications.csv) and [supplement](reports/timing-review/README.md) support the final edition. The final package has its own [SHA-256 manifest](reports/timing-review/edition/SHA256SUMS.txt).

The `tools/` and `tests/` directories contain the analysis implementation and offline validation suite. `reports/btc-lead-lag/` contains the underlying build inputs and frozen August reference measurements, including the historical methodology in `paper.md`. The final edition above incorporates the December 20 presentation revisions. Raw recordings and local generated data belong in the ignored `data/local/` directory.

To run the included tests with Python 3.11 or newer:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```
