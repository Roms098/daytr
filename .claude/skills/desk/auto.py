"""Long, short or wait: one fixed rule on 1-hour candles, with its stop (SL) and target (TP).

    python3 auto.py              every coin on the page now, saved to crypto/auto.json
    python3 auto.py BTC ETH      only these
    python3 auto.py --test       the rule's past record on about a year of candles

Long when all four agree: the adaptive trend is up, EMA 9 > 21 > 55, price is above EMA 200, and buyers led the
last 3 candles. Short is the mirror. It counts as "now" only for FRESH candles after they first agree, because
that is what was tested. The stop is 2x the usual 1-hour move (ATR), the target twice that, out after 4 days.

RECORD is what --test printed on 28 Dec 2026. It lost a little on average, and the range
includes zero: no edge was found, so it is for practice. The first ten coins alone gave -0.07R over 2,479 trades. The ten
added later were picked because they trade a lot today, which flatters their past.
"""

import argparse
import math
import sys
from concurrent.futures import ThreadPoolExecutor

import indicators as ind          # also puts cryptocore on the path
import cryptocore as cc

COINS = ["BTC", "ETH", "SOL", "XRP", "ZEC", "HYPE", "BNB", "DOGE", "NEAR", "PUMP",
         "TAO", "STRK", "ENA", "UNI", "WLD", "SUI", "ADA", "LINK", "LTC", "AVAX"]          # also the coins on the page
TF, HOUR, FRESH, HOLD = "1h", 3600000, 2, "4d"
RECORD = {"n": 4742, "avg_r": -0.017, "win_rate": 0.354, "low": -0.051, "high": 0.017}          # low and high: 90% range
LABELS = ("trend line", "EMA 9/21/55", "EMA 200", "orderflow")


def rule(bars, x):
    """(+1 long, -1 short, 0 not agreed) for every candle, and each check's own side for the last one."""
    c = [b[cc.C] for b in bars]
    slow = cc.ema(c, 200)
    sign = lambda v: (v > 0) - (v < 0)
    out, votes = [0] * len(bars), (0, 0, 0, 0)
    for i in range(210, len(bars)):
        fast, slope = sign(x["e9"][i] - x["e21"][i]), sign(x["e21"][i] - x["e55"][i])
        votes = (x["side"][i], fast if fast == slope else 0, sign(c[i] - slow[i]), sign(sum(x["delta"][i - 2:i + 1])))
        out[i] = votes[0] if votes[0] and len(set(votes)) == 1 else 0
    return out, votes


def starts(agree):
    return [s if s and s != p else 0 for p, s in zip([0] + agree, agree)]


def read(coin, now, fetch=ind.klines):
    coin = cc.clean_coin(coin)
    bars = ind.load(coin + "USDT", TF, now, pages=1, fetch=fetch)
    if len(bars) < 300:
        raise cc.CryptoError("%s has too little history for this rule." % coin)
    x = ind.compute(bars)
    agree, votes = rule(bars, x)
    side, age = agree[-1], 0
    while side and agree[-2 - age] == side:
        age += 1
    price, stop = bars[-1][cc.C], ind.STOP_ATR * x["atr"][-1]
    state = "wait" if not side else ("long" if side > 0 else "short") if age < FRESH else "late"
    lean = side or (1 if sum(votes) > 0 else -1 if sum(votes) < 0 else 0)
    return {"coin": coin, "price": price, "state": state, "side": "long" if lean > 0 else "short" if lean < 0 else None, "hours": age,
            "candle": bars[-1][cc.T], "missing": [n for n, v in zip(LABELS, votes) if v != lean] if lean and not side else [],
            "stop_pct": 100 * stop / price, "stop": price - lean * stop, "target": price + lean * stop * ind.TARGET_R}


def too_thin():
    """Coins the risk check would block on the exchange used here, because too little of them is traded."""
    floor = float(cc.load_config().get("min_quote_volume_usd") or 0) / 4
    try:
        venue = cc.get_venue()
        tickers = venue.tickers()
        return set(m["coin"] for m in venue.markets() if ((tickers.get(m["symbol"]) or {}).get("quote_volume") or 0) < floor)
    except cc.CryptoError:
        return set()          # the risk check still has the last word on every order


def why(r):
    if r["state"] == "thin":
        return "%s, but too little of it is traded here for your risk rules" % r["side"]
    if r["state"] in ("long", "short"):
        return "all signals agree"
    if r["state"] == "late":
        return "%s started %dh ago, too late to join" % (r["side"], r["hours"])
    return "signals are split evenly" if not r["side"] else "leans %s, but not: %s" % (r["side"], ", ".join(r["missing"]))


def word(r):
    return {"long": "LONG now", "short": "SHORT now"}.get(r["state"], "WAIT")


def record_line():
    return "This rule's past: %+.2fR a trade after costs, %.0f%% wins, over %s trades. %s" % (
        RECORD["avg_r"], RECORD["win_rate"] * 100, format(RECORD["n"], ","), "It loses money." if RECORD["high"] < 0 else "No edge found.")


def look(coins, now):
    """(readings, coins that did not load)"""
    def one(c):
        try:
            return read(c, now)
        except cc.CryptoError as e:
            return str(e)
    with ThreadPoolExecutor(5) as pool:
        thin = pool.submit(too_thin)
        got = list(pool.map(one, coins))
    for r in got:
        if isinstance(r, dict) and r["state"] in ("long", "short") and r["coin"] in thin.result():
            r["state"] = "thin"
    return [r for r in got if isinstance(r, dict)], [e for e in got if isinstance(e, str)]


def explain(r):
    out = ["%s: %s (%s)" % (r["coin"], word(r), why(r))]
    if r["state"] == "late":
        out.append("Wait for the signals to split and agree again.")
    elif r["state"] == "wait":
        out.append("It checks again when each 1-hour candle closes.")
    return "\n".join(out + [record_line()])


def rows(doc):
    P, now = cc.fmt_price, lambda r: r["state"] in ("long", "short")
    return [[r["coin"], word(r), P(r["stop"]) if now(r) else "", P(r["target"]) if now(r) else "", why(r)]
            for r in sorted(doc["coins"], key=lambda r: not now(r))]


def test(now, pages=9):
    def one(c):
        bars = ind.load(c + "USDT", TF, now, pages=pages)
        return bars, ind.compute(bars)
    results, orig = [], cc.net_r
    with ThreadPoolExecutor(5) as pool:
        data = list(pool.map(one, COINS))

    def keep(*a):
        results.append(orig(*a))
        return results[-1]
    cc.net_r = keep
    try:
        for bars, x in data:
            ind.record(bars, x["atr"], starts(rule(bars, x)[0]))
    finally:
        cc.net_r = orig
    n, avg = len(results), sum(results) / len(results)
    cc.out("%d trades, %+.3fR a trade (90%% range %+.3f to %+.3f), %.1f%% wins, %d candles a coin" % (
        n, avg, avg - 1.645 * cc.stdev(results) / math.sqrt(n), avg + 1.645 * cc.stdev(results) / math.sqrt(n),
        100 * sum(r > 0 for r in results) / n, len(data[0][0])))


def main():
    p = argparse.ArgumentParser(description="Long, short or wait, with a stop and target. Never places orders.")
    p.add_argument("coins", nargs="*")
    p.add_argument("--test", action="store_true", help="measure the rule on past candles")
    a = p.parse_args()
    now = cc.now_ms()
    if a.test:
        test(now)
        return 0
    good, bad = look(a.coins or COINS, now)
    for r in good:
        cc.out("%-5s %-9s  %s" % (r["coin"], word(r), why(r)))
    cc.out(record_line())
    if good and not a.coins:
        cc.write_json(cc.wpath("auto.json"), {"as_of": now, "coins": good})
    if bad:
        sys.stderr.write("%d of %d coins did not load: %s\n" % (len(bad), len(good) + len(bad), bad[0]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(cc.run(main))
