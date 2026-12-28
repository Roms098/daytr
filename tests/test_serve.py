import http.client
import os
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "skills", "desk"))
import desk  # noqa: E402,F401
import serve  # noqa: E402


class ServeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.old = os.environ.get("CRYPTO_DIR")
        os.environ["CRYPTO_DIR"] = self.dir.name
        for name, text in (("desk.html", "PAGE"), ("config.json", "SECRET")):
            with open(os.path.join(self.dir.name, name), "w") as fh:
                fh.write(text)
        self.server = serve.http.server.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        os.environ.pop("CRYPTO_DIR") if self.old is None else os.environ.update(CRYPTO_DIR=self.old)
        self.dir.cleanup()
        serve.state["busy"] = False
        serve.wake.clear()

    def ask(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        out = r.status, r.read().decode()
        c.close()
        return out

    def test_serves_only_the_page(self):
        self.assertEqual(self.ask("GET", "/"), (200, "PAGE"))
        for path in ("/config.json", "/../config.json", "/crypto/config.json"):
            self.assertEqual(self.ask("GET", path)[0], 404)

    def test_other_sites_are_refused(self):
        self.assertEqual(self.ask("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/scan")[0], 403)
        self.assertFalse(serve.wake.is_set())

    def test_scan_wakes_the_loop(self):
        self.assertEqual(self.ask("POST", "/scan", X_Desk="1")[0], 200)
        self.assertTrue(serve.wake.is_set())

    def test_each_call_is_announced_once(self):
        def calls(old, **states):
            coins = [{"coin": c, "state": st, "candle": t, "hours": h, "price": 100.0} for c, (st, t, h) in states.items()]
            serve.cc.write_json(os.path.join(self.dir.name, "auto.json"), {"coins": coins})
            return serve.fresh_calls(old)
        hour = serve.auto.HOUR
        old, text = calls({}, BTC=("long", 5 * hour, 0), ETH=("wait", 5 * hour, 0))
        self.assertIn("BTC: LONG", text)
        self.assertNotIn("ETH", text)
        old, text = calls(old, BTC=("long", 6 * hour, 1))          # the same call, one candle later
        self.assertEqual(text, "")
        old, text = calls(old, BTC=("short", 7 * hour, 0))
        self.assertIn("BTC: SHORT", text)


if __name__ == "__main__":
    unittest.main()
