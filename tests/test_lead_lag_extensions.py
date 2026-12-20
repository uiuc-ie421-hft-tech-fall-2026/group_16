"""Checks for the placebo, Kaplan–Meier, re-anchoring, Hayashi–Yoshida and trade-loading extensions."""

from datetime import date
from decimal import Decimal
import gzip
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

import numpy as np

from tools.fetch_speed_bump_data import days, sources
from tools.speed_bump.hy_lead_lag import hy_by_hour, intervals
from tools.speed_bump.lead_lag import GAP, Quote, measure
from tools.speed_bump.live_analysis import TENOR, Run, score, with_silence
from tools.speed_bump.lead_lag_rigor import crossing, km_cdf, label, remeasure
from tools.speed_bump.tape import SECOND, read_agg_trades, side_mid

DAY = "2026-08-20"
START = int(np.datetime64(DAY, "us").astype(np.int64))


def archive(folder, rows, header=None):
    path = Path(folder) / f"BTCUSDT-aggTrades-{DAY}.zip"
    text = io.StringIO()
    if header:
        text.write(header + "\n")
    for row in rows:
        text.write(",".join(str(x) for x in row) + "\n")
    with zipfile.ZipFile(path, "w") as zipped:
        zipped.writestr(path.stem + ".csv", text.getvalue())
    return path


class TradeLoadingTests(unittest.TestCase):
    def test_spot_microseconds_without_header(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = [(1, "63000.5", "0.1", 1, 1, START + 2_500, "False", "True"),
                    (2, "63001.0", "0.2", 2, 2, START + 1_000, "True", "True")]
            times, prices = read_agg_trades(archive(folder, rows), DAY)
        self.assertEqual(times.tolist(), [START + 1_000, START + 2_500])
        self.assertEqual(prices.tolist(), [63001.0, 63000.5])

    def test_futures_milliseconds_with_header(self):
        with tempfile.TemporaryDirectory() as folder:
            header = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"
            rows = [(7, "63010.1", "0.5", 9, 9, START // 1000 + 3, "true")]
            times, prices = read_agg_trades(archive(folder, rows, header), DAY)
        self.assertEqual(times.tolist(), [START + 3_000])
        self.assertEqual(prices.tolist(), [63010.1])

    def test_side_mid_removes_bounce_across_a_wide_spread(self):
        times = np.asarray([0, 1, 2, 3, 4, 2_000_000])
        prices = np.asarray([72000.0, 72042.0, 72000.0, 72042.0, 72044.0, 72100.0])
        buyer_maker = np.asarray([True, False, True, False, False, False])
        t, mid = side_mid(times, prices, buyer_maker)
        self.assertEqual(t.tolist(), [1, 2, 3, 4])
        self.assertEqual(mid.tolist(), [72021.0, 72021.0, 72021.0, 72022.0])

    def test_futures_side_column_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            header = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"
            rows = [(7, "63010.1", "0.5", 9, 9, START // 1000 + 3, "true"),
                    (8, "63010.2", "0.5", 10, 10, START // 1000 + 4, "false")]
            _, _, side = read_agg_trades(archive(folder, rows, header), DAY, with_side=True)
        self.assertEqual(side.tolist(), [True, False])

    def test_wrong_day_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = [(1, "63000.5", "0.1", 1, 1, START + 5 * 86_400_000_000, "False", "True")]
            with self.assertRaises(ValueError):
                read_agg_trades(archive(folder, rows), DAY)


class DateGuardTests(unittest.TestCase):
    def test_widened_guard_accepts_the_pinned_release_dates_only(self):
        self.assertEqual(list(days("2026-08-08", "2026-08-09")), ["2026-08-08", "2026-08-09"])
        with self.assertRaises(ValueError):
            list(days("2026-08-07", "2026-08-09"))
        with self.assertRaises(ValueError):
            list(days("2026-08-20", "2026-08-22"))

    def test_perpetual_sources_are_binance_archives_only(self):
        names = [name for name, _ in sources([date(2026, 8, 20).isoformat()], perp=True)]
        self.assertEqual(names, [f"um/BTCUSDT-aggTrades-{DAY}.zip", f"um/BTCUSDT-aggTrades-{DAY}.zip.CHECKSUM"])


class KaplanMeierTests(unittest.TestCase):
    def test_matches_a_hand_computed_curve(self):
        # Events at 10, 20 and 30; censorings at 20 and 40. Events precede censorings at the tie.
        cdf = km_cdf([10, 20, 20, 30, 40], [1, 1, 0, 1, 0], np.asarray([0, 10, 25, 35, 50]))
        np.testing.assert_allclose(cdf, [0, .2, .4, .7, .7])
        self.assertEqual(crossing(cdf, np.asarray([0, 10, 25, 35, 50]))[0], 35)

    def test_bootstrap_weights_reproduce_the_point_curve_when_every_hour_counts_once(self):
        grid = np.asarray([0, 15, 30])
        point = km_cdf([10, 20, 30], [1, 0, 1], grid)
        weighted = km_cdf([10, 20, 30], [1, 0, 1], grid, np.ones((3, 1)), np.zeros(3, dtype=int))
        np.testing.assert_allclose(weighted, np.vstack([point] * 3))


class RemeasureTests(unittest.TestCase):
    def window(self):
        rel = np.asarray([-200_000, 30_000, 70_000, 400_000])
        mid = np.asarray([50.0, 50.0, 51.0, np.nan])
        return rel, mid, -100_000_000, 200_000_000

    def test_anchor_moves_the_baseline_and_the_lag(self):
        self.assertEqual(remeasure(self.window(), 0, 1.0, 1), (70_000, None, 399_999))
        self.assertEqual(remeasure(self.window(), 50_000, 1.0, 1), (20_000, None, 349_999))

    def test_positive_offset_starts_the_window_earlier_in_polymarket_time(self):
        lag, _, observed = remeasure(self.window(), 0, 1.0, 1, shift=50_000)
        self.assertEqual((lag, observed), (120_000, 449_999))
        self.assertEqual(label((lag, None, observed), 100_000), 0.0)
        self.assertEqual(label((lag, None, observed), 250_000), 1.0)

    def test_unusable_baseline_and_expired_trigger(self):
        rel, mid, start, _ = self.window()
        self.assertIsNone(remeasure((rel, mid, start, 10_000), 20_000, 1.0, 1))
        self.assertIsNone(remeasure((rel, np.asarray([np.nan, 50.0, 51.0, 52.0]), start, 10**9), 0, 1.0, 1))


class HayashiYoshidaTests(unittest.TestCase):
    def test_recovers_a_planted_lead(self):
        rng = np.random.default_rng(7)
        step, lead = 1_000, 80_000
        grid = np.arange(0, 2 * 3600 * 1_000_000, step)
        path = np.cumsum(rng.normal(0, 1e-4, len(grid)))
        # The covariance is a triangle about as wide as the lagging series' spacing (100 ms here).
        x_times = np.sort(rng.choice(grid, size=360_000, replace=False))
        y_times = np.sort(rng.choice(grid[grid >= lead], size=72_000, replace=False))
        x = path[x_times // step]
        y = path[(y_times - lead) // step]
        a, b, dy, _, _ = intervals(y_times, y, max_gap=10**12)
        lags = np.arange(-200, 201, 5) * 1000
        _, cov = hy_by_hour(x_times, x, a, b, dy, lags)
        self.assertLessEqual(abs(lags[np.argmax(cov.sum(0))] - lead), 5_000)


if __name__ == "__main__":
    unittest.main()


class LiveAnalysisTests(unittest.TestCase):
    def test_vectorized_scoring_matches_the_frozen_rule(self):
        rng = np.random.default_rng(5)
        steps = rng.choice([1_000, 40_000, 300_000, 2_500_000], size=400, p=[.3, .4, .25, .05])
        t = START + np.cumsum(steps)
        bid = rng.integers(40, 60, size=len(t)) * 100                       # units of 0.0001
        ask = bid + rng.choice([100, 200, -100], size=len(t), p=[.6, .35, .05])
        quotes = []
        for ts, b, a in zip(t.tolist(), bid.tolist(), ask.tolist()):      # as window_quotes() builds them
            if quotes and ts - quotes[-1].ts > GAP:
                quotes.append(Quote(quotes[-1].ts + GAP, None, None, None, "silence"))
            b, a = Decimal(b) / 10_000, Decimal(a) / 10_000
            quotes.append(Quote(ts, None, b, a, "unverified" if 0 < b < a < 1 else "invalid_touch"))
        quotes.append(Quote(quotes[-1].ts + GAP, None, None, None, "silence"))
        times = [q.ts for q in quotes]
        mid = np.where(bid < ask, (bid + ask) / 200.0, np.nan)
        series = with_silence(t, mid)
        market = SimpleNamespace(start=int(t[0]), end=int(t[-1]) + SECOND)
        eligible = 0
        for trigger in rng.integers(market.start, market.end, size=500).tolist():
            direction = int(rng.choice([-1, 1]))
            frozen = measure(quotes, times, market.end, trigger, Decimal("0.01"), direction)
            got = score(series, market, trigger, 1.0, direction)
            if frozen["baseline_status"] != "eligible":
                self.assertIsNone(got)
                continue
            eligible += 1
            self.assertEqual(got, (frozen["first_response_lag_us"], frozen["first_contrary_lag_us"],
                                   frozen["last_observed_rel_us"]))
        self.assertGreater(eligible, 300)

    def test_recorder_lines_parse_on_both_clock_bases(self):
        start_s = START // SECOND
        token = "123"
        lines = [
            {"source": "binance", "receive_utc_us": START - 1_000_000, "receive_monotonic_ns": 3_910_000_000,
             "message": {"e": "aggTrade", "E": str(start_s * 1000 - 999), "T": str(start_s * 1000 - 1000),
                         "p": "62999.90"}},
            {"source": "binance", "receive_utc_us": START + 90_000, "receive_monotonic_ns": 5_000_000_000,
             "message": {"e": "aggTrade", "E": str(start_s * 1000 + 21), "T": str(start_s * 1000 + 20),
                         "p": "63000.10"}},
            {"source": "polymarket", "receive_utc_us": START + 99_000, "receive_monotonic_ns": 5_010_000_000,
             "contracts": ["btc-updown-5m-x"],
             "message": [{"event_type": "book", "asset_id": token, "timestamp": str(start_s * 1000 + 50),
                          "tick_size": "0.01", "bids": [{"price": "0.40", "size": "5"}, {"price": "0.41", "size": "0"}],
                          "asks": [{"price": "0.43", "size": "2"}]}]},
            {"source": "polymarket", "receive_utc_us": START + 120_000, "receive_monotonic_ns": 5_030_000_000,
             "contracts": ["btc-updown-5m-x"],
             "message": [{"event_type": "price_change", "timestamp": str(start_s * 1000 + 60), "price_changes": [
                 {"asset_id": token, "best_bid": "0.41", "best_ask": "0.43"},
                 {"asset_id": token, "best_bid": "0.42", "best_ask": "0.43"},
                 {"asset_id": "other", "best_bid": "0.10", "best_ask": "0.90"}]},
                 {"event_type": "price_change", "timestamp": str(start_s * 1000 + 60), "price_changes": [
                     {"asset_id": token, "best_bid": "0.42", "best_ask": "0.44"}]}]},
            {"source": "binance", "receive_utc_us": START + 300_500_000, "receive_monotonic_ns": 305_410_000_000,
             "message": {"e": "aggTrade", "E": str(start_s * 1000 + 300_401), "T": str(start_s * 1000 + 300_400),
                         "p": "63001.00"}},
            # After a sleep: 99.5 s of wall time but 1 s of monotonic time. The receipt clock ends here.
            {"source": "binance", "receive_utc_us": START + 400_000_000, "receive_monotonic_ns": 306_410_000_000,
             "message": {"e": "aggTrade", "E": str(start_s * 1000 + 399_991), "T": str(start_s * 1000 + 399_990),
                         "p": "63002.00"}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with gzip.open(folder / "capture-0.jsonl.gz", "wt", encoding="utf-8") as stream:
                for line in lines:
                    stream.write(json.dumps(line) + "\n")
            meta = {"files": ["capture-0.jsonl.gz"],
                    "contracts": [{"slug": "btc-updown-5m-x", "start": start_s, "up_token": token, "taker_delay": True}]}
            (folder / "meta.json").write_text(json.dumps(meta))
            run = Run(folder)
        market = run.markets()["btc-updown-5m-x"]
        venue_t, venue_mid = run.quote_series(market, "venue")
        self.assertEqual(venue_t.tolist(), [START + 50_000, START + 60_000])
        self.assertEqual(venue_mid.tolist(), [41.5, 43.0])          # 0.40/0.43, then the last row at +60 ms
        receipt_t, _ = run.quote_series(market, "receipt")
        self.assertEqual(receipt_t.tolist(), [START + 100_000, START + 120_000])   # monotonic, anchored at line 1
        self.assertEqual(np.frombuffer(run.binance["T"], dtype=np.int64).tolist(),
                         [START - 1_000_000, START + 20_000, START + 300_400_000])
        self.assertEqual(run.window, (START, START + TENOR))
        self.assertEqual(run.counts["records_after_first_sleep"], 1)
        self.assertEqual(run.sleep, {"first_record_after_wake_utc_us": START + 400_000_000,
                                     "last_receipt_before_sleep_utc_us": START + 300_500_000})
        self.assertEqual(run.tick_cents(market, "venue", START + 60_000), 1.0)
