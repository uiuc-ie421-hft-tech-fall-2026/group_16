"""Corner cases for the historical replay, the added detectors and the planted signal."""

from decimal import Decimal
from unittest import TestCase
import numpy as np
import pyarrow as pa

from tools.speed_bump import lead_lag as ref
from tools.speed_bump.tape import Market
from tools.signal_lab import archive, challenge, injection


class TestReplay(TestCase):
    def setUp(self):
        self.market = Market("test", 0, 6_000_000, 1)

    def test_integer_snapshot_then_tied_deletion_and_silence(self):
        def make(t, recv, kind, **kwargs):
            defaults = {key: None for key in ref.FIELDS}
            return {**defaults, "timestamp": t, "local_timestamp": recv, "event_type": kind, **kwargs}

        book = dict(bid_prices=[0.49, 0.50], bid_sizes=[1.0, 2.0], ask_prices=[0.53], ask_sizes=[1.0])
        side = dict(pc_side="BUY", pc_price=0.50, best_ask=0.53)
        stream = [
            make(0, 1, "book", **book),
            make(300, 310, "price_change", **side, pc_size=0.0, best_bid=0.49),
            make(200, 207, "tick_size_change", new_tick_size=".001"),
            make(300, 309, "price_change", **side, pc_size=1.0, best_bid=0.50),
            make(400, 405, "price_change", **side, pc_size=2.0, best_bid=0.49),
            make(3_000_000, 3_000_001, "price_change", **side, pc_size=2.0, best_bid=0.5),
            make(3_000_001, 3_000_010, "book", **book),
        ]
        q, k = archive.replay(pa.Table.from_pylist(stream), self.market)
        self.assertEqual(q[:, 3].tolist(), [0, 0, 2, 4, 1, 0, 4])
        self.assertEqual(k.tolist(), [[200, 10]])
        truth = ref.window_quotes(self.market, stream, Decimal(".01"))
        self.assertEqual([v.ts for v in truth], q[:, 0].tolist())
        for row, x in zip(q, truth, strict=True):
            if x.mid is not None:
                self.assertEqual(int(x.mid * 20000), int(row[1] + row[2]))

    def test_price_units_reject_off_grid(self):
        with self.assertRaises(ValueError):
            archive.to_units(0.123456)
        with self.assertRaises(ValueError):
            archive.level_bits([0.52, 0.52], [2, 1])

    def test_random_first_hit_matches_decimal_measure_with_unknowns(self):
        rng = np.random.default_rng(421)
        ts = np.arange(50_000, 6_000_000, 5_000)
        p = 4900 + np.cumsum(rng.choice([-50, 0, 50], len(ts)))
        valid = rng.random(len(ts)) > 0.013
        q = [
            ref.Quote(
                int(t),
                int(t),
                Decimal(int(v)) / 10000,
                Decimal(int(v + 100)) / 10000,
                "agree" if ok else "invalid_touch",
            )
            for t, v, ok in zip(ts, p, valid, strict=True)
        ]
        start = rng.integers(0, 6_000_000, 300) // 1000 * 1000
        direction = rng.choice([-1, 1], len(start))
        lag, stop = challenge.first_hit(
            ts, 2 * p + 100, valid, start, self.market.end, direction, np.full(len(start), 200)
        )
        labels = challenge.flags(lag, stop)
        for t, d, y in zip(start, direction, labels, strict=True):
            truth = ref.measure(q, ts, self.market.end, int(t), Decimal(".01"), int(d))
            old = [truth[f"response_{h}ms"] for h in challenge.H]
            self.assertEqual(y.tolist(), [-1 if a is None else a for a in old])

    def test_no_valid_quote_and_expiry_remain_unknown(self):
        labels = challenge.flags(
            np.array([50_000, 250_000, challenge.INF, challenge.INF]),
            np.array([50_000, 250_000, 249_999, -challenge.INF]),
        )
        self.assertEqual(labels.tolist(), [[1, 1, 1], [0, 1, 1], [0, -1, -1], [-1, -1, -1]])

    def test_tick_change_at_trigger_cannot_change_prior_tick(self):
        k = archive.Tape(*[np.array([]) for _ in range(4)], np.array([100, 200]), np.array([10, 20]))
        self.assertEqual(k.ticks(np.array([99, 100, 101, 201])).tolist(), [100, 100, 10, 20])

    def test_silence_break_censors_a_reverse_hit(self):
        times = np.array([200_000, 2_300_000])
        prices = np.array([100.0, 101.0])
        result = challenge.reverse_measure(
            times, prices, self.market, np.array([2_100_000]), np.array([1])
        )
        self.assertEqual(result.tolist(), [-1])

    def test_reverse_detector_respects_freshness_and_existing_cooldown(self):
        tape = archive.Tape(
            np.array([10000, 90000, 105000, 200000, 1000000, 5500000]),
            np.array([5000, 5100, 5200, 5300, 5400, 5500]),
            np.array([5100, 5200, 5300, 5400, 5500, 5600]),
            np.zeros(6),
            np.array([], dtype=int),
            np.array([], dtype=int),
        )
        found, last = challenge.reverse_candidates(tape, self.market, -5000000)
        self.assertEqual([(j.ts, j.direction) for j in found], [(150000, 1)])
        self.assertEqual(last, 150000)
        self.assertEqual(challenge.reverse_candidates(tape, self.market, 0)[0], [])


class TestInjection(TestCase):
    def test_prehistory_step_is_in_baseline(self):
        data = np.array([[0, 0, 0, 0], [0, -1, 0, 0], [0, 1, 1, 1]])
        treated = injection.detect(data, 1, np.ones(3, dtype=int), np.array([-1, 2, 3]))
        self.assertEqual(treated.tolist(), [injection.MISS, 2, 1])

    def test_negative_control_penalizes_coincidental_timing(self):
        raw = np.array([90, 200, injection.MISS, injection.MISS])
        x = injection.measure(raw, np.array([90, 100, injection.MISS, 150]), 100, 0)
        self.assertEqual(x[:, 4].tolist(), [1, 1, 0, 0])
        self.assertEqual(x[:, 7].tolist(), [0, 1, 0, 0])
        self.assertEqual(x[:, 3:7].sum(1).tolist(), [1] * 4)
