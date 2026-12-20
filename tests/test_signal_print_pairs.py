"""Synthetic checks for independent price-change matching."""

import unittest

import numpy as np
import pyarrow as pa

from tools.signal_lab.print_pairs import DAY, GUARD, SECOND, decreases, guarded, match, prepare


def rows(stamps, levels=None, size=None, delay=100):
    t = np.asarray(stamps, dtype=np.int64)
    return (
        np.asarray(levels) if levels is not None else np.full(len(t), 5000),
        t,
        t + delay,
        np.asarray(size) if size is not None else np.ones(len(t)),
    )


class PrintPairTests(unittest.TestCase):
    def test_guard_on_receipt_and_valid_stamps(self):
        t = pa.table(
            {
                "timestamp": [1, 2, 3, 4, None],
                "local_timestamp": [GUARD - 1, GUARD, DAY - GUARD - 1, DAY - GUARD, GUARD],
            }
        )
        self.assertEqual(guarded(t, 0)["timestamp"].to_pylist(), [2, 3])

    def test_decreases_sort_by_side_level_and_clock(self):
        side, price, stamp, recv, size = map(
            np.asarray,
            (
                [0, 1, 0, 0, 0],
                [0.4, 0.4, 0.4, 0.4, 0.5],
                [4, 2, 1, 4, 5],
                [6, 3, 2, 5, 7],
                [3, 1, 8, 4, 1],
            ),
        )
        result = decreases(side, price, stamp, recv, size)
        self.assertEqual([a.tolist() for a in result], [[4000, 4000], [4, 4], [5, 6], [4, 1]])

    def test_reuse(self):
        counts, result = match(prepare(rows([50])), rows([51, 60]))
        self.assertEqual(counts["trades_using_reused"], 2)
        self.assertEqual(counts["selected_decreases_reused"], 1)
        self.assertEqual(counts["excess_assignments"], 1)
        self.assertEqual(result.tolist(), [[-1, 1, 0], [-10, 10, 0]])

    def test_unique_requires_degrees_before_nearest_selection(self):
        # The second print has two candidates. Its farther candidate is the only one for the first print.
        counts, result = match(prepare(rows([0, SECOND])), rows([-1, SECOND]))
        self.assertEqual((counts["edges"], counts["distinct_selected"], counts["mutual"]), (3, 2, 0))
        self.assertEqual(result[:, 2].tolist(), [0, 0])

    def test_ties_and_filters(self):
        book = prepare(
            rows(
                [SECOND, -SECOND, 0, 0, SECOND + 1],
                levels=[5000, 5000, 5001, 5000, 5000],
                size=[1, 1, 1, 1.000002, 1],
            )
        )
        counts, result = match(book, rows([0]))
        self.assertEqual(counts["edges"], 2)
        self.assertEqual(result.tolist(), [[-SECOND, SECOND, 0]])

    def test_shift_moves_both_clocks(self):
        book = prepare(rows([5 * SECOND - 200]))
        trade = rows([0], delay=120)
        self.assertEqual(match(book, trade, -5)[0]["matched"], 0)
        self.assertEqual(match(book, trade, 5)[1].tolist(), [[-200, 220, 1]])

    def test_brute_force(self):
        rng = np.random.default_rng(421)

        def sample(n):
            return rows(
                rng.integers(0, 15 * SECOND, n), rng.integers(5000, 5003, n), rng.integers(1, 4, n)
            )

        changes, trade = sample(110), sample(90)
        for shift in (-5, 0, 5):
            counts, actual = match(prepare(changes), trade, shift)
            edges = [
                [
                    (abs(c - t - shift * SECOND), c, j)
                    for j, (l, c, _, q) in enumerate(zip(*changes))
                    if l == level and q == size and abs(c - t - shift * SECOND) <= SECOND
                ]
                for level, t, _, size in zip(*trade)
            ]
            expected = []
            for i, candidates in enumerate(edges):
                if not candidates:
                    continue
                _, c, j = min(candidates)
                unique = len(candidates) == 1 and sum(k == j for row in edges for _, _, k in row) == 1
                d = c - trade[1][i] - shift * SECOND
                expected.append([d, -d, int(unique)])
            self.assertEqual(actual.tolist(), expected)
            self.assertEqual(counts["edges"], sum(map(len, edges)))
