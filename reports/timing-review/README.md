# Signal & Delay · How much timing error can the signal take?

[Open the interactive figure](index.html) · [Read the four-page review](timing-review.pdf) · [Scientific audit](audit.md) · [Independent replication](replication.md)

**The association repeated, but the books and clocks limit its interpretation.** The original same-contract comparison is positive on each of 37 observed dates. The wider autumn response survives every tested pair of constant quote shifts. The sign of the autumn hit excess across all recorded shocks depends on unobservable outcomes. No absolute physical lead is identified.

This exploratory supplement reviews the December 19 version of the IE 421 study. The August record uses PMData and Binance. The October 17–November 8 record uses one server for both arrivals. The two clocks do not observe the same thing. Data were already inspected before the [two new tests](protocol.md). [Follow-ups](followup.md) show what was added after scoring. The original December 10 baseline remains separate.

## Try this in the oral defense

1. In **Missing quotes**, set the quote shift to zero and choose **Worst case**. The observed autumn excess is +32.49 percentage points. The full recorded sample admits −3.56 points if every unresolved outcome works against the signal. The point estimate reaches zero if no unknown shock hits and 87.43% of all unresolved controls hit.
2. Select **Halfway**, then add 100 ms to Polymarket stamps. The estimate is +4.13 points. Change **Hours** to **Days**. The 95% lower bound changes from +0.87 to −0.45 points. Dependence across hours matters. The selected severity is a hypothetical assumption about missing outcomes, unrelated to how many quotes went missing.
3. In **Width**, move the common shift to +300 ms. Autumn still takes 294 and 357 ms longer than the earlier and later August samples to cover the middle half of the average response. Those are the smallest gaps even allowing different constant shifts for each period. The magnitudes move with the clocks.
4. Keep the limitation visible. Only 8,952 of 12,642 autumn shocks start with a valid prior quote and at least one eligible control. On those, adverse follow-up still leaves +32.39 points. This check is conditional and was chosen after the original result.

## Evidence and definitions

| Question | Method | Data |
|---|---|---|
| How much missing data could reverse the hit excess? | [Completion algebra and uncertainty](missing-methods.md) | [Hourly CSV](missing.csv), [hourly JSON](missing.json), [daily JSON](missing-days.json) |
| Does the response remain wider across offsets? | [Recomputed price paths and simultaneous bands](width-methods.md) | [Width CSV](width.csv), [hourly JSON](width.json), [daily JSON](width-days.json), [one-cent spread](spread.json) |
| Which recorded message came first? | [Anchor choice, forecast and alarm audit](audit.md) | [Counts and coefficients](anchor.json) |
| Which claims need narrower wording? | [Replication, falsification and benchmark review](replication.md) | [Numerical transcript](replication.txt) |

The hit excess uses binary outcomes and percentage points. The matched move uses complete sets and cents. For the latter, allowing each set its own adverse shift and checking between the original grid points moves the autumn lower-band threshold from ±60 to ±55 ms by hour and ±50 ms by day. These thresholds answer a different question from a common shift applied to all shocks in the interactive figure.

The [reference snapshot](reference.json) freezes the relevant fields from eight evidence files and their original SHA-256 hashes. This separates checks of the December 19 version from later revisions of the main paper. It includes derived counts and timing gaps only, with no raw order books. The scoring scripts verify reference results as they run. The focused tests check timing labels and the output tables.

## Reproduce from the project root

Use the original repository with its trusted modules and existing local data. The offline figure includes all values needed for reading. It requires no server. The review package contains no raw market files. References to the original paper, board and analysis modules in the technical notes resolve in the full project. No new recording, web download or credentials are needed to rescore the local data.

Required inputs are the August event and control tables, raw August ZIP and Parquet files, cached BTC windows, reconstructed books, scored challenge files, October–November recorder and event caches, and the packaged reference.json snapshot. Specifically, retain data/local/btc-lead-lag, data/local/speed-bump/raw, data/local/signal-lab/{archive,challenge,recorder,recorder-events} and reports/btc-lead-lag. The scoring programs read these sources and write only the review outputs. Use a separate copy if you need to compare revisions.

Run in Bash or Zsh. The driver uses Python isolated mode and adds the trusted project root explicitly.

~~~sh
export MPLCONFIGDIR="$PWD/data/local/timing-review/width-mpl"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$MPLCONFIGDIR" reports/timing-review
run_timing_review_module() {
  .venv/bin/python -I -B -c 'import sys,runpy; sys.path.insert(0,"."); runpy.run_module("tools.timing_review."+sys.argv[1],run_name="__main__")' "$1"
}
(
  set -e
  for name in missing challenge_missing width width_days spread anchor_audit; do
    run_timing_review_module "$name"
  done
  .venv/bin/python -I -B tools/timing_review/independent.py > reports/timing-review/replication.txt
  .venv/bin/python -I -B tools/timing_review/reader.py
  .venv/bin/python -I -B -c 'import sys,unittest; sys.path.insert(0,"."); unittest.main(module=None, argv=["unittest","discover","-s","tests","-p","test_review*.py"])'
)
~~~

The command above runs the 21 tests included in this supplement. For the full repository suite, remove the two arguments `"-p","test_review*.py"`.

For the printable review, use a Python interpreter with ReportLab 4.4.10 or a compatible installation. The script uses Matplotlib’s DejaVu fonts from the project environment. The paper is a typeset review with fixed explanatory text. Review the narrative and its test assertions if any data or definitions change.

~~~sh
python3 -I -B tools/timing_review/print_review.py
.venv/bin/python -I -B tools/timing_review/package.py
~~~

The numerical environment here used Python 3.11 and the project virtual environment. ReportLab was supplied separately for the PDF and four typesetting tests. The replication script reuses source data and cached event identification. It independently recalculates reported statistics and does not constitute a second raw capture. The hours and days are finite historical samples. The uncertainty bands cannot cover unknown clock drift, changes to timing conventions or unsampled periods.

## Data and attribution

- [PMData five-minute BTC order books](https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data), revision f846bf0a, August 8–21, 2026. CC BY 4.0. Book reconstruction and aggregation in the original project. This review changes analysis windows and scoring assumptions.
- [Binance public archive](https://github.com/binance/binance-public-data#spot) for August trades. [Fahri-5](https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw), revision 1b133075, provides the autumn recording, recorded as CC0 in the study manifest.
- [Polymarket rule changes](https://docs.polymarket.com/changelog/predictions) supply event dates. [RFC 7679 §3.7](https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7) describes one-way timing uncertainties.
- Codex and Claude Code assisted with implementation, review and checks. The numerical audit and alternative specifications are exploratory.
