"""Audit the recorded-feed forecast, monitor denominators and the choice of BTC print.

Run from the project root, using the command in reports/timing-review/audit.md.
Reads local, frozen tapes. No raw download or model selection.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

import numpy as np

from tools.signal_lab import recorder, recorder_events, recorder_forecast as forecast
from tools.signal_lab.challenge import INF, Z



def read(name):
    return json.loads(Path("reports/timing-review/reference.json").read_text())[name]


def pairs(day, rec):
    """Return paired observations, without changing the detector or the chosen quote.

    For decision grid g the reference is the last BTC price as of g - 100 ms.
    Keep the final print as of g, and find the first in (g - 100 ms, g] reaching
    the same threshold against that reference. Ties use the tape's stable order.
    """
    with np.load(recorder_events.WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
        mask = (z["meta"][:, 2] == 0) & (z["lag"][:, Z] < INF)
        grid, sign = z["meta"][mask, :2].T
        quote = grid + z["lag"][mask, Z]
        start = z["contract"][mask]
    order = np.argsort(rec.arrays["b_v"], kind="stable")
    t, received, price = (rec.arrays["b_" + k][order] for k in ("v", "r", "p"))
    end = np.searchsorted(t, grid, "right") - 1
    base = np.searchsorted(t, grid - 100_000, "right") - 1
    if (base < 0).any() or (end <= base).any() or (quote < grid).any() or (quote > grid + 1_000_000).any():
        raise ValueError(f"Invalid event window in {day}")
    first = np.empty_like(end)
    for i, (a, b, s) in enumerate(zip(base, end, sign, strict=True)):
        bps = 10_000 * np.log(price[a + 1:b + 1] / price[a]) * s
        if bps[-1] < 1.5:
            raise ValueError(f"BTC threshold not reached in {day} at {grid[i]}")
        first[i] = a + 1 + int(np.argmax(bps >= 1.5))

    seen = np.empty_like(end)
    lookup = {int(m.start): i for i, m in enumerate(rec.markets)}
    for slot in np.unique(start):
        v, r, _, _ = rec.rows(lookup[slot])
        ix = np.flatnonzero(start == slot)
        sort = np.argsort(v, kind="stable")
        stamps = v[sort]
        key = (quote[ix] - slot) // 1000
        pos = np.searchsorted(stamps, key, "right") - 1
        if (pos < 0).any() or not np.array_equal(stamps[pos], key):
            raise ValueError(f"Missing quote in {day} at {slot}")
        seen[ix] = slot + 1000 * r[sort[pos]].astype(np.int64)

    return np.column_stack((grid, quote - t[end], seen - received[end], seen - received[first],
                            grid - t[end], t[first] < t[end], first < end))


def pair_counts(rows, evidence):
    grid, stamp, arrival, alternate, age, prior_ms, prior_row = rows.T
    reference = np.asarray(evidence["points_ms"])
    if not np.array_equal(rows[:, 1:3], reference * 1000):
        raise ValueError("Reconstructed pair gaps differ from the published points")
    primary = arrival < 0
    other = alternate < 0
    # Paired bootstrap over occupied UTC hours. Same indices for both definitions.
    _, h = np.unique(grid // 3_600_000_000, return_inverse=True)
    totals = np.column_stack([np.bincount(h), np.bincount(h, primary), np.bincount(h, other)])
    m = len(totals)
    index = np.random.default_rng(421).integers(m, size=(2000, m))
    denom, a, b = totals[index].sum(axis=1).T
    return {
        "selection": "Recorded venue-clock shocks with an aligned quote within 1 s of the 50 ms grid point",
        "contrast": "Fixed grid, sign, quote and inclusion. Compare final as-of-grid BTC trade with first qualifying print relative to the frozen 100 ms lookback price.",
        "n": len(rows), "prior_crossing_print": int(prior_row.sum()),
        "prior_crossing_millisecond": int(prior_ms.sum()),
        "last_trade_age_ms_median_max": [float(np.median(age) / 1000), int(age.max() // 1000)],
        "stamp_gap_over_1000_ms": int((stamp > 1_000_000).sum()),
        "arrival_ties": int((arrival == 0).sum()),
        "outside_plot": int(((stamp > 1_000_000) | (arrival < -250_000) | (arrival > 1_000_000)).sum()),
        "quote_first_last_print": int(primary.sum()), "quote_first_first_qualifying": int(other.sum()),
        "quote_first_last_pct": float(primary.mean() * 100),
        "quote_first_first_qualifying_pct": float(other.mean() * 100),
        "reversals_lost": int((primary & ~other).sum()), "reversals_gained": int((other & ~primary).sum()),
        "change_pp": float(100 * (other.mean() - primary.mean())),
        "change_pp_interval": np.percentile(100 * (b - a) / denom, [2.5, 97.5]).tolist(),
        "interval": "Exploratory paired percentile interval, 2000 draws of occupied UTC hours with seed 421",
    }


def ridge_fit(gram, k):
    """Direct unstandardized solve. Penalize slopes by their centered cross products."""
    penalty = np.maximum(0, np.diag(gram)[:k] - gram[0, :k]**2 / gram[0, 0])
    penalty[0] = 0
    return np.linalg.solve(gram[:k, :k] + 0.01 * np.diag(penalty), gram[:k, -1])


def forecast_day(rec, prior):
    """Reuse original feature construction, independently fit both zero-shift models."""
    bt, bp = rec.bitcoin("arrival")
    counts = Counter()
    stats, models = None, None
    loss = np.zeros((2, 3))
    for i, m in enumerate(rec.markets):
        q = forecast.received(rec, i)
        if not q.shape[1]:
            continue
        at, own, slope, y, _, info = forecast.contract_grid(q, m.start)
        counts.update(info)
        if np.any(at + 250_000 >= m.end):
            raise ValueError("Forecast crosses contract boundary")
        btc = forecast.btc_features(bt, bp, at, 0, slope)[0]
        x = np.column_stack((np.ones(len(y)), own, btc))
        z = np.column_stack((x, y))
        if stats is None:
            stats = np.zeros((z.shape[1], z.shape[1]))
            if prior is not None:
                models = [ridge_fit(prior, k) for k in (1 + own.shape[1], x.shape[1])]
        stats += z.T @ z
        if models is not None:
            predictions = [np.zeros(len(y)), *(x[:, :len(coef)] @ coef for coef in models)]
            error = np.abs(np.array(predictions) - y)
            loss[0] += (error**2).sum(1)
            loss[1] += error.sum(1)
    return stats, counts, loss


def scores(losses, counts, source):
    losses = np.stack(losses)
    means = losses.sum(0) / counts["labels"]
    daily_gain = 100 * (1 - losses[:, :, 2] / losses[:, :, 1])
    if counts["labels"] != source["forecasts"] or counts["grid"] != source["grid"]:
        raise ValueError("Forecast sample changed")
    result = dict(counts)
    result["dropped_after_decision"] = counts["valid_at_decision"] - counts["labels"]
    for i, name in enumerate(("squared", "absolute")):
        src = source[name]
        avg = src["mean_loss"]
        ref = [avg["no_change"], avg["quotes"], avg["with_bitcoin"][source["shifts_ms"].index(0)]]
        np.testing.assert_allclose(means[i], ref, rtol=0, atol=0.00000051)
        np.testing.assert_allclose(daily_gain[:, i], src["by_day"], rtol=0, atol=0.00051)
        result[name] = {
            "means_no_change_quotes_plus_btc": means[i].tolist(),
            "gain_pct_vs_quotes": float(100 * (1 - means[i, 2] / means[i, 1])),
            "days_better": int((daily_gain[:, i] > 0).sum()),
        }
    return result


def monitor_counts(evidence):
    """Reconcile the stored block-level results, without regenerating the injections."""
    full = [row for row in evidence["rows"] if row["complete"]]
    design = evidence["planted_step"]
    start, end = design["onset_min"], design["onset_min"] + design["within_min"]
    quiet = [r for r in full if r["first"] is None or r["first"] > end]
    caught = [sum(r["step_first"][i] is not None and start < r["step_first"][i] <= end for r in quiet)
              for i in range(len(design["ms"]))]
    warned = sum(r["first"] is not None for r in full)
    if (len(full), warned, len(quiet), caught) != (evidence["complete"], evidence["warned"], design["blocks"], design["caught"]):
        raise ValueError("Monitor summaries differ from block-level results")
    return {
        "complete": len(full), "warned": warned, "quiet_all_block": len(full) - warned,
        "first_warning_in_test_window": sum(r["first"] is not None and start < r["first"] <= end for r in full),
        "no_warning_through_window": len(quiet), "warn_later": sum(r["first"] is not None for r in quiet),
        "steps_ms": design["ms"], "caught": caught,
    }


def main():
    counts, gram, rows, losses = Counter(), None, [], []
    source = read("recorder-forecast")
    for day in recorder.DAYS:
        rec = recorder.Recording.load(day)
        rows.append(pairs(day, rec))
        score = day >= "2026-10-24"
        stats, daily, loss = forecast_day(rec, gram if score else None)
        if score:
            counts.update(daily)
            losses.append(loss)
        gram = stats if gram is None else gram + stats
        del rec
    result = {
        "schema": "timing-review-anchor-v1",
        "pairs": pair_counts(np.concatenate(rows), read("order")["pairs"]),
        "forecast": scores(losses, counts, source),
        "monitor": monitor_counts(read("recorder-monitor")),
    }
    path = Path("reports/timing-review/anchor.json")
    path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(path)


if __name__ == "__main__":
    main()
