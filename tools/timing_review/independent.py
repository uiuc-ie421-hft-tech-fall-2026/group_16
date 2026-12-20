"""Read-only review from the project root. No imports from the original analysis.

Inputs are frozen event windows, labels, the recorder cache, raw August settlement
inputs and the published histogram. Historical comparisons condition on the inputs
listed in replication.md. Run .venv/bin/python -I -B tools/timing_review/independent.py
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path("data/local")
LAB = DATA / "signal-lab"
RAW = DATA / "speed-bump/raw"
REPORT = Path("reports/btc-lead-lag")
FALL = LAB / "recorder-events/venue"
SECOND = 1_000_000
HOUR = 3_600 * SECOND
DAY = HOUR * 24
CONTRACT = 300 * SECOND
INF = 10**15
SAMPLES = ("replication", "main", "autumn")


def published(key):
    return json.loads(Path("reports/timing-review/reference.json").read_text())[key]


def stamp(date):
    return int(np.datetime64(date, "us").astype(np.int64))


def recordings():
    return sorted(FALL.glob("2026-*.npz"))


def windows(sample):
    """Yield timestamp, owner, sign, quiet flag, bounds, recorded midpoint path, tick and hit."""
    if sample == "autumn":
        for path in recordings():
            with np.load(path, allow_pickle=False) as z:
                meta, starts, ticks = z["meta"], z["contract"], z["cell"][:, 4]
                edge = np.r_[0, np.cumsum(z["path_n"])]
                t, p, hits = z["path_t"], z["path_mid"], z["y"][:, 10, 0, 1]
                for i, (ts, sign, kind, owner, _) in enumerate(meta):
                    sl = slice(edge[i], edge[i + 1])
                    yield ts, owner, sign, kind == 2, starts[i], t[sl], p[sl], ticks[i], hits[i]
        return
    main = sample == "main"
    dates = "14_2026-08-21" if main else "08_2026-08-13"
    directory = REPORT if main else REPORT / "replication-aug08-13"
    path = DATA / f"btc-lead-lag/windows-spot-2026-08-{dates}.npz"
    with np.load(path, allow_pickle=False) as z:
        for event, filename in (("shock", "events"), ("placebo", "placebo")):
            cols = ["polymarket_baseline_tick_cents", "response_250ms", f"{event}_us"]
            cols += ["polymarket_shift_ms"] if event == "shock" else ["source_shock_us", "placebo_quiet"]
            rows = pd.read_csv(directory / f"{filename}.csv.gz", usecols=cols)
            if event == "shock":
                rows = rows[rows.polymarket_shift_ms == 0].copy()
                rows["source_shock_us"], rows["placebo_quiet"] = rows.shock_us, False
            rows = rows.sort_values(f"{event}_us")
            ts, sign, start, edge, t, p = (z[f"{event}_{key}"] for key in
                                          ("us", "direction", "market_start", "offsets", "rel_us", "mid_cents"))
            assert np.array_equal(ts, rows[f"{event}_us"])
            for i, row in enumerate(rows.itertuples()):
                sl = slice(edge[i], edge[i + 1])
                hit = -1 if pd.isna(row.response_250ms) else int(row.response_250ms)
                yield (ts[i], row.source_shock_us, sign[i], row.placebo_quiet, start[i],
                       t[sl], p[sl], row.polymarket_baseline_tick_cents, hit)


def label(t, p, sign, tick, remaining):
    """First invalid quote stops the path, unless the hit came first."""
    i = t.searchsorted(0)
    if i == 0 or not np.isfinite(p[i - 1]):
        return -1
    observed = p[i:t.searchsorted(min(250_001, remaining))]
    moved = sign * (observed - p[i - 1]) >= tick - 1e-8
    mark = np.flatnonzero(moved | ~np.isfinite(observed))
    if len(mark):
        return 1 if moved[mark[0]] else -1
    return 0 if remaining > 250_000 else -1


# For a clock shift d, read the original path at -d. With integer-ms quotes,
# between two consecutive integer boundaries the full contrast is constant.
GRID = np.arange(-801, 551) * 1000
ANCHOR = np.arange(600, -601, -1) / 2
LEFT = np.ceil(ANCHOR).astype(int) - 1 + 801
RIGHT = np.floor(ANCHOR).astype(int) + 250 + 801


def scores(sample):
    rows, metadata = [], []
    for ts, owner, sign, quiet, start, t, p, tick, hit in windows(sample):
        remaining = start + CONTRACT - ts
        assert start <= ts < start + CONTRACT
        assert label(t, p, sign, tick, remaining) == hit, (sample, ts)
        ix = -1
        if ts - start >= 801_000 and remaining > 1_050_000 and len(t) and t[0] <= GRID[0]:
            a = t.searchsorted(GRID[0], side="right") - 1
            b = t.searchsorted(1_050_000, side="right")
            if np.isfinite(p[a:b]).all():
                assert (t[a:b] % 1000 == 0).all()
                path = p[t.searchsorted(GRID, side="right") - 1] * sign
                ix = len(rows)
                raw = path[RIGHT] - path[LEFT]
                prior = path[RIGHT - 500] - path[LEFT - 500]
                immediate = path[800] - path[550]  # [-250,0), using -251 as baseline
                rows.append(np.r_[raw - prior, raw[600], immediate])
        metadata.append((ts, owner, sign, quiet, start, hit, ix))
    events = pd.DataFrame(metadata, columns="ts owner sign quiet start hit ix".split()).set_index("ts")
    assert events.index.is_unique
    real = events[events.index == events.owner].sort_index()
    controls = events[events.index != events.owner].sort_index()
    assert np.array_equal(real.loc[controls.owner, ["start", "sign"]], controls[["start", "sign"]])
    assert controls.groupby("owner").size().max() <= 3
    anchors = np.asarray(real.index)
    j = np.searchsorted(anchors, controls.index)
    near = np.minimum(abs(anchors[np.maximum(0, j - 1)] - controls.index),
                      abs(anchors[np.minimum(len(anchors) - 1, j)] - controls.index))
    assert (near >= 5 * SECOND).all()
    print(sample, "events/known/hits, real and controls",
          [(len(x), int((x.hit >= 0).sum()), int((x.hit == 1).sum())) for x in (real, controls)],
          "controls quiet", controls.quiet.sum(), "closer than 5 s", int((near < 5 * SECOND).sum()))
    return real, controls, np.array(rows)


def match(real, controls, scores):
    ids = real.index.get_indexer(controls.owner)
    count = np.bincount(ids, minlength=len(real))
    valid = (count > 0) & (real.ix.to_numpy() >= 0)
    total = np.zeros((len(real), scores.shape[1]))
    np.add.at(total, ids, scores[controls.ix])
    return (np.asarray(real.index)[valid], count[valid],
            scores[real.ix.to_numpy()[valid]] - total[valid] / count[valid, None])


def envelope(x):
    center = x.shape[1] // 2
    return np.minimum.accumulate(np.minimum(x[:, center:], x[:, center::-1]), axis=1)


def band(x, ts, block=HOUR):
    """Recreate the published max-statistic resampling whole occupied hours or days."""
    _, slot, n = np.unique(ts // block, return_inverse=True, return_counts=True)
    sums = np.zeros((len(n), x.shape[1]))
    np.add.at(sums, slot, x)
    picks = np.random.default_rng(421).integers(len(n), size=(2000, len(n)))
    w = np.array([np.bincount(i, minlength=len(n)) for i in picks], dtype=float)
    estimate = x.mean(axis=0)
    delta = (w @ sums) / (w @ n)[:, None] - estimate
    sd = np.std(delta, axis=0, ddof=1)
    multiplier = np.quantile(np.max(abs(delta) / np.maximum(sd, 1e-10), axis=1), .95)
    return np.column_stack((estimate, estimate - sd * multiplier, estimate + sd * multiplier))


def stress(sample, ts, all_shifts):
    published_values = (published("recorder")["venue"]["timing"] if sample == "autumn"
                        else published("stress")[sample]["paired_stress"])
    grid = all_shifts[:, ::10]
    uniform = np.column_stack([grid[:, 60 - i:61 + i].mean(axis=1) for i in range(61)])
    coarse = envelope(grid)
    dense = envelope(all_shifts)[:, ::10]
    original = band(np.c_[grid, uniform, coarse], ts)[-61:]
    assert np.allclose(original, published_values["adverse"], atol=5.01e-7, rtol=0)
    alternate = band(np.c_[grid, uniform, dense], ts)[-61:]
    for name, v in [("published", original), ("all real shifts", alternate)]:
        print(name, "first nonpositive in ms (estimate, lower, upper)",
              [int(np.flatnonzero(col <= 0)[0]) * 5 for col in v.T],
              "worst at 150ms", v[30].round(4))
    r = published_values["breaks"]["adverse"]["no_positive_lower"] // 5 - 1
    print("at published safety radius", r * 5, "dense", alternate[r].round(4))
    print("previous 5 ms radius", (r-1) * 5, "dense", alternate[r-1].round(4))
    # Expand the simultaneous family to include both the old and refined minima.
    joint = band(np.c_[grid, uniform, coarse, dense], ts)[-61:]
    print("simultaneous with original", joint[r].round(4), "prior", joint[r-1].round(4))
    date = band(np.c_[grid, uniform, coarse, dense], ts, DAY)[-61:]
    print("whole dates, joint band", date[0].round(4), "lower first nonpositive at",
          5 * np.flatnonzero(date[:, 1] <= 0)[0], "ms")


def check_panel(sample):
    real, ctrl, y = scores(sample)
    complete = ctrl[ctrl.ix >= 0]
    ts, count, v = match(real, complete, y)
    raw, immediate, cents = v[:, -2], v[:, -1], v[:, 600]
    date = (ts // DAY).astype("datetime64[D]")
    grouped = pd.Series(cents).groupby(date).agg(["mean", "size"])
    assert len(grouped) == {"main": 8, "replication": 6, "autumn": 23}[sample]
    assert (grouped["mean"] > 0).all()
    print("daily means and sets", [(str(d.date()), round(a, 4), b) for d, a, b in grouped.itertuples()])
    leave = [(cents.sum() - n * m) / (len(ts) - n) for _, m, n in grouped.itertuples()]
    print("n, count by controls, matched, raw, immediate, using immediate, equal date, leave-one-out",
          len(ts), np.bincount(count), np.round([cents.mean(), raw.mean(), immediate.mean(),
          (raw - immediate).mean(), grouped["mean"].mean(), min(leave), max(leave)], 5))
    print("adjusted immediate positive days", int((pd.Series(raw - immediate).groupby(date).mean() > 0).sum()))
    left = CONTRACT - ts % CONTRACT - 250_000
    for name, use in [("all three", count == 3), ("last 60s", left < 60 * SECOND),
                      ("last 30s", left < 30 * SECOND), ("earlier than 60s", left >= 60 * SECOND)]:
        print(name, use.sum(), round(cents[use].mean(), 5))
    if sample == "main":
        before = ts < stamp("2026-08-19")
        print("before Aug 19", before.sum(), round(cents[before].mean(), 5),
              "shock share Aug19-21", round((real.index >= stamp("2026-08-19")).mean(), 5))
    qt, _, qy = match(real, complete[complete.quiet], y[:, 600:601])
    daily = pd.Series(qy[:, 0]).groupby(qt // DAY).agg(["mean", "size"])
    print("quiet only", len(qt), round(qy.mean(), 5), "days positive", int((daily["mean"] > 0).sum()), len(daily))
    print("nonpositive quiet days", [(str(np.datetime64(int(d), "D")), round(m, 4), n)
          for d, m, n in daily.itertuples() if m <= 0])
    stress(sample, ts, v[:, :-2])


def settlement():
    """Rebuild the three Binance classifications and compare a fourth local benchmark."""
    markets = pd.read_parquet(RAW / "markets.parquet")
    starts = markets.start_time.to_numpy("datetime64[us]").astype("int64")
    oracle = pd.concat([pd.read_parquet(path, columns=["observationsTimestamp", "receiveMicrosecondTimestamp", "price"])
                        for path in sorted(RAW.glob("chainlink_streams_twap60s-2026-08-*.parquet"))])
    oracle = oracle.sort_values("receiveMicrosecondTimestamp").drop_duplicates("observationsTimestamp")
    oracle = dict(zip(oracle.observationsTimestamp.to_numpy("datetime64[us]").astype("int64"),
                      map(int, oracle.price)))
    outcomes = []
    tail = np.empty((2, 0), dtype=np.int64)
    for archive in sorted(RAW.glob("BTCUSDT-aggTrades-2026-08-*.zip")):
        date = archive.stem[-10:]
        start = stamp(date)
        trades = pd.read_csv(archive, header=None, usecols=[1, 5])
        times = trades[5].to_numpy(dtype="int64")
        prices = np.rint(100 * trades[1].to_numpy()).astype(np.int64)
        order = np.argsort(times, kind="stable")
        t, p = np.c_[tail, np.array([times[order], prices[order]])]
        tail = np.array([t, p])[:, t.searchsorted(start + DAY - 60 * SECOND) - 1:]
        # Integral, in integer cents times microseconds, anchored at the first observed trade.
        area = np.r_[0, np.cumsum(np.diff(t) * p[:-1])]
        for i in np.flatnonzero((starts >= start) & (starts < start + DAY) & markets.winning_outcome.notna()):
            a = starts[i]
            b = a + CONTRACT
            if a - 60 * SECOND <= t[0]:
                continue
            up = int(markets.winning_outcome[i] == "yes")
            points = np.array([a, b, a - 30 * SECOND, b - 30 * SECOND, a - 60 * SECOND, b - 60 * SECOND])
            j = t.searchsorted(points) - 1
            mass = area[j] + (points - t[j]) * p[j]
            values = [int(p[j[1]] >= p[j[0]])]
            values.extend(int(mass[1] - mass[k + 1] >= mass[0] - mass[k]) for k in [2, 4])
            observed = None if a not in oracle or b not in oracle else int(oracle[b] >= oracle[a])
            outcomes.append([date, up, *values, observed])
    frame = pd.DataFrame(outcomes, columns=["date", "up", "last", "s30", "s60", "oracle60"])
    for period in published("settlement")["periods"]:
        d = frame[(frame.date >= period["from"]) & (frame.date < period["to"])]
        wrong = d[["last", "s30", "s60"]].ne(d.up, axis=0)
        assert len(d) == period["contracts"] and list(wrong.sum()) == list(period["disagree"].values())
        matched = d.dropna()
        common = matched[["last", "s30", "s60", "oracle60"]].ne(matched.up, axis=0)
        print("Settlement", period["from"], len(d), list(wrong.sum()), "common", len(matched),
              list(common.sum()), "30 wrong only", int((wrong.s30 & ~wrong.s60).sum()),
              "60 wrong only", int((~wrong.s30 & wrong.s60).sum()))
        print("daily wrong 30s minus 60s", (wrong.s30.astype(int) - wrong.s60.astype(int)).groupby(d.date).sum().tolist())


def stage():
    d = published("order")["stages"]
    centers = np.array(d["mid_ms"])
    for season, row in d["months"].items():
        mass = np.array(row["per_100_prints"])
        print("stage", season, "share of full positive excess where quote later",
              (mass[centers > 0].sum() / mass.sum()).round(5))
        for low, high in [(0, 400), (-400, 400), (-600, 600)]:
            selected = (-centers > low) & (-centers < high)
            w = np.maximum(0, mass[selected])
            median = -np.interp(.5, w.cumsum() / w.sum(), centers[selected] + d["bin_ms"] / 2)
            print(low, high, "ms print minus quote median", round(median, 3))
            if low == 0:
                assert abs(median - row["median_lead_ms"]) <= .06


def pair_rows(path):
    with np.load(path, allow_pickle=False) as z:
        use = (z["meta"][:, 2] == 0) & (z["lag"][:, 10] < INF)
        ts, direction = z["meta"][use, :2].T
        quote = ts + z["lag"][use, 10]
        start = z["contract"][use]
    with np.load(LAB / "recorder" / path.name, allow_pickle=False) as z:
        b, r, p = z["b_v"], z["b_r"], z["b_p"]
        seq = np.argsort(b, kind="stable")
        b, r, p = b[seq], r[seq], p[seq]
        q, qr = z["q_v"], z["q_r"]
        edge, contracts = np.r_[0, z["q_n"].cumsum()], z["start"]
    rows = []
    for mark, side, at, ref in zip(ts, direction, quote, start):
        left, last = np.searchsorted(b, [mark - 100_000, mark], side="right") - 1
        crossed = side * 1e4 * np.log(p[left + 1:last + 1] / p[left]) >= 1.5
        assert crossed[-1]
        first = left + 1 + np.flatnonzero(crossed)[0]
        first_same = b.searchsorted(b[last])
        i = contracts.searchsorted(ref)
        sl = slice(edge[i], edge[i + 1])
        recv = qr[sl][q[sl] == (at - ref) // 1000].astype(np.int64) * 1000 + ref
        assert len(recv) and recv[0] <= recv[-1]
        rows.append([at - b[last], recv[-1] - r[last], mark - b[last], b[last] - b[first],
                     recv[-1] - r[first], recv[-1] - recv[0], r[last] - r[first_same]])
    return np.array(rows) // 1000


def pair_check():
    x = np.concatenate([pair_rows(path) for path in recordings()])
    assert np.array_equal(x[:, :2], published("order")["pairs"]["points_ms"])
    gap, arrival, age, span, alt, qties, bties = x.T
    print("pairs/same arrival/quote first/over 1s", len(x), (arrival == 0).sum(), (arrival < 0).sum(),
          (gap > 1000).sum(), "medians", np.median(gap), np.median(arrival))
    print("grid minus trade quantiles", np.quantile(age, [0, .5, .95, 1]), "positive grid age", (age > 0).sum())
    print("first threshold choice distinct stamp", (span > 0).sum(), "distinct arrival", (alt != arrival).sum(),
          "earlier quote", (alt < 0).sum(), "medians", np.median(gap + span), np.median(alt))
    print("quote or trade arrival varies at tied stamps", (qties > 0).sum(), (bties > 0).sum())
    print("range if any tied receipt permitted", ((arrival + bties) < 0).sum(), ((arrival - qties) < 0).sum())


def controls(sample):
    """Recount the four screen results and their hour intervals from cached labels."""
    if sample == "autumn":
        paths = recordings()
        published_rows = published("recorder")["venue"]["checks"]["tests"]
    else:
        paths = sorted((LAB / "challenge").glob(f"*-{sample}.npz"))
        published_rows = published("challenge")["samples"][sample]["falsification"]["tests"]
    chunks = []
    for path in paths:
        with np.load(path, allow_pickle=False) as z:
            meta = z["meta"]
            chunks.append((meta[meta[:, 4] == 1], z["alts"], z["rev"]))
    meta, shifted, reverse = [np.concatenate(v) for v in zip(*chunks)]
    hours = np.unique(np.r_[meta[:, 0], reverse[:, 0]] // HOUR)
    choices = np.random.default_rng(421).integers(len(hours), size=(2000, len(hours)))
    for j, row in enumerate(published_rows):
        events = meta if j < 3 else reverse
        y = shifted[:, j] if j < 3 else reverse[:, 4]
        ids = hours.searchsorted(events[:, 0] // HOUR)
        rates = []
        for group in (events[:, 2] == 0, events[:, 2] > 0):
            num, den = [np.bincount(ids[group & criterion], minlength=len(hours))
                        for criterion in (y == 1, y >= 0)]
            rates.append(np.r_[num.sum(), num[choices].sum(axis=1)] /
                         np.r_[den.sum(), den[choices].sum(axis=1)])
        delta = 100 * (rates[0] - rates[1])
        interval = np.r_[delta[0], np.quantile(delta[1:], [.025, .975])]
        assert np.allclose(interval, row["pointwise"], rtol=0, atol=5.01e-7)
        print(sample, row["name"], interval.round(3))


def lag_frames():
    for folder in (REPORT / "replication-aug08-13", REPORT):
        cols = ["shock_us", "baseline_status", "first_response_lag_us",
                "last_observed_rel_us", "polymarket_shift_ms"]
        df = pd.read_csv(folder / "events.csv.gz", usecols=cols)
        use = df[(df.polymarket_shift_ms == 0) & (df.baseline_status == "eligible")]
        yield np.c_[use.shock_us, use.first_response_lag_us.fillna(INF), use.last_observed_rel_us].astype(np.int64)
    for path in recordings():
        with np.load(path, allow_pickle=False) as z:
            use = (z["meta"][:, 2] == 0) & (z["stop"][:, 10] > -INF)
            yield np.c_[z["meta"][use, 0], z["lag"][use, 10], z["stop"][use, 10]]


def km(rows):
    """Product limit median of observed first ticks, with censoring after ties."""
    _, lag, stop = rows.T
    ends = np.where(lag == INF, np.maximum(0, stop), lag)
    times, ids, count = np.unique(ends, return_inverse=True, return_counts=True)
    hazard = np.bincount(ids, lag < INF) / (len(rows) - np.r_[0, np.cumsum(count[:-1])])
    median = times[np.flatnonzero(np.cumprod(1 - hazard) <= .5 + 1e-12)[0]] / 1000
    return len(rows), int((lag < INF).sum()), median


def delay():
    rows = np.concatenate(list(lag_frames()))
    t = rows[:, 0]
    cutoff = stamp("2026-08-17T11")
    groups = {"250": (t >= stamp("2026-08-14")) & (t < cutoff),
              "50": (t >= cutoff) & (t < stamp("2026-08-19")),
              "250_all": t < cutoff, "50_all": (t >= cutoff) & (t < stamp("2026-08-22")),
              "150": t >= stamp("2026-10-17")}
    for key, use in groups.items():
        short = rows[use]
        n, hits, median = km(short)
        source = published("delay")["first_quote"]["250-150" if key == "150" else
                                                 ("250_all-50_all" if key.endswith("_all") else "250-50")]
        index = 0 if key.startswith("250") else 1
        assert n == source["eligible"][index] and median == source["raw"]["medians_ms"][index]
        print("period", key, "eligible, observed hits by 1s, KM median ms", n, hits, median,
              "among hits alone", np.median(short[short[:, 1] < INF, 1]) / 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = {"panel": lambda: [check_panel(s) for s in SAMPLES],
               "controls": lambda: [controls(s) for s in SAMPLES],
               "delay": delay, "settlement": settlement, "stage": stage, "pairs": pair_check}
    parser.add_argument("--only", choices=options)
    chosen = parser.parse_args().only
    for k, task in options.items():
        if chosen in (None, k):
            task()


if __name__ == "__main__":
    main()
