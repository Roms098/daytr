import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import live  # noqa: E402


class LiveTest(unittest.TestCase):
    def test_book_is_grouped_best_first_and_never_crosses(self):
        b = live.group([(100 - i * .1, 1.0) for i in range(1, 60)], [(100 + i * .1, 2.0) for i in range(1, 60)])
        self.assertGreater(b["asks"][0][0], b["bids"][0][0])
        self.assertEqual([x[0] for x in b["bids"]], sorted((x[0] for x in b["bids"]), reverse=True))
        self.assertEqual([x[0] for x in b["asks"]], sorted(x[0] for x in b["asks"]))
        self.assertTrue(all(p[2] < q[2] for p, q in zip(b["bids"], b["bids"][1:])))
        with self.assertRaises(live.cc.CryptoError):
            live.group([], [])

    def test_log_names_stops_and_targets_and_hides_real_trades(self):
        ledger = [{"type": "open", "at": 1, "id": "a", "coin": "BTC", "side": "long", "qty": .001, "price": 100.0, "paper": True},
                  {"type": "stop_moved", "at": 2, "id": "a", "symbol": "BTC", "to": 101.0, "paper": True},
                  {"type": "close", "at": 3, "id": "a", "coin": "BTC", "price": 98.0, "pnl_usd": -1.0, "reason": "stop hit", "paper": True},
                  {"type": "close", "at": 4, "id": "b", "coin": "ETH", "price": 98.0, "pnl_usd": 2.0, "reason": "target hit", "paper": True},
                  {"type": "open", "at": 5, "id": "c", "coin": "SOL", "side": "long", "qty": 1, "price": 9.0, "paper": False}]
        got = live.events(ledger, [], [{"at": 6, "coin": "BTC", "state": "long", "price": 100.0}])
        self.assertEqual([(e[1], e[3]) for e in got], [("SIGNAL", ""), ("TP", "win"), ("SL", "loss"), ("SL MOVED", ""), ("LONG", "")])

    def test_profit_counts_open_trades_and_shows_losses(self):
        s = {"start": 100.0, "balance": 99.0, "drawdown": 1.0, "trades": [{"pnl_usd": -1.0}]}
        total, facts = live.portfolio(s, [{"paper": True, "unrealized_usd": -0.5}])
        self.assertAlmostEqual(total, -1.5)
        self.assertEqual(dict(facts)["Win rate"], "0%")

    def test_only_known_frames_and_coins(self):
        for coin, tf in (("BTC", "1h"), ("../x", "1m")):
            with self.assertRaises(live.cc.CryptoError):
                live.snapshot(coin, tf)

    def test_signals_come_from_closed_candles_and_do_not_move(self):
        import math
        bars = [(i * 60000, p, p * 1.001, p * .999, p * 1.0002, 10.0, 1000.0, 500.0) for i, p in
                ((i, 100 + 5 * math.sin(i / 15)) for i in range(500))]
        got = live.signals(("X", "1m"), bars, live.MARKS)
        self.assertTrue(got["marks"])
        self.assertLess(max(m[0] for m in got["marks"]), bars[-1][0])
        later = live.signals(("X", "1m"), bars + [(500 * 60000, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0)], live.MARKS)
        self.assertTrue(set(m[0] for m in got["marks"][1:]) <= set(m[0] for m in later["marks"]))
        self.assertEqual({s for _, s, _ in got["marks"]}, {1, -1})

    def test_only_new_candles_are_downloaded_again(self):
        now, asked = live.cc.now_ms() // 60000 * 60000, []

        def fetch(n):
            asked.append(n)
            return [(now - k * 60000, 1.0) for k in range(n)]
        live.history.clear()
        self.assertEqual(len(live.candles("k", 60000, fetch)), live.PAST)
        self.assertEqual(len(live.candles("k", 60000, fetch)), live.PAST)
        self.assertEqual(asked[0], live.PAST)
        self.assertLessEqual(asked[1], 3)


if __name__ == "__main__":
    unittest.main()
