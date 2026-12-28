"""The Live screen: profit so far, a moving chart, the order book, market trades and what the desk did.

snapshot() is asked for every few seconds by the page while the Live tab is open. Prices are Binance spot,
or Hyperliquid where Binance is blocked. Nothing here places an order.
"""

import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import timed          # first: it puts cryptocore on the path
import cryptocore as cc
import desk as d
import indicators as ind

ROWS, BARS, KEEP, PAST = 7, 150, 50, 1000
FRAMES = {"1m": 60000, "5m": 300000}
lock, cache, history = threading.Lock(), {}, {}
esc = d.esc


def kept(key, seconds, make):
    """make() at most once every `seconds` for a key, however many pages are open."""
    hit = cache.get(key)
    if hit and time.monotonic() - hit[0] < seconds:
        return hit[1]
    value = make()
    cache[key] = (time.monotonic(), value)
    return value


def levels(rows, tick, up):
    """Order-book rows grouped to a price step, best first: [price, size, dollars so far]."""
    sizes = {}
    for p, q in rows:
        k = math.ceil(p / tick - 1e-9) if up else math.floor(p / tick + 1e-9)
        sizes[k] = sizes.get(k, 0) + q
    out, total = [], 0.0
    for k in sorted(sizes, reverse=not up)[:ROWS]:
        total += sizes[k] * k * tick
        out.append([k * tick, sizes[k], total])
    return out


def group(bids, asks):
    if not bids or not asks:
        raise cc.CryptoError("The order book is empty.")
    span = min(bids[0][0] - bids[-1][0], asks[-1][0] - asks[0][0]) or bids[0][0] * 1e-5
    tick = ind.nice_tick(span, ROWS)
    return {"tick": tick, "bids": levels(bids, tick, False), "asks": levels(asks, tick, True), "spread": asks[0][0] - bids[0][0]}


def candles(key, step, fetch):
    """The last PAST candles, the running one included. After the first call only the newest are downloaded."""
    rows = history.setdefault(key, {})
    gap = (cc.now_ms() - max(rows)) // step + 2 if rows else PAST
    if gap >= PAST:
        rows.clear()
    for r in fetch(min(gap, PAST)):
        rows[r[0]] = r
    for t in sorted(rows)[:-PAST]:
        del rows[t]
    return [rows[t] for t in sorted(rows)]


def signals(key, bars, names):
    """Buy and sell signals on closed candles only, so a mark never disappears, with each indicator's past."""
    closed = bars[:-1]
    if len(closed) < 300:
        return {"marks": [], "signals": []}
    hit = cache.get(key + ("signals",))
    if hit and hit[0] == closed[-1][0]:
        return hit[1]
    x = ind.compute(closed)
    marks = [[closed[i][0], s, "".join(names[k] for k in names if x["signals"][k][i] == s)]
             for i in range(max(0, len(closed) - BARS), len(closed)) for s in (1, -1) if any(x["signals"][k][i] == s for k in names)]
    out = []
    for k in names:
        last, past = ind.last_signal(closed, x["signals"][k]), ind.record(closed, x["atr"], x["signals"][k])
        out.append({"name": ind.NAMES[k], "side": last["side"] if last else "", "at": last["at"] if last else 0,
                    "price": last["price"] if last else 0, "past": "%+.2fR of %d" % (past["avg_r"], past["n"]) if past["n"] else "none"})
    cache[key + ("signals",)] = (closed[-1][0], {"marks": marks, "signals": out})
    return cache[key + ("signals",)][1]


MARKS = {"ema": "E", "sniper": "S", "trend": "T", "orderflow": "F"}


def from_binance(coin, tf):
    s = coin + "USDT"
    f = lambda rows: [(float(p), float(q)) for p, q in rows]
    book = timed.binance("depth", symbol=s, limit=100)
    tape = timed.binance("aggTrades", symbol=s, limit=12)
    bars = candles((coin, tf, "Binance"), FRAMES[tf], lambda n: [ind.bar(b) for b in timed.binance("klines", symbol=s, interval=tf, limit=n)])
    day = kept((coin, "day"), 60, lambda: timed.binance("ticker/24hr", symbol=s))
    return {"source": "Binance", "book": group(f(book["bids"]), f(book["asks"])), "change": float(day["priceChangePercent"]),
            "tape": [[float(t["p"]), float(t["q"]), int(t["T"]), "sell" if t["m"] else "buy"] for t in reversed(tape)],
            "all": bars, "names": MARKS}


def from_hyperliquid(coin, tf):
    f = lambda rows: [(float(x["px"]), float(x["sz"])) for x in rows]
    book = timed.hyperliquid(type="l2Book", coin=coin) or {}
    bids, asks = (book.get("levels") or [[], []])[:2]
    tape = timed.hyperliquid(type="recentTrades", coin=coin) or []
    end, step = cc.now_ms(), FRAMES[tf]

    def fetch(n):          # no buyer and seller split here, so no orderflow signal
        got = timed.hyperliquid(type="candleSnapshot", req={"coin": coin, "interval": tf, "startTime": end - n * step, "endTime": end}) or []
        rows = [[int(b["t"])] + [float(b[k]) for k in "ohlcv"] for b in got]
        return [tuple(b + [b[5] * b[4], b[5] * b[4] / 2]) for b in rows]
    bars = candles((coin, tf, "Hyperliquid"), step, fetch)
    return {"source": "Hyperliquid", "book": group(f(bids), f(asks)), "change": None,
            "tape": [[float(t["px"]), float(t["sz"]), int(t["time"]), "buy" if t["side"] == "B" else "sell"]
                     for t in sorted(tape, key=lambda t: -t["time"])[:12]],
            "all": bars, "names": dict((k, v) for k, v in MARKS.items() if k != "orderflow")}


def snapshot(coin, tf):
    coin = cc.clean_coin(coin)
    if tf not in FRAMES:
        raise cc.CryptoError("Use 1m or 5m.")

    def make():
        if time.monotonic() >= timed.down_until:
            try:
                return from_binance(coin, tf)
            except cc.CryptoError:
                try:
                    timed.binance("time")
                except cc.CryptoError:
                    timed.down_until = time.monotonic() + 600
        return from_hyperliquid(coin, tf)
    with lock:
        doc = dict(kept((coin, tf), 1.5, make))
        bars = doc.pop("all")
        if not bars:
            raise cc.CryptoError("No candles for %s." % coin)
        doc.update(signals((coin, tf, doc["source"]), bars, doc.pop("names")), bars=[b[:6] for b in bars[-BARS:]])
    doc.update(coin=coin, tf=tf, price=doc["tape"][0][0] if doc["tape"] else doc["bars"][-1][4])
    doc["lines"] = trade_lines(coin)
    return doc


foot_lock, seconds = threading.Lock(), {}


def second_candles(symbol, start, now):
    """One-second candles from start to now. Once loaded, only the new seconds are downloaded."""
    rows = seconds.get(symbol, {})
    if not rows or min(rows) > start + 60000 or max(rows) < now - 900000:
        rows = {}
    at = max(rows) if rows else start
    spans = [(a, min(a + 999999, now)) for a in range(at, now, 1000000)]
    with ThreadPoolExecutor(4) as pool:
        for part in pool.map(lambda s: ind.klines(symbol, "1s", *s), spans):
            rows.update((r[0], r) for r in part or [])
    for other in [s for s in seconds if s != symbol][:-2]:          # keep a few coins, not all, in a phone's memory
        del seconds[other]
    seconds[symbol] = dict((t, r) for t, r in rows.items() if t >= start)
    return seconds[symbol]


def foot(coin, tf):
    """The footprint chart with the running candle, for the Orderflow screen."""
    coin = cc.clean_coin(coin)
    if tf not in ("5m", "15m"):
        raise cc.CryptoError("Use 5m or 15m.")

    def make():
        now, step = cc.now_ms(), ind.TFS[tf]
        start = now // step * step - (ind.FOOT_BARS - 1) * step
        rows = second_candles(coin + "USDT", now // 900000 * 900000 - 7 * 900000 if tf == "15m" else start, now)
        got = ind.footprint(coin + "USDT", tf, now, running=True, fetch=lambda s, i, a, b: [rows[t] for t in sorted(rows) if a <= t <= b])
        if not got:
            raise cc.CryptoError("No trades for %s." % coin)
        bars = candles((coin, tf, "Binance"), step, lambda n: [ind.bar(b) for b in timed.binance("klines", symbol=coin + "USDT", interval=tf, limit=n)])
        ind.add_breakouts(got, bars[:-1], computed(coin, tf, bars[:-1]))
        return {"html": ind.calls_html(got, tf, running=True) + ind.foot_table(got, tf, trade_lines(coin), running=True)}
    with foot_lock:
        return kept((coin, tf, "foot"), 4, make)


def computed(coin, tf, closed):
    """The indicators, worked out again only when a candle has closed."""
    hit = cache.get((coin, tf, "computed"))
    if not hit or hit[0] != closed[-1][0]:
        hit = cache[coin, tf, "computed"] = (closed[-1][0], ind.compute(closed))
    return hit[1]


def trade_lines(coin):
    return [[n, p[k]] for p in (cc.read_json(cc.wpath("positions.json"), None) or {}).get("positions", []) if p["coin"] == coin
            for n, k in (("Entry", "entry"), ("SL", "stop"), ("TP", "target"))]


# ---------------------------------------------------------------- what the desk did

def note_calls(calls):
    """Remember long/short calls for the log: [(coin, state, price)]."""
    old = cc.read_json(cc.wpath("calls.json"), None) or []
    cc.write_json(cc.wpath("calls.json"), (old + [{"at": cc.now_ms(), "coin": c, "state": s, "price": p} for c, s, p in calls])[-KEEP:])


def events(ledger, bets, calls, count=12):
    """Newest first: [time in ms, tag, text, "win", "loss" or ""]."""
    out, coins = [], {}
    tone = lambda v: "win" if v > 0 else "loss" if v < 0 else ""
    for e in ledger:
        if not e.get("paper", True):
            continue
        coins[e.get("id")] = e.get("coin") or coins.get(e.get("id"))
        if e["type"] == "open":
            out.append([e["at"], e["side"].upper(), "%s %s at %s" % (cc.fmt_qty(e["qty"], None), e["coin"], d.price(e["price"])), ""])
        elif e["type"] == "close":
            why = e["reason"].lower()
            tag = "TP" if "target" in why else "SL" if "stop" in why else "TIME" if "time" in why else "CLOSED"
            out.append([e["at"], tag, "%s %s at %s" % (e["coin"], d.money(e["pnl_usd"], True), d.price(e["price"])), tone(e["pnl_usd"])])
        elif e["type"] == "stop_moved":
            out.append([e["at"], "SL MOVED", "%s to %s" % (coins.get(e.get("id")) or e["symbol"], d.price(e["to"])), ""])
    for b in bets:
        out.append([b["at"], b["side"].upper(), "%s from %s, %s timed" % (b["coin"], d.price(b["entry"]), timed.span(b["minutes"])), ""])
        if b.get("result"):
            out.append([b["end"], {"win": "WON", "loss": "LOST"}.get(b["result"], "REFUND"), "%s %s timed" % (b["coin"], d.money(b["pnl"], True)), tone(b["pnl"])])
    for c in calls:
        out.append([c["at"], "SIGNAL", "%s %s at %s" % (c["coin"], c["state"], d.price(c["price"])), ""])
    return sorted(out, key=lambda e: -e[0])[:count]


def portfolio(s, positions):
    now = [p.get("unrealized_usd") for p in positions if p.get("paper", True)]
    known = [x for x in now if x is not None]
    total, wins = s["balance"] - s["start"] + sum(known), sum(e["pnl_usd"] > 0 for e in s["trades"])
    n = len(s["trades"])
    best = max((e["pnl_usd"] for e in s["trades"]), default=None)
    return total, [("Balance", d.money(s["balance"])), ("Open now", "%s in %d" % (d.money(sum(known), True), len(now)) if known else "no price" if now else "none"),
                   ("Trades", "%d, %dW %dL" % (n, wins, n - wins)), ("Win rate", "n/a" if not n else "%.0f%%" % (100.0 * wins / n)),
                   ("Best trade", "n/a" if best is None else d.money(best, True)), ("Worst drop", d.money(s["drawdown"]))]


def ago(ms):
    m = max(0, int(ms // 60000))
    return "just now" if m < 1 else "%dm ago" % m if m < 60 else "%dh %02dm ago" % (m // 60, m % 60)


def newest_html(ind_doc, now):
    rows = [[c, "▲ BUY" if side == "buy" else "▼ SELL", ago(now - last["at"] - ind.TFS["15m"]), ", ".join(names),
             ", ".join("%+.2fR of %d" % (r["avg_r"], r["n"]) if r["n"] else "none" for r in past), d.price(last["price"])]
            for c, side, names, last, past in ind.newest(ind_doc or {})]
    return d.table(["Coin", "Signal", "When", "From", "Past result", "Price then"], rows, "No signals yet. They come with the first scan.")


def html(s, positions, log, table, ind_doc=None, now=0):
    total, facts = portfolio(s, positions)
    tone = "win" if total > 0 else "loss" if total < 0 else ""
    few = "" if len(s["trades"]) >= 30 else '<p class="mute">Too early to judge: %d of 30 closed trades.</p>' % len(s["trades"])
    lines = "".join('<li class="%s"><time>%s</time><b class="t-%s">%s</b><span>%s</span></li>' % (
        e[3], esc(d.when(e[0]).replace(" UTC", "")), esc(e[1].split()[0].lower()), esc(e[1]), esc(e[2])) for e in log)
    return """<section data-tab="live" class="wide fresh folio"><h2>Portfolio<span>practice money, started with %s</span></h2>
<div class="pf"><div><p class="big %s">%s <small>%+.1f%%</small></p><dl class="acct">%s</dl>%s</div><div>%s</div></div></section>
<section data-tab="live" class="wide here" hidden><div class="act"><button type="button" class="b" data-act="buy">Buy, price up</button><button type="button" class="s" data-act="sell">Sell, price down</button><button type="button" data-act="auto">Auto</button><button type="button" class="big-only" data-act="up">Up, 5 min</button><button type="button" class="big-only" data-act="down">Down, 5 min</button></div>
<div class="lh"><h2 id="lname"></h2><b id="lprice"></b><span id="lchange"></span><span class="tf"><button type="button" data-tf="1m" aria-pressed="true">1m</button><button type="button" data-tf="5m" aria-pressed="false">5m</button></span><span id="lread" class="mute"></span></div>
<svg id="lsvg" role="img" aria-label="Live candles with EMA 9, EMA 21 and volume"></svg><p class="mute" id="lnote">Loading live prices...</p></section>
<section data-tab="live" class="wide here" hidden><h2>Buy and sell signals<span id="lsigh"></span></h2><table class="sg"><thead><tr><th>From</th><th>Signal</th><th>When, UTC</th><th>Past result</th></tr></thead><tbody id="lsig"></tbody></table><p class="mute">Past result: average per trade after costs, where 1R is the amount risked. Below zero lost money.</p></section>
<div class="tri"><section data-tab="live" class="here" hidden><h2>Order book<span id="ltick"></span></h2><table class="ob"><thead><tr><th>Price</th><th>Size</th><th>Sum $</th></tr></thead><tbody id="lbook"></tbody></table></section>
<section data-tab="live" class="here" hidden><h2>Market trades</h2><table class="ob"><thead><tr><th>Price</th><th>Size</th><th>Time</th></tr></thead><tbody id="ltape"></tbody></table></section>
<section data-tab="live" class="fresh logs"><h2>Log<span>what your desk did, UTC</span></h2>%s</section></div>
<section data-tab="live" class="wide fresh"><h2>Positions (%d)</h2>%s</section>
<section data-tab="live" class="wide newest"><h2>Newest signal on every coin<span>15m candles</span></h2>%s</section>""" % (
        d.money(s["start"]), tone, d.money(total, True), 100 * total / s["start"], "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), esc(v)) for k, v in facts), few,
        d.equity_svg(s), "<ul class=\"log\">%s</ul>" % lines if lines else '<p class="empty">Nothing yet. Type auto or buy btc.</p>', len(positions), table, newest_html(ind_doc, now))


CSS = """
.folio{outline:2px solid var(--up);outline-offset:-2px}.pf{display:grid;grid-template-columns:minmax(280px,1fr) 2fr;gap:20px;align-items:center}.big{font-size:40px;line-height:1.1;font-weight:600;margin:4px 0 10px}.big small{font-size:18px}.big.win,.log .win b{color:var(--up)}.big.loss,.log .loss b{color:var(--down)}
.act .big-only{display:none}@media(min-width:821px){.act .big-only{display:block}}
.tri{display:grid;grid-template-columns:1fr 1fr 1.3fr;gap:1px;background:var(--rule);grid-column:1/-1}.tri>section{background:var(--card);padding:12px;min-width:0}
.lh{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 14px;margin-bottom:4px}.lh h2{margin:0}#lprice{font-size:24px}.tf button{background:none;border:0;border-bottom:3px solid transparent;min-width:44px;min-height:44px;color:var(--mute)}.tf button[aria-pressed=true]{color:var(--cmd);border-color:var(--cmd)}#lsvg{height:340px;touch-action:pan-y}.ref{stroke:var(--cmd);stroke-dasharray:5 4}svg .rl{fill:var(--cmd);font-weight:600;paint-order:stroke;stroke:var(--card);stroke-width:5px}svg .pl{fill:var(--ink);font-weight:600}.last{stroke:var(--ink);stroke-dasharray:2 3}.v{fill-opacity:.45;stroke:none}
.ob{table-layout:fixed}.ob th,.ob td,.ob td:last-child{min-width:0;padding:3px 0;border:0;text-align:right;white-space:nowrap;overflow:hidden}.ob th:first-child,.ob td:first-child{text-align:left}.ob th:first-child{width:40%}.ob .buy td:first-child{color:var(--up)}.ob .sell td:first-child{color:var(--down)}.ob .mid td{text-align:left;font-size:18px;font-weight:600;padding:6px 0}
.sg th,.sg td,.sg td:last-child{min-width:0;padding:7px 8px 7px 0}.sg .buy td:nth-child(2){color:var(--up);font-weight:600}.sg .sell td:nth-child(2){color:var(--down);font-weight:600}#lsvg .tag{font-size:12px;paint-order:stroke;stroke:var(--card);stroke-width:4px;font-weight:700}
.log{list-style:none;margin:0;padding:0}.log li{display:grid;grid-template-columns:86px 76px 1fr;gap:8px;padding:6px 8px;border-top:1px solid var(--rule)}.log time{color:var(--mute)}.log .win,.log .loss{border:1px solid var(--up);margin-top:4px}.log .loss{border-color:var(--down)}.t-signal{color:var(--cmd)}.t-long{color:var(--up)}.t-short{color:var(--down)}
@media(min-width:821px){[data-tab=chart] .act{display:none}}
@media(max-width:820px){.pf{grid-template-columns:minmax(0,1fr);gap:8px}.js[data-show=live] [data-tab=live]:not([hidden]){display:block}.js .tri{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.js:not([data-show=live]) .tri{display:none}.tri .logs{grid-column:1/-1}.ob{font-size:12.5px}.tri>section{padding:12px 8px}.tri .logs{padding:12px}#lsvg{height:290px}}
"""

JS = """
let tf='1m',ldoc=null,lpick=null,lbusy=false;const el=i=>document.getElementById(i),dp=p=>p>=10000?1:p>=100?2:p>=1?4:p>=.1?5:p>=.01?6:7,num=(x,n)=>x.toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}),short=x=>x>=1e6?num(x/1e6,2)+'M':x>=1e3?num(x/1e3,1)+'k':x>=1?num(x,2):x.toPrecision(3),hms=t=>new Date(t).toISOString().slice(11,19);
const row=(c,cells,bar)=>{const r=document.createElement('tr');r.className=c;cells.forEach(t=>{const x=document.createElement('td');x.textContent=t;r.append(x)});if(bar!=null)r.style.background='linear-gradient(to left,color-mix(in srgb,var(--'+(c=='buy'?'up':'down')+') 28%,transparent) '+bar+'%,transparent '+bar+'%)';return r};
function avg(b,n){let e=null;return b.map((x,i)=>{e=e==null?x[4]:e+(x[4]-e)*2/(n+1);return i<n-1?null:e})}
function drawLive(){const s=el('lsvg'),D=ldoc;if(!D||!s.clientWidth)return;const W=s.clientWidth,H=s.clientHeight,rt=74,all=D.bars,n=Math.min(all.length,Math.max(30,Math.floor((W-rt)/8))),from=all.length-n,b=all.slice(from),e9=avg(all,9).slice(from),e21=avg(all,21).slice(from),h0=8,h1=H*.76,v1=H-22,q=dp(D.price);
let lo=Math.min(...b.map(x=>x[3])),hi=Math.max(...b.map(x=>x[2]));const pad=(hi-lo||hi*1e-4)*.06;lo-=pad;hi+=pad;const w=(W-rt)/n,X=i=>(i+.5)*w,Y=p=>h0+(h1-h0)*(hi-p)/(hi-lo),mv=Math.max(...b.map(x=>x[5]))||1,f=x=>x.toFixed(1);let o='';
for(let k=0;k<4;k++){const p=lo+(hi-lo)*(k+.5)/4;o+=`<line class="grid" x1="0" x2="${W-rt}" y1="${f(Y(p))}" y2="${f(Y(p))}"/><text x="${W-rt+6}" y="${f(Y(p)+4)}">${num(p,q)}</text>`}
for(let i=Math.floor(n/8);i<n;i+=Math.ceil(n/4))o+=`<text x="${f(X(i))}" y="${H-5}" text-anchor="middle">${hms(b[i][0]).slice(0,5)}</text>`;
b.forEach((x,i)=>{const c=x[4]>=x[1]?'up':'down',t=Y(Math.max(x[1],x[4])),z=Y(Math.min(x[1],x[4])),vh=(v1-h1-10)*x[5]/mv;o+=`<line class="${c}" x1="${f(X(i))}" x2="${f(X(i))}" y1="${f(Y(x[2]))}" y2="${f(Y(x[3]))}"/><rect class="${c}" stroke="none" x="${f(X(i)-w*.35)}" y="${f(t)}" width="${f(w*.7)}" height="${f(Math.max(1,z-t))}"/><rect class="${c} v" x="${f(X(i)-w*.35)}" y="${f(v1-vh)}" width="${f(w*.7)}" height="${f(vh)}"/>`});
[[e9,'--e9'],[e21,'--e21']].forEach(([a,c])=>{o+=`<polyline class="l" style="stroke:var(${c})" points="${a.map((v,i)=>v==null?'':f(X(i))+','+f(Y(v))).join(' ')}"/>`});
const shown=(D.marks||[]).map(([t,sd,k])=>[b.findIndex(x=>x[0]==t),sd,k]).filter(x=>x[0]>=0);shown.forEach(([i,sd,k],j)=>{const y=sd>0?Math.min(h1+4,Y(b[i][3])+14):Math.max(h0+8,Y(b[i][2])-6),end=j==shown.length-1;o+=`<text class="tag ${sd>0?'up':'down'}" x="${f(Math.max(end?34:8,Math.min(W-rt-(end?34:8),X(i))))}" y="${f(y)}" text-anchor="middle">${sd>0?'▲':'▼'}${end?(sd>0?' BUY ':' SELL ')+k:k}</text>`});
D.lines.forEach(([t,p])=>{const y=Y(p);if(p>lo&&p<hi)o+=`<line class="ref" x1="0" x2="${W-rt}" y1="${f(y)}" y2="${f(y)}"/><text class="rl" x="4" y="${f(y-4)}">${t} ${num(p,q)}</text>`});
const off=D.lines.filter(([t,p])=>p<=lo||p>=hi);[['▲',off.filter(x=>x[1]>=hi),h0+10],['▼',off.filter(x=>x[1]<=lo),h1-4]].forEach(([a,l,y])=>{if(l.length)o+=`<text class="rl" x="4" y="${f(y)}">${a} ${l.map(([t,p])=>t+' '+num(p,q)).join(', ')}</text>`});
const y=Math.max(h0,Math.min(h1,Y(D.price)));o+=`<line class="last" x1="0" x2="${W-rt}" y1="${f(y)}" y2="${f(y)}"/><rect x="${W-rt+1}" y="${f(y-11)}" width="${rt-1}" height="22" style="fill:var(--ink)"/><text x="${W-rt+6}" y="${f(y+5)}" style="fill:var(--bg);font-weight:600">${num(D.price,q)}</text>`;
s.setAttribute('viewBox',`0 0 ${W} ${H}`);s.innerHTML=o;s._pick=x=>{const i=Math.floor(x/w);lpick=i>=0&&i<n?b[i][0]:null;readLive()};readLive()}
function readLive(){const D=ldoc,q=dp(D.price),x=D.bars.find(x=>x[0]==lpick)||D.bars[D.bars.length-1];el('lread').textContent=hms(x[0]).slice(0,5)+'  O '+num(x[1],q)+'  H '+num(x[2],q)+'  L '+num(x[3],q)+'  C '+num(x[4],q)}
async function liveTick(){if(!HERE||lbusy||document.hidden||!el('lsvg').clientWidth)return;lbusy=true;const want=coin||'BTC',f=tf;try{const r=await fetch('/live?coin='+encodeURIComponent(want)+'&tf='+f);const D=await r.json();if(!r.ok)throw D.error;if(want!=(coin||'BTC')||f!=tf)return;ldoc=D;const q=dp(D.price);
el('lname').textContent=D.coin;el('lprice').textContent=num(D.price,q);const c=el('lchange');c.textContent=D.change==null?'':(D.change>=0?'+':'')+D.change.toFixed(2)+'% in 24h';c.style.color=D.change>=0?'var(--up)':'var(--down)';
const B=D.book,m=Math.max(B.asks.length?B.asks[B.asks.length-1][2]:1,B.bids.length?B.bids[B.bids.length-1][2]:1),k=(c,x)=>row(c,[num(x[0],q),short(x[1]),short(x[2])],100*x[2]/m),mid=row('mid',['']);mid.firstChild.colSpan=3;mid.firstChild.textContent=num(D.price,q);
el('lbook').replaceChildren(...B.asks.slice().reverse().map(x=>k('sell',x)),mid,...B.bids.map(x=>k('buy',x)));el('ltick').textContent='steps of '+B.tick;el('ltape').replaceChildren(...D.tape.map(x=>row(x[3],[(x[3]=='buy'?'▲':'▼')+num(x[0],q),short(x[1]),hms(x[2])])));
el('lsigh').textContent=D.coin+', '+D.tf+' candles';el('lsig').replaceChildren(...D.signals.map(x=>row(x.side||'none',[x.name,x.side?(x.side=='buy'?'▲ BUY':'▼ SELL'):'none yet',x.side?hms(x.at).slice(0,5)+' at '+num(x.price,q):'',x.past])));if(!D.signals.length)el('lsig').replaceChildren(row('none',['Not enough history yet']));
drawLive();el('lnote').textContent='Live from '+D.source+', every 3 seconds. ▲ buy, ▼ sell: E EMA, S Sniper, T Trend, F Orderflow. Orange EMA 9, blue EMA 21. Tap a candle for its numbers.'}catch(e){el('lnote').textContent='Live prices stopped: '+(typeof e=='string'?e:'no answer from Termux')+'. Trying again.'}finally{lbusy=false}}
if(HERE){$('.here').forEach(e=>e.hidden=false);el('lsvg').addEventListener('pointerdown',e=>el('lsvg')._pick&&el('lsvg')._pick(e.clientX-el('lsvg').getBoundingClientRect().left));addEventListener('resize',drawLive);
$('[data-tf]').forEach(b=>b.onclick=()=>{tf=b.dataset.tf;lpick=null;$('[data-tf]').forEach(x=>x.setAttribute('aria-pressed',x==b));liveTick()});setInterval(liveTick,3000);liveTick();
let ftf='15m',fbusy=false;const footTick=async()=>{const want=coin,f=ftf,box=$('.fbox').find(e=>e.clientWidth);if(!box||fbusy||document.hidden)return;fbusy=true;const note=box.previousElementSibling;try{const r=await fetch('/foot?coin='+encodeURIComponent(want)+'&tf='+f),D=await r.json();if(!r.ok)throw D.error;if(want!=coin||f!=ftf)return;
const was=box.querySelector('.scroll'),end=!was||!box.dataset.live||was.scrollLeft+was.clientWidth>was.scrollWidth-20,x=was?was.scrollLeft:0;box.innerHTML=D.html;box.dataset.live=1;const s=box.querySelector('.scroll');s.scrollLeft=end?s.scrollWidth:x;note.textContent='Live, every 5 seconds, from 1-second candles. The last column is still filling.'}catch(e){note.textContent='Live orderflow stopped: '+(typeof e=='string'?e:'no answer from Termux')+'. Showing the last one.'}finally{fbusy=false}};
$('[data-ftf]').forEach(b=>{b.parentNode.hidden=false;b.onclick=()=>{ftf=b.dataset.ftf;$('[data-ftf]').forEach(x=>x.setAttribute('aria-pressed',x.dataset.ftf==ftf));footTick()}});setInterval(footTick,5000);$('[data-pick],[data-go]').forEach(b=>b.addEventListener('click',()=>setTimeout(footTick,0)));footTick()}
"""
