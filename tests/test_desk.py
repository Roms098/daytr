import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import desk  # noqa: E402
import terminal  # noqa: E402

CFG = {"account_usd": 1000, "max_daily_loss_usd": 30, "paper": True}
NOW = 1791472500000


def trade(pnl, at=NOW, **kw):
    return dict({"type": "close", "at": at, "coin": "BTC", "side": "long", "pnl_usd": pnl, "r": pnl / 10,
                 "reason": "stop", "paper": True}, **kw)


class Desk(unittest.TestCase):
    def test_results(self):
        s = desk.summarise([trade(20, NOW - 2 * desk.DAY), trade(-10, NOW - desk.DAY), trade(-5)], CFG, NOW)
        self.assertEqual((s["balance"], s["drawdown"], s["today"], s["loss_left"]), (1005, 15, -5, 25))
        self.assertAlmostEqual(s["win_rate"], 1 / 3)

    def test_daily_limit_reached(self):
        s = desk.summarise([trade(-35)], CFG, NOW)
        self.assertEqual(s["loss_left"], 0)
        self.assertIn("STOP: daily limit reached", terminal.render(s, CFG, [], None, None, NOW, []))

    def test_real_trades_stay_out_of_practice_results(self):
        s = desk.summarise([trade(500, paper=False)], CFG, NOW)
        self.assertEqual((s["balance"], s["live_closes"]), (1000, 1))

    def test_empty_desk_and_live_label(self):
        s = desk.summarise([], CFG, NOW)
        self.assertIn(">PRACTICE<", terminal.render(s, CFG, [], None, None, NOW, []))
        self.assertIn(">REAL MONEY<", terminal.render(s, dict(CFG, paper=False), [], None, None, NOW, []))

    def test_headlines_cannot_inject_html(self):
        pulse = {"as_of": NOW, "up": [{"coin": "X", "price": 1, "change": 0.1, "headline": {"title": "<script>bad()</script>"}}]}
        page = terminal.render(desk.summarise([], CFG, NOW), CFG, [], pulse, None, NOW, [])
        self.assertNotIn("<script>bad", page)

    def test_old_scan_is_marked(self):
        page = terminal.render(desk.summarise([], CFG, NOW), CFG, [], None, {"as_of": NOW - 2 * 3600000, "candidates": []}, NOW, [])
        self.assertIn("OLD, refresh before using", page)

    def test_text_screen(self):
        s = desk.summarise([trade(-35)], CFG, NOW)
        pulse = {"as_of": NOW, "up": [{"coin": "X", "price": 1, "change": 0.1, "headline": {"title": "a\x1b[31mb" + "c" * 300}}]}
        out = terminal.text(s, CFG, [], pulse, None, NOW, [])
        self.assertIn("STOP: daily limit reached", out)
        self.assertNotIn("\x1b", out)
        self.assertLessEqual(max(map(len, out.splitlines())), 100)

    def test_text_fits_a_phone_shell(self):
        row = {"name": "Sniper 10-point", "last": {"side": "sell", "bars_ago": 0}, "record": {"avg_r": -0.07, "n": 76}}
        doc = {"as_of": NOW, "coins": [{"coin": "BTC", "tf": "15m", "price": 49111, "indicators": [row]}]}
        old = os.environ.get("COLUMNS")
        os.environ["COLUMNS"] = "45"
        try:
            out = terminal.text(desk.summarise([trade(-3)], CFG, NOW), CFG, [], None, None, NOW, [], ind_doc=doc)
        finally:
            os.environ.pop("COLUMNS") if old is None else os.environ.update(COLUMNS=old)
        self.assertLessEqual(max(map(len, out.splitlines())), 45)

    def test_config_is_never_overwritten(self):
        old = os.environ.get("CRYPTO_DIR")
        with tempfile.TemporaryDirectory() as d:
            os.environ["CRYPTO_DIR"] = d
            try:
                self.assertTrue(desk.init_config())
                self.assertFalse(desk.init_config())
            finally:
                os.environ.pop("CRYPTO_DIR") if old is None else os.environ.update(CRYPTO_DIR=old)


if __name__ == "__main__":
    unittest.main()
