"""Independent checks for the archive-incident masks, ordering and attrition."""

import unittest

import numpy as np
import pandas as pd

from tools.signal_lab.episodes import (
    MINUTE,
    SECOND,
    affected,
    at,
    second_spans,
    count_rows,
    group_indices,
    incidence,
    linked,
    matched,
    pair_check,
    spans,
    with_silence,
)
from tools.signal_lab.stress import ANY


class ArchiveEpisodeTests(unittest.TestCase):
    def test_final_minute_inclusive_window_end_exact(self):
        intervals = spans([{"start": "2026-08-13 04:31", "end": "2026-08-13 04:49"}])
        start, end = intervals[0]
        self.assertEqual(end - start, 19 * MINUTE)
        inputs = [start - SECOND - 1, start - SECOND, start, end - 1, end]
        self.assertEqual(affected(inputs, intervals).tolist(), [False, True, True, True, False])
        self.assertEqual(
            affected([end + 800999, end + 801000], intervals, left=801000).tolist(), [True, False]
        )

    def test_bridge_flags_and_empty_month(self):
        data = pd.DataFrame({"n_pm_change": [100] * 400, "floor_raw_pm_change": [3.0] * 400})
        self.assertEqual(incidence(data), ([], [], [], []))
        data.loc[[10, 15, 21, 52], "n_pm_change"] = 9
        data.loc[[40, 60, 81], "floor_raw_pm_change"] = -11
        data.loc[99, "n_pm_change"] = 10
        low, runs, broad, clocks = incidence(data)
        self.assertEqual(len(low), 4)
        self.assertEqual(len(runs), 3)
        self.assertEqual(len(broad), 2)
        self.assertEqual(len(clocks), 2)
        self.assertEqual(runs[0], (10 * MINUTE, 16 * MINUTE))
        self.assertEqual(broad[0], (10 * MINUTE, 22 * MINUTE))

    def test_overlap_excludes_each_parent_once(self):
        intervals = [(20 * SECOND, 30 * SECOND), (25 * SECOND, 35 * SECOND)]
        a = np.array([19, 28, 38]) * SECOND
        b = np.array([12, 29, 31, 43]) * SECOND
        origin = np.array([19, 28, 38, 38]) * SECOND
        bad, direct, parent = linked(a, b, origin, intervals)
        self.assertEqual(bad.tolist(), [True, True, False])
        self.assertEqual(direct.tolist(), [False, True, True, False])
        self.assertEqual(parent.tolist(), [True, True, False, False])
        real = pd.DataFrame({"response_250ms": [np.nan, 1, 0]}, index=a)
        control = pd.DataFrame({"source_shock_us": origin, "response_250ms": [0, np.nan, 1, 0]}, index=b)
        summary = count_rows(real, control, intervals)
        self.assertEqual(summary["shock"], {"intersect": 2, "known": 1, "hits": 1, "anchors_inside": 1})
        self.assertEqual(summary["control"]["intersect"], 2)
        self.assertEqual(summary["additional_linked"], 1)

    def test_ties_distinguish_source_and_receipt(self):
        ids = group_indices(np.array([1, 1, 2, 1, 2, 3]), np.array([8, 6, 4, 8, 3, 7]))
        self.assertEqual(ids["stamp"].tolist(), [1, 2, 3])
        self.assertEqual(ids["last_file"].tolist(), [3, 4, 5])
        self.assertEqual(ids["last_receipt"].tolist(), [3, 2, 5])
        self.assertEqual(ids["first_receipt"].tolist(), [1, 4, 5])
        self.assertEqual(ids["first_at_last_receipt"].tolist(), [0, 2, 5])

    def test_gap_endpoints(self):
        t, m = with_silence(np.array([0, 2, 6]) * SECOND, np.array([0.5, 0.6, 0.7]))
        self.assertEqual(t.tolist(), [0, 2000000, 4000000, 6000000, 8000000])
        self.assertEqual(np.flatnonzero(np.isnan(m)).tolist(), [2, 4])

    def test_receipt_check_is_not_source_time_filter(self):
        sample = pd.DataFrame(
            {
                "baseline_source_us": [1, 1],
                "first_response_source_us": [6, 10],
                "baseline_receipt_us": [9, 11],
                "first_response_receipt_us": [10, 3],
            }
        )
        result = pair_check(sample, [(10, 11)])
        self.assertEqual(result["affected"]["pairs"], 1)
        self.assertEqual(result["other"]["receipt_reversals"], 1)
        self.assertEqual(result["all"]["pairs"], 2)

    def test_matched_recomputes_own_control_average_after_exclusion(self):
        data = pd.DataFrame({"shock_direction": [1, 1]}, index=[0, 20 * SECOND])
        controls = pd.DataFrame(
            {"source_shock_us": [0, 0, 20 * SECOND], "shock_direction": [1, 1, 1]},
            index=np.array([5, 10, 15]) * SECOND,
        )
        target = np.broadcast_to(np.array([[10.0], [20.0]]), (2, len(ANY)))
        base = np.broadcast_to(np.array([[4.0], [0.0], [6.0]]), (3, len(ANY)))
        all_sets = matched(data, controls, target, base, [])
        fewer = matched(data, controls, target, base, [(4 * SECOND, 5 * SECOND)])
        self.assertEqual(all_sets["contrast_cents"][0], 11)
        self.assertEqual(fewer["contrast_cents"][0], 12)
        self.assertEqual(fewer["controls"], 2)

    def test_second_spans_join_trade_gaps_and_bridge_short_breaks(self):
        day = "2026-08-13 "
        low = [
            ("04:31:06", "04:44:30", "04:31:01", "04:44:32"),
            ("04:47:37", "04:50:36", "04:47:34", "06:10:22"),
            ("07:00:00", "07:01:00", "07:00:05", "07:00:50"),
        ]
        edges = {
            "days": {
                "2026-08-13": {
                    "low_spans": [
                        dict(
                            zip(
                                ("start", "end", "last_trade_before", "first_trade_after"),
                                (day + x for x in row),
                            )
                        )
                        for row in low
                    ]
                }
            }
        }
        self.assertEqual(
            second_spans(edges),
            [
                (at(day + "04:31:01"), at(day + "06:10:22") + SECOND),
                (at(day + "07:00:00"), at(day + "07:01:00") + SECOND),
            ],
        )

    def test_two_sided_window_catches_triggers_just_after_a_span(self):
        intervals = [(10 * SECOND, 20 * SECOND)]
        t = np.array([20 * SECOND + 500000, 21 * SECOND])
        self.assertEqual(affected(t, intervals).tolist(), [False, False])
        self.assertEqual(affected(t, intervals, left=SECOND).tolist(), [True, False])


if __name__ == "__main__":
    unittest.main()
