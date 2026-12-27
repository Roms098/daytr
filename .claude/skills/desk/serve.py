"""Run the desk on your own phone or computer: a page at http://127.0.0.1:8790 that rescans by itself.

    python3 serve.py [--port 8790] [--every 15] [--open]

Only this device can open it. It never places orders. Practice mode stays whatever crypto/config.json says.
"""

import argparse
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

import desk as d
import cryptocore as cc

wake = threading.Event()
state = {"busy": False, "error": ""}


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


def loop(every):
    while True:
        wake.clear()
        scan()
        wake.wait(every * 60)


def stamp():
    try:
        return os.stat(cc.wpath("desk.html")).st_mtime_ns
    except OSError:
        return 0


WAIT = b"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="4">
<title>Crypto terminal</title><body style="background:#071525;color:#ffb84d;font:18px sans-serif;padding:24px">First scan is running. This page opens by itself in about half a minute."""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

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
            self.reply(200, json.dumps(dict(state, stamp=str(stamp()))).encode())
        else:
            self.reply(404, b"{}")

    def do_POST(self):
        if not self.local():
            return
        if self.path != "/scan" or self.headers.get("X-Desk") != "1":        # other sites cannot send this header
            self.reply(403, b"{}")
            return
        if not state["busy"]:
            state["busy"] = True
            wake.set()
        self.reply(200, b"{}")


def main():
    p = argparse.ArgumentParser(description="Show the desk on this device and keep it fresh. Never places orders.")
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
    threading.Thread(target=loop, args=(max(5, a.every),), daemon=True).start()
    if a.open and shutil.which("termux-open-url"):
        subprocess.Popen(["termux-open-url", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
