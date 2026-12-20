"""The October-November recording: download, tapes, event scoring and the full-book check, on made-up days."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from tools.signal_lab import provenance, recorder, recorder_book, recorder_events, recorder_fetch as fetch
from tools.signal_lab.archive import AGREED, INVALID, SILENT, Tape
from tools.signal_lab.challenge import Z
from tools.speed_bump.tape import Jump, Market, day_start

DAY = "2026-10-17"
ZERO = day_start(DAY) // 1000  # ms
SECOND = 1_000_000
SCHEMA = pa.schema(
    [(k, pa.string()) for k in ("conditionId", "outcome", "eventType", "tradeSide")]
    + [(k, pa.float64()) for k in ("bestBid", "bestAsk", "tradePrice", "tradeSize")]
    + [(k, pa.int64()) for k in ("exchangeTimestampMs", "receivedTimestampMs")]
)


def quote(contract, sent, got, bid, ask, kind="price_change"):
    return {
        "conditionId": contract, "outcome": "UP", "eventType": kind, "bestBid": bid, "bestAsk": ask,
        "exchangeTimestampMs": ZERO + sent, "receivedTimestampMs": ZERO + got,
    }


def trade(contract, sent, got, outcome, side, price, size):
    return {
        "conditionId": contract, "outcome": outcome, "eventType": "last_trade_price", "tradeSide": side,
        "tradePrice": price, "tradeSize": size, "exchangeTimestampMs": ZERO + sent, "receivedTimestampMs": ZERO + got,
    }


def save(root, rows, feed="polymarket"):
    (root / feed).mkdir(exist_ok=True)
    table = pa.Table.from_pylist(rows, schema=SCHEMA) if feed == "polymarket" else pa.table(rows)
    pq.write_table(table, root / feed / f"{DAY}.parquet")


ROWS = [
    quote("later", 300_100, 300_200, 0.99, 1.0),  # the previous contract's last messages, after the switch
    quote("later", 301_400, 301_500, 0.99, 1.0),
    quote("yesterday", -100_000, -99_900, 0.5, 0.51),
    quote("a", 5000, 5030, 0.60, 0.62),  # stored before earlier arrivals
    quote("a", 100, 150, 0.49, 0.51),
    quote("a", 100, 150, 0.50, 0.52),  # shares both stamps with the row above, so it replaces it
    quote("a", 90, 160, 0.48, 0.50),  # older stamp, later arrival
    quote("a", 200, 240, 0.48, 0.50, kind="tick_size_change"),
    quote("a", 6000, 6010, 0.0, 0.01),
    trade("a", 300, 310, "UP", "BUY", 0.52, 3),
    trade("a", 301, 311, "DOWN", "BUY", 0.40, 1),
    trade("a", 302, 312, "DOWN", "SELL", 0.40, 2),
]


class TapeTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        save(self.root, ROWS)
        save(self.root, {
            "price": [100.0, 102.0, 101.0],
            "exchangeTimestampMs": [ZERO + 10, ZERO + 30, ZERO + 20],
            "receivedTimestampMs": [ZERO + 40, ZERO + 60, ZERO + 50],
        }, "btc")
        recorder.build((DAY, self.root, self.root / "cache"))
        self.rec = recorder.Recording.load(DAY, self.root / "cache")

    def test_only_the_days_own_contract_is_kept(self):
        self.assertEqual([m.start for m in self.rec.markets], [ZERO * 1000])
        a = self.rec.arrays
        self.assertEqual([a[k].tolist() for k in ("q_v", "q_r", "q_b", "q_a")], [[100, 90, 5000, 6000], [150, 160, 5030, 6010], [5000, 4800, 6000, 0], [5200, 5000, 6200, 100]])
        self.assertEqual((a["tick_v"].tolist(), a["tick_r"].tolist()), ([200], [240]))

    def test_each_clock_gives_its_own_order_with_silence_and_one_sided_books_marked(self):
        start = ZERO * 1000
        venue, arrival = self.rec.tape(0, "venue"), self.rec.tape(0, "arrival")
        self.assertEqual(((venue.t - start) // 1000).tolist(), [90, 100, 2100, 5000, 6000, 8000])
        self.assertEqual(((arrival.t - start) // 1000).tolist(), [150, 160, 2160, 5030, 6010, 8010])
        self.assertEqual(venue.bid.tolist(), [4800, 5000, -1, 6000, 0, -1])
        self.assertEqual(arrival.bid.tolist(), [5000, 4800, -1, 6000, 0, -1])
        for tape in (venue, arrival):
            self.assertEqual(tape.code.tolist(), [AGREED, AGREED, SILENT, AGREED, INVALID, SILENT])
        self.assertEqual(venue.ticks(np.array([200_000, 200_001]) + start).tolist(), [100, 10])
        self.assertEqual(arrival.ticks(np.array([240_000, 240_001]) + start).tolist(), [100, 10])

    def test_down_trades_become_up_trades(self):
        at, price, side, size = self.rec.prints(0)
        self.assertEqual((price.tolist(), side.tolist(), size.tolist()), ([5200, 6000, 6000], [1, -1, 1], [3, 1, 2]))
        self.assertEqual((at // 1000 - ZERO).tolist(), [300, 301, 302])

    def test_bitcoin_is_sorted_on_the_chosen_clock(self):
        for clock, first in (("venue", 10), ("arrival", 40)):
            at, price = self.rec.bitcoin(clock)
            self.assertEqual(price.tolist(), [100, 101, 102])
            self.assertEqual(at[0] // 1000 - ZERO, first)

    def test_two_contracts_in_one_slot_are_refused(self):
        save(self.root, [*ROWS, quote("b", 4000, 4010, 0.5, 0.52)])
        with self.assertRaisesRegex(ValueError, "share a slot"):
            recorder.quotes_and_prints(DAY, self.root)

    def test_prices_off_the_grid_are_refused(self):
        self.assertEqual(recorder.units(np.array([0.5, 0.001])).tolist(), [5000, 10])
        for bad in (0.12345, 1.2, np.nan):
            with self.assertRaises(ValueError):
                recorder.units(np.array([bad]))


class DownloadTests(unittest.TestCase):
    def test_range_reads_rebuild_the_wanted_columns(self):
        rng = np.random.default_rng(421)
        table = pa.table({k: rng.normal(size=3000) for k in "abcdef"})
        sink = pa.BufferOutputStream()
        pq.write_table(table, sink, row_group_size=1000, compression="zstd")
        raw = sink.getvalue().to_pybytes()
        source = SimpleNamespace(read=lambda span: (raw[-int(span[1:]):], len(raw)))
        size, meta = fetch.footer(source)
        self.assertEqual((size, meta.num_rows), (len(raw), 3000))
        for hole, pieces in ((0, 2), (1 << 20, 1)):
            with patch.object(fetch, "HOLE", hole):
                for g in range(3):
                    blocks = [(a, raw[a:b]) for a, b in fetch.spans(meta.row_group(g), ["b", "e"])]
                    self.assertEqual(len(blocks), pieces)
                    file = pq.ParquetFile(pa.PythonFile(fetch.Sparse(size, blocks)), metadata=meta, pre_buffer=False)
                    self.assertTrue(file.read_row_group(g, columns=["b", "e"]).equals(table.select(["b", "e"]).slice(1000 * g, 1000)))

    def test_bytes_that_were_not_fetched_are_never_made_up(self):
        view = fetch.Sparse(100, [(10, b"abcdef")])
        view.seek(12)
        self.assertEqual(view.read(3), b"cde")
        view.seek(14)
        with self.assertRaises(ValueError):
            view.read(4)

    def test_kept_rows(self):
        market = pa.Table.from_pylist([ROWS[4], {**ROWS[4], "outcome": "DOWN"}, *ROWS[9:]], schema=SCHEMA)
        self.assertEqual(fetch.keep("polymarket", market)["eventType"].to_pylist(), ["price_change"] + 3 * ["last_trade_price"])
        btc = pa.table({"type": ["trade", "trade", "book"], "source": ["binance", "other", "binance"], "price": [1.0, 2.0, 3.0]})
        self.assertEqual(fetch.keep("btc", btc).to_pydict(), {"price": [1.0]})

    def test_manifest_needs_every_day_at_its_published_size(self):
        with TemporaryDirectory() as folder:
            root, files = Path(folder), []
            for feed in ("btc", "polymarket"):
                (root / feed).mkdir()
                for day in provenance.DAYS:
                    name = f"{feed}/{day}.parquet"
                    (root / name).write_text(name)
                    files.append({"path": name, "source_bytes": 7, "source_rows": 9, "rows_kept": 4, "published": {"bytes": 7, "sha256": "00"}})

            def index(rows):
                (root / "index.json").write_text(json.dumps({"repository": "r", "revision": "v", "license": "l", "files": rows}))

            index(files)
            out = provenance.fall_files(root)
            self.assertEqual((out["files"], out["source_rows"], out["rows_kept"], out["source"]["bytes"]), (46, 9 * 46, 4 * 46, 7 * 46))
            index(files[:-1])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                provenance.fall_files(root)
            index([{**files[0], "source_bytes": 8}, *files[1:]])
            with self.assertRaisesRegex(ValueError, "pinned revision"):
                provenance.fall_files(root)


class FillTests(unittest.TestCase):
    """Trade reports matched to the quote decrease of the same price and size, whichever was stamped first."""

    def table(self):
        def change(sent, ask, size, bid=0.4, outcome="UP"):
            return {"conditionId": "a", "outcome": outcome, "eventType": "price_change", "bidPrice": bid, "bidSize": 9.0,
                    "askPrice": ask, "askSize": size, "exchangeTimestampMs": ZERO + sent, "receivedTimestampMs": ZERO + sent + 30}

        rows = [
            change(0, 0.52, 10.0), change(2000, 0.52, 7.0),  # 3 shares leave the ask at 52 cents
            change(1000, 0.60, 5.0), change(4000, 0.60, None),  # all 5 leave at 60 cents
            change(2000, 0.70, 8.0, outcome="DOWN"),  # the Down book repeats the Up book, so it stays out
            change(9000, 0.90, 1.0),
            trade("a", 2021, 2060, "UP", "BUY", 0.52, 3.0),
            trade("a", 3990, 4050, "DOWN", "SELL", 0.40, 5.0),  # stamped 10 ms before its quote change
            trade("a", 5000, 5040, "UP", "BUY", 0.52, 2.0),  # no decrease of this size
            trade("a", 500, 540, "UP", "BUY", 0.52, 3.0),  # within a second of the section's start
        ]
        extra = [(k, pa.float64()) for k in ("bidPrice", "bidSize", "askPrice", "askSize")]
        return pa.Table.from_pylist(rows, schema=pa.schema([*SCHEMA, *extra]))

    def test_either_order_is_allowed_and_chance_matches_are_counted_apart(self):
        found = recorder_book.fills(self.table(), ZERO * 1000)
        self.assertEqual([len(x) for _, x in found], [2, 0, 0])
        self.assertEqual(sorted((found[0][1][:, 0] / 1000).tolist()), [-21, 10])
        self.assertEqual(found[0][0]["trades"], 3)

    def test_gaps_are_pooled_over_contracts(self):
        one = np.array([[-20_000, 0, 1], [-30_000, 0, 0]]), np.array([[0, 0, 1], [5_000, 0, 1]])
        found = [[({"trades": 4}, x)] * 3 for x in one]
        out = recorder_book.gaps(found)
        self.assertEqual((out["contracts"], out["trades"], [r["trades_moved_s"] for r in out["matches"]]), (2, 8, [0, -5, 5]))
        row = out["matches"][0]
        self.assertEqual((row["nearest"]["n"], row["nearest"]["quote_first_pct"], row["nearest"]["same_ms_pct"], row["nearest"]["gap_ms"][2]), (4, 50, 25, -10))
        self.assertEqual((row["one_to_one"]["n"], row["one_to_one"]["gap_ms"][2]), (3, 0))

    def test_a_contract_without_trades_is_skipped(self):
        t = self.table()
        self.assertIsNone(recorder_book.fills(t.slice(0, 6), ZERO * 1000))


class EventTests(unittest.TestCase):
    def setUp(self):
        self.start = day_start(DAY)
        self.market = Market("made-up", self.start, self.start + 300 * SECOND, None)

    def test_shocks_outside_a_recorded_contract_are_counted(self):
        jumps = [Jump(self.start + s * SECOND, 2.0) for s in (-1, 0, 299, 300)]
        kept, lost = recorder_events.inside([self.market], jumps)
        self.assertEqual(([j.ts for j in kept], lost), ([jumps[1].ts, jumps[2].ts], 2))

    def test_a_planted_response_is_found_at_its_true_delay(self):
        # Bitcoin rises 5 bp at 60 s. The quote follows by one tick after 100 ms. A second shock hits no contract.
        shock = self.start + 60 * SECOND
        at = self.start + np.arange(0, 300_000, 100) * 1000
        bid = np.where(at >= shock + 100_000, 5100, 5000)
        none = np.zeros(0, int)
        tape = Tape(at, bid, bid + 100, np.zeros(len(at), int), none, none)
        t = self.start + np.arange(0, 500_000, 20) * 1000
        p = 100_000.0 * (1 + 0.0005 * (t >= shock) + 0.0005 * (t >= shock + 340 * SECOND))
        bank = recorder_events.score(DAY, [self.market], lambda i: tape, t, p)
        self.assertEqual((int(bank["shocks"][0]), int(bank["outside"][0])), (1, 1))
        real = bank["meta"][:, 2] == 0
        self.assertEqual(bank["meta"][real, :2].tolist(), [[shock, 1]])
        self.assertEqual(int(bank["lag"][real, Z][0]), 100_000)
        self.assertEqual(bank["y"][real][0, Z, 0].tolist(), [1, 1, 1])
        self.assertEqual(int(real.sum()), 1)
        self.assertEqual(len(real) - 1, 3)
        self.assertEqual(bank["y"][~real][:, Z, 0, 1].tolist(), [0, 0, 0])
        self.assertEqual(bank["alts"][real].tolist(), [[0, 0, 0]])
        np.testing.assert_allclose(bank["cell"][real][0], [1e4 * np.log(1.0005), 50.5, 1, 240, 1], rtol=1e-9)
        self.assertEqual(bank["path_n"].sum(), len(bank["path_t"]))
        # The one-cent quote rise is also the only reverse trigger. Bitcoin had already moved.
        back = bank["rev"][bank["rev"][:, 2] == 0]
        self.assertEqual(back[:, [0, 1, 4]].tolist(), [[shock + 100_000, 1, 0]])

    def test_window_keeps_the_quote_in_force_and_blanks_bad_ones(self):
        at = np.array([0, 500, 2000, 5000]) * 1000
        tape = Tape(at, np.array([5000, 5100, 0, 5200]), np.array([5200, 5300, 100, 5400]), np.array([AGREED, AGREED, INVALID, AGREED]), np.zeros(0), np.zeros(0))
        rel, mid = recorder_events.window(tape, 1_900_000)
        self.assertEqual(rel.tolist(), [-1_400_000, 100_000])
        np.testing.assert_array_equal(mid, [52.0, np.nan])


class BookTests(unittest.TestCase):
    def test_levels_read_text_and_lists(self):
        self.assertEqual(recorder_book.levels('[{"price":"0.5","size":"10"},{"price":"0.4","size":"0"}]'), {0.5: 10.0})
        self.assertEqual(recorder_book.levels([["0.3", "2"]]), {0.3: 2.0})
        self.assertEqual(recorder_book.levels(None), {})

    def test_rebuilt_touch_is_compared_once_per_venue_millisecond(self):
        def change(t, best, bid=(None, None), ask=(None, None)):
            return {"conditionId": "c", "eventType": "price_change", "exchangeTimestampMs": t, "bestBid": best[0], "bestAsk": best[1],
                    "bidPrice": bid[0], "bidSize": bid[1], "askPrice": ask[0], "askSize": ask[1]}

        rows = [
            change(1, (0.1, 0.9), bid=(0.1, 5)),  # no snapshot yet
            {"conditionId": "c", "eventType": "book", "exchangeTimestampMs": 2, "bids": [["0.50", "3"], ["0.49", "1"]], "asks": [["0.52", "2"]]},
            change(3, (0.50, 0.52), bid=(0.48, 1)),
            change(4, (0.50, 0.52), bid=(0.50, 0)),  # half-applied: the next row shares its millisecond
            change(4, (0.49, 0.51), ask=(0.51, 4)),
            change(5, (0.50, 0.51), bid=(0.47, 1)),  # printed bid is wrong
        ]
        self.assertEqual(recorder_book.replay(rows), {"c": [3, 2]})

    def test_thin_hours(self):
        hour = np.repeat(np.arange(24), 100)
        t = day_start(DAY) + hour * 3_600_000_000 + np.tile(np.arange(100), 24) * SECOND
        starts = day_start(DAY) + np.arange(23) * 3_600_000_000
        fake = {"b_r": t[(hour != 5) | (np.arange(len(t)) % 50 == 0)], "start": starts, "q_n": np.full(23, 80), "q_r": np.tile(np.arange(80) * 1000, 23)}
        with patch.object(recorder_book.Recording, "load", return_value=SimpleNamespace(arrays=fake)):
            self.assertEqual(recorder_book.thin_hours(DAY), {"day": DAY, "bitcoin": [5], "quotes": [23]})


if __name__ == "__main__":
    unittest.main()
