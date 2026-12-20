"""A clock-and-delay model for cross-venue timestamps: estimate what the data identify, bound what they don't.

Every message has a venue stamp v, read from the venue's clock, and a receipt stamp r, read from the
receiver's clock. Write

    r - v = delta(t) + D,    D >= 0

* delta(t) is the receiver's clock minus the venue's clock. It moves slowly (drift) and sometimes jumps
  (a step). It belongs to the pair of clocks, not to any one message.
* D is the one-way delay from the venue's stamping point to the receiver's: the rest of the venue's
  pipeline, the network, queues and the receiver's own processing. It is never negative.

What one-way stamps identify, and what they cannot:
1. The floor of r - v (a low quantile in a short window) estimates delta + d, where d is the delay of the
   window's fastest messages. The two cannot be split, so delta is only bounded. Physics gives
   d >= distance / speed of light. A route assumption gives d <= route factor x fiber time + a processing
   allowance. Claimed clock errors (a venue's specification, a receiver's chrony or ClockBound bound)
   bound each clock against true time. All of these are difference constraints between clocks, so the
   tightest bounds they imply are shortest paths in a small graph, and a negative cycle means the
   evidence contradicts itself.
2. Excess delay, r - v - floor, cancels a locally constant offset. A changing floor, route or timestamp
   convention can still contaminate it. Each event must precede its receipt by at least the minimum
   delivery time. A low quantile alone does not enforce that constraint on every message.
3. Common movement across feeds tracks receiver drift only if venue clocks and fast paths are stable.
   Common congestion is observationally equivalent. The centered fit uses future data. For causal
   replay use recv_ns from a continuous, common recorder clock and preserve tied observations.

Receipt-only feeds (no venue stamp) get one bound: the event happened no later than r - (lower bound on
the delay), on the receiver's clock.
"""

from dataclasses import asdict, dataclass
from itertools import combinations
import math

import numpy as np
import pandas as pd
from scipy.stats import theilslopes

from .geo import FIBER_INDEX, great_circle_km, one_way_ms, parse_site

NS_PER_MS = 1_000_000
EXCESS_PERCENTILES = (50, 90, 99, 99.9)
BURST_SHARE = .10           # a window with more than this share of late messages is a burst window
MAX_THEIL_SEN_POINTS = 2000
TRUE_TIME, RECEIVER = 0, 1  # nodes of the clock graph; venue clocks follow from 2
TOLERANCE_MS = 1e-6


def nonnegative(name, value):
    if value is not None and (not math.isfinite(value) or value < 0):
        raise ValueError(f"{name} must be finite and nonnegative")


def integer_stamps(values, label):
    """Require exact ns. Epoch-scale floating point values have already lost low bits."""
    raw = np.asarray(values)
    if raw.ndim != 1 or (raw.size and raw.dtype.kind not in "iu"):
        raise ValueError(f"{label} must be a one-dimensional integer nanosecond array")
    if raw.dtype.kind == "u" and np.any(raw > np.iinfo(np.int64).max):
        raise ValueError(f"{label} exceeds signed int64 nanoseconds")
    stamps = raw.astype(np.int64, copy=False)
    if np.any(stamps == np.iinfo(np.int64).min):
        raise ValueError(f"{label} contains a missing timestamp")
    return stamps


@dataclass
class Feed:
    """One stream of messages as stamped by one receiver, in integer nanoseconds since the epoch.

    venue_ns is None for a receipt-only feed. Rows are sorted by receipt time; `rows` keeps the caller's
    row id for each message (default: its position in the arrays passed)."""

    name: str
    recv_ns: np.ndarray
    venue_ns: np.ndarray | None = None
    site: tuple | str | None = None            # where the venue publishes from, if known
    clock_error_ms: float | None = None        # claimed bound on |venue clock - true time|
    min_delay_ms: float | None = None          # replaces the physical lower bound on the floor delay
    max_floor_delay_ms: float | None = None    # replaces the route assumption, the upper bound on the floor delay
    rows: np.ndarray | None = None

    def __post_init__(self):
        recv = integer_stamps(self.recv_ns, f"{self.name} receipts")
        if self.rows is not None and np.shape(self.rows) != recv.shape:
            raise ValueError(f"{self.name}: row IDs must match receipt stamps")
        order = np.argsort(recv, kind="stable")
        self.recv_ns = recv[order]
        self.rows = order if self.rows is None else np.asarray(self.rows)[order]
        if self.venue_ns is not None:
            venue = integer_stamps(self.venue_ns, f"{self.name} venue stamps")
            if venue.shape != recv.shape:
                raise ValueError(f"{self.name}: {venue.size} venue stamps for {recv.size} receipt stamps")
            self.venue_ns = venue[order]
        self.site = parse_site(self.site)

    @property
    def stamped(self):
        return self.venue_ns is not None


@dataclass
class Assumptions:
    """Everything the bounds rest on. Each default is a choice the user can change."""

    receiver_site: tuple | str | None = None
    receiver_clock_error_ms: float | None = None   # claimed bound on |receiver clock - true time|
    propagation_index: float = 1.0   # lower bound on the delay: 1.0 is light in vacuum (pure physics); 1.47 assumes fiber
    route_factor: float = 2.0        # upper bound: route length over great-circle distance for the fastest messages
    processing_ms: float = 10.0      # upper bound: venue publishing plus receiver stamping for the fastest messages
    window_s: float = 60.0
    quantile: float = .01            # the floor is this quantile of r - v among a window's distinct (r, v) pairs
    min_count: int = 20              # windows with fewer pairs borrow the other feeds' movement
    late_ms: float = 100.0           # excess delay that marks a message late; the same margin below the
                                     # floor marks a suspect venue stamp (faster than physics allows)
    step_ms: float = 20.0            # a change this large in the receiver's floor between windows is a step
    spike_ms: float = 5.0            # smallest deviation from neighbouring windows treated as a spike
    dedrift: bool = True             # report times on the receiver clock minus its estimated drift

    def __post_init__(self):
        self.receiver_site = parse_site(self.receiver_site)
        for name in ("receiver_clock_error_ms", "route_factor", "processing_ms", "late_ms", "step_ms",
                     "spike_ms", "window_s", "propagation_index", "quantile"):
            nonnegative(name, getattr(self, name))
        if self.propagation_index < 1:
            raise ValueError("propagation_index must be at least 1")
        if self.quantile > 1:
            raise ValueError("quantile must be in [0, 1]")
        if round(self.window_s * 1e9) < 1:
            raise ValueError("window_s must span at least one nanosecond")
        if not isinstance(self.min_count, (int, np.integer)) or self.min_count < 1:
            raise ValueError("min_count must be a positive integer")


def delay_bounds(feed, assumptions):
    """(low, high, km): bounds in ms on the floor delay, the delay of a window's fastest messages."""
    a = assumptions
    for name in ("min_delay_ms", "max_floor_delay_ms", "clock_error_ms"):
        nonnegative(f"{feed.name} {name}", getattr(feed, name))
    km = great_circle_km(feed.site, a.receiver_site) if feed.site and a.receiver_site else None
    low = feed.min_delay_ms if feed.min_delay_ms is not None else (
        one_way_ms(km, a.propagation_index) if km is not None else 0.0)
    high = feed.max_floor_delay_ms if feed.max_floor_delay_ms is not None else (
        a.route_factor * one_way_ms(km, FIBER_INDEX) + a.processing_ms if km is not None else math.inf)
    if high < low:
        raise ValueError(f"{feed.name}: empty delay bounds ({low:.1f} ms > {high:.1f} ms)")
    return low, high, km


def window_floor(recv_ns, venue_ns, t0, window, index, a):
    """Per window: distinct (receipt, venue) pairs and the q-quantile of their receipt minus venue stamp.

    Messages that share both stamps (several fills of one order, a repeated snapshot) count once."""
    pairs = pd.DataFrame({"r": recv_ns, "v": venue_ns}).drop_duplicates()
    y = (pairs["r"].to_numpy() - pairs["v"].to_numpy()) / NS_PER_MS
    groups = pd.Series(y).groupby((pairs["r"].to_numpy() - t0) // window)
    count = groups.size().reindex(index, fill_value=0)
    floor = groups.quantile(a.quantile, interpolation="lower").reindex(index)
    return count, floor.where(count >= a.min_count)


def despike(floor, tol_ms):
    """Replace windows whose floor jumps away from its neighbours and back.

    Congestion raises a window's floor (delays only add); a few bad venue stamps can lower it. Either way
    the window stands out from the median of the five windows around it. A lasting step is kept, because
    that median follows it."""
    base = floor.rolling(5, center=True, min_periods=3).median()
    deviation = floor - base
    scale = 1.4826 * deviation.abs().median()
    limit = max(tol_ms, 5 * scale) if np.isfinite(scale) else tol_ms
    spike = deviation.abs() > limit
    return floor.mask(spike, base), spike


def common_mode(floors, iterations=100):
    """Split window floors into a term per window shared by all feeds and a level per feed.

    floors[w, f] = common[w] + level[f] + residual[w, f], fitted by alternating medians. The common term is
    centred on its median, so it reads as the receiver clock's movement away from its typical position."""
    if floors.shape[1] == 0:
        return pd.Series(np.nan, index=floors.index), pd.Series(dtype=float), floors.copy()
    level = floors.median()
    for _ in range(iterations):
        common = floors.sub(level, axis=1).median(axis=1)
        updated = floors.sub(common, axis=0).median()
        done = np.allclose(updated, level, atol=1e-9, equal_nan=True)
        level = updated
        if done:
            break
    common = floors.sub(level, axis=1).median(axis=1)
    shift = common.median()
    common, level = common - shift, level + shift
    return common, level, floors.sub(common, axis=0).sub(level, axis=1)


def find_steps(common, step_ms):
    """Changes in the common term larger than step_ms between consecutive populated windows."""
    populated = common.dropna()
    jumps = populated.diff()
    steps = []
    for window, size in jumps[jumps.abs() > step_ms].items():
        before = populated.index[populated.index.get_loc(window) - 1]
        steps.append({"window": int(window), "before": int(before), "size_ms": float(size)})
    return steps


def clock_graph(floors, bounds, claims, receiver_claim):
    """Difference constraints between clocks, one graph per window.

    Node 0 is true time, node 1 the receiver's clock, node k >= 2 the k-th stamped venue's clock. With x_k
    the clock's reading minus true time (x_0 = 0), W[w, i, j] is an upper bound on x_j - x_i in window w.
    A floor F with floor-delay bounds [L, U] says receiver - venue lies in [F - U, F - L]; a claimed
    error e says |x_k| <= e."""
    n = floors.shape[1] + 2
    W = np.full((len(floors), n, n), np.inf)
    W[:, np.arange(n), np.arange(n)] = 0.0
    if receiver_claim is not None:
        W[:, TRUE_TIME, RECEIVER] = W[:, RECEIVER, TRUE_TIME] = receiver_claim
    for k, name in enumerate(floors.columns, start=2):
        low, high, _ = bounds[name]
        F = floors[name].to_numpy(dtype=float)
        W[:, k, RECEIVER] = np.where(np.isnan(F), np.inf, F - low)
        W[:, RECEIVER, k] = np.where(np.isnan(F), np.inf, high - F)
        if claims.get(name) is not None:
            W[:, TRUE_TIME, k] = W[:, k, TRUE_TIME] = claims[name]
    return W


def shortest_paths(W):
    """Floyd–Warshall on every graph of the stack: the tightest bounds the constraints imply."""
    D = W.copy()
    for m in range(D.shape[-1]):
        np.minimum(D, D[:, :, m:m + 1] + D[:, m:m + 1, :], out=D)
    return D


def interval(D, i, j):
    """Bounds on x_j - x_i from shortest paths D."""
    return -D[:, j, i], D[:, i, j]


def at_receipt(recv_ns, centers, values):
    """A window series interpolated to each receipt time, or None when no window has a value."""
    ok = np.isfinite(values)
    if not ok.any():
        return None
    origin = centers[ok][0]
    return np.interp(recv_ns - origin, centers[ok] - origin, values[ok])


def shifted(base_ns, offset_ms):
    """base + offset as nullable int64 nanoseconds; missing where the offset is not finite."""
    finite = np.isfinite(offset_ms)
    out = pd.array(base_ns + np.round(np.where(finite, offset_ms, 0.0) * NS_PER_MS).astype(np.int64), dtype="Int64")
    if not finite.all():
        out[~finite] = pd.NA
    return out


@dataclass
class Fit:
    assumptions: Assumptions
    t0_ns: int
    window_ns: int
    bounds: dict        # feed -> (low_ms, high_ms, km)
    windows: pd.DataFrame
    messages: dict      # feed -> per-message DataFrame, sorted by receipt
    pairs: dict         # (a, b) -> per-window DataFrame; offsets are b's clock minus a's clock
    level: pd.Series
    steps: list
    stamped: list
    feeds: dict         # feed -> Feed

    @property
    def dedrifted(self):
        return self.assumptions.dedrift and bool(self.windows["common_ms"].notna().any())

    def window_starts(self):
        return pd.to_datetime(self.t0_ns + self.windows.index.to_numpy() * self.window_ns, utc=True)

    def offset_ms(self, a, b):
        """Per-window bounds on b's clock minus a's clock, in ms."""
        if (a, b) in self.pairs:
            p = self.pairs[(a, b)]
            return p["offset_lo_ms"], p["offset_hi_ms"]
        p = self.pairs[(b, a)]
        return -p["offset_hi_ms"], -p["offset_lo_ms"]

    def offset_interval_ms(self, a, b):
        """Componentwise medians over consistent windows, for descriptive summaries only."""
        lo, hi = self.offset_ms(a, b)
        return float(lo.dropna().median()), float(hi.dropna().median())

    def lag_interval_ms(self, a, b, venue_lag_ms, window=None):
        """Same-window lag under the supplied clock model, or envelope over usable windows.

        No result is identified under a contradiction, a clock step, or missing observations.
        Subtraction only compares the timestamps' actual processing stages.
        """
        lower, upper = self.offset_ms(a, b)
        ok = (~self.windows["inconsistent"] & ~self.windows["step"]
              & self.windows[f"floor_{a}"].notna() & self.windows[f"floor_{b}"].notna())
        if window is not None:
            if not ok.loc[window]:
                return -math.inf, math.inf
            lo, hi = lower.loc[window], upper.loc[window]
        elif ok.any():
            lo, hi = lower[ok].min(), upper[ok].max()
        else:
            return -math.inf, math.inf
        return venue_lag_ms - hi, venue_lag_ms - lo

    def tape(self):
        """Every feed's messages in one table, in the order they reached the receiver."""
        out = pd.concat([m.assign(feed=name) for name, m in self.messages.items()], ignore_index=True)
        out["feed"] = pd.Categorical(out["feed"], categories=list(self.messages))
        columns = ["feed"] + [c for c in out.columns if c != "feed"]
        return out[columns].sort_values(["recv_ns", "feed"], kind="stable").reset_index(drop=True)

    def summary(self):
        a = self.assumptions
        starts = self.window_starts()
        out = {
            "model": "receipt - venue stamp = clock offset (slow) + delay (>= 0); floor = low quantile per window",
            "timebase": ("offline receiver clock minus estimated common movement"
                         if self.dedrifted else "receiver clock as recorded"),
            "replay": "Use raw recv_ns on a common continuous recorder clock. Equal receipts have no "
                      "inferred cross-feed ordering. The centered drift and floor fits use future data.",
            "assumptions": {k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(a).items()},
            "start_utc": starts[0].isoformat(),
            "end_utc": (starts[-1] + pd.Timedelta(self.window_ns)).isoformat(),
            "windows": len(self.windows), "feeds": {}, "pairs": {},
        }
        w = self.windows
        for name, m in self.messages.items():
            low, high, km = self.bounds[name]
            entry = {"stamped": name in self.stamped, "messages": int(len(m)), "distance_km": _num(km),
                     "floor_delay_bounds_ms": [_num(low), _num(high)]}
            if name in self.stamped:
                floor = w[f"floor_{name}"].dropna()
                excess = m["excess_ms"].to_numpy()
                valid = ~m["inconsistent"]
                bounded = m.loc[valid, "event_lo_ns"].notna().mean()
                entry |= {
                    "distinct_pairs": int(w[f"n_{name}"].sum()),
                    "floor_ms": {"median": _num(floor.median()), "p5": _num(floor.quantile(.05)),
                                 "p95": _num(floor.quantile(.95)), "range": _num(floor.max() - floor.min())},
                    "receiver_minus_venue_clock_ms": {"lo": _num(w[f"delta_lo_{name}"].median()),
                                                      "hi": _num(w[f"delta_hi_{name}"].median()),
                                                      "note": "median window; per-window values in windows.csv"},
                    "venue_clock_minus_true_time_ms": {"lo": _num(w[f"venue_lo_{name}"].median()),
                                                       "hi": _num(w[f"venue_hi_{name}"].median())},
                    "excess_ms": {f"p{p:g}": _num(np.percentile(excess, p)) for p in EXCESS_PERCENTILES}
                    | {"max": _num(excess.max())},
                    "late_share": _num(m["late"].mean()),
                    "stale_share": _num(m["stale"].mean()),
                    "out_of_sequence": int(m["out_of_sequence"].sum()),
                    "same_venue_stamp_as_previous": int(m["same_venue_stamp"].sum()),
                    "receipt_capped": int(m["receipt_capped"].sum()),
                    "invalid_intervals": int(m["inconsistent"].sum()),
                    "floor_imputed": int(m["floor_imputed"].sum()),
                    "late_share_of_fresh": _num(m["late"][~m["stale"]].mean()),
                    "suspect_share": _num(m["suspect"].mean()),
                    "burst_windows": int((w[f"late_share_{name}"] > BURST_SHARE).sum()),
                    "despiked_windows": int(w[f"spike_{name}"].sum()),
                    "inconsistent_share": _num(m["inconsistent"].mean()),
                    "event_ns": ("unavailable" if not valid.any() else
                                 "midpoint of feasible bounds" if bounded == 1 else
                                 "upper endpoint only" if bounded == 0 else
                                 "midpoint where bounded, else upper endpoint"),
                }
            else:
                entry["event_ns"] = "upper bound: receipt minus the lower bound on the delay"
            out["feeds"][name] = entry
        common = w["common_ms"].dropna()
        n = len(self.stamped)
        receiver = {"basis": (f"common movement of {n} stamped feeds" if n > 1 else
                              "one stamped feed: its floor's movement mixes receiver and venue drift" if n else
                              "no stamped feed: drift not estimable")}
        if len(common) > 1:
            hours = (common.index.to_numpy() * self.window_ns) / 3.6e12
            stride = max(1, len(common) // MAX_THEIL_SEN_POINTS)
            slope = theilslopes(common.to_numpy()[::stride], hours[::stride])[0]
            receiver |= {"drift_range_ms": _num(common.max() - common.min()),
                         "drift_p5_p95_ms": [_num(common.quantile(.05)), _num(common.quantile(.95))],
                         "slope_ms_per_hour": _num(slope),
                         "largest_change_between_windows_ms": _num(common.diff().abs().max())}
        receiver["steps"] = [{"at_utc": starts[s["window"]].isoformat(), "size_ms": round(s["size_ms"], 1)}
                             for s in self.steps]
        receiver["clock_minus_true_time_ms"] = {"lo": _num(w["receiver_lo_ms"].median()),
                                                "hi": _num(w["receiver_hi_ms"].median())}
        receiver["inconsistent_windows"] = int(w["inconsistent"].sum())
        out["receiver"] = receiver
        for (first, second), p in self.pairs.items():
            difference = p["floor_difference_ms"].dropna()
            lo, hi = self.offset_interval_ms(first, second)
            out["pairs"][f"{second} clock - {first} clock"] = {
                "floor_difference_ms": {"median": _num(difference.median()), "p5": _num(difference.quantile(.05)),
                                        "p95": _num(difference.quantile(.95))},
                "stability_p5_p95_ms": _num(difference.quantile(.95) - difference.quantile(.05)),
                "range_ms": _num(difference.max() - difference.min()),
                "clock_offset_ms": {"lo": _num(lo), "hi": _num(hi)},
                "scope": "Componentwise median offsets over consistent windows. Use the local window "
                         "bounds for timestamp comparisons.",
            }
        return out


def _num(value, digits=3):
    if value is None:
        return None
    value = float(value)
    return round(value, digits) if math.isfinite(value) else None


def fit(feeds, assumptions=None):
    """Fit the model to feeds recorded by one receiver."""
    a = assumptions or Assumptions()
    feeds = [f for f in feeds if len(f.recv_ns)]
    if not feeds:
        raise ValueError("no messages")
    names = [f.name for f in feeds]
    if len(set(names)) != len(names):
        raise ValueError(f"feed names must be unique: {names}")
    window = int(round(a.window_s * 1e9))
    first = min(int(f.recv_ns[0]) for f in feeds)
    last = max(int(f.recv_ns[-1]) for f in feeds)
    t0 = first - first % window
    index = pd.RangeIndex((last - t0) // window + 1, name="window")
    centers = t0 + index.to_numpy() * window + window // 2
    bounds = {f.name: delay_bounds(f, a) for f in feeds}
    stamped = [f for f in feeds if f.stamped]

    windows = pd.DataFrame({"start_ns": t0 + index.to_numpy() * window}, index=index)
    floors = pd.DataFrame(index=index)
    for f in stamped:
        count, raw = window_floor(f.recv_ns, f.venue_ns, t0, window, index, a)
        clean, spike = despike(raw, a.spike_ms)
        windows[f"n_{f.name}"], windows[f"floor_raw_{f.name}"] = count, raw
        windows[f"spike_{f.name}"], floors[f.name] = spike, clean
    common, level, residual = common_mode(floors)
    windows["common_ms"] = common
    for name in floors:
        windows[f"floor_{name}"], windows[f"resid_{name}"] = floors[name], residual[name]
    steps = find_steps(common, a.step_ms)
    step_window = np.zeros(len(index), dtype=bool)
    for s in steps:
        step_window[[s["before"], s["window"]]] = True
    windows["step"] = step_window

    # Each feed's floor in every window: its own, else the common term plus its level.
    used = pd.DataFrame({name: floors[name].fillna(common + level[name]) for name in floors}, index=index)
    claims = {f.name: f.clock_error_ms for f in stamped}
    W = clock_graph(used, bounds, claims, a.receiver_clock_error_ms)
    D = shortest_paths(W)
    windows["inconsistent"] = (np.diagonal(D, axis1=1, axis2=2) < -TOLERANCE_MS).any(axis=1)
    # Shortest paths in a graph with a negative cycle are not feasible clock bounds.
    D[windows["inconsistent"].to_numpy()] = np.nan
    windows["receiver_lo_ms"], windows["receiver_hi_ms"] = interval(D, TRUE_TIME, RECEIVER)
    for k, name in enumerate(used.columns, start=2):
        windows[f"delta_lo_{name}"], windows[f"delta_hi_{name}"] = interval(D, k, RECEIVER)
        windows[f"venue_lo_{name}"], windows[f"venue_hi_{name}"] = interval(D, TRUE_TIME, k)

    common_values = common.to_numpy(dtype=float)
    messages = {}
    for f in feeds:
        low, high, _ = bounds[f.name]
        w = (f.recv_ns - t0) // window
        c_at = at_receipt(f.recv_ns, centers, common_values) if a.dedrift else None
        c_at = np.zeros(len(f.recv_ns)) if c_at is None else c_at
        out = pd.DataFrame({"row": f.rows, "recv_ns": f.recv_ns})
        drift_ns = np.rint(c_at * NS_PER_MS).astype(np.int64)
        out["known_ns"] = f.recv_ns - drift_ns
        out["drift_ms"] = c_at
        minimum_ns = math.ceil(low * NS_PER_MS)
        if not f.stamped:
            missing = pd.array(np.zeros(len(out), dtype=np.int64), dtype="Int64")
            missing[:] = pd.NA
            out["venue_ns"], out["event_lo_ns"] = missing, missing.copy()
            out["event_hi_ns"] = pd.array(out["known_ns"] - minimum_ns, dtype="Int64")
            out["event_ns"] = out["event_hi_ns"]
            for column in ("recv_minus_venue_ms", "floor_ms", "excess_ms", "offset_lo_ms", "offset_hi_ms"):
                out[column] = np.nan
            out["late"] = out["suspect"] = out["stale"] = False
            out["out_of_sequence"] = out["same_venue_stamp"] = False
            out["receipt_capped"] = out["floor_imputed"] = False
            out["inconsistent"] = False
        else:
            k = 2 + list(used.columns).index(f.name)
            y = (f.recv_ns - f.venue_ns) / NS_PER_MS
            floor_at = at_receipt(f.recv_ns, centers, used[f.name].to_numpy(dtype=float))
            if floor_at is None:   # too sparse for any window: one floor for the whole feed
                floor_at = np.full(len(y), np.quantile(y, a.quantile, method="lower"))
            # Bounds on receiver - venue from this message's floor, intersected with what the other
            # constraints (claims, other feeds) say about this pair of clocks in its window.
            alone = W.copy()
            alone[:, k, RECEIVER] = alone[:, RECEIVER, k] = np.inf
            alt_lo, alt_hi = interval(shortest_paths(alone), k, RECEIVER)
            lo = np.maximum(floor_at - high, alt_lo[w])
            hi = np.minimum(floor_at - low, alt_hi[w])
            # The fitted quantile is not a per-message minimum. Even the fastest rows must
            # obey event <= receipt - minimum delivery. Apply the same clock transform once.
            cap = (f.recv_ns - f.venue_ns - minimum_ns) / NS_PER_MS
            out["receipt_capped"] = hi > (y - low) + 1e-9
            hi = np.minimum(hi, cap)
            invalid = (lo > hi + 1e-9) | windows["inconsistent"].to_numpy()[w]
            lo[invalid] = hi[invalid] = np.nan
            out["inconsistent"] = invalid
            out["floor_imputed"] = floors[f.name].isna().to_numpy()[w]
            middle = np.where(np.isfinite(lo), (np.where(np.isfinite(lo), lo, 0.0) + hi) / 2, hi)
            excess = y - floor_at
            out["venue_ns"] = pd.array(f.venue_ns, dtype="Int64")
            reference = f.venue_ns - drift_ns
            out["event_lo_ns"] = shifted(reference, lo)
            out["event_hi_ns"] = shifted(reference, hi)
            out["event_ns"] = shifted(reference, middle)
            out["recv_minus_venue_ms"] = y
            out["floor_ms"] = floor_at
            out["excess_ms"] = excess
            out["offset_lo_ms"], out["offset_hi_ms"] = lo, hi
            out["late"] = excess > a.late_ms
            out["suspect"] = excess < -a.late_ms
            # A regression can also arise from reordering or multiplexed instruments.
            # Equal stamps alone neither imply a duplicate nor establish causal order.
            out["out_of_sequence"] = np.r_[False, f.venue_ns[1:] < np.maximum.accumulate(f.venue_ns)[:-1]]
            out["same_venue_stamp"] = np.r_[False, f.venue_ns[1:] == f.venue_ns[:-1]]
            out["stale"] = out["out_of_sequence"]  # backward-compatible column
            enough = windows[f"n_{f.name}"] >= a.min_count
            windows[f"late_share_{f.name}"] = out["late"].groupby(w).mean().reindex(index).where(enough)
            fresh = ~out["stale"].to_numpy()
            windows[f"late_fresh_share_{f.name}"] = (out["late"][fresh].groupby(w[fresh]).mean()
                                                     .reindex(index).where(enough))
        out["step_window"] = step_window[w]
        messages[f.name] = out

    pairs = {}
    for (i, A), (j, B) in combinations(enumerate(used.columns, start=2), 2):
        lo, hi = interval(D, i, j)    # B's clock minus A's clock
        pairs[(A, B)] = pd.DataFrame({"floor_difference_ms": floors[A] - floors[B],
                                      "offset_lo_ms": lo, "offset_hi_ms": hi}, index=index)
    return Fit(a, t0, window, bounds, windows, messages, pairs, level, steps, [f.name for f in stamped],
               {f.name: f for f in feeds})
