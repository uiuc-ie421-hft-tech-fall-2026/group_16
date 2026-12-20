"""X25. Constant quote-clock shifts and hypothetical completion of missing autumn hits.

Run from the project root, using the invocation in reports/timing-review/README.md.
Shapes: each row in labels is one anchor, columns are signed clock offsets. A, B and
U count hit, unknown and undrawn control slots. No prices are filled in.
"""
from pathlib import Path
import csv
import json

import numpy as np

from tools.signal_lab.archive import INVALID, SILENT, UNIT
from tools.signal_lab.bounds import CENTER, SHIFTS, SLOTS, complete, hit_grid
from tools.signal_lab.challenge import Z
from tools.signal_lab.recorder import DAYS, Recording
from tools.signal_lab.recorder_events import WORK
from tools.signal_lab.stress import HOUR, draws, estimates, bands, stress_paths

OUT = Path("reports/timing-review")
REPS = 2000
LIFE = 300_000_000
BINS = ("under60", "60to120", "120plus")
SEVERITY = np.arange(21) / 20


def strata(left):
    return np.searchsorted([60_000_000, 120_000_000], left, side="right")


def score():
    """Stored event windows carry the last state before the start. Keep frozen ticks."""
    matrices, meta, starts, zero, causes = [], [], [], [], []
    for day in DAYS:
        with np.load(WORK / "venue" / f"{day}.npz", allow_pickle=False) as z:
            m, start, tick = z["meta"], z["contract"], z["cell"][:, 4]
            zero.append(z["y"][:, Z, 0, 1])
            edge = np.r_[0, np.cumsum(z["path_n"])]
            times, mid = z["path_t"], z["path_mid"]
            grid = np.empty((len(m), len(SHIFTS)), dtype=np.int8)
            for k, (t, sign, *_rest) in enumerate(m):
                a, b = edge[k:k+2]
                rel = start[k] - t
                label = hit_grid(times[a:b], mid[a:b], rel, rel + LIFE, sign, tick[k])
                grid[k] = np.nan_to_num(label, nan=-1)
            if not np.array_equal(grid[:, CENTER], zero[-1]):
                raise ValueError(f"{day} does not reproduce frozen event flags")
            meta.append(m)
            starts.append(start)
            matrices.append(grid)
            causes.append(reasons(day, m, start, grid))
    return tuple(np.concatenate(parts) for parts in (meta, starts, matrices, causes))


def reasons(day, meta, start, grid):
    """Identify missingness at trigger and strictly prior, then during follow-up.

    At trigger is included for comparability with recorder.json. Strictly prior
    diagnoses censoring under first_hit. Expiry is kept separate from feed loss.
    """
    rec = Recording.load(day)
    place = {int(m.start): i for i, m in enumerate(rec.markets)}
    out = np.zeros((len(meta), 3), dtype=np.int8)
    for s in np.unique(start):
        where = np.flatnonzero((start == s) & (grid[:, CENTER] < 0))
        if not len(where):
            continue
        tape = rec.tape(place[s], "venue")
        ts = meta[where, 0]
        for j, side in enumerate(("right", "left")):
            ix = np.searchsorted(tape.t, ts, side) - 1
            ii = np.maximum(0, ix)
            code = np.where(ix >= 0, tape.code[ii], SILENT)
            # The archive's INVALID includes locked or crossed touches as well as one-sided ones.
            one = ((tape.bid[ii] <= 0) | (tape.ask[ii] >= UNIT)) & (code == INVALID)
            out[where, j] = np.select([one, code == INVALID, code == SILENT], [1, 2, 3], default=4)
        bad = tape.t[~tape.valid()]
        next_bad = np.r_[bad, np.iinfo(np.int64).max][np.searchsorted(bad, ts)]
        end = s + LIFE
        out[where, 2] = np.where((end <= ts + 250_000) & (end <= next_bad), 1, 0)
    return out


def ownership(meta, starts):
    t, sign, kind, origin, _ = meta.T
    i = np.flatnonzero(kind == 0)
    i = i[np.argsort(t[i])]
    j = np.flatnonzero(kind != 0)
    if np.any(np.diff(t[i]) <= 0):
        raise ValueError("Shock timestamps must be unique")
    owner = np.searchsorted(t[i], origin[j])
    if np.any(owner >= len(i)) or not np.array_equal(t[i][owner], origin[j]):
        raise ValueError("Unmatched control")
    if np.any(sign[j] != sign[i][owner]) or np.any(starts[j] != starts[i][owner]):
        raise ValueError("Direction or market mismatch")
    free = SLOTS - np.bincount(owner, minlength=len(i))
    if np.any(free < 0):
        raise ValueError("Too many controls")
    return i, j, owner, free


def original_limits(a, b, owner, hours, blocks, weights):
    lo, hi = complete(a.astype(float), b.astype(float), owner)
    x = estimates(stress_paths(lo, "shock"), hours, blocks, weights)
    y = estimates(stress_paths(hi, "placebo"), hours, blocks, weights)
    interval, crit = bands(np.c_[x, y])
    return interval[CENTER], interval[len(interval)//2 + CENTER], crit


def means(hits, unknown, total):
    """Re-estimate hit probabilities in each resample and fall back to pooled within side."""
    known = total - unknown
    denominator = known.sum(axis=0)
    if np.any(denominator == 0):
        raise ValueError("No observed support for this side")
    pooled = hits.sum(axis=0) / denominator
    return np.divide(hits, known, out=np.broadcast_to(pooled, hits.shape).copy(), where=known > 0)


def aggregate(labels, group, block, extra, w):
    """Stratum x (sample + bootstrap) x shift count arrays."""
    out = []
    for k in range(len(BINS)):
        rows = group == k
        keys = block[rows]
        counts = np.bincount(keys, minlength=w.shape[1])
        add = np.bincount(keys, weights=extra[rows], minlength=w.shape[1])
        tab = []
        for val in (1, -1):
            c = np.zeros((len(counts), labels.shape[1]))
            np.add.at(c, keys, labels[rows] == val)
            tab.append(w @ c)
        out.append([*tab, (w @ counts)[:, None], (w @ add)[:, None]])
    return [np.stack(z) for z in zip(*out)]


def surfaces(a, b, owner, free, ga, gb, block, w):
    """Return endpoints of the linear completion path plus sufficient statistics."""
    ha, ua, na, undrawn = aggregate(a, ga, block, free, w)
    hb, ub, nb, _ = aggregate(b, gb, block[owner], np.zeros(len(b)), w)
    n = na.sum(0)
    if not np.array_equal(n * SLOTS, (nb + undrawn).sum(0)):
        raise ValueError("Slot accounting failed")
    p = means(ha, ua, na)
    q = means(hb, ub, nb)
    observed = 100 * (ha.sum(0) / (na - ua).sum(0) - hb.sum(0) / (nb - ub).sum(0))
    base = 100 * (ha - hb / SLOTS).sum(0) / n
    shock = 100 * ua.sum(0) / n
    ctrl = 100 * ub.sum(0) / (n * SLOTS)
    extra = 100 * undrawn.sum(0) / (n * SLOTS)
    start = base + 100 * (ua * p - (ub + undrawn) * q / SLOTS).sum(0) / n
    exact_min = base - ctrl - extra
    exact_max = base + shock
    if np.any(start < exact_min - 1e-9) or np.any(start > exact_max + 1e-9):
        raise ValueError("Completion exceeds its sharp limits")
    all_undrawn = start - 100 * (undrawn * (1 - q)).sum(0) / (n * SLOTS)
    details = {}
    for k, name in enumerate(BINS):
        details[name] = dict(shocks=int(na[k,0,0]), controls=int(nb[k,0,0]), undrawn=int(undrawn[k,0,0]),
                             shock_hits=ha[k,0].astype(int).tolist(), control_hits=hb[k,0].astype(int).tolist(),
                             unknown_shocks=ua[k,0].astype(int).tolist(), unknown_controls=ub[k,0].astype(int).tolist())
    coeff = dict(base=base[0], shock=shock[0], control=ctrl[0], undrawn=np.full(a.shape[1], extra[0,0]))
    fallbacks = int(np.count_nonzero(na == ua) + np.count_nonzero(nb == ub))
    return start, exact_min, exact_max, observed, all_undrawn, details, coeff, fallbacks


def first(values, levels):
    idx = np.flatnonzero(np.asarray(values) <= 0)
    return None if not len(idx) else int(levels[idx[0]])


def triple(x):
    return np.round(x, 6).tolist()


def reason_counts(r):
    names = ("one_sided", "other_invalid", "silent_or_absent", "valid")
    def group(column):
        return {key: int((r[:,column] == k).sum()) for k, key in enumerate(names, 1)}
    return {"at_anchor": group(0), "prior": group(1),
            "valid_prior_expiry_first": int(((r[:,1] == 4) & (r[:,2] == 1)).sum())}


def run():
    meta, starts, labels, cause = score()
    real, ctrl, owner, undrawn = ownership(meta, starts)
    a, b = labels[real], labels[ctrl]
    hours = meta[real,0] // HOUR
    blocks, ix = np.unique(hours, return_inverse=True)
    w = draws(len(blocks), REPS)
    lower, upper, crit0 = original_limits(a, b, owner, hours, blocks, w)
    ref = json.loads((OUT / 'reference.json').read_text())['recorder']['venue']
    for key, result in (("lower", lower), ("upper", upper)):
        np.testing.assert_allclose(result, ref['missing'][key], atol=1e-6, rtol=0)
    g = strata(starts + LIFE - meta[:, 0])
    left, right, maximum, observed, strict, detail, coeff, fallback = surfaces(
        a, b, owner, undrawn, g[real], g[ctrl], ix, np.vstack([np.ones(len(blocks)), w]))
    np.testing.assert_allclose(observed[0,CENTER], ref["forward"]["pp"][0], atol=1e-5)
    np.testing.assert_allclose([right[0,CENTER], maximum[0,CENTER]], [lower[0],upper[0]], atol=1e-8)
    observed_ci = np.quantile(observed[1:,CENTER], [0.025,0.975])
    np.testing.assert_allclose(observed_ci, ref["forward"]["pp"][1:], atol=1e-5)
    sev = np.rint(100*SEVERITY).astype(int)
    family = left[:,:,None] + (right - left)[:,:,None] * SEVERITY
    band, crit = bands(family.reshape(len(family), -1))
    band = band.reshape(len(SHIFTS), len(SEVERITY), 3)
    x = coeff
    # p_s=0: pooled missing controls (including unused slots) needed to reach zero.
    threshold = x['base'] / (x['control'] + x['undrawn'])
    zero = dict(published_low=triple(lower), published_high=triple(upper),
                observed=triple([observed[0,CENTER],*observed_ci]),
                reasons={"shocks": reason_counts(cause[real]), "controls": reason_counts(cause[ctrl])},
                shock_hit=[int((a[:,CENTER]==1).sum()),int((a[:,CENTER]>=0).sum())],
                control_hit=[int((b[:,CENTER]==1).sum()),int((b[:,CENTER]>=0).sum())])
    result = dict(schema="timing-missing-v1", offsets_ms=SHIFTS.tolist(), severity_pct=sev.tolist(),
                  clock="venue stamps, positive adds milliseconds to Polymarket",
                  seed=421, hours=len(blocks), draws=REPS, shifts=len(SHIFTS), zero=zero,
                  simultaneous_critical=float(crit), original_critical=float(crit0),
                  band_order=["point_pp","simultaneous_lower_pp","simultaneous_upper_pp"],
                  strata=detail, pooled_fallback_cells=fallback, grid=triple(band),
                  coefficients_pp={k:triple(v) for k,v in x.items()},
                  observed_pp=triple(observed[0]), worst_pp=triple(right[0]), best_pp=triple(maximum[0]),
                  all_undrawn_hit_start_pp=triple(strict[0]),
                  missing_control_break_even_if_no_unknown_shock_hits=triple(threshold),
                  first_nonpositive_pct=[first(row[:,0],sev) for row in band],
                  first_lower_includes_zero_pct=[first(row[:,1],sev) for row in band])
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT/'missing.json').write_text(json.dumps(result,allow_nan=False,indent=1)+'\n')
    with (OUT/'missing.csv').open('w',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['quote_shift_ms','severity_pct',*result['band_order'],'observed_pp','all_undrawn_hit_pp'])
        for i,shift in enumerate(SHIFTS):
            for j,s in enumerate(sev):
                strict_pp = strict[0,i] + SEVERITY[j]*(right[0,i] - strict[0,i])
                writer.writerow([shift,s,*triple(band[i,j]),round(observed[0,i],6),round(strict_pp,6)])
    print(zero)
    print("Critical",crit,"fallback cells",fallback,"threshold",threshold[CENTER])
    for i in range(0,len(SHIFTS),10):
        print(SHIFTS[i],triple(band[i,0]),triple(band[i,-1]),result['first_lower_includes_zero_pct'][i],result['first_nonpositive_pct'][i])

if __name__ == "__main__":
    run()
