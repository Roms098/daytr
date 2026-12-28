#!/usr/bin/env python3
"""The desk: refresh the market, update practice trades, draw crypto/desk.html.

    python3 desk.py start    settings, open trades, market pulse, setups, dashboard
    python3 desk.py dash     redraw the page from what is already saved
    python3 desk.py term     the same screen as text, for a shell

It never places, changes or approves an order. Only crypto-broker can.
"""

import argparse
try:
    import fcntl
except ImportError:          # Windows
    fcntl = None
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SKILLS, "crypto-setup"))
import cryptocore as cc  # noqa: E402
sys.path.insert(0, HERE)

DAY = 86400000
esc = lambda x: html.escape(str(x), quote=True)


def tool(folder, script, *args):
    """Run one of the pack's tools. (exit code, stdout, stderr)."""
    os.makedirs(cc.workdir(), exist_ok=True)
    with open(cc.wpath("broker.lock"), "w") as lock:
        if folder == "crypto-broker" and fcntl:          # a scan and a trade must not rewrite positions.json at once
            fcntl.flock(lock, fcntl.LOCK_EX)
        p = subprocess.run([sys.executable, os.path.join(SKILLS, folder, script)] + list(args),
                           capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def init_config():
    path = cc.wpath("config.json")
    if os.path.exists(path):
        return False
    os.makedirs(cc.workdir(), exist_ok=True)
    shutil.copy(os.path.join(HERE, "config.json"), path)
    return True


def trading_day(ms):
    return ms // DAY


def summarise(ledger, cfg, now):
    """Practice results only: real-money closes are counted but never mixed in."""
    closes = [e for e in ledger if e.get("type") == "close"]
    paper = sorted((e for e in closes if e.get("paper", True)), key=lambda e: e["at"])
    balance = peak = float(cfg["account_usd"])
    curve, drawdown = [], 0.0
    for e in paper:
        balance += e["pnl_usd"]
        peak = max(peak, balance)
        drawdown = max(drawdown, peak - balance)
        curve.append({"at": e["at"], "balance": balance, "coin": e["coin"], "pnl": e["pnl_usd"]})
    wins = [e for e in paper if e["pnl_usd"] > 0]
    today = sum(e["pnl_usd"] for e in paper if trading_day(e["at"]) == trading_day(now))
    limit = float(cfg["max_daily_loss_usd"])
    return {"start": float(cfg["account_usd"]), "balance": balance, "curve": curve, "trades": paper,
            "drawdown": drawdown, "win_rate": len(wins) / len(paper) if paper else None,
            "avg_r": sum(e["r"] for e in paper) / len(paper) if paper else None,
            "today": today, "limit": limit, "loss_left": max(0.0, limit + min(0.0, today)),
            "live_closes": len(closes) - len(paper)}


def money(x, sign=False):
    s = "{:,.2f}".format(abs(x))
    return ("-" if x < 0 else "+" if sign and x > 0 else "") + "$" + s


def when(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%d %b %H:%M UTC")


def price(x, tick=None):
    return cc.fmt_price(x, tick)


def table(heads, rows, empty):
    if not rows:
        return '<p class="empty">%s</p>' % esc(empty)
    return '<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        "".join("<th>%s</th>" % esc(h) for h in heads),
        "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in r) for r in rows))


def equity_svg(s):
    pts = [{"at": None, "balance": s["start"], "coin": "Start", "pnl": 0}] + s["curve"]
    if len(pts) < 2:
        return '<p class="empty">No closed practice trades yet. The balance line starts with your first one.</p>'
    W, H, L, R, T, B = 900, 240, 70, 16, 14, 26
    lo, hi = min(p["balance"] for p in pts), max(p["balance"] for p in pts)
    pad = max((hi - lo) * 0.12, 1.0)
    lo, hi = lo - pad, hi + pad
    x = lambda i: L + (W - L - R) * i / (len(pts) - 1)
    y = lambda v: T + (H - T - B) * (hi - v) / (hi - lo)
    grid = "".join('<line class="grid" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/><text x="%d" y="%.1f" text-anchor="end">%s</text>' % (
        L, W - R, y(v), y(v), L - 8, y(v) + 4, esc(money(v))) for v in [lo + (hi - lo) * k / 4 for k in range(1, 4)])
    line = " ".join("%.1f,%.1f" % (x(i), y(p["balance"])) for i, p in enumerate(pts))
    data = [{"x": round(x(i), 1), "y": round(y(p["balance"]), 1), "t": "%s | %s%s" % (
        p["coin"], money(p["balance"]), "" if p["at"] is None else " (%s, %s)" % (money(p["pnl"], True), when(p["at"])))}
        for i, p in enumerate(pts)]
    return ('<div class="plot"><svg id="eq" viewBox="0 0 %d %d" role="img" aria-label="Practice balance after each closed trade" '
            'data-points="%s">%s<line class="base" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>'
            '<polyline class="line" points="%s"/><line id="cross" class="cross" y1="%d" y2="%d" hidden/>'
            '<circle id="dot" class="dot" r="5" cx="%.1f" cy="%.1f"/>'
            '<text x="%d" y="%d">Start</text><text x="%d" y="%d" text-anchor="end">Trade %d</text></svg>'
            '<div id="tip" hidden></div></div>') % (
        W, H, esc(json.dumps(data)), grid, L, W - R, y(s["start"]), y(s["start"]), line, T, H - B,
        x(len(pts) - 1), y(pts[-1]["balance"]), L, H - 6, W - R, H - 6, len(pts) - 1)


JS = """
function eq(){const s=document.getElementById('eq');if(s){const p=JSON.parse(s.dataset.points),c=document.getElementById('cross'),d=document.getElementById('dot'),t=document.getElementById('tip'),e=p[p.length-1];
s.addEventListener('pointermove',v=>{const b=s.getBoundingClientRect(),x=(v.clientX-b.left)*900/b.width,q=p.reduce((a,z)=>Math.abs(z.x-x)<Math.abs(a.x-x)?z:a);
c.removeAttribute('hidden');c.setAttribute('x1',q.x);c.setAttribute('x2',q.x);d.setAttribute('cx',q.x);d.setAttribute('cy',q.y);t.hidden=false;t.textContent=q.t;
t.style.left=Math.max(0,Math.min(b.width-t.offsetWidth,q.x*b.width/900-t.offsetWidth/2))+'px'});
s.addEventListener('pointerleave',()=>{c.setAttribute('hidden','');t.hidden=true;d.setAttribute('cx',e.x);d.setAttribute('cy',e.y)})}}eq();
"""


def screen(notes=(), as_text=False, quiet=False):
    import terminal
    import timed
    cfg = cc.load_config()
    now = cc.now_ms()
    notes = list(notes)
    positions = (cc.read_json(cc.wpath("positions.json"), None) or {}).get("positions", [])
    if positions:
        code, out, err = tool("crypto-broker", "broker.py", "positions", "--json")
        if code == 0:
            positions = json.loads(out)["positions"]
        else:
            notes.append("Open trades have no current price: " + (err or out).strip()[-200:])
    saved = lambda name: cc.read_json(cc.wpath(name), None)
    args = (summarise(cc.read_ledger(), cfg, now), cfg, positions, saved("pulse.json"), saved("scout.json"), now, notes)
    more = {"simulated": bool(os.environ.get("CRYPTO_FAKE_EXCHANGE")), "ind_doc": saved("indicators.json"), "timed_doc": timed.load(), "auto_doc": saved("auto.json"), "calls": saved("calls.json")}
    if as_text:
        terminal.show(*args, **more)
        return
    path = cc.wpath("desk.html")
    os.makedirs(cc.workdir(), exist_ok=True)
    fd, part = tempfile.mkstemp(dir=cc.workdir(), suffix=".part")          # the server never sends half a page
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(terminal.render(*args, **more))
    os.replace(part, path)
    if not quiet:
        cc.out("Terminal page: %s" % os.path.abspath(path))


def start(top):
    if init_config():
        cc.out("Created crypto/config.json: practice mode, $100 account, $1 max loss a trade, $3 a day, no leverage.")
    cfg = cc.load_config()
    cc.out("Mode: %s" % ("PRACTICE" if cfg.get("paper", True) else "REAL MONEY"))
    from auto import COINS as coins          # here, because auto needs this folder on the path first
    failed = []
    steps = [("Open trades", ("crypto-broker", "broker.py", "sync")), ("Market", ("crypto-pulse", "pulse.py")),
             ("Setups", ("crypto-scout", "scout.py", "--top", str(top))),
             ("Indicators", ("desk", "indicators.py", *coins, "--tf", "15m")),
             ("Long or short", ("desk", "auto.py"))]
    with ThreadPoolExecutor(len(steps)) as pool:          # they do not depend on each other
        results = list(pool.map(lambda x: tool(*x[1]), steps))
    for (label, _), (code, out, err) in zip(steps, results):
        cc.out("\n== %s ==\n%s" % (label, out.strip()))
        if code and not (label == "Setups" and code == 1 and "Nothing on this board" in out):          # 1 there: none cheap enough to trade
            why = (err or out).strip().splitlines()
            failed.append("%s did not update: %s" % (label, why[-1] if why else "exit code %d" % code))
            cc.out(failed[-1])
    cc.out("")
    screen(failed)
    return 1 if failed else 0


def main():
    p = argparse.ArgumentParser(description="Refresh the desk and draw its dashboard. Never places orders.")
    p.add_argument("command", nargs="?", choices=["start", "dash", "term"], default="start")
    p.add_argument("--top", type=int, default=6, help="how many setups to test (default 6)")
    a = p.parse_args()
    if a.command != "start":
        screen(as_text=a.command == "term")
        return 0
    return start(a.top)


if __name__ == "__main__":
    sys.modules["desk"] = sys.modules["__main__"]          # terminal.py imports this file by name
    sys.exit(cc.run(main))
