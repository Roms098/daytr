import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import indicators as ind  # noqa: E402

NOW = 1791472500000 // 900000 * 900000 + 60000
STEP = {"1s": 1000, "1m": 60000, "5m": 300000, "15m": 900000, "1h": 3600000}


def fake(symbol, interval, start, end):
    """Made-up Binance rows: a wave plus noise, the same for the same time."""
    out, step = [], STEP[interval]
    price = lambda t: 60000 * (1 + 0.03 * math.sin(t / 4e7) + 0.004 * math.sin(t / 2.3e6))
    for t in range((start + step - 1) // step * step, end + 1, step):
        rnd = random.Random(t)
        o, c = price(t), price(t + step)
        hi, lo = max(o, c) * (1 + rnd.random() * .001), min(o, c) * (1 - rnd.random() * .001)
        v = (1 + rnd.random() * 3) * step / 1000
        share = min(.95, max(.05, .5 + (c - o) / o * 40 + rnd.uniform(-.1, .1)))
        mid = (o + c) / 2
        out.append([t, str(o), str(hi), str(lo), str(c), str(v), t + step - 1, str(v * mid), 9, str(v * share), str(v * share * mid), "0"])
    return out


def flat(prices, buy=.5):
    return [(i * 900000, p, p + 1, p - 1, p, 10.0, 10.0 * p, 10.0 * p * buy) for i, p in enumerate(prices)]


class Indicators(unittest.TestCase):
    def test_only_closed_candles(self):
        bars = ind.load("BTCUSDT", "15m", NOW, fetch=fake)
        self.assertEqual(len(bars), 3000)
        self.assertLessEqual(bars[-1][0] + 900000, NOW)

    def test_signals_never_change_when_later_candles_arrive(self):
        bars = ind.load("BTCUSDT", "15m", NOW, pages=1, fetch=fake)
        full = ind.compute(bars)["signals"]
        self.assertTrue(all(any(v) for v in full.values()), "every indicator should fire in the test data")
        for cut in (300, 555, 801):
            part = ind.compute(bars[:cut])["signals"]
            for k in ind.NAMES:
                self.assertEqual(part[k], full[k][:cut])

    def test_trend_is_tight_when_clean_and_wide_in_chop(self):
        clean = flat([1000 + 2 * i for i in range(80)])
        chop = flat([1000 + (10 if i % 2 else 0) for i in range(80)])
        for bars, want in ((clean, 1.0), (chop, 0.0)):
            _, _, q = ind.adaptive_trend(bars, ind.cc.atr(bars))
            self.assertAlmostEqual(q[-1], want, places=1)

    def test_record_target_stop_and_costs(self):
        bars = flat([100.0] * 5)
        atr, sig = [1.0] * 5, [1, 0, 0, 0, 0]
        win = bars[:3] + [(0, 100, 106, 99.5, 105, 1, 1, 1)] + bars[4:]
        lose = bars[:3] + [(0, 100, 106, 97, 98, 1, 1, 1)] + bars[4:]
        self.assertTrue(1.9 < ind.record(win, atr, sig)["avg_r"] < 2)
        self.assertTrue(-1.1 < ind.record(lose, atr, sig)["avg_r"] < -1)     # touched both: counts as the stop

    def test_open_trade_is_not_a_result(self):
        self.assertEqual(ind.record(flat([100.0] * 5), [1.0] * 5, [1, 0, 0, 0, 0])["n"], 0)

    def test_footprint_adds_up(self):
        foot = ind.footprint("BTCUSDT", "15m", NOW, fetch=fake)
        self.assertEqual(len(foot["bars"]), ind.FOOT_BARS)
        b = foot["bars"][-1]
        rows = fake("BTCUSDT", "1s", b["t"], b["t"] + 899999)
        self.assertAlmostEqual(b["total"], sum(float(r[7]) for r in rows), delta=1)
        self.assertAlmostEqual(b["delta"], sum(2 * float(r[10]) - float(r[7]) for r in rows), delta=1)

    def test_footprint_chart_shows_every_level_and_total(self):
        foot = ind.footprint("BTCUSDT", "15m", NOW, fetch=fake)
        art = ind.foot_table(foot, "15m", [["SL", foot["bars"][-1]["l"]]])
        self.assertEqual(art.count('class="fc '), sum(len(b["levels"]) for b in foot["bars"]))
        self.assertEqual(art.count('class="poc"'), len(foot["bars"]))
        self.assertEqual(art.count("Σ "), 2 * len(foot["bars"]))
        self.assertIn(">SL ", art)
        for b in foot["bars"]:
            self.assertTrue(b["l"] <= min(b["o"], b["c"]) and max(b["o"], b["c"]) <= b["h"])

    def test_footprint_stacked_buying(self):
        def buyers(symbol, interval, start, end):
            return [[start + i * 1000] + [str(100 + i % 24)] * 4 + ["1", 0, str(100 + i % 24), 1, "1", str(100 + i % 24), 0] for i in range(900)]
        self.assertTrue(ind.footprint("X", "15m", NOW, fetch=buyers, bars=1)["bars"][0]["calls"].get("stack") == 1)

    def test_flow_calls_buy_sell_and_disagree(self):
        even = [(0, side, 100 + k, 100.0) for k in range(10) for side in (0, 1)]
        self.assertEqual(ind.flow_calls(even, [100, 109, 100, 109]), {})
        sold = even + [(0, 0, 105, 300.0)]
        self.assertEqual(ind.flow_calls(sold, [100, 109, 100, 108]).get("absorb"), 1)       # sellers led, price rose
        self.assertNotIn("absorb", ind.flow_calls(sold, [108, 109, 100, 100]))
        self.assertEqual(ind.call_side({"stack": 1, "absorb": 1}), 1)
        self.assertEqual(ind.call_side({"stack": 1, "absorb": -1}), 0)
        ind.flow_calls([(0, 1, 100.0000001, 5.0), (0, 0, 99.9999, 5.0)], [100, 100, 100, 100])       # a flat candle is quick

    def test_flow_calls_do_not_change_as_the_window_moves(self):
        early = ind.footprint("BTCUSDT", "15m", NOW, fetch=fake)["bars"]
        late = dict((b["t"], b["calls"]) for b in ind.footprint("BTCUSDT", "15m", NOW + 3 * 900000, fetch=fake)["bars"])
        same = [b for b in early if b["t"] in late]
        self.assertEqual(len(same), ind.FOOT_BARS - 3)
        self.assertTrue(all(b["calls"] == late[b["t"]] for b in same))

    def test_running_candle_gets_no_signal(self):
        foot = ind.footprint("BTCUSDT", "15m", NOW, fetch=fake)
        for b in foot["bars"]:
            b["calls"] = {}
        foot["bars"][-1]["calls"] = {"stack": 1}
        self.assertIn("▲ BUY", ind.foot_table(foot, "15m"))
        self.assertNotIn("▲ BUY", ind.foot_table(foot, "15m", running=True) + ind.calls_html(foot, "15m", running=True))

    def test_page(self):
        res, bars, values, foot = ind.analyse("btc/usdt", "15m", NOW, fetch=fake)
        text = ind.page(res, bars, values, foot, simulated=True)
        self.assertIn("SIMULATED", text)
        self.assertNotIn("None", text)


class CacheTest(unittest.TestCase):
    def test_saved_candles_give_the_same_answer_with_one_small_request(self):
        import tempfile
        from unittest import mock
        step, calls = 900000, []

        def fetch(symbol, tf, a, b):
            calls.append((b - a) // step + 1)
            return [[t, 1, 2, 0.5, t % 7 + 1, 1, t, 10, 1, 5, 5] for t in range(-(-a // step) * step, b + 1, step)]
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"CRYPTO_DIR": folder}), \
                mock.patch.object(ind, "klines", fetch):
            now = 5000 * step + 1000
            ind.load("AUSDT", "15m", now, fetch=fetch)
            calls.clear()
            again = ind.load("AUSDT", "15m", now + 2 * step, fetch=fetch)
            self.assertEqual(calls, [2])
            self.assertEqual(again, ind.load("AUSDT", "15m", now + 2 * step, fetch=lambda *a: fetch(*a)))


if __name__ == "__main__":
    unittest.main()
