import math
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import desk  # noqa: E402
import auto  # noqa: E402
import trade  # noqa: E402


def candles(n, drift, buy=0.7):
    out, p = [], 100.0
    for i in range(n):
        o, p = p, p * (1 + drift + 0.002 * math.sin(i * 1.7))
        out.append((i * auto.HOUR, o, max(o, p) * 1.001, min(o, p) * 0.999, p, 10.0, 1000.0, 1000.0 * buy))
    return out


class AutoTest(unittest.TestCase):
    def state(self, bars):
        with mock.patch.object(auto.ind, "load", lambda *a, **k: bars):
            return auto.read("BTC", 0)

    def test_up_is_long_down_is_short_and_split_is_wait(self):
        for drift, buy, side in ((.002, .7, 1), (-.002, .3, -1), (.002, .3, 0)):
            bars = candles(400, drift, buy)
            self.assertEqual(auto.rule(bars, auto.ind.compute(bars))[0][-1], side)

    def test_only_a_fresh_agreement_counts(self):
        bars = candles(400, .002)
        self.assertEqual(self.state(bars)["state"], "late")
        bars[-4:] = [b[:7] + (10.0,) for b in bars[-4:]]
        r = self.state(bars)
        self.assertEqual((r["state"], r["side"], r["missing"]), ("wait", "long", ["orderflow"]))

    def test_stop_and_target_are_on_the_right_sides(self):
        for drift, buy, sign in ((.002, .7, 1), (-.002, .3, -1)):
            r = self.state(candles(400, drift, buy))
            self.assertGreater(sign * (r["price"] - r["stop"]), 0)
            self.assertAlmostEqual((r["target"] - r["price"]) / (r["price"] - r["stop"]), 2)

    def test_later_candles_never_change_an_earlier_answer(self):
        bars = candles(420, .0002)
        whole = auto.rule(bars, auto.ind.compute(bars))[0]
        for n in (300, 350, 401):
            self.assertEqual(auto.rule(bars[:n], auto.ind.compute(bars[:n]))[0], whole[:n])

    def test_thin_coins_follow_the_risk_floor(self):
        venue = mock.Mock(**{"markets.return_value": [{"coin": "BTC", "symbol": "B"}, {"coin": "LINK", "symbol": "L"}],
                             "tickers.return_value": {"B": {"quote_volume": 6e6}, "L": {"quote_volume": 4e6}}})
        with mock.patch.object(auto.cc, "get_venue", lambda: venue), \
                mock.patch.object(auto.cc, "load_config", lambda: {"min_quote_volume_usd": 20e6}):
            self.assertEqual(auto.too_thin(), {"LINK"})

    def test_wait_gives_no_ticket_and_long_uses_its_stop(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"CRYPTO_DIR": folder}):
            r = {"coin": "BTC", "state": "wait", "side": "long", "hours": 0, "missing": ["EMA 200"], "stop_pct": 1.5}
            calls, thin = [], set()

            def tool(folder, script, *args):
                calls.append((script,) + args)
                return 1, "", "stop here"
            with mock.patch.object(auto, "read", lambda *a: r), mock.patch.object(auto, "too_thin", lambda: thin), mock.patch.object(desk, "tool", tool):
                t = trade.Terminal()
                got = t.handle("auto btc")
                self.assertIsNone(got["ask"])
                self.assertIn("WAIT", got["text"])
                self.assertEqual(calls, [])
                r["state"] = "short"
                thin.add("BTC")
                self.assertIn("too little", t.handle("auto btc")["text"])
                self.assertEqual(calls, [])
                thin.clear()
                r["state"] = "short"
                with mock.patch.object(trade, "run", lambda *a: calls.append(a) or ""):
                    t.handle("auto btc")
                plan = next(c for c in calls if "plan" in c)
                self.assertEqual([plan[plan.index(k) + 1] for k in ("--side", "--stop", "--target")], ["short", "pct:1.5", "2R"])
                self.assertFalse([c for c in calls if "place" in c])


if __name__ == "__main__":
    unittest.main()
