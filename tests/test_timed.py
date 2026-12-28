import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import desk  # noqa: E402
import timed  # noqa: E402
import trade  # noqa: E402

T0 = 1798416000000


class TimedTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.now, self.price = T0, 100.0
        for p in (mock.patch.dict(os.environ, {"CRYPTO_DIR": self.dir.name}),
                  mock.patch.object(desk, "screen", lambda **k: None),
                  mock.patch.object(timed.cc, "now_ms", lambda: self.now),
                  mock.patch.object(timed, "price_now", lambda c: ("binance", self.price, self.now))):
            p.start()
            self.addCleanup(p.stop)

    def finish(self, price):
        self.now += 300000
        with mock.patch.object(timed, "price_at", lambda *a: price):
            return timed.settle()

    def test_win_loss_tie_and_no_price(self):
        for side, end, pnl in (("up", 101, .92), ("up", 99, -1), ("down", 99, .92), ("down", 101, -1), ("up", 100, 0), ("up", 0, 0)):
            timed.start("BTC", side, 5, 1.0)
            self.assertEqual(len(self.finish(end)), 1)
            self.assertAlmostEqual(timed.load()["bets"][-1]["pnl"], pnl)
        s = timed.stats(timed.load())
        self.assertEqual((s["n"], s["wins"]), (4, 2))               # ties and missing prices are not counted
        self.assertAlmostEqual(s["balance"], 100 + 2 * .92 - 2)
        self.assertEqual(timed.settle(), [])                        # settled once only

    def test_waits_until_the_price_is_known(self):
        timed.start("BTC", "up", 5, 1.0)
        self.assertEqual(timed.settle(), [])
        self.assertEqual(self.finish(None), [])
        self.assertNotIn("result", timed.load()["bets"][0])

    def test_nothing_starts_without_a_yes(self):
        t = trade.Terminal()
        a = t.handle("up btc")["ask"]
        self.assertEqual(timed.load()["bets"], [])
        self.price = 105.0
        t.handle("yes", a)
        t.handle("yes", a)
        self.assertEqual([b["entry"] for b in timed.load()["bets"]], [105.0])      # the price at the yes, once
        self.assertIn("already have", t.handle("down btc")["text"])

    def test_words(self):
        self.assertEqual(timed.parse("down eth 1m 0.5".split(), 1), ("ETH", "down", 1, .5))
        self.assertEqual(timed.parse("up btc".split(), 1), ("BTC", "up", 5, 1.0))
        for bad in ("up", "up btc 5", "up btc 0m", "up btc 5h", "up btc 5m 1m", "up btc 0", "up btc -1", "up b/c"):
            with self.assertRaises(ValueError, msg=bad):
                timed.parse(bad.split(), 1)
        for bad in ("", "x", "nan", "0", "inf"):
            with self.assertRaises(ValueError, msg=bad):
                timed.set_payout(bad)

    def test_verdicts(self):
        doc = lambda w, n: {"payout": .92, "bets": [{"result": "win" if i < w else "loss", "payout": .92, "stake": 1,
                                                    "pnl": .92 if i < w else -1} for i in range(n)]}
        self.assertAlmostEqual(timed.stats(doc(0, 0))["need"], 1 / 1.92)
        for w, n, word in ((9, 10, "early"), (55, 100, "luck"), (70, 100, "Better"), (30, 100, "Losing")):
            self.assertIn(word, timed.stats(doc(w, n))["verdict"])

    def test_binance_uses_the_last_trade_before_the_end(self):
        asked = []

        def fake(path, **p):
            if path == "time":
                return {"serverTime": self.now}
            asked.append(p["endTime"])
            return [{"p": "7"}, {"p": "8"}] if p["endTime"] - p["startTime"] == 10000 else []
        with mock.patch.object(timed, "binance", fake):
            self.assertIsNone(timed.price_at("binance", "BTC", T0))                 # the exchange's clock is not there yet
            self.now += 2000
            self.assertEqual(timed.price_at("binance", "BTC", T0), 8)
        self.assertEqual(asked, [T0, T0])


if __name__ == "__main__":
    unittest.main()
