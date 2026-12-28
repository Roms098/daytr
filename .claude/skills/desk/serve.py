"""Run the desk on your own phone or computer: a page at http://127.0.0.1:8790 that rescans by itself.

    python3 serve.py [--port 8790] [--every 15] [--open]

Only this device can open it. Practice trades are placed when the user types yes to a ticket; real money is refused.
"""

import argparse
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

import desk as d
import cryptocore as cc
import auto
import live
import timed
import trade

wake = threading.Event()
prompt = trade.Terminal()
state = {"busy": False, "error": "", "news": "", "news_id": 0, "news_at": 0}


def scan():
    state["busy"] = True
    print("Scanning the market (about half a minute)...", flush=True)
    try:
        p = subprocess.run([sys.executable, os.path.join(d.HERE, "desk.py"), "start"], capture_output=True, text=True, timeout=600)
        bad = [x for x in p.stdout.splitlines() if " did not update: " in x]
        state["error"] = " ".join(bad) or ("" if p.returncode == 0 else (p.stderr.strip().splitlines() or ["The scan failed."])[-1])
    except subprocess.TimeoutExpired:
        state["error"] = "The scan took over 10 minutes and was stopped."
    state["busy"] = False
    print(state["error"] or "Scan done.", flush=True)


def fresh_calls(old):
    """Coins that turned to long or short since the last scan, as text for the page."""
    doc = cc.read_json(cc.wpath("auto.json"), None) or {"coins": []}
    calls = dict((r["coin"], (r["state"], r["candle"] - r["hours"] * auto.HOUR, r["price"])) for r in doc["coins"] if r["state"] in ("long", "short"))
    new = [r["coin"] for r in doc["coins"] if r["coin"] in calls and old.get(r["coin"], ())[:2] != calls[r["coin"]][:2]]
    return calls, "\n".join("%s: %s now. For a ticket with SL and TP, type: auto %s" % (c, calls[c][0].upper(), c.lower()) for c in new)


def loop(every):
    calls = {}
    while True:
        wake.clear()
        scan()
        try:
            calls, text = fresh_calls(calls)
            if text:
                live.note_calls([(c, calls[c][0], calls[c][2]) for c in calls if "%s: " % c in text])
                tell(text + "\n" + auto.record_line())
        except Exception as e:
            print("Long or short not updated: %s" % e, flush=True)
        wake.wait(every * 60)


def follow():
    """Play open practice trades forward every minute, so stops and targets are hit while you watch. Opens nothing."""
    while True:
        time.sleep(60)
        try:
            if trade.book().get("positions") and cc.load_config().get("paper", True) and not state["busy"]:
                code, out, err = d.tool("crypto-broker", "broker.py", "sync")
                for line in out.splitlines() if code == 0 else []:
                    if " closed at " in line:
                        print(line, flush=True)
                d.screen(quiet=True)
        except Exception as e:          # a dropped connection must not end the loop
            print("Trades not updated: %s" % e, flush=True)


def tell(text):
    print(text, flush=True)
    d.screen(quiet=True)
    state.update(news=text, news_id=state["news_id"] + 1, news_at=time.time())


def stamp():
    try:
        return os.stat(cc.wpath("desk.html")).st_mtime_ns
    except OSError:
        return 0


WAIT = b"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="4">
<title>Crypto terminal</title><body style="background:#1d1a17;color:#ff9a6b;font:18px sans-serif;padding:24px">First scan is running. This page opens by itself in about half a minute."""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            pass          # the page was closed before the answer was ready

    def local(self):
        """Refuse a website that points its own name at this device."""
        port = self.server.server_address[1]
        if self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port):
            return True
        self.reply(403, b"{}")
        return False

    def do_GET(self):
        if not self.local():
            return
        if self.path == "/":
            try:
                with open(cc.wpath("desk.html"), "rb") as fh:
                    self.reply(200, fh.read(), "text/html")
            except OSError:
                self.reply(200, WAIT, "text/html")
        elif self.path == "/state":
            self.reply(200, json.dumps(dict(state, stamp=str(stamp()), news_new=time.time() - state["news_at"] < 60)).encode())
        elif self.path.startswith(("/live?", "/foot?")):
            q = dict(urllib.parse.parse_qsl(self.path[6:]))
            try:
                if not re.fullmatch(r"[A-Za-z0-9]{1,20}", q.get("coin", "")):
                    raise cc.CryptoError("That is not a coin code")
                self.reply(200, json.dumps((live.foot if self.path.startswith("/foot") else live.snapshot)(q["coin"], q.get("tf", ""))).encode())
            except (cc.CryptoError, KeyError, ValueError, TypeError) as e:
                self.reply(502, json.dumps({"error": str(e)[:200]}).encode())
        else:
            self.reply(404, b"{}")

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/scan", "/cmd") or self.headers.get("X-Desk") != "1":        # other sites cannot send this header
            self.reply(403, b"{}")
            return
        if self.path == "/cmd":
            try:
                size = int(self.headers.get("Content-Length") or 0)
                doc = json.loads(self.rfile.read(size)) if 0 < size <= 2000 else {}
                text, seen = str(doc["text"]), doc.get("seen")
            except (ValueError, KeyError, TypeError, AttributeError):
                self.reply(400, b"{}")
                return
            self.reply(200, json.dumps(prompt.handle(text, seen)).encode())
            return
        if not state["busy"]:
            state["busy"] = True
            wake.set()
        self.reply(200, b"{}")


def main():
    p = argparse.ArgumentParser(description="Show the desk on this device, keep it fresh, and take practice trades.")
    p.add_argument("--port", type=int, default=8790)
    p.add_argument("--every", type=float, default=15, help="minutes between scans, at least 5 (default 15)")
    p.add_argument("--open", action="store_true", help="open the page in the phone's browser")
    a = p.parse_args()
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        sys.exit("Port %d is busy (%s). Is the desk already running? Otherwise: PORT=8791 ./start.sh" % (a.port, e.strerror))
    url = "http://127.0.0.1:%d" % a.port
    print("Crypto terminal: %s\nStop with Ctrl+C." % url, flush=True)
    if stamp():
        d.screen(quiet=True)          # a page saved by an older version would show until the first scan ends
    threading.Thread(target=loop, args=(max(5, a.every),), daemon=True).start()
    threading.Thread(target=follow, daemon=True).start()
    threading.Thread(target=timed.watch, args=(tell,), daemon=True).start()
    if a.open and shutil.which("termux-open-url"):
        subprocess.Popen(["termux-open-url", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
