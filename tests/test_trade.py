import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import desk  # noqa: E402
import trade  # noqa: E402

ORDER = {"coin": "BTC", "side": "long", "qty": 0.001, "step": 0.001, "entry": 50000, "stop": 49500, "target": 51000, "margin": 50,
         "leverage": 1, "loss_at_stop_usd": 0.6, "gain_at_target_usd": 0.9, "exit_by": 1798444200000}


class TradeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(os.environ, {"CRYPTO_DIR": self.dir.name})
        env.start()
        self.addCleanup(env.stop)
        self.save("config.json", {"paper": True, "account_usd": 100})
        self.calls, self.verdict = [], {"verdict": "PASS", "reasons": []}
        for target, new in ((desk, "tool"), (desk, "screen")):
            p = mock.patch.object(target, new, side_effect=self.tool if new == "tool" else lambda **k: None)
            p.start()
            self.addCleanup(p.stop)
        self.t = trade.Terminal()

    def save(self, name, doc):
        with open(os.path.join(self.dir.name, name), "w") as fh:
            json.dump(doc, fh)

    def tool(self, folder, script, *args):
        self.calls.append((script,) + args)
        if script == "check.py":
            return 0, json.dumps([self.verdict]), ""
        if script == "timemachine.py":
            return 0, json.dumps({"mc": {"target": .1, "stop": .4, "open": .5, "avg_r": -.08}}), ""
        if args[:1] == ("ticket",):
            return 0, json.dumps({"order": ORDER, "paper": True, "ready": True, "why_not": [], "fingerprint": "abc"}), ""
        if args[:1] == ("positions",):
            return 0, json.dumps({"positions": [{"id": "p1", "coin": "BTC", "side": "long", "mark": 50100, "unrealized_usd": .1, "r_now": .2}]}), ""
        return 0, "done", ""

    def sent(self, word):
        return [c for c in self.calls if word in c]

    def test_only_yes_places_and_only_once(self):
        r = self.t.handle("buy btc")
        self.assertIn("loses on average", r["text"])
        self.assertFalse(self.sent("place"))
        self.assertTrue(self.t.handle("yes", r["ask"])["changed"])
        self.assertEqual(self.sent("place"), [("broker.py", "place", "--yes", "abc")])
        self.t.handle("yes", r["ask"])
        self.assertEqual(len(self.sent("place")), 1)

    def test_a_yes_to_another_or_dropped_or_old_ticket_places_nothing(self):
        old = self.t.handle("buy btc")["ask"]
        self.t.handle("buy btc")
        self.t.handle("yes", old)                                   # an earlier ticket
        a = self.t.handle("buy btc")["ask"]
        self.t.handle("no", a)
        self.t.handle("yes", a)                                     # cancelled
        a = self.t.handle("buy btc")["ask"]
        self.t.handle("help")
        self.t.handle("yes", a)                                     # another command came between
        a = self.t.handle("buy btc")["ask"]
        self.t.ask["at"] -= 301
        self.t.handle("yes", a)                                     # too old
        for text in ("y", "yes please", "ok"):
            self.t.handle(text, self.t.handle("buy btc")["ask"])    # not a plain yes
        self.assertFalse(self.sent("place"))

    def test_real_money_is_refused(self):
        self.save("config.json", {"paper": False})
        for text in ("buy btc", "close btc", "stop btc 5"):
            self.assertIn("real money", self.t.handle(text)["text"])
        self.assertEqual(self.calls, [])
        self.save("config.json", {"paper": True})
        a = self.t.handle("buy btc")["ask"]
        self.save("config.json", {"paper": False})                  # switched while the ticket was open
        self.t.handle("yes", a)
        self.assertFalse(self.sent("place"))
        self.save("config.json", {"paper": True})
        self.save("positions.json", {"positions": [{"id": "p", "coin": "BTC", "side": "long", "paper": False}]})
        self.assertIn("real-money", self.t.handle("close btc")["text"])
        self.assertFalse(self.sent("close"))

    def test_a_block_is_final(self):
        self.verdict = {"verdict": "BLOCK", "reasons": ["daily loss limit"]}
        r = self.t.handle("buy btc")
        self.assertIn("daily loss limit", r["text"])
        self.assertIsNone(r["ask"])

    def test_opposite_side_closes_after_a_yes(self):
        self.save("positions.json", {"positions": [{"id": "p1", "coin": "BTC", "side": "long", "paper": True}]})
        self.assertIn("already have", self.t.handle("buy btc")["text"])
        a = self.t.handle("sell btc")["ask"]
        self.assertFalse(self.sent("close"))
        self.t.handle("yes", a)
        self.assertEqual(self.sent("close"), [("broker.py", "close", "BTC", "--yes", "BTC")])

    def test_words_become_exact_settings(self):
        plan, coin, side, risk = trade.parse_order("sell eth stop 1.5% target 3r hold 4h risk 0.5".split())
        self.assertEqual((coin, side, risk), ("ETH", "short", "0.5"))
        self.assertEqual(plan[plan.index("--stop") + 1], "pct:1.5")
        self.assertEqual(plan[plan.index("--target") + 1], "3R")
        for bad in ("buy", "buy btc 100", "buy btc at 48000", "buy --live", "buy btc stop -1", "buy btc stop nan",
                    "buy btc hold 5", "buy btc risk 1 risk 9", "buy btc target --live"):
            with self.assertRaises(trade.Refused, msg=bad):
                trade.parse_order(bad.split())


if __name__ == "__main__":
    unittest.main()
