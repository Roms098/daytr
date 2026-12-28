#!/usr/bin/env python3
"""Four chart indicators on closed candles, their past record, and a chart.

    python3 indicators.py BTC --tf 15m        reading, record and crypto/chart-BTC-15m.html
    python3 indicators.py BTC ETH SOL --tf 1h

ema        EMA 9/21 cross with a bull/bear score (after "Sniper Entry/Exit V.02")
sniper     EMA 9/21 cross that needs 5 of 10 points (after "Precision Sniper")
trend      a trailing line, tight in a trend and wide in chop (after "Self-Aware Trend System")
orderflow  buyers against sellers in each candle, with a footprint (method from Roms098/ptesting)

The first three are our own versions of the published ideas, not copies of the
TradingView scripts, so their signals will differ from TradingView's.
Data: Binance spot candles, which report how much of the volume was bought at
the market. No key. Shows readings only; it never places an order.
"""

import argparse
import html
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "crypto-setup"))
import cryptocore as cc  # noqa: E402

HOSTS = ("https://data-api.binance.vision", "https://api.binance.com")
TFS = {"5m": 300000, "15m": 900000, "1h": 3600000}
BUY = 7                       # bar index of dollars bought at the market; 0-6 are cryptocore's T..QV
NEED = 5                      # sniper points out of 10
FOOT_BARS, FOOT_ROWS = 8, 24
FINE = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
COSTS = {"taker": 0.0005, "maker": 0.0002, "slippage": 0.0003}
STOP_ATR, TARGET_R, MAX_BARS = 2.0, 2.0, 96
# flowtest.py on BTC, ETH, SOL and XRP, 21 to 28 Dec 2026: average R after costs, trades. Random entries gave
# +0.01R of 78 on 15m and -0.16R of 280 on 5m.
CALL_RECORD = {("15m", "stack"): (-0.53, 69),
               ("15m", "absorb"): (-0.14, 110),
               ("15m", "breakout"): (0.06, 60),
               ("5m", "stack"): (-0.28, 252),
               ("5m", "absorb"): (-0.30, 329),
               ("5m", "breakout"): (-0.23, 207)}
NAMES = {"ema": "EMA 9/21 cross", "sniper": "Sniper 10-point", "trend": "Adaptive trend", "orderflow": "Orderflow"}
esc = lambda x: html.escape(str(x), quote=True)


# ---------------------------------------------------------------- data

def klines(symbol, interval, start, end):
    err = None
    for host in HOSTS:
        try:
            return cc.HTTP.request("GET", host + "/api/v3/klines", params={
                "symbol": symbol, "interval": interval, "startTime": start, "endTime": end, "limit": 1000})
        except cc.CryptoError as e:
            err = e
    raise cc.CryptoError("Binance spot candles for %s did not load: %s" % (symbol, err))


def bar(r):
    """One Binance candle as a tuple: time, open, high, low, close, volume, dollars, dollars bought."""
    return (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[7]), float(r[10]))


def load(symbol, tf, now, pages=3, fetch=klines):
    """Closed candles only, oldest first."""
    step = TFS[tf]
    end = now // step * step
    start, spans = end - pages * 1000 * step, [(end - k * 1000 * step, end - (k - 1) * 1000 * step - 1) for k in range(pages, 0, -1)]
    path = cc.wpath("cache", "bars-%s-%s-%d.json" % (symbol, tf, pages)) if fetch is klines and pages <= 3 else None
    rows, saved = {}, (cc.read_json(path, None) or {}) if path else {}
    if saved.get("rows") and saved["from"] <= start and saved["rows"][-1][0] >= end - 900 * step:
        rows = dict((r[0], tuple(r)) for r in saved["rows"] if r[0] >= start)          # closed candles never change
        spans = [(saved["rows"][-1][0] + step, end - 1)] if saved["rows"][-1][0] + step < end else []
    for a, b in spans:
        for r in fetch(symbol, tf, a, b) or []:
            if r[0] + step <= now:
                rows[r[0]] = bar(r)
    out = [rows[t] for t in sorted(rows)]
    if path and spans and out:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        cc.write_json(path, {"from": start, "rows": out})
    return out


# ---------------------------------------------------------------- indicators

def adx(bars, n=14):
    """(adx, +DI, -DI), Wilder."""
    size = len(bars)
    out, plus, minus = [None] * size, [None] * size, [None] * size
    tr = p = m = d = 0.0
    for i in range(1, size):
        up, dn = bars[i][cc.H] - bars[i - 1][cc.H], bars[i - 1][cc.L] - bars[i][cc.L]
        t = max(bars[i][cc.H] - bars[i][cc.L], abs(bars[i][cc.H] - bars[i - 1][cc.C]), abs(bars[i][cc.L] - bars[i - 1][cc.C]))
        keep = 1.0 if i <= n else 1 - 1.0 / n
        tr, p, m = tr * keep + t, p * keep + (up if up > dn and up > 0 else 0), m * keep + (dn if dn > up and dn > 0 else 0)
        if i < n or not tr:
            continue
        plus[i], minus[i] = 100 * p / tr, 100 * m / tr
        dx = 100 * abs(p - m) / (p + m) if p + m else 0.0
        if i < 2 * n:
            d += dx / n
        else:
            d = (d * (n - 1) + dx) / n
        if i >= 2 * n - 1:
            out[i] = d
    return out, plus, minus


def day_vwap(bars):
    out, day, pv, vol = [], None, 0.0, 0.0
    for b in bars:
        if b[cc.T] // 86400000 != day:
            day, pv, vol = b[cc.T] // 86400000, 0.0, 0.0
        pv += (b[cc.H] + b[cc.L] + b[cc.C]) / 3 * b[cc.V]
        vol += b[cc.V]
        out.append(pv / vol if vol else b[cc.C])
    return out


def adaptive_trend(bars, atr, n=20):
    """SuperTrend whose width goes from 1.5 ATR (clean trend) to 4 ATR (chop).
    Clean means price travelled far for the ground it covered over n bars."""
    line, side, quality = [None] * len(bars), [0] * len(bars), [None] * len(bars)
    for i in range(n, len(bars)):
        if atr[i] is None:
            continue
        path = sum(abs(bars[k][cc.C] - bars[k - 1][cc.C]) for k in range(i - n + 1, i + 1))
        quality[i] = abs(bars[i][cc.C] - bars[i - n][cc.C]) / path if path else 0.0
        width = (4.0 - 2.5 * quality[i]) * atr[i]
        c, mid = bars[i][cc.C], (bars[i][cc.H] + bars[i][cc.L]) / 2
        if not side[i - 1]:
            side[i] = 1 if c >= bars[i - n][cc.C] else -1
            line[i] = mid - side[i] * width
            continue
        s, old = side[i - 1], line[i - 1]
        if s * (c - old) < 0:
            side[i], line[i] = -s, mid + s * width
        else:
            side[i], line[i] = s, max(old, mid - width) if s > 0 else min(old, mid + width)
    return line, side, quality


def compute(bars):
    c = [b[cc.C] for b in bars]
    e9, e21, e55, rsi, atr = cc.ema(c, 9), cc.ema(c, 21), cc.ema(c, 55), cc.rsi(c), cc.atr(bars)
    macd = [a - b if a is not None and b is not None else None for a, b in zip(cc.ema(c, 12), cc.ema(c, 26))]
    first = next((i for i, x in enumerate(macd) if x is not None), len(macd))
    signal = [None] * first + cc.ema(macd[first:], 9)
    strength, plus, minus = adx(bars)
    vwap, vol = day_vwap(bars), cc.sma([b[cc.V] for b in bars], 20)
    line, side, quality = adaptive_trend(bars, atr)
    delta = [2 * b[BUY] - b[cc.QV] for b in bars]
    share = [d / b[cc.QV] if b[cc.QV] else 0.0 for d, b in zip(delta, bars)]
    n = len(bars)
    bull, points = [None] * n, [None] * n
    signals = dict((k, [0] * n) for k in NAMES)
    for i in range(60, n):
        if strength[i] is None or signal[i] is None:
            continue
        ups = [e9[i] > e21[i], c[i] > e55[i], c[i] > vwap[i], rsi[i] > 50, macd[i] > signal[i], plus[i] > minus[i]]
        bull[i] = round(100.0 * sum(ups) / len(ups))
        cross = 1 if e9[i] > e21[i] and e9[i - 1] <= e21[i - 1] else -1 if e9[i] < e21[i] and e9[i - 1] >= e21[i - 1] else 0

        def score(s):
            return sum([s * (e9[i] - e21[i]) > 0, s * (e21[i] - e55[i]) > 0, s * (c[i] - e55[i]) > 0, s * (rsi[i] - 50) > 0,
                        s * (macd[i] - signal[i]) > 0, s * macd[i] > 0, s * (c[i] - vwap[i]) > 0,
                        bars[i][cc.V] > vol[i], strength[i] > 20, s * (plus[i] - minus[i]) > 0])
        points[i] = (score(1), score(-1))
        if cross:
            if (bull[i] if cross > 0 else 100 - bull[i]) > 60:
                signals["ema"][i] = cross
            right_side = cross * (c[i] - e9[i]) > 0 and cross * (c[i] - e21[i]) > 0
            if right_side and 25 < rsi[i] < 75 and score(cross) >= NEED:
                signals["sniper"][i] = cross
        if side[i] and side[i - 1] and side[i] != side[i - 1]:
            signals["trend"][i] = side[i]
        # aggressive buying (or selling) on busy volume that also moved the price out of the last 5 bars
        busy = bars[i][cc.V] > 1.5 * vol[i]
        if busy and share[i] > 0.15 and c[i] > max(b[cc.H] for b in bars[i - 5:i]):
            signals["orderflow"][i] = 1
        elif busy and share[i] < -0.15 and c[i] < min(b[cc.L] for b in bars[i - 5:i]):
            signals["orderflow"][i] = -1
    return {"e9": e9, "e21": e21, "e55": e55, "rsi": rsi, "atr": atr, "adx": strength, "bull": bull, "points": points,
            "line": line, "side": side, "quality": quality, "delta": delta, "share": share, "signals": signals}


def record(bars, atr, sig):
    """Every signal traded the same way: in at the next open, stop 2 ATR, target 2R, out after 96 bars,
    one trade at a time, after fees and slippage (funding is not counted). A candle touching both is a stop."""
    results, i = [], 0
    while i < len(bars) - 1:
        s = sig[i]
        if not s or not atr[i]:
            i += 1
            continue
        entry, risk = bars[i + 1][cc.O], STOP_ATR * atr[i]
        stop, target = entry - s * risk, entry + s * TARGET_R * risk
        end = None
        for k in range(i + 1, min(i + 1 + MAX_BARS, len(bars))):
            b = bars[k]
            if (b[cc.L] <= stop) if s > 0 else (b[cc.H] >= stop):
                worst = min(stop, b[cc.O]) if s > 0 else max(stop, b[cc.O])
                end = (k, worst, "stop")
            elif (b[cc.H] >= target) if s > 0 else (b[cc.L] <= target):
                end = (k, target, "target")
            elif k == i + MAX_BARS:
                end = (k, b[cc.C], "open")
            if end:
                break
        if not end:
            break                                   # still running at the last candle: not a result yet
        results.append(cc.net_r("long" if s > 0 else "short", entry, end[1], end[2], risk, COSTS))
        i = end[0]
    n = len(results)
    if not n:
        return {"n": 0, "avg_r": None, "lo": None, "hi": None, "win_rate": None, "verdict": "no trades"}
    avg = sum(results) / n
    err = 1.645 * cc.stdev(results) / math.sqrt(n) if n > 1 else None
    lo, hi = (avg - err, avg + err) if err is not None else (None, None)
    verdict = ("too few trades to judge" if n < 30 else "lost money" if hi < 0 else
               "made money in this window; not proof" if lo > 0 else "cannot be told from luck")
    return {"n": n, "avg_r": avg, "lo": lo, "hi": hi, "win_rate": sum(r > 0 for r in results) / n, "verdict": verdict}


# ---------------------------------------------------------------- footprint (method from Roms098/ptesting)

def nice_tick(span, rows):
    raw = max(span, 1e-12) / rows
    p = 10 ** math.floor(math.log10(raw))
    return next(m * p for m in (1, 2, 2.5, 5, 10) if m * p >= raw * (1 - 1e-9))


def imbalances(lv, least):
    """({level: 1 where buying is 3x the selling one level below, -1 for the mirror}, longest run of each)"""
    marks, stack, run, last, ks = {}, {1: 0, -1: 0}, 0, 0, range(min(lv), max(lv) + 1)
    for k in ks:
        sold, bought = lv.get(k, (0, 0))
        m = (1 if k > ks[0] and bought >= least and bought >= 3 * lv.get(k - 1, (0, 0))[0] else
             -1 if k < ks[-1] and sold >= least and sold >= 3 * lv.get(k + 1, (0, 0))[1] else 0)
        run, last = run + 1 if m and m == last else 1 if m else 0, m
        if m:
            marks[k] = m
            stack[m] = max(stack[m], run)
    return marks, stack


def flow_calls(trades, ohlc):
    """{"stack": side, "absorb": side} for one candle: 3 imbalances in a row, and one side leading by 5% of the
    dollars while price went the other way. It uses only that candle, cut in about ten price steps, so a call on a
    closed candle never changes."""
    o, h, l, c = ohlc
    tick, lv, calls = nice_tick(max(h - l, c * 1e-5), 10), {}, {}          # a flat candle still gets a sane step
    for _, side, p, usd in trades:
        p = min(h, max(l, p))          # an average of a very small trade can round to outside the candle
        lv.setdefault(int(math.floor(p / tick + 1e-9)), [0.0, 0.0])[side] += usd
    total = sum(sum(v) for v in lv.values())
    if not total:
        return calls
    stack = imbalances(lv, total / 40)[1]
    if (stack[1] >= 3) != (stack[-1] >= 3):
        calls["stack"] = 1 if stack[1] >= 3 else -1
    share = sum(v[1] - v[0] for v in lv.values()) / total
    if abs(share) > 0.05 and share * (c - o) < 0:
        calls["absorb"] = 1 if c > o else -1
    return calls


def footprint(symbol, tf, now, fetch=klines, bars=FOOT_BARS, running=False):
    """Dollars sold and bought per price level, from one-second candles for the biggest coins and one-minute
    candles for the rest and above 15m, which keeps the download small on a phone."""
    step = TFS[tf]
    fine, fine_ms = ("1s", 1000) if step <= 900000 and (running or symbol in FINE) else ("1m", 60000)
    end = now // step * step
    trades, at, ohlc = [], end - bars * step + (step if running else 0), {}
    end = now if running else end
    while at < end:
        stop = min(end, at + 1000 * fine_ms)
        for r in fetch(symbol, fine, at, stop - 1) or []:
            if float(r[5]) > 0:
                o = ohlc.setdefault(int(r[0]) // step * step, [float(r[1]), float(r[2]), float(r[3]), 0])
                o[1], o[2], o[3] = max(o[1], float(r[2])), min(o[2], float(r[3])), float(r[4])
            vol, usd, bvol, busd = float(r[5]), float(r[7]), float(r[9]), float(r[10])
            for side, v, u in ((1, bvol, busd), (0, vol - bvol, usd - busd)):
                if v > 1e-9 and u > 0:
                    trades.append((int(r[0]) // step * step, side, u / v, u))
        at = stop
    if not trades:
        return None
    prices = [t[2] for t in trades]
    tick = nice_tick(max(prices) - min(prices), FOOT_ROWS)
    cells = {}
    for t, side, p, usd in trades:
        cells.setdefault(t, {}).setdefault(int(math.floor(p / tick + 1e-9)), [0.0, 0.0])[side] += usd
    least = sum(t[3] for t in trades) / len(cells) / 40      # a quiet level cannot shout
    out = []
    for t in sorted(cells):
        lv, marks = cells[t], imbalances(cells[t], least)[0]
        out.append({"t": t, "o": ohlc[t][0], "h": ohlc[t][1], "l": ohlc[t][2], "c": ohlc[t][3], "levels": dict((k, tuple(v)) for k, v in lv.items()), "marks": marks,
                    "poc": max(lv, key=lambda k: sum(lv[k])), "delta": sum(v[1] - v[0] for v in lv.values()),
                    "total": sum(sum(v) for v in lv.values())})
        out[-1]["calls"] = flow_calls([x for x in trades if x[0] == t], ohlc[t])
    return {"tick": tick, "bars": out}


def flow_read(bars, ind, foot):
    """One plain sentence about the last closed candle."""
    d, up = ind["share"][-1], bars[-1][cc.C] - bars[-2][cc.C]
    text = "%s led by %.0f%% of volume" % ("buyers" if d > 0 else "sellers", abs(d) * 100) if abs(d) >= 0.01 else "buyers and sellers even"
    if up > 0 and d < -0.05:
        text += "; price rose while sellers led, a weak rise"
    elif up < 0 and d > 0.05:
        text += "; price fell while buyers led, buying is being absorbed"
    if foot:
        f = foot["bars"][-1]
        if "stack" in f["calls"]:
            text += "; stacked %s at 3+ price levels" % ("buying" if f["calls"]["stack"] > 0 else "selling")
    return text


def last_signal(bars, sig):
    for i in range(len(bars) - 1, -1, -1):
        if sig[i]:
            return {"side": "buy" if sig[i] > 0 else "sell", "bars_ago": len(bars) - 1 - i, "at": bars[i][cc.T], "price": bars[i][cc.C]}
    return None


# ---------------------------------------------------------------- one coin

def analyse(coin, tf, now, fetch=klines):
    coin = cc.clean_coin(coin)
    symbol = coin + "USDT"
    bars = load(symbol, tf, now, fetch=fetch)
    if len(bars) < 300:
        raise cc.CryptoError("%s has only %d closed %s candles; 300 are needed" % (symbol, len(bars), tf))
    ind = compute(bars)
    try:
        foot, foot_error = footprint(symbol, tf, now, fetch=fetch), None
        if foot:
            add_breakouts(foot, bars, ind)
    except cc.CryptoError as e:
        foot, foot_error = None, str(e)
    bull, pts, q = ind["bull"][-1], ind["points"][-1], ind["quality"][-1]
    now_text = {"ema": "bull %d%% / bear %d%%" % (bull, 100 - bull),
                "sniper": "buy points %d, sell points %d of 10" % pts,
                "trend": "%s, line at %s, trend quality %.0f%%" % ("up" if ind["side"][-1] > 0 else "down", cc.fmt_price(ind["line"][-1]), q * 100),
                "orderflow": flow_read(bars, ind, foot)}
    rows = [{"key": k, "name": NAMES[k], "now": now_text[k], "last": last_signal(bars, ind["signals"][k]),
             "record": record(bars, ind["atr"], ind["signals"][k])} for k in NAMES]
    return {"coin": coin, "symbol": symbol, "tf": tf, "as_of": now, "from": bars[0][cc.T], "price": bars[-1][cc.C],
            "indicators": rows, "footprint_error": foot_error}, bars, ind, foot


def record_words(r):
    if not r["n"]:
        return "no trades in this window"
    return "%+.2fR a trade over %d (%s)" % (r["avg_r"], r["n"], r["verdict"])


def newest(doc):
    """Each coin's newest signals, freshest first: [coin, "buy" or "sell", names, last signal, their records]."""
    out = []
    for c in doc.get("coins", []):
        fired = [r for r in c["indicators"] if r["last"]]
        ago = min((r["last"]["bars_ago"] for r in fired), default=None)
        for side in ("buy", "sell"):
            hit = [r for r in fired if r["last"]["bars_ago"] == ago and r["last"]["side"] == side]
            if hit:
                out.append([c["coin"], side, [r["name"] for r in hit], hit[0]["last"], [r["record"] for r in hit]])
    return sorted(out, key=lambda r: r[3]["bars_ago"])


def last_words(s):
    return "none" if not s else "%s, %s" % (s["side"].upper(), "on the last candle" if not s["bars_ago"] else "%d candle%s ago" % (s["bars_ago"], "" if s["bars_ago"] == 1 else "s"))


# ---------------------------------------------------------------- chart

CSS = """
:root{color-scheme:light;--bg:#f6f6f5;--card:#fff;--ink:#191919;--mute:#666;--rule:#e4e4e2;--up:#257de0;--down:#dc3c3d;--e9:#f47230;--e21:#008a17;--e55:#6a4ce2;--trend:#191919}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#101010;--card:#191919;--ink:#efefef;--mute:#9c9c9c;--rule:#303030;--up:#338ced;--down:#eb6263;--e9:#e76624;--e21:#0aac23;--e55:#9887ef;--trend:#efefef}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}main{max-width:1180px;margin:auto;padding:24px 16px 48px;display:grid;gap:16px}
h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 8px}p{margin:0 0 8px}.mute{color:var(--mute)}
section{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:16px;min-width:0}.warn{border:2px solid var(--down)}
.scroll{overflow-x:auto}svg{width:100%;min-width:760px;height:auto;display:block}svg text{fill:var(--mute);font-size:12px}
.up{fill:var(--up);stroke:var(--up)}.down{fill:var(--down);stroke:var(--down)}.grid{stroke:var(--rule)}.l{fill:none;stroke-width:2}
svg .tag{font-weight:700;stroke:none}svg .tag.up{fill:var(--up)}svg .tag.down{fill:var(--down)}.hit{fill:transparent}.hit:hover{fill:var(--mute);fill-opacity:.15}
.key{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;color:var(--mute);margin-bottom:8px}.key i{display:inline-block;width:18px;border-top:3px solid;margin-right:6px;vertical-align:middle}
#read{min-height:23px;font-variant-numeric:tabular-nums}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 14px 7px 0;border-top:1px solid var(--rule);min-width:120px}thead th{border-top:0;color:var(--mute);font-weight:500;font-size:13px}
.foot{font-size:12px}.foot tbody th{position:sticky;left:0;background:var(--card)}.foot td,.foot th{min-width:0;padding:2px 6px;text-align:center;white-space:nowrap;border:1px solid var(--rule)}.foot td.poc{outline:2px solid var(--ink);outline-offset:-2px}
svg.fp .fc{stroke:none}svg.fp .bk{fill:var(--card)}svg.fp .ft{fill:var(--ink);text-anchor:middle}svg.fp .im{fill:var(--imb,#2563eb);font-weight:700}svg.fp .poc{fill:none;stroke:var(--ink);stroke-width:2}svg.fp .dup{fill:var(--up)}svg.fp .ddown{fill:var(--down)}
.foot b.b{color:var(--up)}.foot b.s{color:var(--down)}
"""
JS = """document.querySelectorAll('.new').forEach(x=>x.scrollLeft=x.scrollWidth);document.querySelectorAll('.hit').forEach(h=>h.addEventListener('pointerenter',()=>{document.getElementById('read').textContent=h.dataset.t}))"""


def short(x):
    a = abs(x)
    return ("%.1fM" % (x / 1e6) if a >= 1e6 else "%.0fk" % (x / 1e3) if a >= 1e3 else "%.0f" % x)


def chart_svg(bars, ind, show=90):
    a = max(0, len(bars) - show)
    view = range(a, len(bars))
    W, top, H, low, R = 1100, 16, 400, 90, 78
    vals = [bars[i][k] for i in view for k in (cc.H, cc.L)] + [ind[k][i] for i in view for k in ("e9", "e21", "e55", "line") if ind[k][i]]
    hi, lo = max(vals), min(vals)
    pad = (hi - lo) * 0.08 or hi * 0.01
    hi, lo = hi + pad, lo - pad
    w = (W - R) / float(len(view))
    x = lambda i: (i - a + 0.5) * w
    y = lambda p: top + (H - top) * (hi - p) / (hi - lo)
    base, peak = H + 24 + low / 2, max(abs(ind["delta"][i]) for i in view) or 1.0
    s = []
    for k in range(5):
        p = lo + (hi - lo) * (k + 0.5) / 5
        s.append('<line class="grid" x1="0" x2="%d" y1="%.1f" y2="%.1f"/><text x="%d" y="%.1f">%s</text>' % (W - R, y(p), y(p), W - R + 6, y(p) + 4, esc(cc.fmt_price(p))))
    for i in view:
        b = bars[i]
        cls = "up" if b[cc.C] >= b[cc.O] else "down"
        t, h = y(max(b[cc.O], b[cc.C])), max(1.0, abs(y(b[cc.O]) - y(b[cc.C])))
        d = ind["delta"][i] / peak * low / 2
        s.append('<g class="%s"><line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f"/><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f"/></g>' % (
            cls, x(i), x(i), y(b[cc.H]), y(b[cc.L]), x(i) - w * .32, t, w * .64, h))
        s.append('<rect class="%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>' % (
            "up" if d >= 0 else "down", x(i) - w * .32, base - max(d, 0), w * .64, max(abs(d), .5)))
    for key, var in (("e9", "e9"), ("e21", "e21"), ("e55", "e55")):
        pts = " ".join("%.1f,%.1f" % (x(i), y(ind[key][i])) for i in view if ind[key][i])
        s.append('<polyline class="l" style="stroke:var(--%s)" points="%s"/>' % (var, pts))
    run = []
    for i in list(view) + [None]:
        if i is None or (run and ind["side"][i] != ind["side"][run[-1]]):
            s.append('<polyline class="l" style="stroke:var(--trend)" stroke-dasharray="5 4" points="%s"/>' % " ".join("%.1f,%.1f" % (x(k), y(ind["line"][k])) for k in run))
            run = []
        if i is not None and ind["line"][i]:
            run.append(i)
    letter = {"ema": "E", "sniper": "S", "trend": "T", "orderflow": "F"}
    for i in view:
        for side, cls in ((1, "up"), (-1, "down")):
            got = "".join(letter[k] for k in NAMES if ind["signals"][k][i] == side)
            if got:
                yy = min(H - 2, y(bars[i][cc.L]) + 16) if side > 0 else max(12, y(bars[i][cc.H]) - 7)
                s.append('<text class="tag %s" text-anchor="middle" x="%.1f" y="%.1f">%s%s</text>' % (cls, x(i), yy, "▲" if side > 0 else "▼", got))
    s.append('<text x="0" y="%d">Buyers minus sellers, per candle</text>' % (H + 18))
    s.append('<text x="%d" y="%.1f">±%s</text>' % (W - R + 6, base + 4, esc(short(peak))))
    for i in view:
        b = bars[i]
        words = "%s   open %s  high %s  low %s  close %s   buyers minus sellers $%s (%+.0f%%)   bull score %s%%" % (
            cc.fmt_utc(b[cc.T]), cc.fmt_price(b[cc.O]), cc.fmt_price(b[cc.H]), cc.fmt_price(b[cc.L]), cc.fmt_price(b[cc.C]),
            short(ind["delta"][i]), ind["share"][i] * 100, ind["bull"][i])
        s.append('<rect class="hit" x="%.1f" y="0" width="%.1f" height="%d" data-t="%s"/>' % (x(i) - w / 2, w, H + 24 + low, esc(words)))
    return '<svg viewBox="0 0 %d %d" role="img" aria-label="Candles with indicators and buyer minus seller volume">%s</svg>' % (W, H + 28 + low, "".join(s))


CALLS = {("stack", 1): "Strong buyers", ("stack", -1): "Strong sellers", ("absorb", 1): "Sellers absorbed",
         ("absorb", -1): "Buyers absorbed", ("breakout", 1): "Breakout up", ("breakout", -1): "Breakout down"}
CALL_NAMES = {"stack": "Strong side, 3 in a row", "absorb": "Absorption", "breakout": "Orderflow breakout"}


def call_side(calls):
    """+1 buy, -1 sell, 0 when the calls disagree."""
    return list(calls.values())[0] if len(set(calls.values())) == 1 else 0


def call_words(calls):
    return [CALLS[k, v] for k, v in calls.items()]


def add_breakouts(foot, bars, ind):
    """Put the tested orderflow indicator's signals on the footprint's own columns."""
    fired = dict((b[cc.T], s) for b, s in zip(bars, ind["signals"]["orderflow"]) if s)
    for b in foot["bars"]:
        if b["t"] in fired:
            b["calls"]["breakout"] = fired[b["t"]]


def calls_html(foot, tf, running=False):
    """The newest call of each kind, with what the same call did before."""
    rows = []
    for k, name in CALL_NAMES.items():
        hit = next((b for b in reversed(foot["bars"][:-1] if running else foot["bars"]) if k in b["calls"]), None)
        r = CALL_RECORD.get((tf, k))
        rows.append('<tr class="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            "" if not hit else "buy" if hit["calls"][k] > 0 else "sell", name, "none" if not hit else "▲ BUY" if hit["calls"][k] > 0 else "▼ SELL",
            esc(cc.fmt_utc(hit["t"], date=False).replace(" UTC", "")) if hit else "", "%+.2fR of %d" % r if r else "not tested"))
    return '<table class="sg"><thead><tr><th>From</th><th>Signal</th><th>Candle, UTC</th><th>Past result</th></tr></thead><tbody>%s</tbody></table>' % "".join(rows)


def foot_table(foot, tf, lines=(), running=False):
    """The footprint as a chart: every column sits at its price, with its candle on the left."""
    P, tick, bars, W, H, C = cc.fmt_price, foot["tick"], foot["bars"], 118, 21, 14
    keys = [k for b in bars for k in b["levels"]]
    hi, lo = max(keys), min(keys)
    top, right = 104, 78
    width, height = len(bars) * W + right, top + (hi - lo + 1) * H + 78
    y = lambda price: top + (hi + 1 - price / tick) * H          # a level k covers k*tick up to (k+1)*tick
    ky = lambda k: top + (hi - k) * H
    most = max(sum(v) for b in bars for v in b["levels"].values()) or 1
    o = []
    for k in range(hi, lo - 1, -1):
        if (k - lo) % 2 == 0:
            o.append('<line class="grid" x1="0" x2="%d" y1="%d" y2="%d"/><text x="%d" y="%d">%s</text>' % (
                width - right, ky(k) + H // 2, ky(k) + H // 2, width - right + 8, ky(k) + 15, esc(P(k * tick))))
    for n, b in enumerate(bars):
        x, side = n * W, "up" if b["c"] >= b["o"] else "down"
        body = sorted((y(b["o"]), y(b["c"])))
        o.append('<line class="%s" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/><rect class="%s" stroke="none" x="%d" y="%.1f" width="7" height="%.1f"/>' % (
            side, x + 7, x + 7, y(b["h"]), y(b["l"]), side, x + 4, body[0], max(2, body[1] - body[0])))
        o.append('<rect class="bk" x="%d" y="%d" width="%d" height="%d"/>' % (x + C, ky(max(b["levels"])) - 34, W - C - 4, (max(b["levels"]) - min(b["levels"]) + 1) * H + 68))
        for k, (sold, bought) in b["levels"].items():
            m, tone = b["marks"].get(k), "up" if bought > sold else "down"
            t = lambda v, on: '<tspan class="im">%s</tspan>' % short(v) if on else short(v)
            o.append('<rect class="fc %s" x="%d" y="%d" width="%d" height="%d" style="fill-opacity:%.2f"/><text class="ft" x="%d" y="%d">%s×%s</text>' % (
                tone, x + C, ky(k), W - C - 4, H - 1, 0.12 + 0.5 * (sum((sold, bought)) / most) ** 0.6, x + C + (W - C - 4) // 2, ky(k) + 15, t(sold, m == -1), t(bought, m == 1)))
        o.append('<rect class="poc" x="%d" y="%d" width="%d" height="%d"/>' % (x + C, ky(b["poc"]), W - C - 4, H - 1))
        mid, first, last = x + C + (W - C - 4) // 2, ky(max(b["levels"])), ky(min(b["levels"])) + H
        d = '<tspan class="d%s">Δ %s%s</tspan>' % ("up" if b["delta"] >= 0 else "down", "+" if b["delta"] >= 0 else "-", short(abs(b["delta"])))
        for at, text in ((first - 21, d), (first - 6, "Σ " + short(b["total"])), (last + 15, "Σ " + short(b["total"])), (last + 30, d)):
            o.append('<text class="ft" x="%d" y="%d">%s</text>' % (mid, at, text))
        if b["calls"] and not (running and b is bars[-1]):          # a half-filled candle proves nothing yet
            side, words = call_side(b["calls"]), call_words(b["calls"])
            for n_, text in enumerate(reversed(words)):
                o.append('<text class="ft im" x="%d" y="%d">%s</text>' % (mid, first - 37 - 15 * n_, text))
            if side:
                o.append('<text class="ft sigt d%s" x="%d" y="%d">%s</text>' % ("up" if side > 0 else "down", mid, first - 39 - 15 * len(words), "▲ BUY" if side > 0 else "▼ SELL"))
        o.append('<text x="%d" y="%d" text-anchor="middle">%s</text>' % (mid, height - 8, "now" if running and b is bars[-1] else esc(cc.fmt_utc(b["t"], date=False).replace(" UTC", ""))))
    for name, price in lines:
        if lo * tick <= price <= (hi + 1) * tick:
            o.append('<line class="ref" x1="0" x2="%d" y1="%.1f" y2="%.1f"/><text class="rl" x="%d" y="%.1f">%s %s</text>' % (
                width - right, y(price), y(price), width - right + 8, y(price) - 3, esc(name), esc(P(price))))
    return '<div class="scroll new"><svg class="fp" role="img" aria-label="Footprint chart: dollars sold and bought at each price" viewBox="0 0 %d %d" style="width:%dpx;min-width:%dpx;height:%dpx">%s</svg></div>' % (
        width, height, width, width, height, "".join(o))


def page(res, bars, ind, foot, simulated=False):
    rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        esc(r["name"]), esc(r["now"]), esc(last_words(r["last"])), esc(record_words(r["record"]))) for r in res["indicators"])
    foot_html = foot_table(foot, res["tf"]) if foot else "<p>No footprint: %s</p>" % esc(res["footprint_error"] or "no trades")
    return """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s %s</title><style>%s</style><main>
<header><h1>%s %s chart</h1><span class="mute">Binance spot, closed candles, %s. Price %s.</span></header>%s
<section><h2>Indicators</h2><div class="scroll"><table><thead><tr><th>Indicator</th><th>Now</th><th>Last signal</th><th>Past result after costs</th></tr></thead><tbody>%s</tbody></table></div>
<p class="mute">Past results use every signal since %s: in at the next open, stop 2 ATR, target twice the risk. R is the amount risked. Funding is not counted.</p></section>
<section><h2>Chart</h2><div class="key"><span><i style="color:var(--e9)"></i>EMA 9</span><span><i style="color:var(--e21)"></i>EMA 21</span><span><i style="color:var(--e55)"></i>EMA 55</span><span><i style="color:var(--trend);border-top-style:dashed"></i>Adaptive trend</span><span>▲ buy, ▼ sell: E EMA, S Sniper, T Trend, F Orderflow</span></div>
<p id="read" class="mute">Point at or tap a candle for its numbers.</p><div class="scroll new">%s</div></section>
<section><h2>Footprint: sold × bought, in dollars</h2><p class="mute">Outlined: the busiest price of that candle. ▲ buying is at least 3 times the selling one price below. ▼ selling is at least 3 times the buying one price above. This is what traded, not orders waiting.</p>%s</section>
</main><script>%s</script></html>""" % (
        esc(res["coin"]), esc(res["tf"]), CSS, esc(res["coin"]), esc(res["tf"]), esc(cc.fmt_utc(res["as_of"])), esc(cc.fmt_price(res["price"])),
        '<section class="warn">SIMULATED DATA: every number here is made up.</section>' if simulated else "", rows, esc(cc.fmt_utc(res["from"])),
        chart_svg(bars, ind), foot_html, JS)


def main():
    p = argparse.ArgumentParser(description="Indicators, their past record and a chart. Never places orders.")
    p.add_argument("coins", nargs="+")
    p.add_argument("--tf", choices=list(TFS), default="15m")
    a = p.parse_args()
    now, done, bad = cc.now_ms(), [], 0
    os.makedirs(cc.workdir(), exist_ok=True)

    def one(coin):
        try:
            return analyse(coin, a.tf, now)
        except cc.CryptoError as e:
            return e
    with ThreadPoolExecutor(5) as pool:
        got = list(pool.map(one, a.coins))
    for coin, g in zip(a.coins, got):
        if isinstance(g, cc.CryptoError):
            cc.out("%s: %s" % (coin, g))
            bad += 1
            continue
        res, bars, ind, foot = g
        path = cc.wpath("chart-%s-%s.html" % (res["coin"], a.tf))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page(res, bars, ind, foot))
        res["chart"] = os.path.basename(path)
        res["chart_html"] = chart_svg(bars, ind)
        res["foot_html"] = calls_html(foot, a.tf) + foot_table(foot, a.tf) if foot else "<p>No footprint: %s</p>" % esc(res["footprint_error"] or "no trades")
        done.append(res)
        cc.out("%s %s at %s | %s" % (res["coin"], a.tf, cc.fmt_price(res["price"]), os.path.abspath(path)))
        for r in res["indicators"]:
            cc.out("  %-16s %s | last signal: %s | past: %s" % (r["name"], r["now"], last_words(r["last"]), record_words(r["record"])))
    if done:
        cc.write_json(cc.wpath("indicators.json"), {"as_of": now, "coins": done})
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(cc.run(main))
