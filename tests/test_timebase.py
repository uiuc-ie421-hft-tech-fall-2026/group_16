"""The clock-and-delay model (tools/timebase) against feeds whose clocks and delays are known."""

from dataclasses import replace
import unittest
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from tools.timebase.geo import FIBER_INDEX, SITES, great_circle_km, one_way_ms
from tools.timebase.model import (NS_PER_MS, RECEIVER, TRUE_TIME, Assumptions, Feed, clock_graph, fit, interval,
                                  shortest_paths)
from tools.timebase.simulate import Scenario, simulate
from tools.timebase.adapters import nanoseconds, recorder_block, table

ASSUME = dict(receiver_site="Champaign")


def matched(result, truth, name):
    """The model's rows for one feed and the true values in the same order."""
    m = result.messages[name]
    return m, truth["messages"][name].iloc[m["row"].to_numpy()].reset_index(drop=True)


def as_float(column):
    return column.to_numpy(dtype="float64", na_value=np.nan)


class Simulated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.feeds, cls.truth = simulate()
        cls.result = fit(cls.feeds, Assumptions(**ASSUME))

    def clean(self, m, t):
        """Messages away from a clock step and with a correct venue stamp."""
        return ~m["step_window"].to_numpy() & ~t["bad_stamp"].to_numpy()

    def test_offset_bounds_contain_the_true_offset(self):
        for name in ("binance", "polymarket"):
            m, t = matched(self.result, self.truth, name)
            true = (t["receiver_ms"] - t["venue_ms"]).to_numpy()
            inside = (m["offset_lo_ms"].to_numpy() <= true) & (true <= m["offset_hi_ms"].to_numpy())
            self.assertEqual(inside[self.clean(m, t)].mean(), 1.0, name)

    def test_event_bounds_contain_the_true_event(self):
        for name in ("binance", "polymarket"):
            m, t = matched(self.result, self.truth, name)
            # the true event on the reference clock: receiver clock at the event, minus the estimated drift
            true = t["event_receiver_ns"].to_numpy() - np.round(m["drift_ms"].to_numpy() * NS_PER_MS)
            lo, hi = as_float(m["event_lo_ns"]), as_float(m["event_hi_ns"])
            inside = (lo - 1e3 <= true) & (true <= hi + 1e3)
            self.assertEqual(inside[self.clean(m, t)].mean(), 1.0, name)

    def test_receipt_only_feed_gets_a_sound_upper_bound(self):
        m, t = matched(self.result, self.truth, "coinbase")
        true = t["event_receiver_ns"].to_numpy() - np.round(m["drift_ms"].to_numpy() * NS_PER_MS)
        self.assertTrue((true <= as_float(m["event_hi_ns"]) + 1e3).all())
        self.assertTrue(m["event_lo_ns"].isna().all())

    def test_common_movement_tracks_the_receiver_clock(self):
        w = self.result.windows
        centers = self.result.t0_ns + (w.index.to_numpy() + .5) * self.result.window_ns
        error = (w["common_ms"] - np.interp(centers, self.truth["grid_ns"], self.truth["receiver_ms"])).dropna()
        error = error[~w["step"].reindex(error.index).to_numpy()]
        self.assertLess((error - error.median()).abs().quantile(.99), 3.0)

    def test_receiver_step_is_found(self):
        steps = self.result.steps
        self.assertEqual(len(steps), 1)
        self.assertAlmostEqual(steps[0]["size_ms"], 40, delta=3)
        self.assertIn(steps[0]["window"], (60, 61))

    def test_late_messages_are_flagged(self):
        for name in ("binance", "polymarket"):
            m, t = matched(self.result, self.truth, name)
            ok = self.clean(m, t)
            late, excess = m["late"].to_numpy()[ok], t["excess_ms"].to_numpy()[ok]
            self.assertGreater(late[excess > 110].mean(), .999, name)
            self.assertGreater((excess[late] > 90).mean(), .999, name)

    def test_bad_venue_stamps_are_suspect(self):
        m, t = matched(self.result, self.truth, "binance")
        self.assertGreater(m["suspect"].to_numpy()[t["bad_stamp"].to_numpy()].mean(), .8)
        self.assertLess(m["suspect"].mean(), 1e-3)

    def test_empty_bounds_mark_only_bad_stamps(self):
        for name in ("binance", "polymarket"):
            m, t = matched(self.result, self.truth, name)
            empty, bad = m["inconsistent"].to_numpy(dtype=bool), t["bad_stamp"].to_numpy()
            self.assertGreater(empty.sum(), 0, name)
            self.assertFalse((empty & ~bad).any(), name)
            self.assertGreater(empty[bad].mean(), .9, name)

    def test_pair_offset_contains_truth_and_floor_difference_is_steady(self):
        lo, hi = self.result.offset_ms("binance", "polymarket")
        true = -2.0 - 3.0     # polymarket clock - binance clock
        ok = ~self.result.windows["step"]
        self.assertTrue(((lo[ok] <= true) & (true <= hi[ok])).all())
        difference = self.result.pairs[("binance", "polymarket")]["floor_difference_ms"].dropna()
        self.assertLess(difference.quantile(.95) - difference.quantile(.05), 2.0)
        lag_lo, lag_hi = self.result.lag_interval_ms("binance", "polymarket", 100.0)
        self.assertLessEqual(lag_lo, 105.0)
        self.assertGreaterEqual(lag_hi, 105.0)

    def test_tape_keeps_every_message_in_receipt_order(self):
        tape = self.result.tape()
        self.assertEqual(len(tape), sum(len(f.recv_ns) for f in self.feeds))
        self.assertTrue(tape["known_ns"].is_monotonic_increasing)
        self.assertEqual(str(tape["event_ns"].dtype), "Int64")


class Invariance(unittest.TestCase):
    def test_a_constant_venue_clock_error_leaves_event_times_unchanged(self):
        feeds, _ = simulate(Scenario(hours=.5, receiver_steps=()))
        shifted = [Feed(f.name, f.recv_ns, None if f.venue_ns is None else f.venue_ns + 250 * NS_PER_MS,
                        site=f.site) if f.name == "binance" else f for f in feeds]
        before = fit(feeds, Assumptions(**ASSUME)).messages["binance"]
        after = fit(shifted, Assumptions(**ASSUME)).messages["binance"]
        for column in ("event_lo_ns", "event_hi_ns", "event_ns"):
            # Invalid synthetic stamps have no feasible event time before or after a constant offset.
            self.assertTrue(after[column].isna().equals(before[column].isna()))
            self.assertLessEqual((after[column] - before[column]).abs().max(), 1, column)
        self.assertAlmostEqual((after["offset_hi_ms"] - before["offset_hi_ms"]).median(), -250, places=6)


class Claims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.feeds, cls.truth = simulate(Scenario(hours=1, receiver_steps=()))

    def with_claims(self, receiver, venue):
        feeds = [Feed(f.name, f.recv_ns, f.venue_ns, site=f.site, clock_error_ms=venue) if f.stamped else f
                 for f in self.feeds]
        return fit(feeds, Assumptions(receiver_clock_error_ms=receiver, **ASSUME))

    def test_true_claims_tighten_the_bounds_and_still_hold(self):
        receiver = float(np.abs(self.truth["receiver_ms"]).max()) + 1
        result = self.with_claims(receiver, 4.0)
        self.assertEqual(result.windows["inconsistent"].sum(), 0)
        lo, hi = result.offset_ms("binance", "polymarket")
        self.assertTrue(((lo <= -5) & (-5 <= hi)).all())
        self.assertLessEqual((hi - lo).max(), 16.0 + 1e-9)     # |venue - venue| <= 4 + 4
        m, t = matched(result, self.truth, "binance")
        true = (t["receiver_ms"] - t["venue_ms"]).to_numpy()
        ok = ~t["bad_stamp"].to_numpy()
        inside = (m["offset_lo_ms"].to_numpy() <= true) & (true <= m["offset_hi_ms"].to_numpy())
        self.assertEqual(inside[ok].mean(), 1.0)

    def test_claims_that_contradict_physics_are_flagged(self):
        # the receiver's clock runs 200 ms ahead, so a 0.5 ms claim on every clock cannot hold
        feeds, _ = simulate(Scenario(hours=1, receiver_steps=((0.0, 200.0),)))
        feeds = [Feed(f.name, f.recv_ns, f.venue_ns, site=f.site, clock_error_ms=.5) if f.stamped else f
                 for f in feeds]
        result = fit(feeds, Assumptions(receiver_clock_error_ms=.5, **ASSUME))
        w = result.windows
        self.assertTrue(w["inconsistent"][w["n_binance"] >= 20].all())    # an empty window contradicts nothing
        self.assertEqual(result.messages["binance"]["inconsistent"].mean(), 1.0)
        self.assertTrue(result.messages["binance"]["event_ns"].isna().all())
        self.assertTrue(result.pairs[("binance", "polymarket")].loc[
            w["inconsistent"], ["offset_lo_ms", "offset_hi_ms"]].isna().all().all())
        self.assertEqual(result.lag_interval_ms("binance", "polymarket", 100, window=1),
                         (-np.inf, np.inf))


class FixedDelay(unittest.TestCase):
    """A delay of fixed size that the route cap does not allow for: the shift argument under Limits in the README."""

    @staticmethod
    def slower(scenario, extra_ms, name="binance"):
        return replace(scenario, venues=tuple(replace(v, processing_ms=v.processing_ms + extra_ms)
                                              if v.name == name else v for v in scenario.venues))

    @staticmethod
    def geometry(scenario, name):
        """(true floor delay, physical lower bound, default cap) in ms for one simulated venue."""
        v = next(v for v in scenario.venues if v.name == name)
        km = great_circle_km(SITES[v.site], SITES[scenario.receiver_site])
        a = Assumptions(**ASSUME)
        fiber = one_way_ms(km, FIBER_INDEX)
        return v.route_factor * fiber + v.processing_ms, one_way_ms(km, 1.0), a.route_factor * fiber + a.processing_ms

    def flagged_share(self, base, extra, receiver_claim):
        """Share of populated windows found inconsistent with true 5 ms claims on both venue clocks."""
        feeds, _ = simulate(self.slower(base, extra))
        feeds = [Feed(f.name, f.recv_ns, f.venue_ns, site=f.site, clock_error_ms=5.0) if f.stamped else f
                 for f in feeds]
        w = fit(feeds, Assumptions(receiver_clock_error_ms=receiver_claim, **ASSUME)).windows
        return w["inconsistent"][w["n_binance"] >= 20].mean()

    def test_without_claims_nothing_objects_and_the_intervals_miss(self):
        # 60 ms more Binance processing puts its fastest route about 32 ms past the cap. Making every delay longer,
        # every event earlier and the venue clock ahead by one amount leaves each stamp pair unchanged.
        base = Scenario(hours=.5, receiver_steps=())
        runs = []
        for extra in (0, 60):
            feeds, truth = simulate(self.slower(base, extra))
            result = fit(feeds, Assumptions(**ASSUME))
            self.assertEqual(result.windows["inconsistent"].sum(), 0)
            runs.append(matched(result, truth, "binance"))
        (m0, _), (m, t) = runs
        # Wrong stamps still conflict with their floor, the same ones as before: a message and its floor move together.
        self.assertTrue(np.array_equal(m["inconsistent"].to_numpy(), m0["inconsistent"].to_numpy()))
        ok = ~t["bad_stamp"].to_numpy()
        self.assertFalse(m["inconsistent"].to_numpy()[ok].any())
        true = (t["receiver_ms"] - t["venue_ms"]).to_numpy()
        self.assertGreater((true < m["offset_lo_ms"].to_numpy())[ok].mean(), .99)    # nonempty, yet wrong

    def test_venue_claims_flag_it_only_past_the_predicted_onset(self):
        # Through Polymarket a contradiction needs v > (D_pm - L_pm) + e_b + e_pm + (x_b - x_pm), where v is how far
        # Binance's floor delay exceeds its cap. True 5 ms claims on both venue clocks put the onset near 69 ms.
        base = Scenario(hours=1, receiver_steps=())
        d_b, _, u_b = self.geometry(base, "binance")
        d_pm, l_pm, _ = self.geometry(base, "polymarket")
        x = {v.name: v.clock_ms for v in base.venues}
        onset = (u_b - d_b) + (d_pm - l_pm) + 2 * 5.0 + (x["binance"] - x["polymarket"])
        self.assertAlmostEqual(onset, 69.15, delta=.05)
        self.assertEqual(self.flagged_share(base, onset - 4, None), 0)
        self.assertGreater(self.flagged_share(base, onset + 4, None), .9)

    def test_a_receiver_clock_claim_lowers_the_onset(self):
        # Receiver held at true time and claimed within 1 ms: v > e_r + e_b - (x_r - x_b), about 37 ms.
        base = Scenario(hours=1, receiver_steps=(), receiver_rate_ms_per_hour=0.0, receiver_walk_ms=0.0)
        d_b, _, u_b = self.geometry(base, "binance")
        onset = (u_b - d_b) + 1.0 + 5.0 + next(v.clock_ms for v in base.venues if v.name == "binance")
        self.assertAlmostEqual(onset, 37.13, delta=.05)
        self.assertEqual(self.flagged_share(base, onset - 4, 1.0), 0)
        self.assertGreater(self.flagged_share(base, onset + 4, 1.0), .9)


class Graph(unittest.TestCase):
    def solve(self, claim_a):
        floors = pd.DataFrame({"a": [100.0], "b": [60.0]})
        bounds = {"a": (30.0, 80.0, None), "b": (20.0, 50.0, None)}
        return shortest_paths(clock_graph(floors, bounds, {"a": claim_a, "b": None}, 5.0))

    def test_hand_worked_bounds(self):
        D = self.solve(20.0)
        a, b = 2, 3
        self.assertEqual([float(v[0]) for v in interval(D, TRUE_TIME, RECEIVER)], [0.0, 5.0])
        self.assertEqual([float(v[0]) for v in interval(D, a, RECEIVER)], [20.0, 25.0])
        self.assertEqual([float(v[0]) for v in interval(D, TRUE_TIME, a)], [-20.0, -15.0])
        self.assertEqual([float(v[0]) for v in interval(D, a, b)], [-20.0, 15.0])

    def test_contradiction_is_a_negative_cycle(self):
        D = self.solve(5.0)
        self.assertTrue((np.diagonal(D, axis1=1, axis2=2) < 0).any())


class Edges(unittest.TestCase):
    def test_low_quantile_cannot_put_a_fast_message_after_its_receipt(self):
        recv = 1_800_000_000_000_000_000 + np.arange(1000) * NS_PER_MS
        delays = np.full(1000, 80 * NS_PER_MS)
        delays[0] -= 12 * NS_PER_MS
        for floor in (0., 1.0456789):
            f = Feed("test", recv, recv - delays, min_delay_ms=floor)
            m = fit([f]).messages["test"]
            self.assertEqual(int(m["receipt_capped"].sum()), 1)
            self.assertTrue((m["event_hi_ns"] <= m["known_ns"] - np.ceil(floor * NS_PER_MS).astype(int)).all())
            self.assertEqual(m["event_ns"].iloc[0], m["known_ns"].iloc[0] - int(np.ceil(floor * NS_PER_MS)))
            self.assertEqual(m["excess_ms"].iloc[0], -12.0)

    def test_impossible_message_bound_does_not_destroy_entire_window(self):
        recv = np.arange(1000) * NS_PER_MS
        venue = recv - 50 * NS_PER_MS
        venue[10] += 40 * NS_PER_MS
        f = Feed("test", recv, venue, min_delay_ms=20, max_floor_delay_ms=30)
        result = fit([f])
        self.assertFalse(result.windows["inconsistent"].any())
        m = result.messages["test"]
        self.assertEqual(int(m["inconsistent"].sum()), 1)
        self.assertTrue(m.loc[10, ["event_lo_ns", "event_ns", "event_hi_ns"]].isna().all())
        self.assertTrue(m["recv_ns"].equals(pd.Series(recv)))

    def test_receipt_order_is_invariant_to_an_extreme_drift_fit(self):
        recv = np.arange(160) * NS_PER_MS
        venue = recv - (np.arange(160) // 40) * 80 * NS_PER_MS
        fit_ = fit([Feed("test", recv, venue)], Assumptions(window_s=.04))
        self.assertFalse(fit_.tape()["known_ns"].is_monotonic_increasing)
        self.assertTrue(fit_.tape()["recv_ns"].is_monotonic_increasing)

    def test_tied_stamps_do_not_imply_a_duplicate(self):
        recv = np.array([10, 20, 30, 40])
        venue = np.array([10, 10, 9, 11])
        m = fit([Feed("test", recv, venue)]).messages["test"]
        self.assertEqual(m["same_venue_stamp"].tolist(), [False, True, False, False])
        self.assertEqual(m["out_of_sequence"].tolist(), [False, False, True, False])
        self.assertTrue(m["out_of_sequence"].equals(m["stale"]))

    def test_same_window_lag_bounds_and_envelope(self):
        ns = np.arange(120) * 10**9
        a = Feed("a", ns, ns - np.repeat([50, 60], 60)*NS_PER_MS, min_delay_ms=10, max_floor_delay_ms=20)
        b = Feed("b", ns, ns - 40*NS_PER_MS, min_delay_ms=10, max_floor_delay_ms=20)
        result = fit([a, b])
        self.assertEqual(result.lag_interval_ms("a", "b", 100., window=0), (80., 100.))
        self.assertEqual(result.lag_interval_ms("a", "b", 100., window=1), (70., 90.))
        self.assertEqual(result.lag_interval_ms("a", "b", 100.), (70., 100.))
        self.assertEqual(result.lag_interval_ms("b", "a", -100.), (-100., -70.))

    def test_invalid_configuration_and_missing_receipts_fail_closed(self):
        with self.assertRaises(ValueError):
            Assumptions(quantile=1.1)
        with self.assertRaises(ValueError):
            Assumptions(receiver_site="92,0")
        with self.assertRaises(ValueError):
            Assumptions(receiver_clock_error_ms=-1)
        with self.assertRaises(ValueError):
            fit([Feed("a", [0], [0], clock_error_ms=-1)])
        with self.assertRaises(ValueError):
            Feed("a", [np.iinfo(np.int64).min])
        with self.assertRaises(ValueError):
            Feed("a", np.array([1.8e18]))
        with self.assertRaises(ValueError):
            nanoseconds(pd.Series([1.8e18, np.nan]))

    def test_nullable_integer_input_does_not_round_or_zero_fill_nanoseconds(self):
        raw = "feed,recv,venue\na,1800000000000000001,1799999999999999999\nb,1800000000000000002,\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ticks.csv"
            path.write_text(raw)
            a, b = table(path)
            self.assertEqual(a.venue_ns.tolist(), [1799999999999999999])
            self.assertEqual(b.recv_ns.tolist(), [1800000000000000002])
            self.assertIsNone(b.venue_ns)
            path.write_text(raw.replace("1800000000000000002", ""))
            with self.assertRaisesRegex(ValueError, "missing receipt"):
                table(path)

    def test_the_autumn_files_become_two_feeds_of_distinct_messages(self):
        day = pd.Timestamp("2026-10-17", tz="UTC").value // 1_000_000  # ms
        hour = 3_600_000
        with tempfile.TemporaryDirectory() as folder:
            for name, rows in (
                ("btc", {"receivedTimestampMs": [day + hour + 9, day + hour + 5, day + hour + 5, day + hour - 1],
                         "exchangeTimestampMs": [day + 7, day + 4, day + 3, day + 1]}),
                ("polymarket", {"receivedTimestampMs": [day + hour + 5, day + hour + 5, day + hour + 6, day + 2 * hour],
                                "exchangeTimestampMs": [day + 2, day + 2, day + 3, day + 4],
                                "eventType": ["price_change", "price_change", "book", "price_change"]}),
            ):
                (Path(folder) / name).mkdir()
                pq.write_table(pa.table(rows), Path(folder) / name / "2026-10-17.parquet")
            (binance, polymarket), notes = recorder_block(folder, "2026-10-17", hour=1, hours=1)
        # Receipts in the same millisecond are ordered by venue stamp. Repeated pairs count once.
        self.assertEqual((binance.recv_ns // NS_PER_MS - day - hour).tolist(), [5, 5, 9])
        self.assertEqual((binance.venue_ns // NS_PER_MS - day).tolist(), [3, 4, 7])
        self.assertEqual((polymarket.recv_ns // NS_PER_MS - day - hour).tolist(), [5])
        self.assertEqual((notes["polymarket"]["rows"], notes["polymarket"]["messages"]), (2, 1))

    def test_a_sparse_feed_falls_back_to_one_floor(self):
        recv = np.arange(10, dtype=np.int64) * 10**9
        result = fit([Feed("sparse", recv + 70 * NS_PER_MS, recv)])
        m = result.messages["sparse"]
        self.assertTrue(np.allclose(m["floor_ms"], 70))
        self.assertTrue(m["event_lo_ns"].isna().all())     # no sites: no upper bound on the delay

    def test_a_stamp_older_than_one_already_received_is_stale(self):
        recv = np.arange(40, dtype=np.int64) * 10**8
        venue = recv - 50 * NS_PER_MS
        venue[20] -= 400 * NS_PER_MS            # a quote re-sent with its old stamp
        m = fit([Feed("venue", recv, venue)]).messages["venue"]
        self.assertEqual(np.flatnonzero(m["stale"]).tolist(), [20])
        self.assertTrue(m["late"].iloc[20])

    def test_tokyo_london_fiber_time(self):
        km = great_circle_km(SITES["Tokyo"], SITES["London"])
        self.assertAlmostEqual(one_way_ms(km, FIBER_INDEX), 46.9, delta=.1)


class Archive(unittest.TestCase):
    """tools/timebase/pmdata.py: exact stamps, per-minute floors and the placebo-switch comparison."""

    def test_load_keeps_nanoseconds_exact_and_drops_missing_stamps(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        from tools.timebase.pmdata import load
        recv = [1_786_924_800_123_457, None, 1_786_924_800_200_001, 1_786_924_800_300_000]
        venue = [1_786_924_800_120_000, 1_786_924_800_150_000, None, 1_786_924_800_299_000]
        kinds = ["price_change", "book", "book", None]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "l2.parquet"
            pq.write_table(pa.table({"local_timestamp": pa.array(recv, pa.timestamp("us")),
                                     "timestamp": pa.array(venue, pa.timestamp("us")),
                                     "event_type": pa.array(kinds)}), path)
            r, v, masks, n = load(path, "local_timestamp", "timestamp", kinds=("price_change", "book"))
        self.assertEqual(n, 2)
        self.assertEqual(r.tolist(), [1_786_924_800_123_457_000, 1_786_924_800_300_000_000])
        self.assertEqual(v.tolist(), [1_786_924_800_120_000_000, 1_786_924_800_299_000_000])
        self.assertEqual(masks["price_change"].tolist(), [True, False])
        self.assertEqual(masks["book"].tolist(), [False, False])

    def test_minute_stats_floor_late_share_and_duplicates(self):
        from tools.timebase.pmdata import MINUTE, minute_stats
        start = 29_782_080                                   # an epoch minute
        offsets = np.arange(100) * 500 * NS_PER_MS           # 100 messages over 50 s
        recv = start * MINUTE + offsets + 10 * NS_PER_MS
        delay = np.full(100, 4.0)
        delay[:3] = 3.0                                      # the fastest messages set the 1% floor
        delay[-10:] = 150.0                                  # ten late messages
        venue = recv - (delay * NS_PER_MS).astype(np.int64)
        recv, venue = np.r_[recv, recv[:5]], np.r_[venue, venue[:5]]   # repeated pairs count once
        out = minute_stats("x", recv, venue, start, start + 2, Assumptions())
        self.assertEqual(out.loc[start, "n_x"], 100)
        self.assertEqual(out.loc[start, "floor_raw_x"], 3.0)
        self.assertEqual(out.loc[start, "min_x"], 3.0)
        self.assertAlmostEqual(out.loc[start, "late_x"], .10)
        self.assertTrue(np.isnan(out.loc[start + 1, "floor_raw_x"]))   # empty minute: no floor

    def test_change_and_placebo_switch(self):
        from tools.timebase.pmdata import change, event_test
        minutes = pd.RangeIndex(0, 10 * 1440)
        series = pd.Series(4.0, index=minutes)
        event = 3 * 1440 + 660                               # 11:00 on day 3
        series[event:] += 2.0                                # a lasting 2 ms step at the event
        days = [d * 1440 + 660 for d in range(10) if d != 3]
        self.assertEqual(change(series, event, 60), 2.0)
        self.assertIsNone(change(series.where(minutes >= event), event, 60))   # no data before the event
        result = event_test(series, event, days, 60)
        self.assertTrue(result["outside_placebo_range"])
        self.assertEqual(result["placebo_abs_max"], 0.0)
        self.assertAlmostEqual(result["p_value"], 1 / 10)



class ArchiveChecks(unittest.TestCase):
    """tools/timebase/pmdata_checks.py: the C4 and C5 follow-ups."""

    @staticmethod
    def frame(rows, columns):
        d = pd.DataFrame(rows, columns=columns)
        for c in ("market_slug", "pc_side", "outcome"):
            if c in d:
                d[c] = d[c].astype("category")
        return d

    def test_fill_pairing_uses_level_size_and_nearest_stamp(self):
        from tools.timebase.pmdata_checks import fills
        ms = 1000
        changes = self.frame([
            ("m", 1_000 * ms, 1_004 * ms, .53, 40.0, "SELL"),
            ("m", 1_100 * ms, 1_105 * ms, .53, 30.0, "SELL"),   # shrinks the 0.53 level by 10
            ("m", 1_150 * ms, 1_154 * ms, .53, 25.0, "SELL"),   # shrinks it by 5: wrong size
            ("m", 1_400 * ms, 1_404 * ms, .53, 15.0, "SELL"),   # shrinks it by 10 again, farther away
            ("m", 1_000 * ms, 1_003 * ms, .50, 20.0, "BUY"),
            ("m", 1_190 * ms, 1_193 * ms, .50, 10.0, "BUY"),    # shrinks 0.50 by 10, the wrong level
        ], ["market_slug", "timestamp", "local_timestamp", "pc_price", "pc_size", "pc_side"])
        trades = self.frame([
            ("m", 1_200 * ms, 1_310 * ms, "no", .47, 10.0),     # "no" at 0.47 sits at the "yes" level 0.53
            ("m", 5_000 * ms, 5_010 * ms, "yes", .53, 10.0),    # nothing within a second
            ("x", 1_200 * ms, 1_205 * ms, "yes", .53, 10.0),    # a market with no book changes
        ], ["market_slug", "timestamp", "local_timestamp", "outcome", "price", "size"])
        n, stamp_gap, receipt_gap = fills(changes, trades)
        self.assertEqual(n, 2)
        np.testing.assert_allclose(stamp_gap, [-100.0])        # change at 1,100 ms, trade at 1,200 ms
        np.testing.assert_allclose(receipt_gap, [205.0])       # trade received at 1,310, change at 1,105

    def test_pairing_precision_labels_reuse_one_to_one_side_and_shifted_chance(self):
        import json
        from tools.timebase.pmdata_checks import fills
        from tools.timebase.pmdata_pairing import (SHIFTS_S, Day, binned_median, histogram, score, summarize)
        ms = 1000
        changes = self.frame([
            ("m", 0, 5, .50, 100.0, "SELL"),
            ("m", 900 * ms, 905 * ms, .50, 90.0, "SELL"),       # ask 0.50 shrinks by 10
            ("m", 950 * ms, 955 * ms, .50, 80.0, "SELL"),       # and by 10 again
            ("m", 0, 4, .40, 50.0, "BUY"),
            ("m", 2_000 * ms, 2_004 * ms, .40, 45.0, "BUY"),    # bid 0.40 shrinks by 5
            ("m", 5_000 * ms, 5_006 * ms, .50, 70.0, "SELL"),   # ask 0.50 shrinks by 10, seconds later
        ], ["market_slug", "timestamp", "local_timestamp", "pc_price", "pc_size", "pc_side"])
        trades = self.frame([
            ("m", 1_000 * ms, 1_090 * ms, "yes", .50, 10.0, "BUY"),   # two candidates
            ("m", 1_100 * ms, 1_180 * ms, "yes", .50, 10.0, "BUY"),   # the same two: reuses the first's choice
            ("m", 2_080 * ms, 2_150 * ms, "no", .60, 5.0, "BUY"),     # "no" at 0.60 = yes bid 0.40: one-to-one
        ], ["market_slug", "timestamp", "local_timestamp", "outcome", "price", "size", "side"])
        d = Day(changes, trades, max(abs(k) for k in SHIFTS_S) * 1_000_000)
        s = score(d)
        np.testing.assert_allclose(s["gap_ms"], [-50.0, -150.0, -80.0])
        np.testing.assert_allclose(s["receipt_ms"], [135.0, 225.0, 146.0])
        self.assertEqual(s["shared"].tolist(), [True, True, False])
        self.assertEqual(s["one"].tolist(), [False, False, True])
        self.assertEqual(s["right_side"].tolist(), [True, True, True])   # yes buy: ask; no buy: bid
        n, stamp_gap, receipt_gap = fills(changes, trades)              # the C5 function agrees exactly
        self.assertEqual(n, 3)
        self.assertTrue(np.array_equal(stamp_gap, s["gap_ms"]) and np.array_equal(receipt_gap, s["receipt_ms"]))
        moved = score(d, 3_000_000)                                     # 3 s later only the far shrink is in reach
        np.testing.assert_allclose(moved["gap_ms"], [1000.0, 900.0])
        self.assertEqual(moved["one"].tolist(), [False, False])
        self.assertEqual(binned_median(histogram(np.full(10, -95.0))), -95.0)
        out = summarize([s], {k: [score(d, k * 1_000_000)] for k in SHIFTS_S}, {}, True)
        json.dumps(out)
        self.assertEqual(out["c5_check"]["paired"], 3)
        self.assertEqual(out["pairs"]["one_to_one"]["pairs"], 1)
        self.assertEqual(out["reuse"]["paired_trades_whose_change_another_trade_chose"], round(2 / 3, 4))
        self.assertEqual(out["chance"]["real_share"]["all"], 1.0)
        self.assertEqual(out["shifted"]["+3"]["all_share"], round(2 / 3, 4))

    def test_same_stamp_control_counts_any_change(self):
        from tools.timebase.pmdata_checks import paired
        changes = self.frame([("m", 1000, 1500), ("m", 1000, 1400), ("m", 3000, 3300)],
                             ["market_slug", "timestamp", "local_timestamp"])
        trades = self.frame([("m", 1000, 2400), ("m", 2000, 2600)], ["market_slug", "timestamp", "local_timestamp"])
        n, found = paired(changes, trades, offsets_ms=(0, 1))
        self.assertEqual(n, 2)
        self.assertEqual(found[0][0], 1)
        np.testing.assert_allclose(found[0][1], [1.0])         # earliest change receipt (1,400 us) is used
        self.assertEqual(found[1][0], 1)                       # the change 1 ms after the second trade
        np.testing.assert_allclose(found[1][1], [-0.7])

    def test_matched_floors_use_the_trade_count(self):
        from tools.timebase.pmdata_checks import minute_floors
        rng = np.random.default_rng(0)
        changes = {0: np.arange(1000, dtype=float)}            # a minute of 1,000 price changes: 0..999 ms
        trades = {0: np.full(100, 3.0)}
        f = minute_floors(changes, trades, rng, draws=5, min_trades=20)
        self.assertEqual(f.loc[0, "n_trade"], 100)
        self.assertEqual(f.loc[0, "trade_q01"], 3.0)
        self.assertEqual(f.loc[0, "change_q01"], 9.0)          # "lower" 1% of 1,000 values
        # 100 values drawn from 0..999: the 1% "lower" quantile is the smallest, near 10 on average
        self.assertGreater(f.loc[0, "change_q01_matched"], 0.0)
        self.assertLess(f.loc[0, "change_q01_matched"], 40.0)
        self.assertTrue(minute_floors(changes, {0: np.ones(10)}, rng).empty)   # too few trades

    def test_low_spans_bridge_short_recoveries(self):
        from tools.timebase.pmdata_checks import low_spans
        counts = np.full(600, 100)
        counts[100:200] = 0
        counts[230:300] = 0                                    # 30 s of normal flow in between: bridged
        counts[500:520] = 0                                    # far away: a separate span
        spans = low_spans(counts, usual=100, share=.1, width=10, bridge=60)
        self.assertEqual(len(spans), 2)
        self.assertLessEqual(abs(spans[0][0] - 100), 5)
        self.assertLessEqual(abs(spans[0][1] - 299), 5)
        self.assertLessEqual(abs(spans[1][0] - 500), 5)
        self.assertEqual(low_spans(np.full(60, 100), usual=100), [])

if __name__ == "__main__":
    unittest.main()
