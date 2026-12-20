# Signal & Delay

**IE 421 · High-Frequency Trading Technology · Fall 2026 · Group 16**

Shuming Zhao · Haohan Li · Sisi Chen · Chaozhi Geng

University of Illinois Urbana-Champaign

[Open the dashboard](reports/timing-review/edition/index.html) · [Read the 19-page report](reports/btc-lead-lag/signal-and-delay.pdf) · [Presentation guide](reports/btc-lead-lag/defense.md) · [Four-page scientific review](reports/timing-review/timing-review.pdf)

## What survives clock uncertainty?

Polymarket’s five-minute Bitcoin quotes moved farther in the direction of a Binance price shock than at comparison times in the same contract. The average difference was positive on all 37 observed dates. The measured order can flip when the clock assumption changes. Earlier movement and reverse-direction tests also limit what we can say about which market moved first.

The study uses August 8–21 and October 17–November 8, 2026. August combines PMData order books with Binance trades. A public autumn recording supplies both feeds on one arrival clock. A date with observations may contain gaps.

## Explore the study

Extract the entire repository and open **index.html** in a browser with JavaScript enabled. Everything needed for the dashboard is local. The compact dashboard ZIP is also self-contained. Open its own index.html after extraction. Links on a repository hosting page may display HTML source.

| View | What to try |
| --- | --- |
| [Replay](reports/timing-review/edition/index.html#replay) | Choose Audited drop, then Event zoom. Shift Polymarket stamps by −100 ms. The same quote moves from +72 to −28 ms. |
| [Delay change](reports/timing-review/edition/index.html#delay) | Compare the observed autumn response with the range implied by August, then vary the clock tolerance. |
| [Clock audit](reports/timing-review/edition/index.html#clocks) | Switch from Clocks agree to 30 ms slow. Compare the filled dots with the fixed arrival rings. |
| [Noise tests](reports/timing-review/edition/index.html#stress) | Choose autumn with a separate adverse shift per matched set. The hourly band first includes zero at ±55 ms. The estimate itself reaches zero at ±65 ms. |
| [Controls](reports/timing-review/edition/index.html#checks) | Test the earlier and reverse windows and the recovery of a planted response. |
| [Research](reports/timing-review/edition/index.html#research) | Inspect daily results, coverage, settlement rules and source tables. |

The [3D order book](reports/timing-review/edition/orderbook-3d.html) uses the same sampled markets as Replay. The [sensitivity explorer](reports/timing-review/edition/sensitivity.html) combines timestamp shifts with assumptions about missing quotes. The site includes Three.js r128 and OrbitControls under the [MIT license](reports/timing-review/edition/vendor/LICENSE-three.txt).

## Research and implementation

| Track | Evidence | Methods and code |
| --- | --- | --- |
| BTC jumps and quote responses | [Main study](reports/btc-lead-lag/signal-and-delay.md) · [Specification grid](reports/btc-lead-lag/evidence/specifications.csv) | [Study pipeline](tools/signal_lab/README.md) · [August event detector](tools/speed_bump/lead_lag.py) |
| Clock alignment and delivery | [Timestamp audit](reports/btc-lead-lag/timestamp-audit.md) · [August diagnostics](reports/timebase/pmdata-aug2026/README.md) | [Timebase model](tools/timebase/README.md) · [Relative timing alarm](tools/signal_lab/recorder_monitor.py) |
| Sensitivity and replication | [Methods and tables](reports/timing-review/README.md) · [Independent checks](reports/timing-review/replication.md) | [Missing outcomes](tools/timing_review/missing.py) · [Response width](tools/timing_review/width.py) |
| Offline presentation | [Reader assets](reports/timing-review/edition/) | [Build and validation](tools/signal_lab/build.py) · [Paper generator](tools/signal_lab/report.py) |

## Reproduce from the included evidence

Use Python 3.11+ in a virtual environment at the repository root. These commands re-typeset the report, verify the evidence, assemble the offline reader and run the tests. The first dependency installation needs a package source.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m tools.signal_lab.report
python -m tools.signal_lab.build --zip
python -m unittest discover -s tests
```

The build writes `reports/timing-review/edition/Signal-and-Delay.zip`. The [input manifest](reports/btc-lead-lag/evidence/provenance.json) records the checksums and verified comparisons. The [full reconstruction guide](tools/signal_lab/README.md) describes the pinned upstream files and large local caches needed to start from raw observations. They are excluded from submission. Code and analysis assistance are disclosed on the last page of the report.
