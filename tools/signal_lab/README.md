# Reproduce Signal & Delay

Read the [paper](../../reports/btc-lead-lag/signal-and-delay.pdf) or [Markdown](../../reports/btc-lead-lag/signal-and-delay.md). To explore offline, open [index.html](../../reports/timing-review/edition/index.html) in a browser with JavaScript enabled. Keep the entire edition directory together. For `reports/timing-review/edition/Signal-and-Delay.zip`, extract the entire archive and open `Signal and Delay/index.html`. Reading requires no server, Python, credentials or raw data.

## Scope and setup

The complete December 10 study is archived locally. Preserve [analysis-plan.md](../../reports/btc-lead-lag/analysis-plan.md) and the baseline outputs below. The [extension design](../../reports/btc-lead-lag/extension-design.md) and [dated challenge plan](../../reports/btc-lead-lag/challenge-plan.md) distinguish the original tests from follow-ups developed after inspecting the data.

Use the trusted repository root for **every command**, including the shell function below. Python 3.11+ and the packages in [requirements.txt](../../requirements.txt) are needed for a full rebuild. For exact analysis versions see `environment` in the [reference manifest](../../reports/btc-lead-lag/evidence/provenance.json). The recorded analysis used Python 3.11.13. To set up offline, create `.venv` with `python3.11 -I -m venv .venv`, set `WHEELHOUSE` to a directory of compatible wheels and run `.venv/bin/python -I -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt`.

Run this setup once in Bash or Zsh. Isolated mode ignores Python environment overrides. The helper adds the repository root explicitly so modules can import each other without running Python inside an archive directory.

```sh
scratch=data/local/signal-lab
baseline=data/local/btc-lead-lag
study=reports/btc-lead-lag
run_ie421_module() {
  "${IE421_PYTHON:-.venv/bin/python}" -I -B -c '
import importlib, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
sys.argv = sys.argv[1:]
importlib.import_module("tools." + sys.argv[0]).main()
' "$@"
}
```

## Frozen inputs for an offline rebuild

Keep these local inputs with the project. Git ignores them.

| Location | Required contents |
| --- | --- |
| `data/local/speed-bump/raw/` | August 8–21, 2026. Three manifests, PMData release `f846bf0a142e3697b463b28f327542d315ea0d7f`, Binance spot and USD-M aggregate trades with checksum sidecars. Both Binance series need all 14 days for the prior-move checks. |
| `data/local/recorder-oct2026/` | October 17 to November 8, 2026. Binance trades and Polymarket messages logged by one server, from a public CC0 dataset pinned to one revision. Download once with `run_ie421_module signal_lab.recorder_fetch`. |
| `$study/`, `$study/replication-aug08-13/` and `$study/perp/` | Each needs `events.csv.gz`, `placebo.csv.gz` and `analysis/rigor-summary.json`. Also keep `$study/analysis/hy-summary.json`. |
| `reports/timing-review/` | `reference.json`, which the missing-outcome map is checked against. |

## Rebuild windows and perform an independent raw check

For a full rerun work in a separate copy. The commands replace derived evidence, the extension paper and the reader payload. Keep a reference manifest outside the regenerated evidence folder.

Run in the order below, everything takes about an hour and a half on a 12-core laptop with 18 GB of memory. Most of that is the five `lead_lag` runs, `timebase.pmdata` and `archive`. These groups do not depend on each other, so running them in separate terminals brings the total to about 35 minutes:

- the `lead_lag` runs, which also accept `--workers 5`
- the `timebase` steps and `print_pairs`
- `archive`, then `challenge`
- `recorder`, then `recorder_events`, `recorder_monitor` and `recorder_book`

The remaining steps need those results, and `provenance` must come last. The final presentation is built from the retained evidence. Compare the results to the supplied manifest.

```sh
mkdir -p "$scratch" "$baseline"
cp "$study/evidence/provenance.json" "$scratch/reference.json"
```

Only if `$baseline/windows-*.npz` files are missing, regenerate the three inputs in scratch. Explicit `--out` paths protect frozen CSVs. The copy leaves existing windows alone.

```sh
(
  set -e
  first="$scratch/window-build"
  run_ie421_module speed_bump.lead_lag --first 2026-08-08 --last 2026-08-13 --work "$first" --out "$first/replication"
  run_ie421_module speed_bump.lead_lag --first 2026-08-14 --last 2026-08-21 --work "$first" --out "$first/main"
  run_ie421_module speed_bump.lead_lag --first 2026-08-14 --last 2026-08-21 --venue um --work "$first" --out "$first/perp"
  for file in "$first"/windows-*.npz; do
    [ -f "$baseline/${file##*/}" ] || cp "$file" "$baseline/"
  done
)
```

Independently rerun both spot samples from raw data into `raw-check/`. Copying windows there would invalidate the check. If the originals were missing, comparing two fresh runs tests repeatability. The archived CSVs and original manifest provide the historical comparison.

```sh
(
  set -e
  check="$scratch/raw-check"
  run_ie421_module speed_bump.lead_lag --first 2026-08-14 --last 2026-08-21 --work "$check" --out "$check/main"
  run_ie421_module speed_bump.lead_lag --first 2026-08-08 --last 2026-08-13 --work "$check" --out "$check/replication"
)
```

## Regenerate evidence in dependency order

Stop on a failed block. These steps use local files, except `recorder_book`, which reads about 40 MB from the pinned public source. Allow for large reads and working files under `$scratch`.

```sh
(
  set -e
  run_ie421_module timebase.pmdata
  run_ie421_module timebase.pmdata_checks edges
  run_ie421_module timebase.pmdata_checks trade-gap
  sides=reports/timebase/pmdata-aug2026/fill-pairing.json
  if [ -e "$sides" ]; then
    trial=$(mktemp -d "$scratch/pair-check.XXXXXX")
    run_ie421_module timebase.pmdata_pairing --raw data/local/speed-bump/raw --out "$trial/fill-pairing.json"
    cmp "$trial/fill-pairing.json" "$sides"
  else
    run_ie421_module timebase.pmdata_pairing --raw data/local/speed-bump/raw --out "$sides"
  fi
  run_ie421_module signal_lab.print_pairs
  run_ie421_module signal_lab.archive --workers 3
  run_ie421_module signal_lab.challenge --workers 2
  for name in stress bounds injection recovery rotation followup paired regimes episodes lifetime calibration step_guard depth settlement; do
    run_ie421_module "signal_lab.$name"
  done
  for name in recorder recorder_events recorder_study delay_levels stamp_order recorder_monitor recorder_book review travel; do
    run_ie421_module "signal_lab.$name"
  done
  for name in missing challenge_missing; do
    .venv/bin/python -I -B -c 'import runpy, sys; sys.path.insert(0, "."); runpy.run_module("tools.timing_review." + sys.argv[1], run_name="__main__")' "$name"
  done
  run_ie421_module signal_lab.provenance --check-rebuild
)
```

- `recorder` builds the autumn price tapes and `recorder_events` scores them with the August rules on both clocks. `recorder_study`, `delay_levels`, `stamp_order` and `recorder_monitor` read those two and write the autumn results.
- `recorder_book` rebuilds selected full books to check the best prices, counts nearly empty hours, and measures the gap between a trade report and the quote change it caused. `print_pairs` runs the same gap test on four August days. Both search in either order.
- `review` holds the checks made after the [scientific review](../../reports/timing-review/audit.md): worst cases for shocks with a quote just before, the matched move by day and with Bitcoin still, the first trade that completes each move, and response lengths with a wrong clock. It stops if its matched move differs from `stress.json` or `recorder.json`.
- `travel` compares response times with the time light needs from Tokyo to London. Polymarket's documentation names London for its servers, and a public timing test points to Tokyo for Binance. It must return the December 10 paper's August counts before it scores autumn.
- `timing_review.missing` and `challenge_missing` write the missing-outcome map in `reports/timing-review/`. The manifest hashes both JSON files and the reader stops if they differ from the autumn result. Rerun `provenance` after changing them.
- Where each matched set takes its worst shift, `stress`, `bounds`, `episodes` and `recorder_study` try every possible shift inside the limit. Limits are still reported in 5 ms steps.
- `pmdata` rebuilds `data/local/timebase/pmdata-aug2026/minutes.csv`. Its summary and the pairing and gap checks go to `reports/timebase/pmdata-aug2026/`. `episodes` reads the minutes, summary, second-level edges and `stress.json`. `print_pairs` checks trade matching against `trade-gap.json`.
- `archive` reconstructs 4,032 books. `challenge` scores 22 day/sample files and writes the 2,268-row specification grid. Reuse unchanged caches with `run_ie421_module signal_lab.challenge --summarize-only`. After interruption, rescore missing dates with e.g. `run_ie421_module signal_lab.challenge --score-only --days 2026-08-14` before summarizing. `paired` checks `followup` with equal weight per shock. `lifetime` splits the four checks and the matched move at each contract's last minute, and stops if its pooled rows differ from `challenge.json` or `stress.json`.
- `calibration` simulates five seeds per delay level and compares each fast-path assumption with a known correction. The 1 µs tolerance is applied after subtracting integer nanosecond times.
- `provenance --check-rebuild` checks archive hashes, records analysis code, timebase and evidence fingerprints and compares both spot samples array by array, plus four decompressed CSV streams. It does not independently rebuild the perpetual sample. Omitting the flag drops this verification from the new manifest.

Compare the original and regenerated manifests before accepting a rerun. Investigate changes in the sections printed below, especially the archive, baseline and evidence hashes.

```sh
.venv/bin/python -I -B -c '
import json, sys
from pathlib import Path
a, b = [json.loads(Path(p).read_text()) for p in sys.argv[1:]]
print("Changed sections", sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)))
' "$scratch/reference.json" "$study/evidence/provenance.json"
```

## Verify, typeset and package

To rebuild only the paper and reader from existing evidence, start here after setup. Keep the original HTML, CSS, JavaScript and icon in `reports/timing-review/edition/`. The build verifies hashes and cross-table counts, updates `evidence.js`, copies the PDF and packages the reader. The tests come last because one of them checks the links to the finished files.

```sh
(
  set -e
  if ! .venv/bin/python -I -B -c 'import reportlab' 2>/dev/null; then
    IE421_PYTHON="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
  fi
  run_ie421_module signal_lab.report
  unset IE421_PYTHON
  run_ie421_module signal_lab.build --include-pdf --zip
  .venv/bin/python -I -B -c '
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
unittest.main(module=None, argv=["unittest", "discover", "-s", "tests"])
'
)
```

The report checks evidence hashes and page overflow, then writes `signal-and-delay.md` and `signal-and-delay.pdf`. This laptop's analysis environment lacks ReportLab. The fallback above uses a separate interpreter with ReportLab 4.4.10 for the report only. Elsewhere, install the declared dependencies in `.venv`. Fonts come from Matplotlib or `report --fonts DIRECTORY` containing DejaVu Sans regular, bold and mono faces.

## Working with the submitted code

The dashboard, sample book data, sensitivity explorer, Three.js renderer, controls and both PDFs are bundled locally. The site source lives in `reports/timing-review/edition/`. The builder refreshes generated data and checksums in place. The 3D view reads the replay data and falls back to a canvas projection when WebGL is unavailable.

To regenerate the sensitivity tables and typeset the four-page review after obtaining the raw caches, follow [the supplement instructions](../../reports/timing-review/README.md), then refresh provenance, regenerate the main paper, and build the dashboard. For the submitted evidence alone, the [shorter procedure](../../README.md) needs no raw caches. Source fingerprints cover the final Python modules in the four analysis packages. Archived experiments have separate manifests.
