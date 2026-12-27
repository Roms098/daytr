#!/usr/bin/env python3
"""The desk: refresh the market, update practice trades, draw crypto/desk.html.

    python3 desk.py start    settings, open trades, market pulse, setups, dashboard
    python3 desk.py dash     redraw the dashboard from what is already saved

It never places, changes or approves an order. Only crypto-broker can.
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SKILLS, "crypto-setup"))
import cryptocore as cc  # noqa: E402
sys.path.insert(0, HERE)
import indicators  # noqa: E402

DAY = 86400000
esc = lambda x: html.escape(str(x), quote=True)


def tool(folder, script, *args):
    """Run one of the pack's tools. (exit code, stdout, stderr)."""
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


CSS = """
:root{color-scheme:light;--bg:#f6f6f5;--card:#fff;--ink:#191919;--mute:#666;--rule:#e4e4e2;--line:#257de0;--good:#006c10;--bad:#b52a2b}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#101010;--card:#191919;--ink:#efefef;--mute:#9c9c9c;--rule:#303030;--line:#338ced;--good:#0aac23;--bad:#eb6263}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:24px 16px 48px;display:grid;gap:16px}
header{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline;justify-content:space-between}
h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 8px}p{margin:0 0 8px}.mute,.empty{color:var(--mute)}
.mode{font-weight:700;border:2px solid currentColor;border-radius:6px;padding:1px 10px}.live{color:var(--bad)}
section{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:16px;min-width:0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.kpis div{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:12px 14px}
.kpis b{display:block;font-size:24px;line-height:1.3}.kpis span{color:var(--mute);font-size:13px}
.stop{border:2px solid var(--bad)}
.scroll{overflow-x:auto}a{color:inherit;margin-right:12px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th{color:var(--mute);font-weight:500;font-size:13px}th,td{text-align:left;padding:7px 14px 7px 0;border-top:1px solid var(--rule);white-space:nowrap}td:last-child{white-space:normal;min-width:190px}
thead th{border-top:0}.plot{position:relative}svg{width:100%;height:auto;display:block}svg text{fill:var(--mute);font-size:12px}
.grid{stroke:var(--rule)}.base{stroke:var(--mute);stroke-dasharray:3 4}.line{fill:none;stroke:var(--line);stroke-width:2;stroke-linejoin:round}
.dot{fill:var(--line);stroke:var(--card);stroke-width:2}.cross{stroke:var(--mute)}
#tip{position:absolute;top:0;background:var(--ink);color:var(--card);border-radius:6px;padding:4px 9px;font-size:13px;pointer-events:none}
"""
JS = """
const s=document.getElementById('eq');if(s){const p=JSON.parse(s.dataset.points),c=document.getElementById('cross'),d=document.getElementById('dot'),t=document.getElementById('tip'),e=p[p.length-1];
s.addEventListener('pointermove',v=>{const b=s.getBoundingClientRect(),x=(v.clientX-b.left)*900/b.width,q=p.reduce((a,z)=>Math.abs(z.x-x)<Math.abs(a.x-x)?z:a);
c.removeAttribute('hidden');c.setAttribute('x1',q.x);c.setAttribute('x2',q.x);d.setAttribute('cx',q.x);d.setAttribute('cy',q.y);t.hidden=false;t.textContent=q.t;
t.style.left=Math.max(0,Math.min(b.width-t.offsetWidth,q.x*b.width/900-t.offsetWidth/2))+'px'});
s.addEventListener('pointerleave',()=>{c.setAttribute('hidden','');t.hidden=true;d.setAttribute('cx',e.x);d.setAttribute('cy',e.y)})}
"""


def render(s, cfg, positions, pulse, scout, now, notes, simulated=False, ind=None):
    live = not cfg.get("paper", True)
    pct = lambda v: "n/a" if v is None else "%.0f%%" % (v * 100)
    r = lambda v: "n/a" if v is None else "%+.2fR" % v
    stopped = s["loss_left"] <= 0
    kpis = [("Practice balance", money(s["balance"]), "started at " + money(s["start"])),
            ("Today", money(s["today"], True), "closed trades, UTC day"),
            ("Loss room left today", money(s["loss_left"]), "STOP: daily limit reached" if stopped else "of " + money(s["limit"])),
            ("Win rate", pct(s["win_rate"]), "%d closed trades" % len(s["trades"])),
            ("Average result", r(s["avg_r"]), "1R = amount risked"),
            ("Worst drop", money(s["drawdown"]), "from a balance high")]
    pos = [["PRACTICE" if p.get("paper", True) else "REAL", p["coin"], p["side"], price(p["entry"], p.get("tick")),
            price(p["mark"], p.get("tick")) if p.get("mark") else "no price",
            "n/a" if p.get("unrealized_usd") is None else "%s (%+.2fR)" % (money(p["unrealized_usd"], True), p["r_now"]),
            price(p["stop"], p.get("tick")), price(p["target"], p.get("tick")), when(p["exit_by"])] for p in positions]
    setups = []
    for c in (scout or {}).get("candidates", []):
        pl = c["plan"]
        setups.append([c["coin"], c["side"], c["setup"], price(pl["entry"], pl.get("tick")), price(pl["stop"], pl.get("tick")),
                       price(pl["target"], pl.get("tick")), r((c.get("backtest") or {}).get("avg_r"))])
    movers = [[m["coin"], price(m["price"], m.get("tick")), "%+.1f%%" % (m["change"] * 100),
               m.get("read") or "", (m.get("headline") or {}).get("title", "")]
              for m in ((pulse or {}).get("up", []) + (pulse or {}).get("down", []))]
    closed = [[when(e["at"]), e["coin"], e["side"], e.get("setup") or "manual", money(e["pnl_usd"], True), "%+.2fR" % e["r"], e["reason"]]
              for e in reversed(s["trades"][-15:])]
    reads = [[c["coin"], c["tf"], r["name"], r["now"], indicators.last_words(r["last"]), indicators.record_words(r["record"])]
             for c in (ind or {}).get("coins", []) for r in c["indicators"]]
    charts = " ".join('<a href="%s">%s %s chart</a>' % (esc(c["chart"]), esc(c["coin"]), esc(c["tf"])) for c in (ind or {}).get("coins", []))
    btc = ((pulse or {}).get("mood") or {}).get("btc") or {}
    mood = "BTC %s (%+.1f%% in 24h). " % (price(btc["price"], btc.get("tick")), btc["change"] * 100) if btc.get("price") else ""
    age = lambda d: "never" if not d else when(d["as_of"]) + (" (OLD, refresh before using)" if now - d["as_of"] > 3600000 else "")
    warn = (["SIMULATED MARKET: every price on this page is made up."] if simulated else []) + notes
    if s["live_closes"]:
        warn.append("%d real-money trades are left out of these practice results." % s["live_closes"])
    return """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crypto desk</title><style>%s</style><main>
<header><h1>Crypto desk</h1><span class="mode%s">%s</span><span class="mute">Updated %s</span></header>%s
<div class="kpis">%s</div>
<section><h2>Practice balance after each trade</h2>%s</section>
<section><h2>Open trades</h2>%s</section>
<section><h2>Setups</h2><p class="mute">%s%s Scanned: %s. Past result is the average per trade after costs. None of these setups has a proven edge.</p>%s</section>
<section><h2>Indicators</h2><p class="mute">Checked: %s. %s</p>%s</section>
<section><h2>Biggest movers</h2><p class="mute">Checked: %s</p>%s</section>
<section><h2>Closed trades</h2>%s</section></main><script>%s</script></html>""" % (
        CSS, " live" if live else "", "REAL MONEY" if live else "PRACTICE", when(now),
        '<section class="stop">%s</section>' % "".join("<p>%s</p>" % esc(w) for w in warn) if warn else "",
        "".join('<div%s><span>%s</span><b>%s</b><span>%s</span></div>' % (
            ' class="stop"' if stopped and k.startswith("Loss") else "", esc(k), esc(v), esc(n)) for k, v, n in kpis),
        equity_svg(s),
        table(["Mode", "Coin", "Side", "Entry", "Now", "Result", "Stop", "Target", "Out by"], pos, "No open trades."),
        esc(mood), esc((scout or {}).get("regime_read") or ""), age(scout),
        table(["Coin", "Side", "Setup", "Entry", "Stop", "Target", "Past result"], setups, "No setups. Not trading is a fine result."),
        age(ind), charts, table(["Coin", "Candles", "Indicator", "Now", "Last signal", "Past result after costs"], reads, "No indicator readings yet."),
        age(pulse), table(["Coin", "Price", "24h", "Read", "Headline"], movers, "No market data yet."),
        table(["Closed", "Coin", "Side", "Setup", "Result", "R", "Why"], closed, "No closed trades yet."), JS)


def dash(notes=()):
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
    s = summarise(cc.read_ledger(), cfg, now)
    page = render(s, cfg, positions, cc.read_json(cc.wpath("pulse.json"), None), cc.read_json(cc.wpath("scout.json"), None),
                  now, notes, simulated=bool(os.environ.get("CRYPTO_FAKE_EXCHANGE")),
                  ind=cc.read_json(cc.wpath("indicators.json"), None))
    path = cc.wpath("desk.html")
    os.makedirs(cc.workdir(), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(page)
    cc.out("Dashboard: %s" % os.path.abspath(path))


def start(top):
    if init_config():
        cc.out("Created crypto/config.json: practice mode, $1,000 account, $10 max loss a trade, $30 a day, no leverage.")
    cfg = cc.load_config()
    cc.out("Mode: %s" % ("PRACTICE" if cfg.get("paper", True) else "REAL MONEY"))
    failed = []
    for label, args in [("Open trades", ("crypto-broker", "broker.py", "sync")),
                        ("Market", ("crypto-pulse", "pulse.py")),
                        ("Setups", ("crypto-scout", "scout.py", "--top", str(top))),
                        ("Indicators", ("desk", "indicators.py", "BTC", "ETH", "SOL", "--tf", "15m"))]:
        code, out, err = tool(*args)
        cc.out("\n== %s ==\n%s" % (label, out.strip()))
        if code:
            why = (err or out).strip().splitlines()
            failed.append("%s did not update: %s" % (label, why[-1] if why else "exit code %d" % code))
            cc.out(failed[-1])
    cc.out("")
    dash(failed)
    return 1 if failed else 0


def main():
    p = argparse.ArgumentParser(description="Refresh the desk and draw its dashboard. Never places orders.")
    p.add_argument("command", nargs="?", choices=["start", "dash"], default="start")
    p.add_argument("--top", type=int, default=6, help="how many setups to test (default 6)")
    a = p.parse_args()
    if a.command == "dash":
        dash()
        return 0
    return start(a.top)


if __name__ == "__main__":
    sys.exit(cc.run(main))
