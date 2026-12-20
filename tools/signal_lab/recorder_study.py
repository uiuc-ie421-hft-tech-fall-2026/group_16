"""C16, part 1. Does the August association hold on 23 new days from a different recorder?

challenge-plan.md holds the design, written before scoring. Every estimate comes from the functions that
produced the August numbers: the four checks, the matched move and its timing sweep, the last-minute split,
the pre-trigger check after flat earlier moves and the completion bound for missing outcomes.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from tools.speed_bump.tape import SECOND
from .archive import INVALID, SILENT
from .bounds import CENTER, SHIFTS, SLOTS, STEP, complete, envelopes, first, hit_grid
from .challenge import DRAWS, Z, do_falsification
from .followup import GROUPS, categorize, classes
from .lifetime import LAST, checks as last_minute, left_after, summary
from .recorder import DAYS, SLOT, Recording
from .recorder_events import merge
from .stress import ANY, EVIDENCE, HOUR, PRE_GRID, Cohort, any_shift, checks, complete_path, draws, estimates
from .stress import json_write, paired_differences, paired_stress, path_scores, rounded

LIFE = SLOT * 1000


def day_of(ts):
    return datetime.fromtimestamp(int(ts) / 1e6, timezone.utc).date().isoformat()


def paths(bank):
    """Split the stored quote windows back into one (times, mids) pair per event."""
    edge = np.r_[0, np.cumsum(bank["path_n"])]
    return [(bank["path_t"][a:b], bank["path_mid"][a:b]) for a, b in zip(edge[:-1], edge[1:])]


def cohorts(bank, windows):
    """Complete event windows as the stress module's cohorts: shocks, then controls."""
    ts, side, kind, origin, _ = bank["meta"].T
    _, price, _, left, tick = bank["cell"].T
    hit = bank["y"][:, Z, 0, 1]
    out = []
    for name, mask in (("shock", kind == 0), ("placebo", kind > 0)):
        keep, lost, score, whole, state, moves = [], {}, [], [], [], []
        for i in np.flatnonzero(mask):
            start = bank["contract"][i]
            path, why = complete_path(*windows[i], start - ts[i], start + LIFE - ts[i])
            if path is None:
                lost[why] = lost.get(why, 0) + 1
                continue
            s, exact, f = path_scores(path, side[i], tick[i], name)
            keep.append(i)
            score.append(s)
            whole.append(exact)
            state.append(f)
            moves.append(any_shift(path, side[i]).astype(np.float32))
        keep = np.array(keep)
        rows = pd.DataFrame(
            {
                "market_slug": bank["contract"][keep],
                "shock_direction": side[keep],
                "source_shock_us": origin[keep],
                "expiry_ms": left[keep] * 1000,
                "baseline_mid_cents": price[keep],
                "response_250ms": hit[keep].astype(float),
                "agree_response_250ms": hit[keep].astype(float),
            },
            index=ts[keep],
        )
        order = np.argsort(rows.index.to_numpy(), kind="stable")
        score = np.array(score)[order]
        rows = rows.iloc[order]
        if not np.array_equal(score[:, 1, score.shape[2] // 2], rows.response_250ms.to_numpy() * 100):
            raise ValueError("Path hits disagree with the scored labels")
        out.append(Cohort(rows, score, np.array(whole)[order], np.array(state)[order], np.array(moves)[order], lost, len(keep)))
    return out


def equal_days(x):
    """Mean over days with a 95% t interval."""
    x = np.asarray(x, dtype=float)
    half = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / len(x) ** 0.5
    return rounded([x.mean(), x.mean() - half, x.mean() + half], 4)


def rate(flag):
    return [int((flag == 1).sum()), int((flag >= 0).sum())]


def excess(real, control):
    return 100 * (real[0] / real[1] - control[0] / control[1])


def by_day(bank, a, b):
    """Each UTC day on its own, then every estimate with days weighted equally."""
    ts, _, kind, _, _ = bank["meta"].T
    rev = bank["rev"]
    day = ts // (24 * HOUR)
    y, keep, _ = paired_differences(a, b)
    move, when = y[:, len(PRE_GRID) // 2], a.t[keep] // (24 * HOUR)
    flags = {"hit": bank["y"][:, Z, 0, 1], "pre": bank["alts"][:, 0], "minus10": bank["alts"][:, 1], "plus10": bank["alts"][:, 2]}
    rows = []
    for d in np.unique(day):
        use, back = day == d, rev[:, 0] // (24 * HOUR) == d
        row = {"day": day_of(d * 24 * HOUR), "shocks": int((use & (kind == 0)).sum())}
        for name, flag in flags.items():
            real, control = rate(flag[use & (kind == 0)]), rate(flag[use & (kind > 0)])
            row[name] = [*real, *control, round(excess(real, control), 4)]
        real, control = rate(rev[back & (rev[:, 2] == 0), 4]), rate(rev[back & (rev[:, 2] > 0), 4])
        row["reverse"] = [*real, *control, round(excess(real, control), 4)]
        row["sets"], row["cents"] = int((when == d).sum()), round(float(move[when == d].mean()), 4)
        rows.append(row)
    mean = {k: equal_days([r[k][-1] for r in rows]) for k in (*flags, "reverse")}
    mean["cents"] = equal_days([r["cents"] for r in rows])
    return {"days": rows, "equal_weight": mean, "positive_cents": int(sum(r["cents"] > 0 for r in rows)), "positive_hit": int(sum(r["hit"][-1] > 0 for r in rows))}


def split_move(a, b):
    """The matched move before and inside each contract's last minute."""
    y, keep, _ = paired_differences(a, b)
    y = y[:, [len(PRE_GRID) // 2]]
    left = left_after(a.t[keep])
    out = {}
    for key, mask in (("all", left > -HOUR), ("earlier", left >= LAST), ("last", left < LAST)):
        hours = a.hours[keep][mask]
        blocks = np.unique(hours)
        est = estimates(y[mask], hours, blocks, draws(len(blocks), DRAWS))[:, 0]
        out[key] = {"sets": int(mask.sum()), "hours": len(blocks), "cents": summary(est)}
    return out


def completion(bank, windows):
    """Assign every unknown outcome against the association, as bounds.py does for August."""
    ts, side, kind, origin, _ = bank["meta"].T
    start, tick = bank["contract"], bank["cell"][:, 4]
    grid = np.array([hit_grid(*windows[i], start[i] - ts[i], start[i] + LIFE - ts[i], side[i], tick[i], ANY) for i in range(len(ts))])
    now = grid[:, STEP * CENTER]
    if not np.array_equal(np.nan_to_num(now, nan=-1), bank["y"][:, Z, 0, 1]):
        raise ValueError("Zero-shift labels differ")
    real = np.flatnonzero(kind == 0)
    real = real[np.argsort(ts[real])]
    owner = np.searchsorted(ts[real], origin[kind > 0])
    lo, hi = complete(grid[real], grid[kind > 0], owner)
    low, high, *_ = envelopes(lo, hi, ts[real] // HOUR, DRAWS)
    worst = low[len(SHIFTS) + CENTER + 1 :]
    return {
        "shocks": len(real),
        "unknown_shocks": int(np.isnan(now[real]).sum()),
        "drawn": int((kind > 0).sum()),
        "unknown_drawn": int(np.isnan(now[kind > 0]).sum()),
        "undrawn": int(len(real) * SLOTS - (kind > 0).sum()),
        "lower": rounded(low[CENTER]),
        "upper": rounded(high[CENTER]),
        "first_uncertain_ms": first(worst[:, 1]),
        "first_nonpositive_ms": first(worst[:, 0]),
    }



def reasons(bank):
    """Why a shock has no outcome: what the book looked like when it happened, and how late in the contract."""
    ts, _, kind, _, _ = bank["meta"].T
    lost = np.flatnonzero((kind == 0) & (bank["y"][:, Z, 0, 1] < 0))
    start, out = bank["contract"][lost], {"one_sided_at_shock": 0, "silent_at_shock": 0, "later": 0}
    for day in DAYS:
        rec = Recording.load(day)
        place = {int(m.start): i for i, m in enumerate(rec.markets)}
        for s in np.unique(start):
            if int(s) not in place:
                continue
            tape = rec.tape(place[int(s)], "venue")
            at = np.searchsorted(tape.t, ts[lost[start == s]], "right") - 1
            code = np.where(at >= 0, tape.code[np.maximum(at, 0)], SILENT)
            out["one_sided_at_shock"] += int((code == INVALID).sum())
            out["silent_at_shock"] += int((code == SILENT).sum())
            out["later"] += int((code < INVALID).sum())
    left = (start + LIFE - ts[lost]) / SECOND
    return {**out, "last_two_minutes": int((left < 120).sum()), "median_s_left": round(float(np.median(left)), 1)}


def flat_pretest(bank, clock):
    """The pre-trigger check for shocks whose earlier Bitcoin move was flat, aligned or opposite."""
    ts, side, kind, origin, _ = bank["meta"].T
    trend = np.full(len(ts), 3)
    for day in DAYS:
        use = (ts >= (lo := int(np.datetime64(day, "us").astype(np.int64)))) & (ts < lo + 24 * HOUR)
        if use.any():
            trend[use] = categorize(*Recording.load(day).bitcoin(clock), ts[use], side[use], None)
    cases = classes(trend, ts, kind == 0, origin, bank["alts"][:, 0], bank["y"][:, Z, 0, 1])
    return {g: cases[g] for g in GROUPS}


def forward(bank):
    """Pooled 250 ms hit excess with whole hours resampled."""
    from .lifetime import contrast

    ts, _, kind, _, _ = bank["meta"].T
    blocks = np.unique(ts // HOUR)
    return contrast(bank["y"][:, Z, 0, 1].astype(int), kind == 0, np.searchsorted(blocks, ts // HOUR), draws(len(blocks), DRAWS), np.ones(len(ts), bool))


def study(clock, reps=DRAWS):
    bank = merge(clock)
    kind = bank["meta"][:, 2]
    out = {
        "shocks": int((kind == 0).sum()),
        "controls": int((kind > 0).sum()),
        "outside_contract": int(bank["outside"].sum()),
        "contracts": len(np.unique(bank["contract"][kind == 0])),
        "hours": len(np.unique(bank["meta"][kind == 0, 0] // HOUR)),
        "forward": forward(bank),
        "checks": do_falsification(bank),
    }
    out["last_minute"] = last_minute(bank, out["checks"])
    windows = paths(bank)
    a, b = cohorts(bank, windows)
    out["complete"] = [len(a.t), len(b.t)]
    out["excluded"] = [a.excluded, b.excluded]
    out["days"] = by_day(bank, a, b)
    if clock == "venue":
        out["matched"] = checks(a, b, reps)
        out["matched"]["by_subset"].pop("hit_label_agreement")
        out["split_move"] = split_move(a, b)
        sweep = paired_stress(a, b, reps)
        out["timing"] = {k: sweep[k] for k in ("n", "shifts", "critical", "fixed", "uniform", "adverse", "breaks", "breaks_by_day", "hour_lower", "global_lower", "deletion")}
        out["flat_pretest"] = flat_pretest(bank, clock)
    return out


def unknown(clock):
    """What the unknown outcomes could do to the result, and why they are unknown."""
    bank = merge(clock)
    return {**completion(bank, paths(bank)), "why": reasons(bank)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EVIDENCE / "recorder.json")
    args = parser.parse_args()
    with ProcessPoolExecutor(3) as pool:
        venue, arrival, lost = pool.submit(study, "venue"), pool.submit(study, "arrival"), pool.submit(unknown, "venue")
        studies = {"venue": venue.result() | {"missing": lost.result()}, "arrival": arrival.result()}
    result = {
        "schema": "recorder-v1",
        "seed": 421,
        "draws": DRAWS,
        "days": [DAYS[0], DAYS[-1], len(DAYS)],
        "clock": "venue: Binance trade time against Polymarket venue time. arrival: both feeds on the recording server's clock.",
        **studies,
    }
    json_write(args.out, result)
    for clock in ("venue", "arrival"):
        r = result[clock]
        print(clock, "shocks", r["shocks"], "forward", r["forward"]["pp"], "equal days", r["days"]["equal_weight"])
        print("   checks", [(t["name"], t["pointwise"], t["screen"]) for t in r["checks"]["tests"]])


if __name__ == "__main__":
    main()
